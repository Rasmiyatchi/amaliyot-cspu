"""Audit log service — yozish + ro'yxat olish + Excel eksport.

Jurnal append-only: DB trigger (`trg_audit_logs_append_only`) UPDATE/DELETE ni rad etadi,
API'da ham tahrirlash/o'chirish endpointlari yo'q. Ommaviy amallar bitta yozuv bilan
(`affected_count`, `result`) yoziladi; tahrirlashlar `changes: [{field, before, after}]`
ko'rinishida eski va yangi qiymatlarni saqlaydi.

2026-12-23: har bir yozuvga ta'sirlangan talabalar (`subject_student_ids`) qo'shiladi —
talaba «Tarix»i shu bo'yicha (eski yozuvlar obyekt bo'yicha) topiladi. Kirish yozuvlari
(`login`, `login_failed`) 12 oy saqlanadi va har kuni tozalanadi; boshqa amallar abadiy.
"""

import hashlib
from collections.abc import Iterable
from datetime import date, datetime, timedelta
from io import BytesIO
from typing import Any
from uuid import UUID

from fastapi import HTTPException, Request, status
from sqlalchemy import and_, func, or_, select, text
from sqlalchemy import inspect as sa_inspect
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.clock import UZB_TZ
from app.core.request_meta import client_ip
from app.models.academic import Direction, Group
from app.models.access_restriction import AccessRestriction
from app.models.attendance import AttendanceDay
from app.models.audit_log import AuditLog
from app.models.audit_log_hidden import AuditLogHidden
from app.models.contract import Contract
from app.models.final_report import FinalReport
from app.models.practice_application import PracticeApplication
from app.models.practice_assignment import PracticeAssignment
from app.models.student import Student
from app.models.supervisor import Supervisor
from app.models.task import JournalEntry, LessonAnalysis, Task
from app.models.user import User
from app.services.search_utils import like_pattern, normalized_col

#: Excel eksportidagi maksimal qatorlar — undan ko'pi filtr bilan toraytiriladi
EXPORT_MAX_ROWS = 10_000
#: Ommaviy amal metadata'sida saqlanadigan maksimal element (diff) soni
BULK_DETAIL_LIMIT = 300
#: Bitta yozuvdagi ta'sirlangan talabalar ro'yxatining chegarasi
SUBJECTS_LIMIT = 5000
#: Kirish yozuvlari — 12 oy saqlanadi (trigger ham shu muddatdan yangisini o'chirtirmaydi;
#: muddat migratsiyadagi trigger bilan bir xil bo'lishi shart — a7c9e1b3d5f2)
LOGIN_ACTIONS = ("login", "login_failed")
_PURGE_LOGINS_SQL = text(
    "DELETE FROM audit_logs WHERE id IN ("
    " SELECT id FROM audit_logs WHERE action IN ('login', 'login_failed')"
    " AND created_at < now() - interval '12 months' LIMIT :batch)"
)
#: Ma'lumotnomalar diff'ida uzun matn (masalan, shablon HTML) qisqartiriladi
CHANGE_TEXT_LIMIT = 300


def _full_name(user: User) -> str:
    parts = [user.last_name or "", user.first_name or ""]
    return " ".join(p for p in parts if p).strip() or user.username


def _jsonable(value: Any) -> Any:
    """UUID/sana/enum qiymatlarini JSON'ga yoziladigan ko'rinishga keltiradi."""
    if value is None or isinstance(value, bool | int | float | str):
        return value
    if isinstance(value, UUID):
        return str(value)
    if isinstance(value, datetime | date):
        return value.isoformat()
    if hasattr(value, "value"):  # StrEnum
        return value.value
    if isinstance(value, dict):
        return {str(k): _jsonable(v) for k, v in value.items()}
    if isinstance(value, list | tuple | set):
        return [_jsonable(v) for v in value]
    return str(value)


def diff(
    before: dict[str, Any], after: dict[str, Any], fields: Iterable[str] | None = None
) -> list[dict[str, Any]]:
    """Eski va yangi qiymatlar farqi — faqat o'zgargan maydonlar.

    `fields` berilsa shu maydonlar tekshiriladi, aks holda `after` kalitlari.
    """
    keys = list(fields) if fields is not None else list(after.keys())
    out: list[dict[str, Any]] = []
    for key in keys:
        old = _jsonable(before.get(key))
        new = _jsonable(after.get(key))
        if old != new:
            out.append({"field": key, "before": old, "after": new})
    return out


def _as_uuid(value: Any) -> UUID | None:
    if isinstance(value, UUID):
        return value
    try:
        return UUID(str(value)) if value else None
    except (TypeError, ValueError):
        return None


def _unique_ids(values: Iterable[Any]) -> list[UUID]:
    seen: dict[UUID, None] = {}
    for v in values:
        u = _as_uuid(v)
        if u is not None:
            seen.setdefault(u, None)
    return list(seen)[:SUBJECTS_LIMIT]


# Obyekt turi → biriktirish orqali talabaga bog'lanadigan model
_VIA_ASSIGNMENT: dict[str, Any] = {
    "attendance_day": AttendanceDay,
    "task": Task,
    "journal_entry": JournalEntry,
    "lesson_analysis": LessonAnalysis,
    "final_report": FinalReport,
}


async def resolve_subjects(
    db: AsyncSession, entity_type: str, entity_id: UUID | None
) -> list[UUID]:
    """Yozuv obyektidan ta'sirlangan talaba(lar)ni aniqlaydi (students.id).

    `student` — Student.id yoki User.id bo'lishi mumkin; `session`/`account` — User.id.
    O'chirilgan obyekt topilmaydi — bunday joylarda chaqiruvchi `subjects` ni o'zi beradi.
    """
    if entity_id is None:
        return []
    pa = PracticeAssignment
    stmt: Any
    if entity_type == "student":
        stmt = select(Student.id).where(or_(Student.id == entity_id, Student.user_id == entity_id))
    elif entity_type in ("session", "account"):
        stmt = select(Student.id).where(Student.user_id == entity_id)
    elif entity_type == "practice_assignment":
        stmt = select(pa.student_id).where(pa.id == entity_id)
    elif entity_type in _VIA_ASSIGNMENT:
        model = _VIA_ASSIGNMENT[entity_type]
        stmt = select(pa.student_id).join(model, model.assignment_id == pa.id)
        stmt = stmt.where(model.id == entity_id)
    elif entity_type == "access_restriction":
        stmt = (
            select(Student.id)
            .join(AccessRestriction, AccessRestriction.user_id == Student.user_id)
            .where(AccessRestriction.id == entity_id)
        )
    elif entity_type == "practice_application":
        stmt = select(PracticeApplication.student_id).where(PracticeApplication.id == entity_id)
    elif entity_type == "contract":
        rows = (
            await db.execute(select(Contract.students).where(Contract.id == entity_id))
        ).scalar_one_or_none() or []
        asn_ids = _unique_ids(r.get("assignment_id") for r in rows if isinstance(r, dict))
        if not asn_ids:
            return []
        stmt = select(pa.student_id).where(pa.id.in_(asn_ids))
    else:
        return []
    return _unique_ids((await db.execute(stmt)).scalars().all())


async def students_of(db: AsyncSession, entity_type: str, ids: Iterable[Any]) -> list[UUID]:
    """Ommaviy amallar uchun: obyektlar (biriktirish, davomat kuni, talaba…) → talabalar.

    Obyekt o'chirilishidan OLDIN chaqiriladi."""
    id_list = _unique_ids(ids)
    if not id_list:
        return []
    pa = PracticeAssignment
    stmt: Any
    if entity_type == "practice_assignment":
        stmt = select(pa.student_id).where(pa.id.in_(id_list))
    elif entity_type in _VIA_ASSIGNMENT:
        model = _VIA_ASSIGNMENT[entity_type]
        stmt = select(pa.student_id).join(model, model.assignment_id == pa.id)
        stmt = stmt.where(model.id.in_(id_list))
    elif entity_type == "student":
        stmt = select(Student.id).where(
            or_(Student.id.in_(id_list), Student.user_id.in_(id_list))
        )
    else:
        return []
    return _unique_ids((await db.execute(stmt)).scalars().all())


async def log(
    db: AsyncSession,
    *,
    actor: User | None,
    action: str,
    entity_type: str,
    entity_id: UUID | None,
    summary: str,
    metadata: dict[str, Any] | None = None,
    request: Request | None = None,
    subjects: Iterable[Any] | None = None,
) -> None:
    """Audit yozuvi qo'shadi. Hech qachon transaction'ni rollback qilmaydi.

    Asosiy commit'dan ALOHIDA flush qilinadi — caller commit qilishi kerak.
    Yozuv SAVEPOINT ichida qo'shiladi: audit xato bersa (masalan, talabani aniqlashda)
    faqat yozuv bekor bo'ladi, asosiy amal davom etadi; xato jim log qilinadi.

    `subjects` — ta'sirlangan talabalar (students.id); berilmasa obyektdan aniqlanadi,
    bo'sh ro'yxat — hech kim.
    """
    try:
        ip = None
        ua = None
        if request:
            ip = client_ip(request)
            ua = request.headers.get("user-agent")

        async with db.begin_nested():
            if subjects is None:
                subject_ids = await resolve_subjects(db, entity_type, entity_id)
            else:
                subject_ids = _unique_ids(subjects)
            entry = AuditLog(
                actor_user_id=actor.id if actor else None,
                actor_role=actor.role.value if actor else None,
                actor_name=_full_name(actor) if actor else None,
                action=action,
                entity_type=entity_type,
                entity_id=entity_id,
                summary=summary[:500],
                metadata_json=_jsonable(metadata) if metadata is not None else None,
                subject_student_ids=subject_ids or None,
                ip=ip,
                user_agent=ua,
            )
            db.add(entry)
    except Exception:
        # Audit log xatosi asosiy oqimni to'xtatmasin
        from loguru import logger

        logger.exception("Audit log yozishda xato")


# ─── Ma'lumotnoma o'zgarishlari (yaratish / tahrirlash / o'chirish) ─────────

#: Jurnal matni uchun obyekt nomlari
ENTITY_TITLES: dict[str, str] = {
    "faculty": "Fakultet",
    "direction": "Yo'nalish",
    "department": "Kafedra",
    "academic_year": "O'quv yili",
    "group": "Guruh",
    "practice_type": "Amaliyot turi",
    "organization": "Tashkilot",
    "area": "Hudud",
    "contract_template": "Shartnoma shabloni",
    "document": "Hujjat",
    "task_template": "Topshiriq shabloni",
}
_LABEL_FIELDS = ("name", "title", "code")
_SNAPSHOT_SKIP = frozenset({"id", "created_at", "updated_at"})
_VERBS = {"create": "yaratildi", "update": "tahrirlandi", "delete": "o'chirildi"}


def _clip(value: Any) -> Any:
    """Uzun matn qisqartiriladi; oxiridagi qisqa xesh — kesilgan qismdagi o'zgarish ham
    «eski → yangi» farqida ko'rinsin."""
    if isinstance(value, str) and len(value) > CHANGE_TEXT_LIMIT:
        digest = hashlib.sha1(value.encode("utf-8"), usedforsecurity=False).hexdigest()[:8]
        return f"{value[:CHANGE_TEXT_LIMIT]}… ({len(value)} belgi, #{digest})"
    return value


def snapshot(obj: Any, *, exclude: Iterable[str] = ()) -> dict[str, Any]:
    """ORM obyektining ustunlari (JSON ko'rinishda, uzun matnlar qisqartirilgan)."""
    skip = _SNAPSHOT_SKIP | set(exclude)
    mapper = sa_inspect(obj).mapper
    return {
        attr.key: _clip(_jsonable(getattr(obj, attr.key)))
        for attr in mapper.column_attrs
        if attr.key not in skip
    }


async def snapshot_of(
    db: AsyncSession, model: type[Any], id_: UUID, *, exclude: Iterable[str] = ()
) -> dict[str, Any] | None:
    """Bazadagi joriy holat (identity map'dagi eski nusxa emas)."""
    obj = await db.get(model, id_, populate_existing=True)
    return snapshot(obj, exclude=exclude) if obj is not None else None


def _label(snap: dict[str, Any] | None, fallback: UUID) -> str:
    for key in _LABEL_FIELDS:
        value = (snap or {}).get(key)
        if value:
            return str(value)[:200]
    return str(fallback)


async def record_change(
    db: AsyncSession,
    *,
    actor: User | None,
    request: Request | None,
    model: type[Any],
    entity_type: str,
    entity_id: UUID,
    before: dict[str, Any] | None,
    deleted: bool = False,
    exclude: Iterable[str] = (),
) -> None:
    """Ma'lumotnoma obyekti o'zgarishini jurnalga yozadi va commit qiladi.

    `before` — o'zgarishdan oldingi `snapshot_of` (yaratishda None). Keyingi holat bazadan
    o'qiladi. Hech narsa o'zgarmagan tahrir yozilmaydi.
    """
    after = None if deleted else await snapshot_of(db, model, entity_id, exclude=exclude)
    if before is None and after is None:
        return
    if before is None:
        action = "create"
        changes = [d for d in diff({}, after or {}) if d["after"] not in (None, "", [], {})]
    elif after is None:
        action = "delete"
        changes = [d for d in diff(before, {}, before.keys()) if d["before"] not in (None, "")]
    else:
        action = "update"
        changes = diff(before, after, set(before) | set(after))
        if not changes:
            return
    title = ENTITY_TITLES.get(entity_type, entity_type)
    await log(
        db,
        actor=actor,
        action=action,
        entity_type=entity_type,
        entity_id=entity_id,
        summary=f"{title} {_VERBS[action]}: {_label(after or before, entity_id)}",
        metadata={"changes": changes},
        request=request,
        subjects=[],
    )
    await db.commit()


async def log_export(
    db: AsyncSession,
    *,
    actor: User | None,
    request: Request | None,
    entity_type: str,
    summary: str,
    filters: dict[str, Any] | None = None,
    rows: int | None = None,
    entity_id: UUID | None = None,
    subjects: Iterable[Any] | None = (),
) -> None:
    """Shaxsiy ma'lumotli faylni yuklab olish — kim, qachon, qaysi filtr bilan. Commit qiladi."""
    meta: dict[str, Any] = {
        "filters": {k: v for k, v in (filters or {}).items() if v not in (None, "", [])}
    }
    if rows is not None:
        meta["affected_count"] = rows
    await log(
        db,
        actor=actor,
        action="export",
        entity_type=entity_type,
        entity_id=entity_id,
        summary=summary,
        metadata=meta,
        request=request,
        subjects=subjects,
    )
    await db.commit()


def mask_login(value: str) -> str:
    """Topilmagan login jurnalga ochiq yozilmaydi — u adashib yozilgan parol bo'lishi mumkin."""
    v = value.strip()
    if not v:
        return ""
    head = v[:2] if len(v) > 4 else v[:1]
    return f"{head}•••({len(v)} belgi)"


# ─── Kirish yozuvlarini saqlash muddati (12 oy) ─────────────

#: Bir tranzaksiyada o'chiriladigan partiya
PURGE_BATCH = 5000


async def purge_expired_logins(db: AsyncSession) -> int:
    """12 oydan eski kirish yozuvlarini o'chiradi (trigger faqat shularga ruxsat beradi).

    Bir nechta API jarayoni bir vaqtda ishga tushsa — advisory lock bilan faqat bittasi
    tozalaydi. O'chirilganlar soni jurnalga bitta yozuv bilan tushadi. Commit qiladi.
    """
    got = (
        await db.execute(text("SELECT pg_try_advisory_xact_lock(hashtext('audit_login_purge'))"))
    ).scalar_one()
    if not got:
        await db.rollback()
        return 0
    total = 0
    while True:
        result: Any = await db.execute(_PURGE_LOGINS_SQL, {"batch": PURGE_BATCH})
        deleted = int(result.rowcount or 0)
        total += deleted
        if deleted < PURGE_BATCH:
            break
    if total:
        # Yashirish belgilari o'chgan yozuvlarga osilib qolmasin
        await db.execute(
            text(
                "DELETE FROM audit_log_hidden h WHERE NOT EXISTS "
                "(SELECT 1 FROM audit_logs a WHERE a.id = h.audit_log_id)"
            )
        )
        await log(
            db,
            actor=None,
            action="purge",
            entity_type="audit_log",
            entity_id=None,
            summary=f"12 oydan eski kirish yozuvlari tozalandi: {total} ta",
            metadata={"affected_count": total, "actions": list(LOGIN_ACTIONS)},
            subjects=[],
        )
    await db.commit()
    return total


async def log_committed(
    db: AsyncSession,
    *,
    actor: User | None,
    action: str,
    entity_type: str,
    entity_id: UUID | None,
    summary: str,
    metadata: dict[str, Any] | None = None,
    request: Request | None = None,
    subjects: Iterable[Any] | None = None,
) -> None:
    """Asosiy oqim xato bilan tugaganda ham (masalan, muvaffaqiyatsiz login) yozuv
    saqlanishi uchun — o'zi commit qiladi; xato bo'lsa jim rollback."""
    try:
        await db.rollback()
        await log(
            db,
            actor=actor,
            action=action,
            entity_type=entity_type,
            entity_id=entity_id,
            summary=summary,
            metadata=metadata,
            request=request,
            subjects=subjects,
        )
        await db.commit()
    except Exception:
        from loguru import logger

        logger.exception("Audit log (committed) yozishda xato")
        try:
            await db.rollback()
        except Exception:  # noqa: BLE001
            logger.warning("Audit log rollback ham xato berdi")


def _actor_faculty_subquery(faculty_id: UUID) -> Any:
    """Fakultet bo'yicha filtr: admin (users.faculty_id), talaba (guruh → yo'nalish),
    supervizor (supervisors.faculty_id) — shu fakultetga tegishli foydalanuvchilar."""
    admins = select(User.id).where(User.faculty_id == faculty_id)
    students = (
        select(Student.user_id)
        .join(Group, Group.id == Student.group_id)
        .join(Direction, Direction.id == Group.direction_id)
        .where(Direction.faculty_id == faculty_id)
    )
    supervisors = select(Supervisor.user_id).where(Supervisor.faculty_id == faculty_id)
    return admins.union(students, supervisors)


async def student_history_clause(db: AsyncSession, student_id: UUID) -> Any:
    """Talaba «Tarix»i: unga ta'sir qilgan barcha yozuvlar.

    Yangi yozuvlar — `subject_student_ids` bo'yicha. Undan oldingi yozuvlar (ustun NULL)
    obyekt bo'yicha topiladi: talaba/hisob, biriktirishlar, davomat kunlari, topshiriqlar,
    kundalik, dars tahlili, yakuniy hisobot, kirish cheklovi, ariza va muvaffaqiyatsiz kirishlar.
    """
    new = AuditLog.subject_student_ids.contains([student_id])
    row = (
        await db.execute(
            select(Student.user_id, User.username)
            .join(User, User.id == Student.user_id)
            .where(Student.id == student_id)
        )
    ).first()
    if row is None:
        return new
    user_id, username = row
    asn_ids = select(PracticeAssignment.id).where(PracticeAssignment.student_id == student_id)

    def by_entity(entity_type: str, ids: Any) -> Any:
        return and_(AuditLog.entity_type == entity_type, AuditLog.entity_id.in_(ids))

    legacy = [
        by_entity("student", [student_id, user_id]),
        and_(AuditLog.entity_type.in_(("session", "account")), AuditLog.entity_id == user_id),
        by_entity("practice_assignment", asn_ids),
        by_entity(
            "access_restriction",
            select(AccessRestriction.id).where(AccessRestriction.user_id == user_id),
        ),
        by_entity(
            "practice_application",
            select(PracticeApplication.id).where(PracticeApplication.student_id == student_id),
        ),
        and_(
            AuditLog.action == "login_failed",
            func.lower(AuditLog.metadata_json["username"].astext) == username.lower(),
        ),
    ]
    for entity_type, model in _VIA_ASSIGNMENT.items():
        legacy.append(
            by_entity(entity_type, select(model.id).where(model.assignment_id.in_(asn_ids)))
        )
    return or_(new, and_(AuditLog.subject_student_ids.is_(None), or_(*legacy)))


def _filters(
    *,
    actor_user_id: UUID | None,
    action: str | None,
    entity_type: str | None,
    date_from: date | None,
    date_to: date | None,
    search: str | None,
    faculty_id: UUID | None,
    exclude_actions: list[str] | None = None,
) -> list[Any]:
    conds: list[Any] = []
    if exclude_actions:
        conds.append(AuditLog.action.not_in(exclude_actions))
    if actor_user_id:
        conds.append(AuditLog.actor_user_id == actor_user_id)
    if action:
        conds.append(AuditLog.action == action)
    if entity_type:
        conds.append(AuditLog.entity_type == entity_type)
    # Sanalar Toshkent kuni bo'yicha: [date_from 00:00, date_to 24:00)
    if date_from:
        conds.append(
            AuditLog.created_at >= datetime.combine(date_from, datetime.min.time(), UZB_TZ)
        )
    if date_to:
        conds.append(
            AuditLog.created_at
            < datetime.combine(date_to + timedelta(days=1), datetime.min.time(), UZB_TZ)
        )
    if search and search.strip():
        pattern = like_pattern(search)
        conds.append(
            or_(
                normalized_col(AuditLog.summary).like(pattern, escape="\\"),
                normalized_col(func.coalesce(AuditLog.actor_name, "")).like(pattern, escape="\\"),
            )
        )
    if faculty_id:
        conds.append(AuditLog.actor_user_id.in_(_actor_faculty_subquery(faculty_id)))
    return conds


async def list_logs(
    db: AsyncSession,
    *,
    offset: int = 0,
    limit: int = 50,
    actor_user_id: UUID | None = None,
    action: str | None = None,
    entity_type: str | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    search: str | None = None,
    faculty_id: UUID | None = None,
    exclude_actions: list[str] | None = None,
    include_hidden: bool = False,
    student_id: UUID | None = None,
) -> tuple[list[AuditLog], int]:
    conds = _filters(
        actor_user_id=actor_user_id,
        action=action,
        entity_type=entity_type,
        date_from=date_from,
        date_to=date_to,
        search=search,
        faculty_id=faculty_id,
        exclude_actions=exclude_actions,
    )
    if student_id:
        conds.append(await student_history_clause(db, student_id))
    if not include_hidden:
        # UIda yashirilgan yozuvlar oddiy ko'rinishdan chiqariladi (faqat ROOT show_hidden ko'radi).
        conds.append(AuditLog.id.not_in(select(AuditLogHidden.audit_log_id)))
    total = (await db.execute(select(func.count(AuditLog.id)).where(*conds))).scalar_one()
    rows = (
        (
            await db.execute(
                select(AuditLog)
                .where(*conds)
                .order_by(AuditLog.created_at.desc())
                .offset(offset)
                .limit(limit)
            )
        )
        .scalars()
        .all()
    )
    return list(rows), total


async def list_actions(db: AsyncSession) -> list[str]:
    """Filtr ro'yxati uchun jurnalda uchragan amal turlari."""
    rows = (await db.execute(select(AuditLog.action).distinct().order_by(AuditLog.action))).all()
    return [r[0] for r in rows]


# ─── UIda yashirish (audit o'zi append-only, faqat ko'rinish boshqariladi) ──────


async def hidden_ids_for(db: AsyncSession, ids: list[UUID]) -> set[UUID]:
    """Berilgan id'lardan qaysilari yashirilgan — ROOT ko'rinishida belgilash uchun."""
    if not ids:
        return set()
    rows = (
        (
            await db.execute(
                select(AuditLogHidden.audit_log_id).where(AuditLogHidden.audit_log_id.in_(ids))
            )
        )
        .scalars()
        .all()
    )
    return set(rows)


async def hide_log(
    db: AsyncSession, audit_log_id: UUID, actor: User, request: Request | None = None
) -> bool:
    """Audit yozuvini UIda yashiradi. DBda to'liq qoladi; yashirish amali auditlanadi."""
    already = (
        await db.execute(
            select(AuditLogHidden.id).where(AuditLogHidden.audit_log_id == audit_log_id)
        )
    ).scalar_one_or_none()
    if already:
        return False
    exists = (
        await db.execute(select(AuditLog.id).where(AuditLog.id == audit_log_id))
    ).scalar_one_or_none()
    if not exists:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Audit yozuvi topilmadi")
    db.add(AuditLogHidden(audit_log_id=audit_log_id, hidden_by_id=actor.id))
    await db.flush()
    await log(
        db,
        actor=actor,
        action="hide",
        entity_type="audit_log",
        entity_id=audit_log_id,
        summary="Audit yozuvi UIda yashirildi",
        metadata={"audit_log_id": str(audit_log_id)},
        request=request,
    )
    await db.commit()
    return True


async def unhide_log(
    db: AsyncSession, audit_log_id: UUID, actor: User, request: Request | None = None
) -> bool:
    """Yashirilgan yozuvni qayta ko'rsatadi. Amal auditlanadi."""
    row = (
        await db.execute(
            select(AuditLogHidden).where(AuditLogHidden.audit_log_id == audit_log_id)
        )
    ).scalar_one_or_none()
    if not row:
        return False
    await db.delete(row)
    await db.flush()
    await log(
        db,
        actor=actor,
        action="unhide",
        entity_type="audit_log",
        entity_id=audit_log_id,
        summary="Audit yozuvi qayta ko'rsatildi",
        metadata={"audit_log_id": str(audit_log_id)},
        request=request,
    )
    await db.commit()
    return True


# ─── Excel eksport ────────────────────────────────────────

_EXPORT_HEADERS = [
    "№",
    "Vaqt (Toshkent)",
    "Kim",
    "Rol",
    "Amal",
    "Obyekt turi",
    "Obyekt ID",
    "Tafsilot",
    "O'zgarishlar (eski → yangi)",
    "Ta'sir (soni)",
    "IP",
]


def _format_changes(meta: dict[str, Any] | None) -> str:
    if not meta:
        return ""
    parts: list[str] = []
    changes = meta.get("changes")
    if isinstance(changes, list):
        for ch in changes[:20]:
            if isinstance(ch, dict):
                parts.append(f"{ch.get('field')}: {ch.get('before')} → {ch.get('after')}")
    before, after = meta.get("before"), meta.get("after")
    if isinstance(before, dict) and isinstance(after, dict):
        for d in diff(before, after)[:20]:
            parts.append(f"{d['field']}: {d['before']} → {d['after']}")
    if not parts:
        # Boshqa metadata — qisqa JSON ko'rinishda
        import json

        small = {k: v for k, v in meta.items() if k not in ("items", "changes")}
        text = json.dumps(small, ensure_ascii=False)
        return text[:500]
    return "\n".join(parts)


def _affected(meta: dict[str, Any] | None) -> str:
    if not meta:
        return ""
    n = meta.get("affected_count")
    result = meta.get("result")
    if n is None and result is None:
        return ""
    return f"{n if n is not None else ''}{' · ' + str(result) if result else ''}".strip(" ·")


def build_audit_xlsx(rows: list[AuditLog]) -> bytes:
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill

    wb = Workbook()
    ws = wb.active
    ws.title = "Audit jurnali"
    fill = PatternFill(start_color="E0E7FF", end_color="E0E7FF", fill_type="solid")
    for i, h in enumerate(_EXPORT_HEADERS, start=1):
        c = ws.cell(row=1, column=i, value=h)
        c.fill = fill
        c.font = Font(bold=True)
        c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)

    for idx, r in enumerate(rows, start=1):
        row = idx + 1
        created = r.created_at.astimezone(UZB_TZ).strftime("%d.%m.%Y %H:%M:%S")
        ws.cell(row=row, column=1, value=idx)
        ws.cell(row=row, column=2, value=created)
        ws.cell(row=row, column=3, value=r.actor_name or "")
        ws.cell(row=row, column=4, value=r.actor_role or "")
        ws.cell(row=row, column=5, value=r.action)
        ws.cell(row=row, column=6, value=r.entity_type)
        ws.cell(row=row, column=7, value=str(r.entity_id) if r.entity_id else "")
        ws.cell(row=row, column=8, value=r.summary)
        ws.cell(row=row, column=9, value=_format_changes(r.metadata_json))
        ws.cell(row=row, column=10, value=_affected(r.metadata_json))
        ws.cell(row=row, column=11, value=r.ip or "")

    widths = [6, 20, 28, 12, 16, 18, 38, 60, 60, 14, 16]
    for i, w in enumerate(widths, start=1):
        ws.column_dimensions[ws.cell(row=1, column=i).column_letter].width = w
    ws.freeze_panes = "A2"
    buf = BytesIO()
    wb.save(buf)
    return buf.getvalue()


async def export_logs(
    db: AsyncSession,
    *,
    actor_user_id: UUID | None = None,
    action: str | None = None,
    entity_type: str | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    search: str | None = None,
    faculty_id: UUID | None = None,
    exclude_actions: list[str] | None = None,
    student_id: UUID | None = None,
) -> tuple[bytes, int, int]:
    """Excel: (bytes, eksport qilingan qatorlar, filtrga mos jami qatorlar)."""
    rows, total = await list_logs(
        db,
        offset=0,
        limit=EXPORT_MAX_ROWS,
        actor_user_id=actor_user_id,
        action=action,
        entity_type=entity_type,
        date_from=date_from,
        date_to=date_to,
        search=search,
        faculty_id=faculty_id,
        exclude_actions=exclude_actions,
        student_id=student_id,
    )
    return build_audit_xlsx(rows), len(rows), total
