"""Task, Journal, LessonAnalysis endpoints."""

from datetime import date
from typing import Any
from uuid import UUID

from fastapi import APIRouter, HTTPException, Query, Request, status
from pydantic import BaseModel, Field

from app.api.deps import CurrentUser, RequirePractice, RequireSuperAdmin
from app.db.session import SessionDep
from app.models.enums import Semester, UserRole
from app.models.task import Task
from app.schemas.task import (
    JournalCreateRequest,
    JournalRead,
    JournalRejectRequest,
    JournalUpdateRequest,
    LessonAnalysisCreateRequest,
    LessonAnalysisRead,
    LessonAnalysisRejectRequest,
    LessonAnalysisUpdateRequest,
    OverdueTaskRead,
    TaskGradeRequest,
    TaskRead,
    TaskRejectRequest,
    TaskSubmitRequest,
    TaskTemplateCreate,
    TaskTemplateRead,
    TaskTemplateUpdate,
)
from app.services import audit_log as audit
from app.services import task as svc
from app.services.scoping import assert_assignment_access, assert_child_assignment_access

router = APIRouter(tags=["tasks"])


class TaskAssignItem(BaseModel):
    template_id: UUID
    due_date: date = Field(..., description="Topshiriq deadline'i — majburiy")
    notes: str | None = Field(None, max_length=2000)


class AddTasksRequest(BaseModel):
    items: list[TaskAssignItem] = Field(..., min_length=1, max_length=100)


def _require_student(user_role: UserRole) -> None:
    if user_role != UserRole.STUDENT:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Faqat talaba amal qiladi")


def _require_grader(user_role: UserRole) -> None:
    if user_role not in (UserRole.SUPERVISOR, UserRole.ADMIN, UserRole.SUPER_ADMIN):
        raise HTTPException(status.HTTP_403_FORBIDDEN)


# ─── TaskTemplate ────────────────────────────────────────


@router.get("/task-templates", response_model=list[TaskTemplateRead])
async def list_templates(
    db: SessionDep,
    _: CurrentUser,
    practice_type_id: UUID | None = None,
    course: int | None = Query(None, ge=1, le=5),
    semester: Semester | None = None,
    include_inactive: bool = False,
) -> list[TaskTemplateRead]:
    items = await svc.list_templates(
        db,
        practice_type_id=practice_type_id,
        course=course,
        semester=semester,
        include_inactive=include_inactive,
    )
    return [TaskTemplateRead.model_validate(i) for i in items]


@router.post(
    "/task-templates",
    response_model=TaskTemplateRead,
    status_code=status.HTTP_201_CREATED,
    summary="Admin: yangi topshiriq shabloni",
)
async def create_template(
    data: TaskTemplateCreate, db: SessionDep, _: RequirePractice
) -> TaskTemplateRead:
    return TaskTemplateRead.model_validate(await svc.create_template(db, data))


@router.patch(
    "/task-templates/{template_id}",
    response_model=TaskTemplateRead,
    summary="Admin: topshiriq shablonini tahrirlash",
)
async def update_template(
    template_id: UUID,
    data: TaskTemplateUpdate,
    db: SessionDep,
    _: RequirePractice,
) -> TaskTemplateRead:
    return TaskTemplateRead.model_validate(await svc.update_template(db, template_id, data))


@router.delete(
    "/task-templates/{template_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Admin: topshiriq shablonini o'chirish",
)
async def delete_template(template_id: UUID, db: SessionDep, _: RequirePractice) -> None:
    await svc.delete_template(db, template_id)


# ─── Overdue tasks (admin/super/supervisor) ─────────────


@router.get(
    "/tasks/overdue",
    response_model=list[OverdueTaskRead],
    summary="Deadline o'tib ketgan, topshirilmagan topshiriqlar",
)
async def list_overdue_tasks(db: SessionDep, user: CurrentUser) -> list[OverdueTaskRead]:
    if user.role not in (
        UserRole.ADMIN,
        UserRole.SUPER_ADMIN,
        UserRole.SUPERVISOR,
    ):
        raise HTTPException(status.HTTP_403_FORBIDDEN)
    items = await svc.list_overdue_tasks(db, user)
    return [OverdueTaskRead.model_validate(i) for i in items]


# ─── Task — per assignment ──────────────────────────────


@router.post(
    "/assignments/{assignment_id}/tasks/ensure",
    response_model=dict,
    summary="Admin: barcha mos templatelarni qo'shish",
)
async def ensure_tasks(
    assignment_id: UUID, db: SessionDep, user: RequirePractice
) -> dict[str, Any]:
    await assert_assignment_access(db, user, assignment_id)
    created = await svc.ensure_tasks_for_assignment(db, assignment_id)
    return {"assignment_id": str(assignment_id), "created": created}


@router.post(
    "/assignments/{assignment_id}/tasks",
    response_model=dict,
    summary="Admin: tanlangan templatelarni qo'shish",
)
async def add_tasks(
    assignment_id: UUID,
    payload: AddTasksRequest,
    db: SessionDep,
    user: RequirePractice,
) -> dict[str, Any]:
    await assert_assignment_access(db, user, assignment_id)
    created_ids = await svc.add_tasks_by_template_ids(db, assignment_id, payload.items)
    return {
        "assignment_id": str(assignment_id),
        "created": len(created_ids),
        "task_ids": [str(i) for i in created_ids],
    }


@router.get(
    "/assignments/{assignment_id}/available-templates",
    response_model=list[TaskTemplateRead],
    summary="Assignment uchun qo'shish mumkin bo'lgan templatelar (hali qo'shilmaganlar)",
)
async def available_templates(
    assignment_id: UUID, db: SessionDep, user: RequirePractice
) -> list[TaskTemplateRead]:
    await assert_assignment_access(db, user, assignment_id)
    items = await svc.list_available_templates_for_assignment(db, assignment_id)
    return [TaskTemplateRead.model_validate(i) for i in items]


@router.delete(
    "/tasks/{task_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Admin: taskni o'chirish (tasdiqlangandan tashqari)",
)
async def delete_task(task_id: UUID, db: SessionDep, user: RequirePractice) -> None:
    await assert_child_assignment_access(db, user, Task, task_id, "Topshiriq topilmadi")
    await svc.delete_task(db, task_id)


@router.get(
    "/assignments/{assignment_id}/tasks",
    response_model=list[TaskRead],
    summary="Biriktirish bo'yicha topshiriqlar ro'yxati",
)
async def list_tasks(assignment_id: UUID, db: SessionDep, user: CurrentUser) -> list[TaskRead]:
    if user.role == UserRole.STUDENT:
        await svc._check_student_owns(db, assignment_id, user.id)
    elif user.role == UserRole.SUPERVISOR:
        await svc._check_supervisor_owns(db, assignment_id, user.id)
    else:
        # Fakultet admini — faqat o'z fakulteti biriktirishlari (super admin — hammasi)
        await assert_assignment_access(db, user, assignment_id)
    items = await svc.list_tasks_for_assignment(db, assignment_id)
    return [TaskRead.model_validate(i) for i in items]


@router.get(
    "/assignments/{assignment_id}/progress",
    response_model=dict,
    summary="Biriktirish bo'yicha progress statistikasi",
)
async def assignment_progress(
    assignment_id: UUID, db: SessionDep, user: CurrentUser
) -> dict[str, Any]:
    if user.role == UserRole.STUDENT:
        await svc._check_student_owns(db, assignment_id, user.id)
    elif user.role == UserRole.SUPERVISOR:
        await svc._check_supervisor_owns(db, assignment_id, user.id)
    else:
        # Fakultet admini — faqat o'z fakulteti biriktirishlari (super admin — hammasi)
        await assert_assignment_access(db, user, assignment_id)
    return await svc.assignment_progress_summary(db, assignment_id)


@router.post("/tasks/{task_id}/submit", response_model=TaskRead)
async def student_submit(
    task_id: UUID,
    payload: TaskSubmitRequest,
    db: SessionDep,
    user: CurrentUser,
) -> TaskRead:
    _require_student(user.role)
    return TaskRead.model_validate(await svc.student_submit_task(db, task_id, user, payload))


async def _grade_snapshot(db: SessionDep, task_id: UUID) -> dict[str, Any] | None:
    """Audit uchun: tasdiqlangan topshiriqning oldingi bahosi (qayta baholashda)."""
    task = await db.get(Task, task_id)
    if task is None or task.status.value != "approved":
        return None
    return {
        "status": task.status.value,
        "points_earned": task.points_earned,
        "graded_by_id": task.graded_by_id,
    }


async def _audit_regrade(
    db: SessionDep,
    request: Request,
    user: Any,
    task_id: UUID,
    before: dict[str, Any] | None,
    after: dict[str, Any],
    action: str,
) -> None:
    """Qo'yilgan bahoni o'zgartirish — faqat super admin; har holat jurnalga eski → yangi bilan."""
    if before is None:
        return
    changes = audit.diff(
        before,
        {
            "status": str(after.get("status")),
            "points_earned": after.get("points_earned"),
            "graded_by_id": after.get("graded_by_id"),
        },
    )
    await audit.log(
        db,
        actor=user,
        action=action,
        entity_type="task",
        entity_id=task_id,
        summary=f"Baho o'zgartirildi: {after.get('template_title', '')}",
        metadata={"changes": changes, "assignment_id": after.get("assignment_id")},
        request=request,
    )
    await db.commit()


@router.post("/tasks/{task_id}/approve", response_model=TaskRead)
async def supervisor_approve(
    task_id: UUID,
    payload: TaskGradeRequest,
    request: Request,
    db: SessionDep,
    user: CurrentUser,
) -> TaskRead:
    _require_grader(user.role)
    before = await _grade_snapshot(db, task_id)
    result = await svc.supervisor_approve_task(db, task_id, user, payload)
    await _audit_regrade(db, request, user, task_id, before, result, "grade")
    return TaskRead.model_validate(result)


@router.post("/tasks/{task_id}/reject", response_model=TaskRead)
async def supervisor_reject(
    task_id: UUID,
    payload: TaskRejectRequest,
    request: Request,
    db: SessionDep,
    user: CurrentUser,
) -> TaskRead:
    _require_grader(user.role)
    before = await _grade_snapshot(db, task_id)
    result = await svc.supervisor_reject_task(db, task_id, user, payload)
    await _audit_regrade(db, request, user, task_id, before, result, "reject")
    return TaskRead.model_validate(result)


# ─── JournalEntry ───────────────────────────────────────


@router.get(
    "/assignments/{assignment_id}/journal",
    response_model=list[JournalRead],
)
async def list_journal(assignment_id: UUID, db: SessionDep, user: CurrentUser) -> list[JournalRead]:
    if user.role == UserRole.STUDENT:
        await svc._check_student_owns(db, assignment_id, user.id)
    elif user.role == UserRole.SUPERVISOR:
        await svc._check_supervisor_owns(db, assignment_id, user.id)
    else:
        # Fakultet admini — faqat o'z fakulteti biriktirishlari (super admin — hammasi)
        await assert_assignment_access(db, user, assignment_id)
    items = await svc.list_journal_entries(db, assignment_id)
    return [JournalRead.model_validate(i) for i in items]


@router.post(
    "/assignments/{assignment_id}/journal",
    response_model=JournalRead,
    status_code=status.HTTP_201_CREATED,
    summary="Talaba: yangi kundalik yozuvi",
)
async def create_journal(
    assignment_id: UUID,
    payload: JournalCreateRequest,
    db: SessionDep,
    user: CurrentUser,
) -> JournalRead:
    _require_student(user.role)
    return JournalRead.model_validate(
        await svc.student_create_journal(db, assignment_id, user, payload)
    )


@router.patch("/journal/{entry_id}", response_model=JournalRead)
async def update_journal(
    entry_id: UUID,
    payload: JournalUpdateRequest,
    db: SessionDep,
    user: CurrentUser,
) -> JournalRead:
    _require_student(user.role)
    return JournalRead.model_validate(await svc.student_update_journal(db, entry_id, user, payload))


@router.post("/journal/{entry_id}/approve", response_model=JournalRead)
async def approve_journal(entry_id: UUID, db: SessionDep, user: CurrentUser) -> JournalRead:
    _require_grader(user.role)
    return JournalRead.model_validate(await svc.supervisor_approve_journal(db, entry_id, user))


@router.post("/journal/{entry_id}/reject", response_model=JournalRead)
async def reject_journal(
    entry_id: UUID,
    payload: JournalRejectRequest,
    db: SessionDep,
    user: CurrentUser,
) -> JournalRead:
    _require_grader(user.role)
    return JournalRead.model_validate(
        await svc.supervisor_reject_journal(db, entry_id, user, payload)
    )


# ─── LessonAnalysis ─────────────────────────────────────


@router.get(
    "/assignments/{assignment_id}/lesson-analyses",
    response_model=list[LessonAnalysisRead],
)
async def list_analyses(
    assignment_id: UUID,
    db: SessionDep,
    user: CurrentUser,
    quarter: int | None = Query(None, ge=1, le=4),
) -> list[LessonAnalysisRead]:
    if user.role == UserRole.STUDENT:
        await svc._check_student_owns(db, assignment_id, user.id)
    elif user.role == UserRole.SUPERVISOR:
        await svc._check_supervisor_owns(db, assignment_id, user.id)
    else:
        # Fakultet admini — faqat o'z fakulteti biriktirishlari (super admin — hammasi)
        await assert_assignment_access(db, user, assignment_id)
    items = await svc.list_lesson_analyses(db, assignment_id, quarter=quarter)
    return [LessonAnalysisRead.model_validate(i) for i in items]


@router.post(
    "/assignments/{assignment_id}/lesson-analyses",
    response_model=LessonAnalysisRead,
    status_code=status.HTTP_201_CREATED,
)
async def create_analysis(
    assignment_id: UUID,
    payload: LessonAnalysisCreateRequest,
    db: SessionDep,
    user: CurrentUser,
) -> LessonAnalysisRead:
    _require_student(user.role)
    return LessonAnalysisRead.model_validate(
        await svc.student_create_lesson_analysis(db, assignment_id, user, payload)
    )


@router.patch("/lesson-analyses/{analysis_id}", response_model=LessonAnalysisRead)
async def update_analysis(
    analysis_id: UUID,
    payload: LessonAnalysisUpdateRequest,
    db: SessionDep,
    user: CurrentUser,
) -> LessonAnalysisRead:
    _require_student(user.role)
    return LessonAnalysisRead.model_validate(
        await svc.student_update_lesson_analysis(db, analysis_id, user, payload)
    )


@router.post("/lesson-analyses/{analysis_id}/approve", response_model=LessonAnalysisRead)
async def approve_analysis(
    analysis_id: UUID, db: SessionDep, user: CurrentUser
) -> LessonAnalysisRead:
    _require_grader(user.role)
    return LessonAnalysisRead.model_validate(
        await svc.supervisor_approve_lesson_analysis(db, analysis_id, user)
    )


@router.post("/lesson-analyses/{analysis_id}/reject", response_model=LessonAnalysisRead)
async def reject_analysis(
    analysis_id: UUID,
    payload: LessonAnalysisRejectRequest,
    db: SessionDep,
    user: CurrentUser,
) -> LessonAnalysisRead:
    _require_grader(user.role)
    return LessonAnalysisRead.model_validate(
        await svc.supervisor_reject_lesson_analysis(db, analysis_id, user, payload)
    )


# ─── Admin Revert Endpoints ─────────────────────────────


@router.post(
    "/tasks/{task_id}/revert",
    response_model=TaskRead,
    summary="Super admin: topshiriq bahosini bekor qilish (tahrirga qaytarish)",
)
async def revert_task(
    task_id: UUID, request: Request, db: SessionDep, user: RequireSuperAdmin
) -> TaskRead:
    before = await _grade_snapshot(db, task_id)
    result = await svc.admin_revert_task(db, task_id, user)
    await _audit_regrade(db, request, user, task_id, before, result, "revert")
    return TaskRead.model_validate(result)


@router.post(
    "/journal/{entry_id}/revert",
    response_model=JournalRead,
    summary="Super admin: kundalik tasdiqini bekor qilish",
)
async def revert_journal(
    entry_id: UUID, request: Request, db: SessionDep, user: RequireSuperAdmin
) -> JournalRead:
    result = await svc.admin_revert_journal(db, entry_id, user)
    await audit.log(
        db,
        actor=user,
        action="revert",
        entity_type="journal_entry",
        entity_id=entry_id,
        summary="Kundalik tasdig'i bekor qilindi",
        request=request,
    )
    await db.commit()
    return JournalRead.model_validate(result)


@router.post(
    "/lesson-analyses/{analysis_id}/revert",
    response_model=LessonAnalysisRead,
    summary="Super admin: dars tahlili tasdiqini bekor qilish",
)
async def revert_analysis(
    analysis_id: UUID, request: Request, db: SessionDep, user: RequireSuperAdmin
) -> LessonAnalysisRead:
    result = await svc.admin_revert_lesson_analysis(db, analysis_id, user)
    await audit.log(
        db,
        actor=user,
        action="revert",
        entity_type="lesson_analysis",
        entity_id=analysis_id,
        summary="Dars tahlili tasdig'i bekor qilindi",
        request=request,
    )
    await db.commit()
    return LessonAnalysisRead.model_validate(result)
