"""Bir xil F.I.Sh.li talabalar va birlashtirish sxemalari (2026-11-27)."""

from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel


class DuplicateStudent(BaseModel):
    id: UUID
    user_id: UUID
    hemis_id: str
    username: str
    last_name: str
    first_name: str
    middle_name: str | None = None
    full_name: str
    status: Any
    is_active: bool
    created_at: datetime | None = None
    last_login_at: datetime | None = None
    # str (EmailStr emas): bazadagi eski noto'g'ri email ro'yxatni to'xtatib qo'ymasin
    email: str | None = None
    is_email_verified: bool = False
    phone: str | None = None
    avatar_url: str | None = None
    group_name: str | None = None
    course: int | None = None
    faculty_name: str | None = None
    assignments: int = 0
    applications: int = 0
    inquiries: int = 0


class DuplicateGroup(BaseModel):
    key: str
    students: list[DuplicateStudent]


class StudentMergeRequest(BaseModel):
    primary_id: UUID
    secondary_id: UUID
    #: true — faqat reja (nima ko'chadi, to'qnashuvlar); hech narsa o'zgarmaydi
    dry_run: bool = False


class StudentMergeResult(BaseModel):
    primary_id: UUID
    secondary_id: UUID
    primary_label: str
    secondary_label: str
    #: jadval (yoki jadval.ustun) → ko'chadigan yozuvlar soni
    moves: dict[str, int]
    daily_hours_dropped: int
    fills: list[str]
    conflicts: list[str]
    can_merge: bool
    done: bool = False
