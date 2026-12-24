"""Students endpoints — list/get/create/update/delete (admin-only)."""

from datetime import date
from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from loguru import logger

from app.api.deps import RequireAdmin, RequirePractice, RequireStructure, require_any_permission
from app.db.session import SessionDep
from app.models.enums import StudentStatus, UserRole
from app.models.student import Student
from app.models.user import User
from app.schemas.common import CredentialsUpdate, Paginated
from app.schemas.student import (
    DeviceResetRequest,
    DeviceResetResult,
    PracticeExemptBulkRequest,
    PracticeExemptBulkResult,
    StaleAssignmentStudent,
    StaleCancelRequest,
    StaleCancelResult,
    StudentBulkDeleteError,
    StudentBulkDeleteRequest,
    StudentBulkDeleteResult,
    StudentCreate,
    StudentDailyHoursRead,
    StudentDailyHoursSet,
    StudentDevicePolicyUpdate,
    StudentPracticeHoursUpdate,
    StudentRead,
    StudentUpdate,
)
from app.services import audit_log as audit
from app.services import student_daily_hours as svc_daily_hours
from app.services import student_review as review_svc
from app.services.scoping import assert_faculty_scope, group_faculty_id, is_faculty_scoped
from app.services.student import bulk_reset_devices as svc_bulk_reset_devices
from app.services.student import create_student as svc_create_student
from app.services.student import delete_student as svc_delete_student
from app.services.student import get_student as svc_get_student
from app.services.student import list_students as svc_list_students
from app.services.student import reset_device as svc_reset_device
from app.services.student import update_credentials as svc_update_credentials
from app.services.student import update_student as svc_update_student

# O'qish (GET) — har qanday admin (biriktirish ustasi talabani tanlaydi), fakultet bo'yicha
# cheklangan.
# Yozish, o'chirish, login/parol, qurilma — faqat "structure" ruxsati bilan.
router = APIRouter(prefix="/students", tags=["students"])


def _check_faculty_access(user: Any, student: dict[str, Any], action: str = "ko'rish") -> None:
    # Guruhsiz talaba ham fakultet admini doirasidan tashqarida (ilgari har kim tahrirlay olardi)
    if is_faculty_scoped(user) and student.get("faculty_id") != user.faculty_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"Sizda boshqa fakultet talabasini {action} huquqi yo'q",
        )


@router.get("", response_model=Paginated[StudentRead])
async def list_students(
    db: SessionDep,
    user: RequireAdmin,
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    faculty_id: UUID | None = None,
    direction_id: UUID | None = None,
    group_id: UUID | None = None,
    course: int | None = Query(None, ge=1, le=5),
    academic_year_id: UUID | None = None,
    status_filter: StudentStatus | None = Query(None, alias="status"),
    has_assignment: bool | None = Query(None),
    has_device: bool | None = Query(None, description="Qurilmasi bog'langanlar"),
    has_contract: bool | None = Query(None, description="Shartnoma olganlar (ariza yoki rasmiy)"),
    desktop_device: bool | None = Query(
        None, description="Qurilmasi kompyuter yoki ilova ichidagi brauzerga bog'langanlar"
    ),
    search: str | None = Query(None, min_length=1, max_length=100),
    practice_exempt: bool | None = Query(None, description="2-OTM (saytda amaliyot o'tmaydi)"),
) -> Paginated[StudentRead]:
    if user.role == UserRole.ADMIN and user.faculty_id:
        faculty_id = user.faculty_id
    offset = (page - 1) * page_size
    items, total = await svc_list_students(
        db,
        offset,
        page_size,
        faculty_id,
        direction_id,
        group_id,
        course,
        academic_year_id,
        status_filter,
        search,
        has_assignment,
        has_device,
        has_contract,
        desktop_device,
        practice_exempt,
    )
    return Paginated(
        items=[StudentRead.model_validate(i) for i in items],
        total=total,
        page=page,
        page_size=page_size,
    )


# ─── Status / 2-OTM (2026-12-24) — statik yo'llar `/{id_}` dan OLDIN ─────────


@router.get(
    "/stale-assignments",
    response_model=list[StaleAssignmentStudent],
    summary="O'qimayotgan yoki 2-OTM, lekin hali tugamagan biriktirishi bor talabalar",
)
async def list_stale_assignments(
    db: SessionDep,
    user: RequireAdmin,
    student_ids: Annotated[list[UUID] | None, Query()] = None,
) -> list[StaleAssignmentStudent]:
    """Status o'zgarganda biriktirish avtomatik bekor qilinmaydi — admin shu ro'yxatni ko'radi."""
    rows = await review_svc.list_stale(db, user, student_ids)
    return [StaleAssignmentStudent.model_validate(r) for r in rows]


@router.post(
    "/stale-assignments/cancel",
    response_model=StaleCancelResult,
    summary="O'qimayotgan / 2-OTM talabalarning tugamagan biriktirishlarini bekor qilish",
)
async def cancel_stale_assignments(
    data: StaleCancelRequest, request: Request, db: SessionDep, user: RequirePractice
) -> StaleCancelResult:
    reason = data.reason.strip()
    ids, students = await review_svc.cancel_stale(db, user, data.student_ids, reason)
    if ids:
        await audit.log(
            db,
            actor=user,
            action="bulk_update",
            entity_type="practice_assignment",
            entity_id=None,
            summary=(
                f"Statusi o'zgargan / 2-OTM talabalar biriktirishlari bekor qilindi: "
                f"{len(ids)} ta ({len(students)} talaba)"
            ),
            metadata={
                "reason": reason,
                "assignment_ids": [str(i) for i in ids[:200]],
                "changes": [{"field": "status", "before": "active", "after": "cancelled"}],
            },
            request=request,
            subjects=students,
        )
        await db.commit()
    return StaleCancelResult(cancelled=len(ids), students=len(students))


@router.post(
    "/practice-exempt",
    response_model=PracticeExemptBulkResult,
    summary="2-OTM belgisini ommaviy qo'yish yoki olib tashlash",
)
async def bulk_practice_exempt(
    data: PracticeExemptBulkRequest, request: Request, db: SessionDep, user: RequireStructure
) -> PracticeExemptBulkResult:
    try:
        ids = await review_svc.set_practice_exempt(
            db, user, value=data.value, student_ids=data.student_ids, group_ids=data.group_ids
        )
    except ValueError as e:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(e)) from e
    stale = 0
    if ids:
        verb = "qo'yildi" if data.value else "olib tashlandi"
        await audit.log(
            db,
            actor=user,
            action="bulk_update",
            entity_type="student",
            entity_id=None,
            summary=f"2-OTM belgisi {verb}: {len(ids)} talaba",
            metadata={
                "changes": [
                    {"field": "practice_exempt", "before": not data.value, "after": data.value}
                ],
                "group_ids": [str(g) for g in data.group_ids],
            },
            request=request,
            subjects=ids,
        )
        await db.commit()
        if data.value:
            stale = len(await review_svc.list_stale(db, user, ids))
    return PracticeExemptBulkResult(updated=len(ids), student_ids=ids, stale_students=stale)


@router.get("/{id_}", response_model=StudentRead)
async def get_student(id_: UUID, db: SessionDep, user: RequireAdmin) -> StudentRead:
    student = await svc_get_student(db, id_)
    _check_faculty_access(user, student, "ko'rish")
    return StudentRead.model_validate(student)


@router.post(
    "",
    response_model=StudentRead,
    status_code=status.HTTP_201_CREATED,
    summary="Admin: yakka talaba qo'shish",
)
async def create_student(
    data: StudentCreate,
    request: Request,
    db: SessionDep,
    user: RequireStructure,
) -> StudentRead:
    # Fakultet admini faqat o'z fakulteti guruhiga talaba qo'sha oladi
    assert_faculty_scope(user, await group_faculty_id(db, data.group_id))
    result = await svc_create_student(db, data)
    full_name = f"{data.last_name} {data.first_name}".strip()
    await audit.log(
        db,
        actor=user,
        action="create",
        entity_type="student",
        entity_id=result["id"],
        summary=f"Yangi talaba: {full_name}",
        request=request,
    )
    await db.commit()
    return StudentRead.model_validate(result)


def _plain(value: Any) -> Any:
    return getattr(value, "value", value)


@router.patch(
    "/{id_}",
    response_model=StudentRead,
    summary="Admin: talaba ma'lumotlarini tahrirlash",
)
async def update_student(
    id_: UUID,
    data: StudentUpdate,
    request: Request,
    db: SessionDep,
    user: RequireStructure,
) -> StudentRead:
    before = await svc_get_student(db, id_)
    _check_faculty_access(user, before, "tahrirlash")
    # Guruh o'zgarishi tarixga ta'sir qiladi — oldingi qiymatni auditga yozib qo'yamiz,
    # keyin "qachon qaysi guruhdan qaysi guruhga o'tgan"ni tiklab bo'lsin.
    payload = data.model_dump(exclude_unset=True)
    if payload.get("group_id"):
        # Boshqa fakultet guruhiga ko'chirib yuborish ham taqiqlanadi
        assert_faculty_scope(user, await group_faculty_id(db, payload["group_id"]))
    old_group_id = before.get("group_id") if "group_id" in payload else None

    result = await svc_update_student(db, id_, data)
    full_name = result.get("full_name", "")
    metadata: dict[str, Any] = {"changed_fields": list(payload.keys())}
    if "group_id" in payload and str(old_group_id) != str(payload["group_id"]):
        metadata["group_change"] = {
            "from": str(old_group_id) if old_group_id else None,
            "to": str(payload["group_id"]) if payload["group_id"] else None,
        }
    # Status va 2-OTM statistikaga ta'sir qiladi — oldingi/yangi qiymat tarixda ko'rinsin
    changes = [
        {"field": f, "before": _plain(before.get(f)), "after": _plain(result.get(f))}
        for f in ("status", "practice_exempt")
        if f in payload and _plain(before.get(f)) != _plain(result.get(f))
    ]
    if changes:
        metadata["changes"] = changes
    await audit.log(
        db,
        actor=user,
        action="update",
        entity_type="student",
        entity_id=id_,
        summary=f"Talaba tahrirlandi: {full_name}",
        metadata=metadata,
        request=request,
    )
    await db.commit()
    return StudentRead.model_validate(result)


@router.post(
    "/bulk-delete",
    response_model=StudentBulkDeleteResult,
    summary="Admin: ko'p tanlangan talabalarni o'chirish",
)
async def bulk_delete_students(
    payload: StudentBulkDeleteRequest,
    request: Request,
    db: SessionDep,
    user: RequireStructure,
) -> StudentBulkDeleteResult:
    """Har bir talaba alohida o'chiriladi — biri xato bersa (masalan amaliyoti bor)
    qolganlari o'chaveradi va xatolar ro'yxatda qaytariladi."""
    deleted = 0
    failed: list[StudentBulkDeleteError] = []

    for sid in payload.ids:
        full_name: str | None = None
        try:
            student = await svc_get_student(db, sid)
            _check_faculty_access(user, student, "o'chirish")
            full_name = student.get("full_name")
            await svc_delete_student(db, sid)
            await audit.log(
                db,
                actor=user,
                action="delete",
                entity_type="student",
                entity_id=sid,
                summary=f"Talaba o'chirildi (ommaviy): {full_name or sid}",
                request=request,
                subjects=[sid],
            )
            await db.commit()
            deleted += 1
        except HTTPException as e:
            await db.rollback()
            failed.append(StudentBulkDeleteError(id=sid, full_name=full_name, error=str(e.detail)))
        except Exception:  # noqa: BLE001
            await db.rollback()
            # Xom xato (SQL, parametrlar) foydalanuvchiga ko'rsatilmaydi — logga yoziladi
            logger.exception(f"Talabani o'chirishda kutilmagan xato: {sid}")
            failed.append(
                StudentBulkDeleteError(id=sid, full_name=full_name, error="Kutilmagan xatolik")
            )

    return StudentBulkDeleteResult(requested=len(payload.ids), deleted=deleted, failed=failed)


@router.delete(
    "/{id_}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Admin: talabani o'chirish",
)
async def delete_student(
    id_: UUID, request: Request, db: SessionDep, user: RequireStructure
) -> None:
    # Snapshot for audit before delete
    student = await svc_get_student(db, id_)
    _check_faculty_access(user, student, "o'chirish")
    full_name = student.get("full_name", "")
    await svc_delete_student(db, id_)
    await audit.log(
        db,
        actor=user,
        action="delete",
        entity_type="student",
        entity_id=id_,
        summary=f"Talaba o'chirildi: {full_name}",
        request=request,
        subjects=[id_],
    )
    await db.commit()


@router.patch(
    "/{id_}/credentials",
    response_model=StudentRead,
    summary="Admin: talaba login/parolini yangilash",
)
async def update_student_credentials(
    id_: UUID, data: CredentialsUpdate, db: SessionDep, user: RequireStructure
) -> StudentRead:
    student = await svc_get_student(db, id_)
    _check_faculty_access(user, student, "tahrirlash")
    return StudentRead.model_validate(await svc_update_credentials(db, id_, data))


# Davomat sozlamasi — tuzilma yoki amaliyot moduli adminlari (davomat bilan ishlaydiganlar)
RequireStructureOrPractice = Annotated[
    User, Depends(require_any_permission("structure", "practice"))
]


@router.patch(
    "/{id_}/practice-hours",
    response_model=StudentRead,
    summary="Admin: talaba uchun individual kunlik majburiy amaliyot vaqti",
)
async def update_student_practice_hours(
    id_: UUID,
    payload: StudentPracticeHoursUpdate,
    request: Request,
    db: SessionDep,
    user: RequireStructureOrPractice,
) -> StudentRead:
    """`min_practice_minutes`: daqiqa (0–720); `null` — umumiy sozlamaga qaytarish."""
    student = await svc_get_student(db, id_)
    _check_faculty_access(user, student, "tahrirlash")
    old = student.get("min_practice_minutes")
    new = payload.min_practice_minutes
    if old != new:
        row = await db.get(Student, id_)
        assert row is not None  # svc_get_student 404 qaytargan bo'lardi
        row.min_practice_minutes = new
        await audit.log(
            db,
            actor=user,
            action="update",
            entity_type="student",
            entity_id=id_,
            summary=f"Kunlik majburiy vaqt o'zgartirildi: {student.get('full_name') or id_}",
            metadata={"changes": [{"field": "min_practice_minutes", "before": old, "after": new}]},
            request=request,
        )
        await db.commit()
    return StudentRead.model_validate(await svc_get_student(db, id_))


@router.patch(
    "/{id_}/device-policy",
    response_model=StudentRead,
    summary="Admin: talabaga kompyuterni bog'lash ruxsati",
)
async def update_student_device_policy(
    id_: UUID,
    payload: StudentDevicePolicyUpdate,
    request: Request,
    db: SessionDep,
    user: RequireStructure,
) -> StudentRead:
    """`allow_desktop_binding=true` — telefoni yo'q talaba profilini kompyuterga bog'lay oladi va
    kompyuterdan davomat belgilay oladi. Ilova ichidagi brauzer (webview) baribir rad etiladi."""
    student = await svc_get_student(db, id_)
    _check_faculty_access(user, student, "tahrirlash")
    old = bool(student.get("allow_desktop_binding"))
    new = payload.allow_desktop_binding
    if old != new:
        row = await db.get(Student, id_)
        assert row is not None  # svc_get_student 404 qaytargan bo'lardi
        row.allow_desktop_binding = new
        await audit.log(
            db,
            actor=user,
            action="update",
            entity_type="student",
            entity_id=id_,
            summary=(
                f"Kompyuterga bog'lash {'ruxsat etildi' if new else 'taqiqlandi'}: "
                f"{student.get('full_name') or id_}"
            ),
            metadata={
                "changes": [{"field": "allow_desktop_binding", "before": old, "after": new}],
                "username": student.get("username"),
            },
            request=request,
        )
        await db.commit()
    return StudentRead.model_validate(await svc_get_student(db, id_))


@router.post(
    "/{id_}/reset-device",
    response_model=StudentRead,
    summary="Admin: talabaning bog'langan qurilmasini o'chirish",
)
async def reset_student_device(
    id_: UUID, request: Request, db: SessionDep, user: RequireStructure
) -> StudentRead:
    student = await svc_get_student(db, id_)
    _check_faculty_access(user, student, "tahrirlash")
    updated = await svc_reset_device(db, id_)
    await audit.log(
        db,
        actor=user,
        action="device_reset",
        entity_type="student",
        entity_id=id_,
        summary=f"Qurilma uzildi: {student.get('full_name') or id_}",
        metadata={
            "affected_count": 1,
            "result": "ok",
            "before": {"device_label": student.get("device_label")},
            "username": student.get("username"),
        },
        request=request,
    )
    await db.commit()
    return StudentRead.model_validate(updated)


@router.post(
    "/bulk-reset-device",
    response_model=DeviceResetResult,
    summary="Admin: qurilmalarni ommaviy uzish (barchasi / fakultet / guruh / tanlangan)",
)
async def bulk_reset_devices(
    payload: DeviceResetRequest,
    request: Request,
    db: SessionDep,
    user: RequireStructure,
) -> DeviceResetResult:
    """`dry_run=true` — faqat nechta talabada qurilma bog'langanini hisoblaydi.
    Qo'llashda `confirm=true` shart. Uzilgan talabalar keyingi kirishda qayta
    autentifikatsiya qiladi (sessiyalar yopiladi); amal audit jurnaliga yoziladi."""
    if payload.scope == "group" and payload.group_id:
        assert_faculty_scope(user, await group_faculty_id(db, payload.group_id))
    res = await svc_bulk_reset_devices(db, payload, user)
    if not payload.dry_run:
        await audit.log(
            db,
            actor=user,
            action="device_reset",
            entity_type="student",
            entity_id=None,
            summary=(
                f"Qurilmalar ommaviy uzildi: {res['reset']} ta "
                f"({payload.scope}{' · ' + res['group_name'] if res.get('group_name') else ''}"
                f"{' · ' + res['faculty_name'] if res.get('faculty_name') else ''})"
            ),
            metadata={
                "affected_count": res["reset"],
                "students_total": res["students_total"],
                "bound": res["bound"],
                "result": "ok",
                "scope": payload.scope,
                "faculty_id": payload.faculty_id,
                "group_id": payload.group_id,
                "student_ids": payload.student_ids,
                "user_ids": res["user_ids"],
                "truncated": res["bound"] > len(res["user_ids"]),
            },
            request=request,
            subjects=await audit.students_of(
                db, "student", [*res["user_ids"], *(payload.student_ids or [])]
            ),
        )
        await db.commit()
    return DeviceResetResult(
        dry_run=payload.dry_run,
        scope=payload.scope,
        students_total=res["students_total"],
        bound=res["bound"],
        reset=res["reset"],
        faculty_name=res.get("faculty_name"),
        group_name=res.get("group_name"),
    )


# ─── Per-sana individual soat majburiyati (TZ item 5) ──────


@router.get(
    "/{id_}/daily-hours",
    response_model=list[StudentDailyHoursRead],
    summary="Admin: talabaning per-sana individual soat ro'yxati",
)
async def list_student_daily_hours(
    id_: UUID, db: SessionDep, user: RequireStructureOrPractice
) -> list[StudentDailyHoursRead]:
    student = await svc_get_student(db, id_)
    _check_faculty_access(user, student)
    rows = await svc_daily_hours.list_for_student(db, id_)
    return [StudentDailyHoursRead.model_validate(r) for r in rows]


@router.put(
    "/{id_}/daily-hours/{day}",
    response_model=StudentDailyHoursRead,
    summary="Admin: talaba uchun ma'lum sanaga individual soat belgilash",
)
async def set_student_daily_hours(
    id_: UUID,
    day: date,
    payload: StudentDailyHoursSet,
    request: Request,
    db: SessionDep,
    user: RequireStructureOrPractice,
) -> StudentDailyHoursRead:
    student = await svc_get_student(db, id_)
    _check_faculty_access(user, student, "tahrirlash")
    row = await svc_daily_hours.set_for_date(
        db, id_, day, payload.required_minutes, payload.note, user.id
    )
    await audit.log(
        db,
        actor=user,
        action="update",
        entity_type="student",
        entity_id=id_,
        summary=f"Kunlik individual soat belgilandi ({day}): {student.get('full_name') or id_}",
        metadata={
            "date": str(day),
            "required_minutes": payload.required_minutes,
            "note": payload.note,
        },
        request=request,
    )
    await db.commit()
    return StudentDailyHoursRead.model_validate(row)


@router.delete(
    "/{id_}/daily-hours/{day}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Admin: talaba uchun ma'lum sanadagi individual soatni bekor qilish",
)
async def delete_student_daily_hours(
    id_: UUID,
    day: date,
    request: Request,
    db: SessionDep,
    user: RequireStructureOrPractice,
) -> None:
    student = await svc_get_student(db, id_)
    _check_faculty_access(user, student, "tahrirlash")
    removed = await svc_daily_hours.delete_for_date(db, id_, day)
    if not removed:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Bu sana uchun individual soat yo'q")
    await audit.log(
        db,
        actor=user,
        action="delete",
        entity_type="student",
        entity_id=id_,
        summary=f"Kunlik individual soat bekor qilindi ({day}): {student.get('full_name') or id_}",
        metadata={"date": str(day)},
        request=request,
    )
    await db.commit()
