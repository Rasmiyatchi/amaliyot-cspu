"""Amaliyot rahbari baholash qulfi (2026-12-23) — bazasiz qismlar.

Muddat hisobi (semestr sanasi / N kun / Super Admin uzaytirishi), muddatdan keyin baholanmagan
mezon 0, sozlamani yozish va past davomat ro'yxati Excel'i.
"""

import io
from datetime import date, timedelta
from types import SimpleNamespace
from typing import Any
from uuid import uuid4

import pytest
from app.db.seed_practice_types import GRADING_4_PLUS_2
from app.models.enums import AssignmentStatus, Semester
from app.models.practice_assignment import PracticeAssignment
from app.models.practice_type import PracticeType
from app.services import attendance_control, excel_reports, grading, grading_lock
from app.services import system_settings as settings_svc
from app.services.grading_lock import DeadlineConfig, GradingLock
from fastapi import HTTPException
from openpyxl import load_workbook


def _ns(**kw: Any) -> Any:
    """Sozlama obyekti o'rnida (faqat `extra` o'qiladi)."""
    return SimpleNamespace(**kw)


FALL_END = date(2026, 12, 28)
FALL_START = date(2026, 9, 14)
SPRING_START = date(2027, 2, 1)
SPRING_END = date(2027, 5, 20)


def _deadline(cfg: DeadlineConfig, **kw: Any) -> date | None:
    args: dict[str, Any] = {
        "start_date": FALL_START,
        "end_date": FALL_END,
        "semester": Semester.FALL,
        "override": None,
        "cfg": cfg,
    }
    args.update(kw)
    return grading_lock.deadline_for(**args)


# ─── Sozlamani o'qish ─────────────────────────────────────────────────────


def test_sozlama_yoq_yoki_buzuq_bolsa_ochiq() -> None:
    assert grading_lock.deadline_config(None) == DeadlineConfig()
    assert grading_lock.deadline_config(_ns(extra=None)).enabled is False
    broken = _ns(
        extra={
            grading_lock.GRADING_DEADLINE_KEY: {
                "enabled": "ha",  # bool emas — o'chiq
                "days": 9999,
                "fall_date": "30-01-2027",
                "spring_date": 5,
            }
        }
    )
    cfg = grading_lock.deadline_config(broken)
    assert cfg == DeadlineConfig(enabled=False, days=grading_lock.DEFAULT_DEADLINE_DAYS)


def test_sozlama_oqiladi() -> None:
    s = _ns(
        extra={
            grading_lock.GRADING_DEADLINE_KEY: {
                "enabled": True,
                "days": 10,
                "fall_date": "2027-01-30",
                "spring_date": None,
                "enabled_on": "2026-12-23",
            }
        }
    )
    assert grading_lock.deadline_config(s) == DeadlineConfig(
        enabled=True, days=10, fall_date=date(2027, 1, 30), enabled_on=date(2026, 12, 23)
    )


# ─── Muddat hisobi ────────────────────────────────────────────────────────


def test_ochiq_sozlamada_muddat_yoq_uzaytirish_ham_tasir_qilmaydi() -> None:
    cfg = DeadlineConfig(enabled=False, fall_date=date(2027, 1, 30))
    assert _deadline(cfg) is None
    assert _deadline(cfg, override=date(2027, 2, 15)) is None


def test_semestr_sanasi_qollanadi() -> None:
    cfg = DeadlineConfig(enabled=True, days=14, fall_date=date(2027, 1, 30))
    assert _deadline(cfg) == date(2027, 1, 30)


def test_semestr_sanasi_bolmasa_n_kun() -> None:
    cfg = DeadlineConfig(enabled=True, days=14, spring_date=date(2027, 6, 30))
    assert _deadline(cfg) == FALL_END + timedelta(days=14)


def test_bahorgi_sana() -> None:
    cfg = DeadlineConfig(
        enabled=True, days=14, fall_date=date(2027, 1, 30), spring_date=date(2027, 6, 30)
    )
    got = _deadline(cfg, start_date=SPRING_START, end_date=SPRING_END, semester=Semester.SPRING)
    assert got == date(2027, 6, 30)


def test_semestr_ustuni_bosh_bolsa_sanadan_aniqlanadi() -> None:
    cfg = DeadlineConfig(enabled=True, days=14, fall_date=date(2027, 1, 30))
    assert _deadline(cfg, semester=None) == date(2027, 1, 30)


def test_eskirgan_sana_yangi_amaliyotni_yopmaydi() -> None:
    """O'tgan yilgi sana yangilanmay qolgan: amaliyot sanadan KEYIN tugaydi — N kun."""
    cfg = DeadlineConfig(enabled=True, days=14, fall_date=date(2026, 1, 30))
    assert _deadline(cfg) == FALL_END + timedelta(days=14)


def test_kelgusi_yil_sanasi_eski_amaliyotni_ochmaydi() -> None:
    """Sana amaliyot tugaganidan bir yildan ko'p keyin — boshqa o'quv yili: N kun."""
    cfg = DeadlineConfig(enabled=True, days=14, fall_date=date(2028, 1, 30))
    assert _deadline(cfg) == FALL_END + timedelta(days=14)


def test_yoqilishidan_oldin_tugaganlarga_n_kun_yoqilgan_kundan() -> None:
    cfg = DeadlineConfig(enabled=True, days=14, enabled_on=date(2027, 3, 1))
    assert _deadline(cfg) == date(2027, 3, 15)
    # Yoqilgandan keyin tugaydigan amaliyot — o'z tugash sanasidan
    later = DeadlineConfig(enabled=True, days=14, enabled_on=date(2026, 12, 1))
    assert _deadline(later) == FALL_END + timedelta(days=14)


def test_super_admin_uzaytirishi_ustun() -> None:
    cfg = DeadlineConfig(enabled=True, days=14, fall_date=date(2027, 1, 30))
    assert _deadline(cfg, override=date(2027, 2, 10)) == date(2027, 2, 10)


def test_muddat_kuni_ham_kiradi() -> None:
    d = date(2027, 1, 30)
    assert grading_lock.deadline_passed(d, date(2027, 1, 30)) is False
    assert grading_lock.deadline_passed(d, date(2027, 1, 31)) is True
    assert grading_lock.deadline_passed(None, date(2030, 1, 1)) is False


# ─── Qulf xabari ──────────────────────────────────────────────────────────


def test_qulf_xabarlari() -> None:
    with pytest.raises(HTTPException) as e:
        grading_lock.raise_if_locked(GradingLock(None, False, True))
    assert e.value.status_code == 403
    assert e.value.detail == grading_lock.RESTRICTED_DETAIL

    with pytest.raises(HTTPException) as e:
        grading_lock.raise_if_locked(GradingLock(date(2027, 1, 30), True, False))
    assert e.value.status_code == 403
    assert "30.01.2027" in str(e.value.detail)

    grading_lock.raise_if_locked(GradingLock(date(2027, 1, 30), False, False))
    grading_lock.raise_if_locked(grading_lock.UNLOCKED)


def test_qulf_faqat_rahbarga() -> None:
    lock = GradingLock(date(2027, 1, 30), True, False)
    assert lock.supervisor_locked
    assert GradingLock(None, False, True).supervisor_locked
    assert not grading_lock.UNLOCKED.supervisor_locked


# ─── Muddatdan keyin baholanmagan mezon — 0 ──────────────────────────────


def _breakdown(lock: GradingLock, manual: dict[str, int]) -> dict[str, Any]:
    pt = PracticeType(name="4+2", grading_rules=GRADING_4_PLUS_2)
    asn = PracticeAssignment(
        id=uuid4(),
        start_date=FALL_START,
        end_date=FALL_END,
        required_weekdays=[1, 2, 3, 4, 5, 6, 7],
        criteria_scores=manual,
        status=AssignmentStatus.ACTIVE,
        credit_earned=False,
    )
    att = {"green": 10, "red": 0, "pending": 0, "excused": 0}
    return grading._breakdown(asn, pt, att, 40, 15, FALL_END, lock=lock)


def test_muddat_otmagan_baholanmagan_mezon_bosh() -> None:
    b = _breakdown(GradingLock(date(2027, 1, 30), False, False), {})
    defense = next(c for c in b["criteria"] if c["key"] == "defense")
    assert defense["score"] is None
    assert defense["auto_zero"] is False
    assert b["missing_criteria"] == ["defense"]
    assert grading.qaydnoma_scores(b)["total"] is None
    assert b["grading_deadline"] == date(2027, 1, 30)
    assert b["grading_deadline_passed"] is False


def test_muddat_otgach_baholanmagan_mezon_0_qaydnoma_yakuniy() -> None:
    b = _breakdown(GradingLock(date(2027, 1, 30), True, False), {})
    defense = next(c for c in b["criteria"] if c["key"] == "defense")
    assert defense["score"] == 0
    assert defense["auto_zero"] is True
    assert defense["detail"] == grading.UNGRADED_AFTER_DEADLINE
    assert b["missing_criteria"] == []
    scores = grading.qaydnoma_scores(b)
    assert scores["report_score"] == 0
    assert scores["total"] == b["total"]
    assert scores["grade5"] is not None
    assert b["grading_deadline_passed"] is True


def test_muddat_otgach_qoyilgan_ball_ozgarmaydi() -> None:
    b = _breakdown(GradingLock(date(2027, 1, 30), True, False), {"defense": 9})
    defense = next(c for c in b["criteria"] if c["key"] == "defense")
    assert defense["score"] == 9
    assert defense["auto_zero"] is False


def test_cheklov_ballarga_tasir_qilmaydi() -> None:
    b = _breakdown(GradingLock(None, False, True), {})
    assert b["student_restricted"] is True
    assert b["missing_criteria"] == ["defense"]


# ─── Sozlamani yozish ─────────────────────────────────────────────────────


def _settings(extra: dict[str, Any] | None = None) -> Any:
    return SimpleNamespace(extra=extra or {})


def test_yoqilganda_kun_belgilanadi(monkeypatch: pytest.MonkeyPatch) -> None:
    import app.core.clock as clock

    monkeypatch.setattr(clock, "today_uzb", lambda: date(2026, 12, 23))
    s = _settings()
    payload: dict[str, Any] = {
        "grading_deadline_enabled": True,
        "grading_deadline_days": 10,
        "grading_deadline_fall_date": date(2027, 1, 30),
        "site_name": "X",
    }
    settings_svc._apply_grading_deadline(s, payload)
    assert payload == {"site_name": "X"}  # boshqa maydonlar umumiy yo'lga qoladi
    cfg = s.extra[grading_lock.GRADING_DEADLINE_KEY]
    assert cfg == {
        "enabled": True,
        "days": 10,
        "fall_date": "2027-01-30",
        "enabled_on": "2026-12-23",
    }

    # Qayta saqlash (yoqilgan holda) — yoqilgan kun o'zgarmaydi; sana null — o'chiriladi
    monkeypatch.setattr(clock, "today_uzb", lambda: date(2027, 1, 5))
    settings_svc._apply_grading_deadline(
        s, {"grading_deadline_enabled": True, "grading_deadline_fall_date": None}
    )
    cfg = s.extra[grading_lock.GRADING_DEADLINE_KEY]
    assert cfg["enabled_on"] == "2026-12-23"
    assert cfg["fall_date"] is None
    assert grading_lock.deadline_config(s).fall_date is None

    # O'chirib qayta yoqish — yangi kun
    settings_svc._apply_grading_deadline(s, {"grading_deadline_enabled": False})
    settings_svc._apply_grading_deadline(s, {"grading_deadline_enabled": True})
    assert s.extra[grading_lock.GRADING_DEADLINE_KEY]["enabled_on"] == "2027-01-05"


def test_sozlama_maydonlari_yoq_bolsa_tegilmaydi() -> None:
    s = _settings({"other": 1})
    settings_svc._apply_grading_deadline(s, {"site_name": "X"})
    assert s.extra == {"other": 1}


def test_sozlama_lugatda_korinadi() -> None:
    s = SimpleNamespace(
        id=uuid4(),
        site_name="CHDPU",
        site_description=None,
        max_file_size_mb=10,
        allowed_file_types=[],
        email_notifications_enabled=False,
        maintenance_mode=False,
        maintenance_message=None,
        min_practice_minutes=0,
        force_password_change_students=False,
        force_password_change_supervisors=False,
        device_auto_rebind_enabled=False,
        device_auto_rebind_ios=False,
        extra={
            grading_lock.GRADING_DEADLINE_KEY: {
                "enabled": True,
                "days": 21,
                "spring_date": "2027-06-30",
                "enabled_on": "2026-12-23",
            }
        },
        created_at=None,
        updated_at=None,
    )
    d = settings_svc._to_dict(s)  # type: ignore[arg-type]
    assert d["grading_deadline_enabled"] is True
    assert d["grading_deadline_days"] == 21
    assert d["grading_deadline_fall_date"] is None
    assert d["grading_deadline_spring_date"] == date(2027, 6, 30)
    assert d["grading_deadline_enabled_on"] == date(2026, 12, 23)


# ─── Past davomat ro'yxati — Excel ────────────────────────────────────────


def _warning(**kw: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "student_full_name": "Aliyeva Malika",
        "student_last_name": "Aliyeva",
        "student_first_name": "Malika",
        "student_middle_name": "Rustamovna",
        "faculty_name": "Tabiiy fanlar",
        "direction_name": "Biologiya",
        "course": 3,
        "group_name": "B-301",
        "practice_type_name": "4+2",
        "percent": 42,
        "green_days": 21,
        "expected_days": 50,
        "restricted": True,
    }
    base.update(kw)
    return base


def test_excel_toliq_fish_fakultet_yonalish_guruh() -> None:
    data = {
        "enabled": True,
        "threshold": 60,
        "items": [
            _warning(),
            _warning(
                student_full_name="Karimov Jasur",
                student_last_name="Karimov",
                student_first_name="Jasur",
                student_middle_name=None,
                restricted=False,
                expected_days=None,
                group_name='=HYPERLINK("x")',
            ),
        ],
    }
    sheet = attendance_control.warnings_sheet(data, day=date(2026, 12, 23))
    content = excel_reports.build_workbook(sheet)
    ws = load_workbook(io.BytesIO(content)).active
    assert ws is not None
    header = [c.value for c in ws[excel_reports.HEADER_ROW]]
    assert header == [
        "T/R",
        "Talaba (F.I.Sh.)",
        "Fakultet",
        "Yo'nalish",
        "Kurs",
        "Guruh",
        "Amaliyot turi",
        "Davomat",
        "Kelgan / kerakli kunlar",
        "Kirish",
    ]
    first = [c.value for c in ws[excel_reports.HEADER_ROW + 1]]
    assert first[:7] == [
        1,
        "Aliyeva Malika Rustamovna",
        "Tabiiy fanlar",
        "Biologiya",
        3,
        "B-301",
        "4+2",
    ]
    assert first[7] == pytest.approx(0.42)
    assert first[8] == "21 / 50"
    assert first[9] == attendance_control.RESTRICTED_LABEL
    second = [c.value for c in ws[excel_reports.HEADER_ROW + 2]]
    assert second[1] == "Karimov Jasur"
    assert second[8] == excel_reports.DASH
    assert second[9] == attendance_control.NOT_RESTRICTED_LABEL
    # Formula sifatida ishlamaydi
    assert ws.cell(row=excel_reports.HEADER_ROW + 2, column=6).data_type == "s"
    assert "60%" in str(ws["A2"].value)
    assert "Jami: 2 ta talaba" in str(ws["A4"].value)


def test_excel_hemis_va_telefon_yozilmaydi() -> None:
    data = {"enabled": True, "threshold": 60, "items": [_warning(student_hemis_id="123456789012")]}
    sheet = attendance_control.warnings_sheet(data)
    flat = " ".join(str(v) for row in sheet.rows for v in row)
    assert "123456789012" not in flat
