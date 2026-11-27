"""Faol biriktirishda amaliyot obyektini (tashkilot/hudud) o'zgartirish — 2026-11-26.

Obyekt o'zgarishi oddiy tahrir: shartnomaga tegmaydi (CONTRACT_SYNC_FIELDS'da yo'q).
"""

from types import SimpleNamespace
from uuid import uuid4

import pytest
from app.schemas.assignment_bulk import AssignmentBulkChanges, AssignmentBulkUpdateRequest
from app.services.assignment_bulk import CONTRACT_SYNC_FIELDS, OBJECT_FIELDS, _changes_for
from pydantic import ValidationError


class TestObjectChangeSchema:
    def test_faqat_tashkilot(self) -> None:
        org = uuid4()
        c = AssignmentBulkChanges(organization_id=org)
        assert c.model_dump(exclude_unset=True) == {"organization_id": org}

    def test_faqat_hudud(self) -> None:
        area = uuid4()
        c = AssignmentBulkChanges(area_id=area)
        assert c.model_dump(exclude_unset=True) == {"area_id": area}

    def test_ikkalasi_birga_mumkin_emas(self) -> None:
        with pytest.raises(ValidationError):
            AssignmentBulkChanges(organization_id=uuid4(), area_id=uuid4())

    def test_bosh_obyekt_mumkin_emas(self) -> None:
        with pytest.raises(ValidationError):
            AssignmentBulkChanges(organization_id=None)
        with pytest.raises(ValidationError):
            AssignmentBulkChanges(organization_id=None, area_id=None)

    def test_eski_sorovlar_ozgarmaydi(self) -> None:
        # Obyekt yuborilmasa — avvalgi xatti-harakat (backward compatible)
        c = AssignmentBulkChanges(supervisor_id=None)
        assert c.model_dump(exclude_unset=True) == {"supervisor_id": None}
        req = AssignmentBulkUpdateRequest(
            assignment_ids=[uuid4()], changes={"required_weekdays": [1, 2, 3]}
        )
        assert "organization_id" not in req.changes.model_dump(exclude_unset=True)

    def test_sorov_ichida_obyekt(self) -> None:
        org = uuid4()
        req = AssignmentBulkUpdateRequest(
            assignment_ids=[uuid4()], changes={"organization_id": str(org)}
        )
        assert req.changes.organization_id == org


class TestObjectChangeDiff:
    def _assignment(self, **kw: object) -> SimpleNamespace:
        base = {"organization_id": None, "area_id": None, "supervisor_id": None}
        base.update(kw)
        return SimpleNamespace(**base)

    def test_tashkilotdan_hududga(self) -> None:
        old_org, new_area = uuid4(), uuid4()
        a = self._assignment(organization_id=old_org)
        changes = _changes_for(
            a,
            {"area_id": new_area, "organization_id": None},
            labels={
                "organization_id": ("48-maktab", None),
                "area_id": (None, "Chimyon"),
            },
        )
        by_field = {c.field: c for c in changes}
        assert set(by_field) == {"organization_id", "area_id"}
        assert by_field["organization_id"].before_label == "48-maktab"
        assert by_field["organization_id"].after_label is None
        assert by_field["area_id"].before_label is None
        assert by_field["area_id"].after_label == "Chimyon"

    def test_tashkilot_almashishi(self) -> None:
        old_org, new_org = uuid4(), uuid4()
        a = self._assignment(organization_id=old_org)
        changes = _changes_for(
            a,
            {"organization_id": new_org, "area_id": None},
            labels={"organization_id": ("1-maktab", "2-maktab"), "area_id": (None, None)},
        )
        # area_id avval ham None edi — farq sifatida chiqmaydi
        assert [c.field for c in changes] == ["organization_id"]
        assert changes[0].before_label == "1-maktab"
        assert changes[0].after_label == "2-maktab"

    def test_ozgarishsiz(self) -> None:
        org = uuid4()
        a = self._assignment(organization_id=org)
        assert _changes_for(a, {"organization_id": org, "area_id": None}) == []

    def test_supervizor_yorligi_saqlanadi(self) -> None:
        old_sup, new_sup = uuid4(), uuid4()
        a = self._assignment(supervisor_id=old_sup)
        changes = _changes_for(
            a,
            {"supervisor_id": new_sup},
            old_supervisor_name="Eski F.I.SH.",
            new_supervisor_name="Yangi F.I.SH.",
        )
        assert changes[0].before_label == "Eski F.I.SH."
        assert changes[0].after_label == "Yangi F.I.SH."


def test_obyekt_shartnomaga_tegmaydi() -> None:
    assert not (OBJECT_FIELDS & CONTRACT_SYNC_FIELDS)
