"""PracticeAssignment schemas."""

from datetime import date, datetime
from typing import Annotated
from uuid import UUID

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, computed_field

from app.models.enums import AssignmentStatus, Semester
from app.services.semester_period import effective_semester


def _clean_weekdays(v: list[int] | None) -> list[int] | None:
    """ISO hafta kunlari: 1=Dushanba ... 7=Yakshanba. Tartiblab, takrorlarni olib tashlaymiz."""
    if v is None:
        return None
    if not v:
        raise ValueError("Kamida bitta hafta kuni tanlanishi kerak")
    out = sorted(set(v))
    if out[0] < 1 or out[-1] > 7:
        raise ValueError("Hafta kuni 1 (Dushanba) va 7 (Yakshanba) oralig'ida bo'lishi kerak")
    return out


RequiredWeekdays = Annotated[list[int] | None, AfterValidator(_clean_weekdays)]


class PracticeAssignmentCreate(BaseModel):
    student_id: UUID
    practice_type_id: UUID
    academic_year_id: UUID
    organization_id: UUID | None = None
    area_id: UUID | None = None
    supervisor_id: UUID | None = None
    start_date: date
    end_date: date
    semester: Semester | None = None
    required_weekdays: RequiredWeekdays = None
    notes: str | None = None


class PracticeAssignmentBulkCreate(BaseModel):
    """Ko'p talabani bir xil amaliyotga biriktirish (masalan butun guruh)."""

    student_ids: list[UUID] = Field(..., min_length=1, max_length=200)
    practice_type_id: UUID
    academic_year_id: UUID
    organization_id: UUID | None = None
    area_id: UUID | None = None
    supervisor_id: UUID | None = None
    start_date: date
    end_date: date
    semester: Semester | None = None
    required_weekdays: RequiredWeekdays = None
    notes: str | None = None


class PracticeAssignmentUpdate(BaseModel):
    organization_id: UUID | None = None
    area_id: UUID | None = None
    supervisor_id: UUID | None = None
    start_date: date | None = None
    end_date: date | None = None
    semester: Semester | None = None
    required_weekdays: RequiredWeekdays = None
    status: AssignmentStatus | None = None
    # Yakuniy baho va kredit faqat baholash (grading finalize) orqali qo'yiladi. Ilgari tahrirlash
    # so'rovi bilan baho qo'yib, amaliyotni "yakunlangan" qilish mumkin edi.
    cancelled_reason: str | None = None
    notes: str | None = None


class AssignmentReopenRequest(BaseModel):
    """Super admin: adashib yakunlangan amaliyotni faolga qaytarish sababi (audit uchun)."""

    reason: str = Field(..., min_length=3, max_length=500)


class TaskDeadlineExtension(BaseModel):
    """Super Admin: muddati o'tgan topshiriqlarni talaba shu sanagacha (shu kun ham) yuklay
    oladi; null — uzaytirishni bekor qilish."""

    until: date | None = None


class GradingDeadlineOverride(BaseModel):
    """Super Admin: shu talaba (biriktirish) uchun rahbar baholash muddati; null — sozlamadagiga
    qaytarish."""

    deadline: date | None = None


class PracticeAssignmentRead(BaseModel):
    id: UUID

    # Student
    student_id: UUID
    student_full_name: str
    student_hemis_id: str
    student_group_name: str | None
    student_course: int | None

    # Practice Type
    practice_type_id: UUID
    practice_type_code: str
    practice_type_name: str
    requires_contract: bool

    # Academic Year
    academic_year_id: UUID
    academic_year_name: str

    # Obyekt (XOR)
    organization_id: UUID | None
    organization_name: str | None
    # Talaba kabinetidagi xarita uchun: tashkilot manzili va geo-fence
    organization_address: str | None = None
    organization_geo_lat: float | None = None
    organization_geo_lng: float | None = None
    organization_geo_radius_m: int | None = None
    area_id: UUID | None
    area_name: str | None

    # Supervisor
    supervisor_id: UUID | None
    supervisor_full_name: str | None

    # Sana + status
    start_date: date
    end_date: date
    semester: Semester | None
    required_weekdays: list[int] | None
    status: AssignmentStatus
    final_grade: int | None
    credit_earned: bool
    criteria_scores: dict[str, int]

    cancelled_reason: str | None
    cancelled_at: datetime | None
    notes: str | None
    #: Qayta biriktirishda manba (oldingi semestr) biriktirishi
    source_assignment_id: UUID | None = None

    #: Rahbar baholash qulfi (2026-12-23) — faqat rahbarning «/my» ro'yxati va bitta
    #: biriktirish (GET /{id}) javobida to'ldiriladi; boshqa joyda standart qiymatlar.
    grading_deadline: date | None = None
    grading_deadline_passed: bool = False
    student_restricted: bool = False
    #: Super Admin uzaytirgan sana va sozlamadan chiqadigan muddat (uzaytirishsiz)
    grading_deadline_override: date | None = None
    grading_deadline_default: date | None = None
    #: Topshiriq deadline qulfi (2026-12-23): Super Admin talabaga shu sanagacha yuklashni ochgan
    task_deadline_extension: date | None = None

    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)

    @computed_field  # type: ignore[prop-decorator]
    @property
    def effective_semester(self) -> Semester | None:
        """Qo'shimcha (TZ 2026-12-19, B): `semester` bo'sh bo'lsa sanadan aniqlanadi."""
        return effective_semester(self.semester, self.start_date, self.end_date)


class FacetOption(BaseModel):
    """Filtr varianti: joriy boshqa filtrlar bo'yicha nechta biriktirishda uchraydi."""

    id: UUID
    name: str
    count: int
    #: Guruh uchun kurs, yo'nalish uchun kod (boshqalarda yo'q)
    course: int | None = None
    code: str | None = None


class CourseFacet(BaseModel):
    value: int
    count: int


class AssignmentFacets(BaseModel):
    """O'zaro bog'liq filtrlar — faqat haqiqiy biriktirishlar asosida (2026-11-26)."""

    organizations: list[FacetOption]
    supervisors: list[FacetOption]
    groups: list[FacetOption]
    directions: list[FacetOption]
    practice_types: list[FacetOption]
    courses: list[CourseFacet]


class BulkAssignmentError(BaseModel):
    student_id: UUID
    error: str


class BulkAssignmentResult(BaseModel):
    requested: int
    created: int
    failed: list[BulkAssignmentError]
    assignment_ids: list[UUID]
