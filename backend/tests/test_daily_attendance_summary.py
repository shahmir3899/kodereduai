"""daily_attendance_summary: LEAVE is a marked state, so it must never land in not_marked_count."""
from datetime import date
from unittest.mock import patch

import pytest

from academic_sessions.models import SchoolCalendarEntry
from attendance.models import AttendanceRecord
from attendance.summary import daily_attendance_summary
from core.bootstrap_views import _get_attendance_section

DAY = date(2026, 10, 6)
Status = AttendanceRecord.AttendanceStatus


def _mark(school, student, ay, status):
    AttendanceRecord.objects.create(
        school=school, student=student, date=DAY, status=status, academic_year=ay,
    )


@pytest.fixture(autouse=True)
def working_day():
    # Keeps the result independent of the weekday/holiday calendar.
    with patch('attendance.summary.is_off_day_for_date', return_value=False), \
            patch('attendance.summary.off_day_types_for_date', return_value=[]):
        yield


@pytest.mark.django_db
class TestDailyAttendanceSummary:

    def test_states_add_up_to_total(self, seed_data):
        school, ay = seed_data['school_a'], seed_data['academic_year']
        s = seed_data['students']
        _mark(school, s[0], ay, Status.PRESENT)
        _mark(school, s[1], ay, Status.ABSENT)
        _mark(school, s[2], ay, Status.LEAVE)

        out = daily_attendance_summary(school.id, DAY)

        assert (out['present_count'], out['absent_count'], out['leave_count']) == (1, 1, 1)
        assert out['not_marked_count'] == out['total_students'] - 3
        assert (out['present_count'] + out['absent_count'] + out['leave_count']
                + out['not_marked_count']) == out['total_students']

    def test_leave_student_is_not_unmarked(self, seed_data):
        school, ay = seed_data['school_a'], seed_data['academic_year']
        students = seed_data['students']
        for st in students[:-1]:
            _mark(school, st, ay, Status.PRESENT)
        _mark(school, students[-1], ay, Status.LEAVE)

        assert daily_attendance_summary(school.id, DAY)['not_marked_count'] == 0

    def test_student_without_record_is_unmarked(self, seed_data):
        school, ay = seed_data['school_a'], seed_data['academic_year']
        students = seed_data['students']
        for st in students[:-1]:
            _mark(school, st, ay, Status.PRESENT)

        assert daily_attendance_summary(school.id, DAY)['not_marked_count'] == 1

    def test_off_day_reports_zero_unmarked(self, seed_data):
        school = seed_data['school_a']
        with patch('attendance.summary.is_off_day_for_date', return_value=True):
            out = daily_attendance_summary(school.id, DAY)
        assert out['is_off_day'] is True
        assert out['not_marked_count'] == 0

    def test_bootstrap_section_matches_summary(self, seed_data):
        school, ay = seed_data['school_a'], seed_data['academic_year']
        _mark(school, seed_data['students'][0], ay, Status.LEAVE)

        direct = daily_attendance_summary(school.id, DAY)
        boot = _get_attendance_section(school.id, DAY, None)
        assert {k: v for k, v in boot.items() if k != 'absent_students'} == \
               {k: v for k, v in direct.items() if k != 'absent_students'}

    def test_record_of_a_deactivated_student_is_not_counted(self, seed_data):
        school, ay = seed_data['school_a'], seed_data['academic_year']
        gone = seed_data['students'][0]
        _mark(school, gone, ay, Status.PRESENT)
        for st in seed_data['students'][1:]:
            _mark(school, st, ay, Status.PRESENT)
        type(gone).objects.filter(pk=gone.pk).update(is_active=False)

        out = daily_attendance_summary(school.id, DAY)

        assert out['present_count'] == len(seed_data['students']) - 1
        assert out['present_count'] <= out['total_students']

    def test_record_of_a_student_not_enrolled_that_year_is_not_counted(self, seed_data, seed_sections):
        # The dashboard showed Attendance Rate 125%: present came from every record on the
        # date, the total only from this year's enrolment.
        school, ay = seed_data['school_a'], seed_data['academic_year']
        stranger = type(seed_data['students'][0]).objects.create(
            school=school, class_obj=seed_data['classes'][0], name='Not Enrolled', roll_number='99',
        )
        for st in seed_sections['a_students'] + seed_sections['b_students']:
            _mark(school, st, ay, Status.PRESENT)
        _mark(school, stranger, ay, Status.PRESENT)

        out = daily_attendance_summary(school.id, DAY, ay.id)

        assert out['total_students'] == 4
        assert out['present_count'] == 4
        assert out['present_count'] <= out['total_students']


def _class_off(seed_sections, school, ay, sections=(), **extra):
    entry = SchoolCalendarEntry.objects.create(
        school=school, academic_year=ay, name='Exam Break', entry_kind='OFF_DAY', off_day_type='EXAM_BREAK',
        scope='CLASS', start_date=DAY, end_date=DAY, **extra,
    )
    entry.classes.set([seed_sections['master']])
    entry.session_classes.set(sections)
    return entry


@pytest.mark.django_db
class TestClassOffDay:
    """A class that is off is not expected: it must not inflate the total or "not marked"."""

    @pytest.mark.parametrize('with_year', [True, False])
    def test_one_section_off(self, seed_data, seed_sections, with_year):
        school, ay = seed_data['school_a'], seed_data['academic_year']
        _class_off(seed_sections, school, ay, [seed_sections['section_a']])
        _mark(school, seed_sections['b_students'][0], ay, Status.PRESENT)

        # The endpoint passes the year as the query string's text.
        out = daily_attendance_summary(school.id, DAY, str(ay.id) if with_year else None)

        assert out['is_off_day'] is False
        assert out['off_count'] == 2
        assert out['expected_count'] == out['total_students'] - 2
        assert out['present_count'] == 1
        assert out['not_marked_count'] == out['expected_count'] - 1
        assert [o['reason'] for o in out['off_classes']] == ['Exam Break']
        assert out['off_classes'][0]['classes'] == [seed_sections['section_a'].label]

    def test_every_class_off_expects_nobody(self, seed_data, seed_sections):
        school, ay = seed_data['school_a'], seed_data['academic_year']
        _class_off(seed_sections, school, ay)

        out = daily_attendance_summary(school.id, DAY, ay.id)

        # Not a school off day: staff may still be working.
        assert out['is_off_day'] is False
        assert (out['total_students'], out['expected_count'], out['off_count'], out['not_marked_count']) == (4, 0, 4, 0)

    def test_marks_of_an_off_class_are_left_out(self, seed_data, seed_sections):
        school, ay = seed_data['school_a'], seed_data['academic_year']
        _class_off(seed_sections, school, ay, [seed_sections['section_a']])
        _mark(school, seed_sections['a_students'][0], ay, Status.ABSENT)

        out = daily_attendance_summary(school.id, DAY, ay.id)

        assert out['absent_count'] == 0 and out['absent_students'] == []
        assert out['not_marked_count'] == 2

    def test_staff_only_off_day_still_expects_students(self, seed_data, seed_sections):
        school, ay = seed_data['school_a'], seed_data['academic_year']
        _class_off(seed_sections, school, ay, affects_students=False, affects_staff=True)

        out = daily_attendance_summary(school.id, DAY, ay.id)

        assert (out['expected_count'], out['off_count'], out['off_classes']) == (4, 0, [])
