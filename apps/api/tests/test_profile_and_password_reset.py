"""TZ talablar bo'yicha profil to'ldirish va parolni tiklash testlari."""

from app.models.enums import UserRole
from app.models.user import User


class TestStudentProfileCompletion:
    def test_admin_is_always_complete(self):
        admin = User(
            role=UserRole.ADMIN,
            first_name="Admin",
            last_name="Test",
            username="admin1",
            phone=None,
            email=None,
            avatar_url=None,
            is_email_verified=False,
        )
        assert admin.is_profile_complete is True

    def test_supervisor_is_always_complete(self):
        sup = User(
            role=UserRole.SUPERVISOR,
            first_name="Rahbar",
            last_name="Test",
            username="sup1",
            phone=None,
            email=None,
            avatar_url=None,
            is_email_verified=False,
        )
        assert sup.is_profile_complete is True

    def test_student_incomplete_without_avatar(self):
        student = User(
            role=UserRole.STUDENT,
            first_name="Talaba",
            last_name="Test",
            username="stud1",
            phone="+998901234567",
            email="talaba@mail.uz",
            avatar_url=None,
            is_email_verified=True,
        )
        assert student.is_profile_complete is False

    def test_student_incomplete_without_verified_email(self):
        student = User(
            role=UserRole.STUDENT,
            first_name="Talaba",
            last_name="Test",
            username="stud1",
            phone="+998901234567",
            email="talaba@mail.uz",
            avatar_url="/uploads/avatar.jpg",
            is_email_verified=False,
        )
        assert student.is_profile_complete is False

    def test_student_incomplete_with_invalid_phone(self):
        student = User(
            role=UserRole.STUDENT,
            first_name="Talaba",
            last_name="Test",
            username="stud1",
            phone="12345",  # noto'g'ri telefon formati
            email="talaba@mail.uz",
            avatar_url="/uploads/avatar.jpg",
            is_email_verified=True,
        )
        assert student.is_profile_complete is False

    def test_student_complete_with_all_valid(self):
        student = User(
            role=UserRole.STUDENT,
            first_name="Talaba",
            last_name="Test",
            username="stud1",
            phone="+998 90 123 45 67",
            email="talaba@mail.uz",
            avatar_url="/uploads/avatar.jpg",
            is_email_verified=True,
        )
        assert student.is_profile_complete is True


if __name__ == "__main__":
    t = TestStudentProfileCompletion()
    t.test_admin_is_always_complete()
    t.test_supervisor_is_always_complete()
    t.test_student_incomplete_without_avatar()
    t.test_student_incomplete_without_verified_email()
    t.test_student_incomplete_with_invalid_phone()
    t.test_student_complete_with_all_valid()
    print("All StudentProfileCompletion tests passed successfully!")

