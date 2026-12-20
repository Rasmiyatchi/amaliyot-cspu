"""Monitoring markazi (TZ «Monitoring kengaytirish», 2026-12-20) — so'rov sxemalari."""

from uuid import UUID

from pydantic import BaseModel, Field


class SupervisorReminderRequest(BaseModel):
    """«Eslatma yuborish»: tanlangan rahbarlar (qamrovdan tashqaridagilar o'tkazib yuboriladi)."""

    supervisor_ids: list[UUID] = Field(min_length=1, max_length=500)
