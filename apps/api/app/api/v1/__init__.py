"""API v1 — barcha v1 router'lar shu joydan birlashtiriladi."""

from fastapi import APIRouter

from app.api.v1 import (
    academic,
    access_restrictions,
    admins,
    archive,
    areas,
    attendance,
    attendance_control,
    audit_logs,
    auth,
    contract_templates,
    contracts,
    documents,
    exports,
    final_reports,
    grade_sheets,
    grading,
    health,
    hemis,
    inquiries,
    notifications,
    organizations,
    pending_reviews,
    practice_applications,
    practice_assignments,
    practice_types,
    records,
    reports,
    stats,
    student_merge,
    students,
    supervisors,
    system_settings,
    tasks,
    uploads,
)

api_router = APIRouter(prefix="/v1")
api_router.include_router(health.router)
api_router.include_router(auth.router)
api_router.include_router(academic.router)
api_router.include_router(students.router)
api_router.include_router(student_merge.router)
api_router.include_router(hemis.router)
api_router.include_router(practice_types.router)
api_router.include_router(organizations.router)
api_router.include_router(areas.router)
api_router.include_router(supervisors.router)
api_router.include_router(practice_applications.router)
api_router.include_router(practice_assignments.router)
api_router.include_router(contracts.router)
# Qaydnoma tekshiruvi (/verify/q/{token}) shartnomanikidan OLDIN — yo'llar to'qnashmasin
api_router.include_router(grade_sheets.public_router)
api_router.include_router(contracts.public_router)
api_router.include_router(contract_templates.router)
api_router.include_router(attendance.router)
api_router.include_router(tasks.router)
api_router.include_router(archive.router)
api_router.include_router(stats.router)
api_router.include_router(reports.router)
api_router.include_router(notifications.router)
api_router.include_router(admins.router)
api_router.include_router(access_restrictions.router)
api_router.include_router(attendance_control.router)
api_router.include_router(system_settings.router)
api_router.include_router(uploads.router)
api_router.include_router(exports.router)
api_router.include_router(documents.router)
api_router.include_router(final_reports.router)
api_router.include_router(audit_logs.router)
api_router.include_router(grading.router)
api_router.include_router(records.router)
api_router.include_router(pending_reviews.router)
api_router.include_router(inquiries.router)
