"""Email tasdiqlash, parolni tiklash, vaqtinchalik parol bilan kirish, profil eslatmasi
(bloklamaslik), avatar/fayl ruxsati va supervizor "kutilayotgan tasdiqlar" soni (2026-11-26).
DB talab qilinmaydi — sessiya soxtalari bilan."""

import asyncio
from collections import defaultdict
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from typing import Any
from uuid import uuid4

import pytest
from app.api import deps
from app.api.v1 import uploads as uploads_api
from app.models.enums import AssignmentStatus, UserRole
from app.models.user import User
from app.services import auth as auth_svc
from app.services import email as email_svc
from app.services import stats as stats_svc
from app.services import uploads as uploads_svc
from fastapi import HTTPException
from sqlalchemy.exc import IntegrityError


def _student(**kw: Any) -> User:
    base: dict[str, Any] = {
        "id": uuid4(),
        "role": UserRole.STUDENT,
        "first_name": "Ali",
        "last_name": "Valiyev",
        "username": "382211100001",
        "password_hash": "real-pw",
        "email": None,
        "is_email_verified": False,
        "is_active": True,
        "must_change_password": False,
    }
    base.update(kw)
    return User(**base)


class _Result:
    def __init__(self, value: Any = None, rows: list[Any] | None = None) -> None:
        self._value = value
        self._rows = rows or []

    def scalar_one_or_none(self) -> Any:
        return self._value

    def scalar_one(self) -> Any:
        return self._value

    def scalars(self) -> "_Result":
        return self

    def all(self) -> list[Any]:
        return self._rows

    def mappings(self) -> "_Result":
        return self

    def first(self) -> Any:
        return self._value


class _Db:
    """Ketma-ket javoblar beradigan soxta sessiya; flush/commit tartibini yozib boradi."""

    def __init__(self, results: list[_Result] | None = None, fail_commit: bool = False) -> None:
        self.results = list(results or [])
        self.statements: list[Any] = []
        self.events: list[str] = []
        self.fail_commit = fail_commit

    async def execute(self, stmt: Any) -> _Result:
        self.statements.append(stmt)
        return self.results.pop(0) if self.results else _Result()

    async def flush(self) -> None:
        self.events.append("flush")

    async def commit(self) -> None:
        self.events.append("commit")
        if self.fail_commit:
            raise IntegrityError("UPDATE users", {}, Exception("duplicate key"))

    async def rollback(self) -> None:
        self.events.append("rollback")

    async def refresh(self, obj: Any) -> None: ...

    def add(self, obj: Any) -> None:
        self.events.append(f"add:{type(obj).__name__}")


def _code(email: str, code: str = "123456", attempts: int = 0) -> SimpleNamespace:
    return SimpleNamespace(
        email=email,
        code=code,
        attempts=attempts,
        is_verified=False,
        expires_at=datetime.now(UTC) + timedelta(minutes=5),
        created_at=datetime.now(UTC) - timedelta(minutes=5),
    )


def _holders(monkeypatch: pytest.MonkeyPatch, holders: list[User]) -> None:
    async def fake(db: Any, user: Any, email: str) -> list[User]:
        return holders

    monkeypatch.setattr(auth_svc, "_other_email_holders", fake)


# ─── Email tasdiqlash ───────────────────────────────────────


class TestVerifyEmailCode:
    def test_muvaffaqiyat(self, monkeypatch: pytest.MonkeyPatch) -> None:
        _holders(monkeypatch, [])
        user = _student()
        verif = _code("ali@mail.uz")
        db = _Db([_Result(verif)])
        out = asyncio.run(auth_svc.verify_email_code(db, user, " Ali@Mail.uz ", "123456"))  # type: ignore[arg-type]
        assert out.email == "ali@mail.uz"
        assert out.is_email_verified is True
        assert out.email_verified_at is not None
        assert verif.is_verified is True
        assert db.events == ["commit"]

    def test_notogri_kod_urinish_oshadi(self, monkeypatch: pytest.MonkeyPatch) -> None:
        _holders(monkeypatch, [])
        user = _student()
        verif = _code("ali@mail.uz", attempts=1)
        db = _Db([_Result(verif)])
        with pytest.raises(HTTPException) as e:
            asyncio.run(auth_svc.verify_email_code(db, user, "ali@mail.uz", "000000"))  # type: ignore[arg-type]
        assert e.value.status_code == 400
        assert verif.attempts == 2
        assert "3" in str(e.value.detail)
        assert user.is_email_verified is False

    def test_urinishlar_tugagan(self, monkeypatch: pytest.MonkeyPatch) -> None:
        _holders(monkeypatch, [])
        db = _Db([_Result(_code("ali@mail.uz", attempts=5))])
        with pytest.raises(HTTPException) as e:
            asyncio.run(auth_svc.verify_email_code(db, _student(), "ali@mail.uz", "123456"))  # type: ignore[arg-type]
        assert e.value.status_code == 400

    def test_kod_topilmadi(self, monkeypatch: pytest.MonkeyPatch) -> None:
        _holders(monkeypatch, [])
        with pytest.raises(HTTPException) as e:
            asyncio.run(auth_svc.verify_email_code(_Db([_Result(None)]), _student(), "a@b.uz", "1"))  # type: ignore[arg-type]
        assert e.value.status_code == 400

    def test_tasdiqlanmagan_boshqa_talabadan_boshatiladi(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Ilgari: users.email unikal → 500. Endi: egasi kod bilan isbotladi — bo'shatiladi."""
        squatter = _student(username="382211100002", email="ali@mail.uz", is_email_verified=False)
        _holders(monkeypatch, [squatter])
        user = _student()
        db = _Db([_Result(_code("ali@mail.uz"))])
        out = asyncio.run(auth_svc.verify_email_code(db, user, "ali@mail.uz", "123456"))  # type: ignore[arg-type]
        assert out.email == "ali@mail.uz" and out.is_email_verified is True
        assert squatter.email is None
        assert squatter.is_email_verified is False
        # Bo'shatish UPDATE'i (flush) joriy foydalanuvchiga yozishdan oldin
        assert db.events == ["flush", "commit"]

    @pytest.mark.parametrize(
        "holder",
        [
            {"role": UserRole.STUDENT, "is_email_verified": True},
            {"role": UserRole.SUPERVISOR, "is_email_verified": False},
            {"role": UserRole.ADMIN, "is_email_verified": False},
        ],
    )
    def test_tasdiqlangan_yoki_xodim_emaili_bosatilmaydi(
        self, monkeypatch: pytest.MonkeyPatch, holder: dict[str, Any]
    ) -> None:
        other = _student(username="other", email="ali@mail.uz", **holder)
        _holders(monkeypatch, [other])
        user = _student()
        db = _Db([_Result(_code("ali@mail.uz"))])
        with pytest.raises(HTTPException) as e:
            asyncio.run(auth_svc.verify_email_code(db, user, "ali@mail.uz", "123456"))  # type: ignore[arg-type]
        assert e.value.status_code == 409
        assert other.email == "ali@mail.uz"
        assert user.email is None and user.is_email_verified is False
        assert "commit" not in db.events

    def test_parallel_integrity_error_409(self, monkeypatch: pytest.MonkeyPatch) -> None:
        _holders(monkeypatch, [])
        db = _Db([_Result(_code("ali@mail.uz"))], fail_commit=True)
        with pytest.raises(HTTPException) as e:
            asyncio.run(auth_svc.verify_email_code(db, _student(), "ali@mail.uz", "123456"))  # type: ignore[arg-type]
        assert e.value.status_code == 409
        assert db.events == ["commit", "rollback"]


class TestSendEmailCode:
    def _sent(self, monkeypatch: pytest.MonkeyPatch, ok: bool = True) -> list[str]:
        sent: list[str] = []

        async def fake_send(to: str, name: str, code: str) -> bool:
            sent.append(to)
            assert len(code) == 6 and code.isdigit()
            return ok

        monkeypatch.setattr(email_svc, "send_verification_email", fake_send)
        return sent

    def test_notogri_format(self, monkeypatch: pytest.MonkeyPatch) -> None:
        _holders(monkeypatch, [])
        with pytest.raises(HTTPException) as e:
            asyncio.run(auth_svc.send_email_verification_code(_Db(), _student(), "yaroqsiz"))  # type: ignore[arg-type]
        assert e.value.status_code == 422

    def test_tasdiqlangan_band_email_409(self, monkeypatch: pytest.MonkeyPatch) -> None:
        _holders(monkeypatch, [_student(username="x", email="a@b.uz", is_email_verified=True)])
        sent = self._sent(monkeypatch)
        with pytest.raises(HTTPException) as e:
            asyncio.run(auth_svc.send_email_verification_code(_Db(), _student(), "a@b.uz"))  # type: ignore[arg-type]
        assert e.value.status_code == 409
        assert sent == []

    def test_tasdiqlanmagan_talaba_emaili_kodga_halal_bermaydi(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        _holders(monkeypatch, [_student(username="x", email="a@b.uz", is_email_verified=False)])
        sent = self._sent(monkeypatch)
        db = _Db([_Result(None)])  # oxirgi kod yo'q
        out = asyncio.run(auth_svc.send_email_verification_code(db, _student(), "A@B.uz"))  # type: ignore[arg-type]
        assert out["email"] == "a@b.uz"
        assert out["expires_in"] == 600
        assert sent == ["a@b.uz"]
        assert "add:EmailVerificationCode" in db.events

    def test_60_soniya_cooldown(self, monkeypatch: pytest.MonkeyPatch) -> None:
        _holders(monkeypatch, [])
        sent = self._sent(monkeypatch)
        recent = SimpleNamespace(created_at=datetime.now(UTC) - timedelta(seconds=10))
        with pytest.raises(HTTPException) as e:
            asyncio.run(
                auth_svc.send_email_verification_code(_Db([_Result(recent)]), _student(), "a@b.uz")  # type: ignore[arg-type]
            )
        assert e.value.status_code == 429
        assert sent == []


# ─── Parolni tiklash ────────────────────────────────────────


def _request(ip: str) -> Any:
    return SimpleNamespace(headers={}, client=SimpleNamespace(host=ip))


@pytest.fixture
def reset_env(monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    """Toza IP hisoblagich, tez hash, soxta email va IP."""
    env: dict[str, Any] = {"user": None, "sent": [], "ok": True}
    monkeypatch.setattr(auth_svc, "_reset_requests", defaultdict(__import__("collections").deque))
    monkeypatch.setattr(auth_svc, "_client_meta", lambda req: (None, req.client.host))

    async def find(db: Any, username: str) -> Any:
        return env["user"]

    async def send(to: str, name: str, pw: str) -> bool:
        env["sent"].append((to, pw))
        return bool(env["ok"])

    async def fast_hash(pw: str, **kw: Any) -> str:
        return f"h:{pw}"

    monkeypatch.setattr(auth_svc, "_find_user_by_username", find)
    monkeypatch.setattr(email_svc, "send_password_reset_email", send)
    monkeypatch.setattr("app.core.security.hash_password_async", fast_hash)
    return env


class TestPasswordReset:
    def test_muvaffaqiyat_15_daqiqa_niqoblangan(self, reset_env: dict[str, Any]) -> None:
        user = _student(email="alisher@gmail.com", is_email_verified=True)
        reset_env["user"] = user
        out = asyncio.run(
            auth_svc.request_password_reset(_Db(), "382211100001", _request("1.1.1.1"))  # type: ignore[arg-type]
        )
        assert out["masked_email"] == "a***r@gmail.com"
        (to, pw), = reset_env["sent"]
        assert to == "alisher@gmail.com" and len(pw) == 8
        assert user.temp_password_hash == f"h:{pw}"
        assert user.temp_password_used is False
        left = user.temp_password_expires_at - datetime.now(UTC)  # type: ignore[operator]
        assert timedelta(minutes=14) < left <= timedelta(minutes=15)

    def test_topilmadi_va_emailsiz(self, reset_env: dict[str, Any]) -> None:
        with pytest.raises(HTTPException) as e:
            asyncio.run(auth_svc.request_password_reset(_Db(), "yoq", _request("1.1.1.1")))  # type: ignore[arg-type]
        assert e.value.status_code == 404
        reset_env["user"] = _student(email="a@b.uz", is_email_verified=False)
        with pytest.raises(HTTPException) as e:
            asyncio.run(auth_svc.request_password_reset(_Db(), "x", _request("1.1.1.1")))  # type: ignore[arg-type]
        assert e.value.status_code == 400
        reset_env["user"] = _student(
            role=UserRole.SUPERVISOR, email="a@b.uz", is_email_verified=True
        )
        with pytest.raises(HTTPException) as e:
            asyncio.run(auth_svc.request_password_reset(_Db(), "x", _request("1.1.1.1")))  # type: ignore[arg-type]
        assert e.value.status_code == 404

    def test_bir_login_1_daqiqa(self, reset_env: dict[str, Any]) -> None:
        user = _student(email="a@b.uz", is_email_verified=True)
        reset_env["user"] = user
        asyncio.run(auth_svc.request_password_reset(_Db(), "x", _request("1.1.1.1")))  # type: ignore[arg-type]
        with pytest.raises(HTTPException) as e:
            asyncio.run(auth_svc.request_password_reset(_Db(), "x", _request("1.1.1.1")))  # type: ignore[arg-type]
        assert e.value.status_code == 429
        assert len(reset_env["sent"]) == 1

    def test_ip_cheklovi(self, reset_env: dict[str, Any]) -> None:
        """Turli loginlarga ham — bitta IP'dan 15 daqiqada RESET_MAX_PER_IP tadan ko'p emas."""
        for _ in range(auth_svc.RESET_MAX_PER_IP):
            with pytest.raises(HTTPException) as e:
                asyncio.run(auth_svc.request_password_reset(_Db(), "yoq", _request("9.9.9.9")))  # type: ignore[arg-type]
            assert e.value.status_code == 404
        with pytest.raises(HTTPException) as e:
            asyncio.run(auth_svc.request_password_reset(_Db(), "yoq", _request("9.9.9.9")))  # type: ignore[arg-type]
        assert e.value.status_code == 429
        assert e.value.headers and "Retry-After" in e.value.headers
        # Boshqa IP'ga ta'sir qilmaydi
        with pytest.raises(HTTPException) as e:
            asyncio.run(auth_svc.request_password_reset(_Db(), "yoq", _request("8.8.8.8")))  # type: ignore[arg-type]
        assert e.value.status_code == 404

    def test_eski_sorovlar_hisobdan_chiqadi(self, reset_env: dict[str, Any]) -> None:
        old = datetime.now(UTC) - auth_svc.RESET_WINDOW - timedelta(seconds=5)
        auth_svc._reset_requests["7.7.7.7"].extend([old] * auth_svc.RESET_MAX_PER_IP)
        with pytest.raises(HTTPException) as e:
            asyncio.run(auth_svc.request_password_reset(_Db(), "yoq", _request("7.7.7.7")))  # type: ignore[arg-type]
        assert e.value.status_code == 404

    def test_email_ketmasa_vaqtinchalik_parol_bekor(self, reset_env: dict[str, Any]) -> None:
        user = _student(email="a@b.uz", is_email_verified=True)
        reset_env["user"] = user
        reset_env["ok"] = False
        with pytest.raises(HTTPException) as e:
            asyncio.run(auth_svc.request_password_reset(_Db(), "x", _request("1.1.1.1")))  # type: ignore[arg-type]
        assert e.value.status_code == 500
        assert user.temp_password_hash is None
        assert user.temp_password_expires_at is None
        # Darhol qayta so'rash mumkin (1 daqiqa kutish shart emas)
        reset_env["ok"] = True
        asyncio.run(auth_svc.request_password_reset(_Db(), "x", _request("1.1.1.1")))  # type: ignore[arg-type]
        assert user.temp_password_hash is not None


# ─── Vaqtinchalik parol bilan kirish ────────────────────────


@pytest.fixture
def login_env(monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    env: dict[str, Any] = {"user": None}
    monkeypatch.setattr(auth_svc, "_failed_attempts", defaultdict(__import__("collections").deque))

    async def find(db: Any, username: str) -> Any:
        return env["user"]

    async def verify(pw: str, h: str | None) -> bool:
        return h == f"h:{pw}"

    async def not_restricted(db: Any, user: Any) -> None: ...

    monkeypatch.setattr(auth_svc, "_find_user_by_username", find)
    monkeypatch.setattr(auth_svc, "verify_password_async", verify)
    monkeypatch.setattr(auth_svc, "raise_if_restricted", not_restricted)
    return env


class TestTempPasswordLogin:
    def test_bir_martalik_va_parol_almashtirish_majburiy(self, login_env: dict[str, Any]) -> None:
        user = _student(
            password_hash="h:asosiy",
            temp_password_hash="h:Vaqt1234",
            temp_password_used=False,
            temp_password_expires_at=datetime.now(UTC) + timedelta(minutes=10),
        )
        login_env["user"] = user
        out = asyncio.run(auth_svc.authenticate(_Db(), "x", "Vaqt1234"))  # type: ignore[arg-type]
        assert out is user
        assert user.temp_password_used is True and user.temp_password_hash is None
        assert user.must_change_password is True and user.password_reset_required is True
        # Ikkinchi marta ishlamaydi
        with pytest.raises(HTTPException) as e:
            asyncio.run(auth_svc.authenticate(_Db(), "x", "Vaqt1234"))  # type: ignore[arg-type]
        assert e.value.status_code == 401

    def test_muddati_otgan(self, login_env: dict[str, Any]) -> None:
        login_env["user"] = _student(
            password_hash="h:asosiy",
            temp_password_hash="h:Vaqt1234",
            temp_password_used=False,
            temp_password_expires_at=datetime.now(UTC) - timedelta(seconds=1),
        )
        with pytest.raises(HTTPException) as e:
            asyncio.run(auth_svc.authenticate(_Db(), "x", "Vaqt1234"))  # type: ignore[arg-type]
        assert e.value.status_code == 401

    def test_asosiy_parol_ishlayveradi(self, login_env: dict[str, Any]) -> None:
        user = _student(
            password_hash="h:asosiy",
            temp_password_hash="h:Vaqt1234",
            temp_password_expires_at=datetime.now(UTC) + timedelta(minutes=10),
        )
        login_env["user"] = user
        assert asyncio.run(auth_svc.authenticate(_Db(), "x", "asosiy")) is user  # type: ignore[arg-type]
        assert user.must_change_password is False


# ─── Profil to'liq emas — bloklanmaydi ─────────────────────


class TestProfileNotBlocking:
    @pytest.mark.parametrize(
        "path", ["/api/v1/attendance/today", "/api/v1/tasks/x", "/api/v1/stats"]
    )
    def test_toliq_bolmagan_talaba_otadi(
        self, monkeypatch: pytest.MonkeyPatch, path: str
    ) -> None:
        user = _student()  # email/telefon/rasm yo'q
        assert user.is_profile_complete is False
        monkeypatch.setattr(deps, "decode_token", lambda *a, **k: {"sub": str(user.id)})

        async def not_restricted(db: Any, u: Any) -> None: ...

        monkeypatch.setattr(deps, "raise_if_restricted", not_restricted)
        req = SimpleNamespace(url=SimpleNamespace(path=path))
        out = asyncio.run(deps.get_current_user(req, "tok", _Db([_Result(user)])))  # type: ignore[arg-type]
        assert out is user


# ─── Fayllar: avatar ochiq, qolgani auth bilan ─────────────


@pytest.fixture
def storage(tmp_path: Any, monkeypatch: pytest.MonkeyPatch) -> Any:
    root = tmp_path / "storage" / "uploads"
    (root / "u" / "abc" / "2026" / "11").mkdir(parents=True)
    (root / "u" / "abc" / "2026" / "11" / "avatar.jpg").write_bytes(b"\xff\xd8jpg")
    (root / "u" / "abc" / "2026" / "11" / "hisobot.pdf").write_bytes(b"%PDF")
    monkeypatch.setattr(uploads_svc, "STORAGE_ROOT", root)
    return root


AVATAR = "uploads/u/abc/2026/11/avatar.jpg"
REPORT = "uploads/u/abc/2026/11/hisobot.pdf"


class TestServeFile:
    def _auth(self, monkeypatch: pytest.MonkeyPatch) -> list[str]:
        calls: list[str] = []

        async def fake_user(request: Any, token: str, db: Any) -> Any:
            calls.append(token)
            if token != "ok":
                raise HTTPException(401)
            return _student()

        monkeypatch.setattr(uploads_api, "get_current_user", fake_user)
        return calls

    def test_avatar_loginsiz(self, storage: Any, monkeypatch: pytest.MonkeyPatch) -> None:
        calls = self._auth(monkeypatch)
        db = _Db([_Result(uuid4())])  # users.avatar_url mos keldi
        resp = asyncio.run(uploads_api.serve_file(None, db, None, AVATAR))  # type: ignore[arg-type]
        assert resp.media_type == "image/jpeg"
        assert resp.headers["cache-control"] == "private, max-age=86400"
        assert calls == []
        # So'rov aynan avatar_url qiymatini qidiradi
        params = db.statements[0].compile().params
        assert any(
            isinstance(v, list | tuple | set) and f"/api/v1/uploads/file/{AVATAR}" in v
            for v in params.values()
        )

    def test_boshqa_fayl_loginsiz_401(self, storage: Any, monkeypatch: pytest.MonkeyPatch) -> None:
        self._auth(monkeypatch)
        for path in (REPORT, "uploads/u/abc/yoq.pdf", "../../etc/passwd"):
            with pytest.raises(HTTPException) as e:
                asyncio.run(uploads_api.serve_file(None, _Db([_Result(None)]), None, path))  # type: ignore[arg-type]
            # Fayl bor-yo'qligi ham bildirilmaydi
            assert e.value.status_code == 401

    def test_boshqa_fayl_login_bilan(self, storage: Any, monkeypatch: pytest.MonkeyPatch) -> None:
        calls = self._auth(monkeypatch)
        resp = asyncio.run(uploads_api.serve_file(None, _Db([_Result(None)]), "ok", REPORT))  # type: ignore[arg-type]
        assert resp.media_type == "application/pdf"
        assert "cache-control" not in resp.headers
        assert calls == ["ok"]
        with pytest.raises(HTTPException) as e:
            missing = "uploads/u/yoq.pdf"
            asyncio.run(uploads_api.serve_file(None, _Db([_Result(None)]), "ok", missing))  # type: ignore[arg-type]
        assert e.value.status_code == 404
        with pytest.raises(HTTPException) as e:
            asyncio.run(uploads_api.serve_file(None, _Db([_Result(None)]), "yomon", REPORT))  # type: ignore[arg-type]
        assert e.value.status_code == 401


class TestAssignmentFilesScope:
    @pytest.mark.parametrize("role", [UserRole.ADMIN, UserRole.SUPER_ADMIN])
    def test_admin_fakultet_tekshiruvidan_otadi(
        self, monkeypatch: pytest.MonkeyPatch, role: UserRole
    ) -> None:
        seen: list[Any] = []

        async def scope(db: Any, user: Any, assignment_id: Any) -> None:
            seen.append(assignment_id)
            raise HTTPException(404, "Biriktirish topilmadi")

        async def listing(db: Any, assignment_id: Any) -> list[Any]:
            raise AssertionError("ro'yxat chaqirilmasligi kerak")

        monkeypatch.setattr(uploads_api, "assert_assignment_access", scope)
        monkeypatch.setattr(uploads_svc, "list_all_for_assignment", listing)
        aid = uuid4()
        user = SimpleNamespace(role=role, id=uuid4(), faculty_id=uuid4())
        with pytest.raises(HTTPException) as e:
            asyncio.run(uploads_api.list_assignment_attachments(aid, _Db(), user))  # type: ignore[arg-type]
        assert e.value.status_code == 404
        assert seen == [aid]


# ─── Supervizor: bekor qilinganlar sanalmaydi ──────────────


class TestSupervisorPendingCounts:
    def test_bekor_qilingan_biriktirish_ishlari_sanalmaydi(self) -> None:
        active, done, cancelled = uuid4(), uuid4(), uuid4()
        db = _Db(
            [
                _Result(rows=[uuid4()]),  # supervizor id'lari
                _Result(
                    rows=[
                        (active, AssignmentStatus.ACTIVE),
                        (done, AssignmentStatus.COMPLETED),
                        (cancelled, AssignmentStatus.CANCELLED),
                    ]
                ),
                _Result(rows=[]),  # bugungi davomat
                _Result(2),  # topshiriqlar
                _Result(1),  # kundaliklar
                _Result(0),  # tahlillar
                _Result(0),  # kutilayotgan davomat
                _Result(None),  # ball
            ]
        )
        user = SimpleNamespace(id=uuid4())
        out = asyncio.run(stats_svc.supervisor_overview(db, user, academic_year_id="all"))  # type: ignore[arg-type]
        assert out["assignments_total"] == 3
        assert out["pending_reviews"] == {"tasks": 2, "journals": 1, "analyses": 0, "total": 3}

        def in_list(stmt: Any) -> list[Any]:
            lists = [v for v in stmt.compile().params.values() if isinstance(v, list)]
            assert len(lists) == 1
            return lists[0]

        # Kutilayotgan ishlar — bekor qilinganlarsiz; davomat — hammasi (o'zgarmagan)
        for stmt in db.statements[3:6]:
            assert sorted(map(str, in_list(stmt))) == sorted(map(str, [active, done]))
        assert len(in_list(db.statements[6])) == 3


class TestEntityAttachmentScope:
    """Fayl yuklash/o'chirish (topshiriq, kundalik, tahlil): fakultet admini faqat o'z
    fakulteti yozuvlariga; boshqa fakultet → 404 va fayl diskka yozilmaydi."""

    @pytest.fixture
    def env(self, monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
        env: dict[str, Any] = {
            "scope": [],
            "student": [],
            "saved": [],
            "deny": False,
            "deadline": [],
        }

        async def scope(db: Any, user: Any, assignment_id: Any) -> None:
            env["scope"].append(assignment_id)
            if env["deny"]:
                raise HTTPException(404, "Biriktirish topilmadi")

        async def student_owns(db: Any, assignment_id: Any, user_id: Any) -> None:
            env["student"].append(assignment_id)

        async def save(db: Any, file: Any, user: Any, **kw: Any) -> dict[str, Any]:
            env["saved"].append(file)
            return {"id": "a1"}

        async def attach(db: Any, kind: str, entity_id: Any, att: Any) -> list[Any]:
            return [att]

        async def detach(db: Any, kind: str, entity_id: Any, attachment_id: str) -> None:
            env["saved"].append(f"del:{attachment_id}")

        monkeypatch.setattr(uploads_api, "assert_assignment_access", scope)
        monkeypatch.setattr(uploads_api, "_check_student_owns", student_owns)

        # Topshiriq deadline qulfi (2026-12-23) — bu yerda faqat chaqirilganini tekshiramiz
        async def deadline_open(db: Any, task_id: Any) -> None:
            env["deadline"].append(task_id)

        monkeypatch.setattr(uploads_api, "assert_task_submission_open", deadline_open)
        monkeypatch.setattr(uploads_svc, "save_file", save)
        monkeypatch.setattr(uploads_svc, "attach_to_entity", attach)
        monkeypatch.setattr(uploads_svc, "detach_from_entity", detach)
        return env

    class _GetDb:
        def __init__(self, entity: Any) -> None:
            self.entity = entity
            self.gets = 0

        async def get(self, model: Any, entity_id: Any) -> Any:
            self.gets += 1
            return self.entity

    def _user(self, role: UserRole) -> Any:
        return SimpleNamespace(role=role, id=uuid4(), faculty_id=uuid4())

    @pytest.mark.parametrize("kind", ["task", "journal", "analysis"])
    def test_admin_oz_fakulteti(self, env: dict[str, Any], kind: str) -> None:
        aid = uuid4()
        db = self._GetDb(SimpleNamespace(assignment_id=aid))
        out = asyncio.run(
            uploads_api.upload_attachment(kind, uuid4(), db, self._user(UserRole.ADMIN), "fayl")  # type: ignore[arg-type]
        )
        assert out == {"attachment": {"id": "a1"}, "all": [{"id": "a1"}]}
        assert env["scope"] == [aid]
        assert env["saved"] == ["fayl"]

    def test_admin_boshqa_fakultet_yuklay_olmaydi(self, env: dict[str, Any]) -> None:
        env["deny"] = True
        db = self._GetDb(SimpleNamespace(assignment_id=uuid4()))
        with pytest.raises(HTTPException) as e:
            asyncio.run(
                uploads_api.upload_attachment("task", uuid4(), db, self._user(UserRole.ADMIN), "f")  # type: ignore[arg-type]
            )
        assert e.value.status_code == 404
        assert env["saved"] == []  # fayl diskka yozilmadi

    def test_admin_boshqa_fakultet_ochira_olmaydi(self, env: dict[str, Any]) -> None:
        env["deny"] = True
        db = self._GetDb(SimpleNamespace(assignment_id=uuid4()))
        admin = self._user(UserRole.ADMIN)
        with pytest.raises(HTTPException) as e:
            asyncio.run(
                uploads_api.delete_attachment("journal", uuid4(), "a1", db, admin)  # type: ignore[arg-type]
            )
        assert e.value.status_code == 404
        assert env["saved"] == []

    def test_admin_yozuv_topilmadi(self, env: dict[str, Any]) -> None:
        db, admin = self._GetDb(None), self._user(UserRole.ADMIN)
        with pytest.raises(HTTPException) as e:
            asyncio.run(
                uploads_api.upload_attachment("task", uuid4(), db, admin, "f")  # type: ignore[arg-type]
            )
        assert e.value.status_code == 404
        assert env["scope"] == [] and env["saved"] == []

    def test_super_admin_hammasi_tekshiruvsiz(self, env: dict[str, Any]) -> None:
        db = self._GetDb(None)
        root = self._user(UserRole.SUPER_ADMIN)
        asyncio.run(
            uploads_api.delete_attachment("task", uuid4(), "a1", db, root)  # type: ignore[arg-type]
        )
        assert db.gets == 0 and env["scope"] == []
        assert env["saved"] == ["del:a1"]

    def test_talaba_ozgarmagan(self, env: dict[str, Any]) -> None:
        aid, tid = uuid4(), uuid4()
        db = self._GetDb(SimpleNamespace(assignment_id=aid))
        asyncio.run(
            uploads_api.upload_attachment("task", tid, db, self._user(UserRole.STUDENT), "f")  # type: ignore[arg-type]
        )
        assert env["student"] == [aid] and env["scope"] == []
        assert env["deadline"] == [tid]  # talaba topshirig'iga yozishda deadline tekshiriladi
