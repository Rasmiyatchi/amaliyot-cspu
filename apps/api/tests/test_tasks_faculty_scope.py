"""Xavfsizlik (2026-11-26): biriktirish ishlari (topshiriq, progress, kundalik, dars tahlili)
ro'yxatlari fakultet admini uchun fakultet cheklovini tekshiradi.

Ilgari admin roli uchun hech qanday tekshiruv yo'q edi — fakultet admini biriktirish ID'sini
bilsa, boshqa fakultet talabasining ishlari va fayllarini ko'ra olardi.
"""

import asyncio
from collections.abc import Callable
from types import SimpleNamespace
from typing import Any
from uuid import uuid4

import pytest
from app.api.v1 import tasks as tasks_api
from app.models.enums import UserRole
from fastapi import HTTPException

HANDLERS: dict[str, tuple[Callable[..., Any], str]] = {
    "tasks": (tasks_api.list_tasks, "list_tasks_for_assignment"),
    "progress": (tasks_api.assignment_progress, "assignment_progress_summary"),
    "journal": (tasks_api.list_journal, "list_journal_entries"),
    "analyses": (tasks_api.list_analyses, "list_lesson_analyses"),
}


@pytest.fixture
def calls(monkeypatch: pytest.MonkeyPatch) -> dict[str, list[Any]]:
    """Servis va tekshiruv funksiyalarini yozib oluvchi soxtalari bilan almashtiradi."""
    rec: dict[str, list[Any]] = {"scope": [], "student": [], "supervisor": [], "svc": []}

    async def scope(db: Any, user: Any, assignment_id: Any) -> None:
        rec["scope"].append((user.role, assignment_id))
        if getattr(user, "deny", False):
            raise HTTPException(404, "Biriktirish topilmadi")

    async def student_owns(db: Any, assignment_id: Any, user_id: Any) -> None:
        rec["student"].append(assignment_id)

    async def supervisor_owns(db: Any, assignment_id: Any, user_id: Any) -> None:
        rec["supervisor"].append(assignment_id)

    def fake_svc(name: str) -> Callable[..., Any]:
        async def _f(*args: Any, **kwargs: Any) -> Any:
            rec["svc"].append(name)
            return {} if name == "assignment_progress_summary" else []

        return _f

    monkeypatch.setattr(tasks_api, "assert_assignment_access", scope)
    monkeypatch.setattr(tasks_api.svc, "_check_student_owns", student_owns)
    monkeypatch.setattr(tasks_api.svc, "_check_supervisor_owns", supervisor_owns)
    for _, svc_name in HANDLERS.values():
        monkeypatch.setattr(tasks_api.svc, svc_name, fake_svc(svc_name))
    return rec


def _call(name: str, user: Any) -> Any:
    handler, _ = HANDLERS[name]
    kwargs: dict[str, Any] = {"assignment_id": uuid4(), "db": object(), "user": user}
    if name == "analyses":
        kwargs["quarter"] = None
    return asyncio.run(handler(**kwargs))


@pytest.mark.parametrize("name", list(HANDLERS))
@pytest.mark.parametrize("role", [UserRole.ADMIN, UserRole.SUPER_ADMIN])
def test_admin_fakultet_tekshiruvidan_otadi(
    calls: dict[str, list[Any]], name: str, role: UserRole
) -> None:
    _call(name, SimpleNamespace(role=role, id=uuid4()))
    assert [r for r, _ in calls["scope"]] == [role]
    assert calls["svc"] == [HANDLERS[name][1]]


@pytest.mark.parametrize("name", list(HANDLERS))
def test_boshqa_fakultet_404_va_malumot_oqilmaydi(calls: dict[str, list[Any]], name: str) -> None:
    with pytest.raises(HTTPException) as exc:
        _call(name, SimpleNamespace(role=UserRole.ADMIN, id=uuid4(), deny=True))
    assert exc.value.status_code == 404
    assert calls["svc"] == []  # ma'lumot umuman so'ralmaydi


@pytest.mark.parametrize("name", list(HANDLERS))
def test_talaba_va_supervizor_avvalgidek(calls: dict[str, list[Any]], name: str) -> None:
    _call(name, SimpleNamespace(role=UserRole.STUDENT, id=uuid4()))
    _call(name, SimpleNamespace(role=UserRole.SUPERVISOR, id=uuid4()))
    assert len(calls["student"]) == 1
    assert len(calls["supervisor"]) == 1
    assert calls["scope"] == []  # ularning tekshiruvi o'zgarmagan
