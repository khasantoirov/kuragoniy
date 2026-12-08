"""Partner schools: name matching / linking, automatic attachment of new
classes, the statistics formulas, and who may see what."""

from datetime import date

import pytest
from django.core.cache import cache

from journal.models import AttendanceEntry, ClassDay, GradeEntry, JournalClass, Student
from schools.matching import norm, unlinked_names
from schools.models import School, SchoolTeacher
from timetable.models import TimetableSlot

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def _clear_cache():
    cache.clear()
    yield
    cache.clear()


def test_norm_ignores_case_spacing_and_apostrophes():
    assert norm("Sodiq school (istirohat )") == norm("sodiq  School(istirohat)")
    assert norm("Qorako‘l school") == norm("Qorako'l school")


def test_creating_school_links_matching_classes_and_teachers(as_user, admin, teacher):
    JournalClass.objects.create(teacher=teacher, name="7-A", school="Sodiq School (Aeroport)")
    JournalClass.objects.create(teacher=teacher, name="7-B", school="Boshqa maktab")
    TimetableSlot.objects.create(teacher=teacher, day_index=0, period_index=1, maktab="Sodiq")

    resp = as_user(admin).post("/api/schools/", {"name": "Sodiq School (Aeroport)", "aliases": ["Sodiq"]}, format="json")
    assert resp.status_code == 201, resp.data
    school = School.objects.get()
    assert JournalClass.objects.get(name="7-A").partner_school == school
    assert JournalClass.objects.get(name="7-B").partner_school is None
    assert SchoolTeacher.objects.filter(school=school, teacher=teacher).exists()


def test_link_tool_renames_to_the_official_name(as_user, admin, teacher):
    school = School.objects.create(name="Iftixor school")
    JournalClass.objects.create(teacher=teacher, name="8-A", school="Iftixor")
    assert [r["text"] for r in unlinked_names()] == ["Iftixor"]

    resp = as_user(admin).post("/api/schools/link/", {"variants": ["Iftixor"], "school": school.id}, format="json")
    assert resp.status_code == 200 and resp.data["classes"] == 1
    cls = JournalClass.objects.get()
    assert cls.partner_school == school and cls.school == "Iftixor school"
    school.refresh_from_db()
    assert school.aliases == []  # the misspelling is kept nowhere
    assert unlinked_names() == []


def test_link_tool_can_create_school(as_user, admin, teacher):
    JournalClass.objects.create(teacher=teacher, name="9-A", school="Virtus international school")
    resp = as_user(admin).post("/api/schools/link/", {"variants": ["Virtus international school"]}, format="json")
    assert resp.status_code == 200
    assert JournalClass.objects.get().partner_school.name == "Virtus international school"


def test_alias_cannot_belong_to_two_schools(as_user, admin):
    School.objects.create(name="Cambridge", aliases=["Kembrij"])
    resp = as_user(admin).post("/api/schools/", {"name": "Boshqa", "aliases": ["kembrij"]}, format="json")
    assert resp.status_code == 400


def test_new_class_is_attached_automatically(as_user, teacher):
    school = School.objects.create(name="Cambridge", aliases=["Cambridge (2soat: 8-9-soat)"])
    resp = as_user(teacher).post("/api/journal/classes/", {"name": "7-A", "school": "cambridge"}, format="json")
    assert resp.status_code == 201
    assert JournalClass.objects.get().partner_school == school
    assert SchoolTeacher.objects.filter(school=school, teacher=teacher).exists()


def test_picking_partner_school_sets_name(as_user, teacher):
    school = School.objects.create(name="Tafakkur")
    resp = as_user(teacher).post("/api/journal/classes/", {"name": "8-B", "partner_school": school.id}, format="json")
    assert resp.status_code == 201
    assert resp.data["school"] == "Tafakkur" and resp.data["partner_school_name"] == "Tafakkur"


def _class_with_data(teacher, school):
    """4 pupils, 2 lesson days. Marks 5, 4, 4, 2, 4, 2 -> mean 3.5 of 5
    -> o'zlashtirish 70%. Absences: 1 sababli + 2 sababsiz over 4 x 2 = 8
    student-days -> attendance 62.5%."""
    jc = JournalClass.objects.create(teacher=teacher, name="7-A", school=school.name)
    kids = [Student.objects.create(journal_class=jc, full_name=f"O'quvchi {i}", order=i) for i in range(4)]
    d1 = ClassDay.objects.create(journal_class=jc, date=date(2026, 9, 10), chorak=1)
    d2 = ClassDay.objects.create(journal_class=jc, date=date(2026, 10, 10), chorak=1)
    for kid, marks in zip(kids, [(5,), (4, 4), (2, 4), (2,)]):
        for day, m in zip((d1, d2), marks):
            GradeEntry.objects.create(student=kid, day=day, mark=m)
    AttendanceEntry.objects.create(student=kids[3], day=d1, status="s")
    AttendanceEntry.objects.create(student=kids[3], day=d2, status="n")
    AttendanceEntry.objects.create(student=kids[2], day=d2, status="n")
    AttendanceEntry.objects.create(student=kids[1], day=d2, status="k")
    return jc


def test_stats_formulas(as_user, admin, teacher):
    school = School.objects.create(name="Sodiq")
    _class_with_data(teacher, school)
    data = as_user(admin).get("/api/schools/stats/overview/").data
    row = next(r for r in data["schools"] if r["id"] == school.id)
    assert row["students"] == 4 and row["days"] == 2
    assert row["avg_mark"] == round((5 + 4 + 4 + 2 + 4 + 2) / 6, 2)
    # O'zlashtirish: the mean mark 3.5 of 5 = 70%.
    assert row["uzlashtirish"] == 70.0
    assert row["attendance"] == 62.5
    # Sifat: pupils averaging 5 and 4 are "a'lo"/"yaxshi", 3 and 2 are not -> 2 of 4
    assert (row["sifat"], row["sifat_n"], row["graded"]) == (50.0, 2, 4)
    assert (row["abs_s"], row["abs_n"], row["late"]) == (1, 2, 1)
    assert {t["month"] for t in data["trend"]} == {"2026-09", "2026-10"}


def test_school_detail_stats_and_attention(as_user, admin, teacher):
    school = School.objects.create(name="Sodiq")
    _class_with_data(teacher, school)
    data = as_user(admin).get(f"/api/schools/stats/school/{school.id}/").data
    assert data["teachers"][0]["name"] == teacher.name
    assert data["classes"][0]["uzlashtirish"] == 70.0
    flagged = {r["name"]: r for r in data["attention"]}
    assert "O'quvchi 3" in flagged and "low_mark" in flagged["O'quvchi 3"]["reasons"]


def test_teacher_cannot_see_school_overview_but_sees_own_classes(as_user, teacher, make_user):
    school = School.objects.create(name="Sodiq")
    _class_with_data(teacher, school)
    other = make_user("other@example.com", approved=True)
    JournalClass.objects.create(teacher=other, name="9-A", school="Sodiq")
    assert as_user(teacher).get("/api/schools/stats/overview/").status_code == 403
    rows = as_user(teacher).get("/api/schools/stats/classes/").data
    assert [r["name"] for r in rows] == ["7-A"]
    # Teachers see the brief list (for the journal's school picker) only.
    listed = as_user(teacher).get("/api/schools/").data["results"]
    assert listed and "director" not in listed[0]


def test_observer_reads_but_cannot_edit(jwt_as, observer):
    School.objects.create(name="Sodiq")
    client = jwt_as(observer)
    assert client.get("/api/schools/stats/overview/").status_code == 200
    assert client.get("/api/schools/directory/").status_code == 200
    assert client.post("/api/schools/", {"name": "Yangi"}, format="json").status_code == 403


def test_directory_search(as_user, admin, teacher):
    school = School.objects.create(name="Sodiq")
    _class_with_data(teacher, school)
    data = as_user(admin).get("/api/schools/directory/", {"q": "O'quvchi 3", "school": school.id}).data
    assert data["count"] == 1
    row = data["results"][0]
    assert row["school"] == "Sodiq" and row["avg_mark"] == 2.0 and row["abs_n"] == 1


def test_student_cannot_reach_schools_api(jwt_as, student):
    assert jwt_as(student).get("/api/schools/").status_code == 403


def test_stats_refresh_right_after_linking(as_user, admin, teacher):
    JournalClass.objects.create(teacher=teacher, name="7-A", school="Iftixor")
    school = School.objects.create(name="Iftixor school")
    client = as_user(admin)
    before = client.get("/api/schools/stats/overview/").data
    assert next(r for r in before["schools"] if r["id"] == school.id)["classes"] == 0
    client.post("/api/schools/link/", {"variants": ["Iftixor"], "school": school.id}, format="json")
    after = client.get("/api/schools/stats/overview/").data
    assert next(r for r in after["schools"] if r["id"] == school.id)["classes"] == 1


def test_trend_periods_and_composition(as_user, admin, teacher):
    school = School.objects.create(name="Sodiq")
    _class_with_data(teacher, school)
    c = as_user(admin)
    week = c.get("/api/schools/stats/overview/", {"period": "week"}).data["trend"]
    assert [p["label"] for p in week] == ["07.09", "05.10"]
    month = c.get("/api/schools/stats/overview/").data
    assert [p["label"] for p in month["trend"]] == ["09.26", "10.26"]
    quarter = c.get("/api/schools/stats/overview/", {"period": "quarter"}).data["trend"]
    assert len(quarter) == 1 and quarter[0]["label"] == "1-chorak"
    assert quarter[0]["avg_mark"] == 3.5 and quarter[0]["attendance"] == 62.5
    year = c.get("/api/schools/stats/overview/", {"period": "year"}).data["trend"]
    assert [p["label"] for p in year] == ["2026–27"]
    comp = month["composition"]
    assert comp["marks"] == {"5": 1, "4": 3, "3": 0, "2": 2, "1": 0}
    assert comp["attendance"] == {"present": 4, "late": 1, "excused": 1, "unexcused": 2}
    mine = as_user(teacher).get("/api/schools/stats/mine/", {"period": "quarter"}).data
    assert mine["trend"][0]["label"] == "1-chorak" and "composition" in mine


def test_overview_groups_by_teacher_and_class(as_user, admin, teacher):
    school = School.objects.create(name="Sodiq")
    jc = _class_with_data(teacher, school)
    url = "/api/schools/stats/overview/"

    by_school = as_user(admin).get(url).data
    assert by_school["group"] == "school" and by_school["rows"] == by_school["schools"]

    by_teacher = as_user(admin).get(url, {"group": "teacher"}).data
    assert by_teacher["group"] == "teacher" and "schools" not in by_teacher
    row = next(r for r in by_teacher["rows"] if r["id"] == teacher.id)
    assert (row["uzlashtirish"], row["classes"], row["schools"], row["unlinked"]) == (70.0, 1, ["Sodiq"], False)

    by_class = as_user(admin).get(url, {"group": "class"}).data
    assert [(r["class_id"], r["uzlashtirish"], r["teacher"]) for r in by_class["rows"]] == [(jc.id, 70.0, teacher.name)]

    # Every grouping pools to the same totals.
    assert by_school["totals"] == by_teacher["totals"] == by_class["totals"]


def test_overview_counts_pupils_by_band_and_trends_mastery(as_user, admin, teacher):
    _class_with_data(teacher, School.objects.create(name="Sodiq"))
    data = as_user(admin).get("/api/schools/stats/overview/").data
    # pupils' averages 5, 4, 3 and 2
    assert data["bands"] == {"alo": 1, "yaxshi": 1, "qoniqarli": 1, "qoniqarsiz": 1, "yomon": 0, "ungraded": 0}
    # September's marks 5, 4, 2, 2 -> (100 + 80 + 40 + 40) / 4; October's 4, 4
    assert {t["month"]: t["uzlashtirish"] for t in data["trend"]} == {"2026-09": 65.0, "2026-10": 80.0}


def test_overview_lists_pupils_needing_attention(as_user, admin, teacher):
    _class_with_data(teacher, School.objects.create(name="Sodiq"))
    data = as_user(admin).get("/api/schools/stats/overview/").data
    # only the pupil whose average (2) is below "3"; nobody has 3 unexcused absences
    assert [(r["name"], r["reasons"]) for r in data["attention"]] == [("O'quvchi 3", ["low_mark"])]


def test_timetable_picker_lists_only_the_teachers_schools(as_user, teacher, make_user):
    mine, other = School.objects.create(name="Sodiq"), School.objects.create(name="Boshqa")
    SchoolTeacher.objects.create(school=mine, teacher=teacher)
    SchoolTeacher.objects.create(school=other, teacher=make_user("other@example.com", approved=True))
    names = lambda q: sorted(r["name"] for r in as_user(teacher).get("/api/schools/" + q).data["results"])  # noqa: E731
    assert names("?teacher=me") == ["Sodiq"]
    assert names("") == ["Boshqa", "Sodiq"]  # the journal's picker: all of them, as before
