"""Off days made from the date sheet (examinations/exam_off_days.py), and who an off day applies to.

The exam weeks below are the real one that went wrong: 2nd Term at a school where 8 December was
entered by hand for the wrong class, and its register was blocked on the day of its Urdu paper.
"""
from datetime import date
from unittest.mock import patch

import pytest

from academic_sessions.calendar_rules import StudentOffDays
from academic_sessions.coverage_service import attendance_coverage
from academic_sessions.models import SchoolCalendarEntry, SessionClass, StudentEnrollment
from academics.models import ClassSubject, Subject
from assistant.skills.lms_common import working_days
from attendance.models import AttendanceRecord
from examinations.models import Exam, ExamGroup, ExamSubject, ExamType
from examinations.views import _build_date_sheet_grid
from hr.performance.periods import load_calendar
from reports.generators.student import StudentComprehensiveReportGenerator

pytestmark = pytest.mark.django_db

START, END = date(2026, 12, 4), date(2026, 12, 12)
WIZARD = '/api/examinations/exam-groups/wizard-create/'
ENTRIES = '/api/sessions/calendar-entries/'


def dec(*days):
    return [date(2026, 12, d) for d in days]


@pytest.fixture(autouse=True)
def today():
    with patch('examinations.exam_off_days.timezone.localdate', return_value=date(2026, 12, 1)) as clock:
        yield clock


@pytest.fixture
def school(seed_data, seed_sections):
    """Class_1A in sections A and B; Class_1B as one section. Five subjects each."""
    sa, year = seed_data['school_a'], seed_data['academic_year']
    other = seed_data['classes'][1]
    whole = SessionClass.objects.create(
        school=sa, academic_year=year, class_obj=other, display_name=other.name, section='',
        grade_level=other.grade_level,
    )
    subjects = [Subject.objects.create(school=sa, name=f'Off {i}', code=f'OFF{i}') for i in range(5)]
    a, b = seed_sections['section_a'], seed_sections['section_b']
    for sc in (a, b, whole):
        for subject in subjects:
            ClassSubject.objects.create(
                school=sa, academic_year=year, class_obj=sc.class_obj, session_class=sc, subject=subject)
    return {
        **seed_data, 'subjects': subjects, 'a': a, 'b': b, 'whole': whole, 'sa': sa, 'year': year,
        'a_students': seed_sections['a_students'],
        'type': ExamType.objects.create(school=sa, name='2nd Term Exam OFF'),
    }


def sheet(school, **days_by_section):
    return [
        {'session_class_id': school[name].id, 'subject_id': subject.id, 'exam_date': day.isoformat()}
        for name, days in days_by_section.items() for subject, day in zip(school['subjects'], days)
    ]


@pytest.fixture
def create(api, school):
    def _create(sections=None, exam_type=None, **extra):
        sections = sections or {'a': dec(4, 5, 7, 9, 11), 'b': dec(4, 5, 8, 10, 12), 'whole': dec(4, 5, 7, 8, 9)}
        response = api.post(WIZARD, {
            'academic_year': school['year'].id, 'exam_type': (exam_type or school['type']).id,
            'name': 'OFF exam', 'start_date': str(START), 'end_date': str(END),
            'session_class_ids': [school[n].id for n in sections], 'date_sheet': sheet(school, **sections), **extra,
        }, school['tokens']['admin'], school['SID_A'])
        assert response.status_code == 201, response.content[:400]
        return ExamGroup.objects.get(id=response.json()['group_id'])
    return _create


def off(group):
    """{day of month: section/class labels} of the group's live off days."""
    return {
        e.start_date.day: sorted([sc.section for sc in e.session_classes.all()] or [c.name for c in e.classes.all()])
        for e in SchoolCalendarEntry.objects.filter(exam_group=group, is_active=True)
    }


class TestSync:
    def test_each_section_is_off_between_its_own_papers(self, create):
        group = create()
        # 6 December is a Sunday. Class_1B ends on the 9th with no gap after the 5th.
        assert off(group) == {7: ['B'], 8: ['A'], 9: ['B'], 10: ['A'], 11: ['B']}

    def test_the_entry_closes_students_only(self, create):
        entry = SchoolCalendarEntry.objects.filter(exam_group=create()).first()
        assert (entry.name, entry.off_day_type, entry.affects_students, entry.affects_staff) == (
            'Exam Break', 'EXAM_BREAK', True, False)

    def test_both_sections_off_is_stored_as_the_whole_class(self, create, school):
        group = create({'a': dec(4, 7), 'b': dec(4, 7)})
        entry = SchoolCalendarEntry.objects.get(exam_group=group, start_date=date(2026, 12, 5))
        assert not entry.session_classes.exists()
        assert list(entry.classes.all()) == [school['a'].class_obj]

    def test_after_the_last_paper_only_when_asked(self, create, api, school):
        group = create({'a': dec(4, 7)})
        assert list(off(group)) == [5]
        response = api.patch(f'/api/examinations/exam-groups/{group.id}/', {'off_after_last_paper': True},
                             school['tokens']['admin'], school['SID_A'])
        assert response.status_code == 200, response.content[:300]
        assert sorted(off(group)) == [5, 8, 9, 10, 11, 12]

    def test_no_dates_no_off_days(self, create):
        assert off(create({'a': []})) == {}

    def test_switched_off(self, create):
        assert off(create(auto_off_days=False)) == {}

    def test_tests_default_to_off(self, create, school):
        monthly = ExamType.objects.create(school=school['sa'], name='Monthly Tests OFF', is_test=True)
        assert off(create(exam_type=monthly)) == {}

    def test_a_manual_off_day_is_left_alone(self, create, school):
        SchoolCalendarEntry.objects.create(
            school=school['sa'], academic_year=school['year'], name='Holiday', entry_kind='OFF_DAY',
            off_day_type='NATIONAL_HOLIDAY', start_date=date(2026, 12, 8), end_date=date(2026, 12, 8))
        assert 8 not in off(create())

    def test_a_paper_in_another_exam_keeps_the_day_open(self, create, api, school):
        group = create()
        other = Exam.objects.create(
            school=school['sa'], academic_year=school['year'], exam_type=school['type'], name='Extra',
            class_obj=school['a'].class_obj, session_class=school['a'], term=school['terms'][0] if school.get('terms') else None)
        paper = ExamSubject.objects.create(school=school['sa'], exam=other, subject=school['subjects'][0])
        response = api.patch(f'/api/examinations/exam-subjects/{paper.id}/', {'exam_date': '2026-12-08'},
                             school['tokens']['admin'], school['SID_A'])
        assert response.status_code == 200, response.content[:300]
        assert 8 not in off(group)

    def test_passed_days_and_marked_registers_are_left_alone(self, create, school, today):
        today.return_value = date(2026, 12, 8)
        AttendanceRecord.objects.create(
            school=school['sa'], academic_year=school['year'], student=school['a_students'][0],
            date=date(2026, 12, 8), status='PRESENT')
        assert off(create()) == {9: ['B'], 10: ['A'], 11: ['B']}

    def test_a_changed_date_moves_the_off_day(self, create, api, school):
        group = create()
        paper = ExamSubject.objects.get(exam__exam_group=group, exam__session_class=school['a'],
                                        exam_date=date(2026, 12, 9))
        response = api.patch(f'/api/examinations/exam-groups/{group.id}/date-sheet/',
                             {'date_sheet': [{'exam_subject_id': paper.id, 'exam_date': '2026-12-08'}]},
                             school['tokens']['admin'], school['SID_A'])
        assert response.status_code == 200
        assert off(group)[9] == [school['a'].class_obj.name]  # both sections, so the whole class
        assert 8 not in off(group)

    def test_deleting_the_exam_removes_them(self, create, api, school):
        group = create()
        api.delete(f'/api/examinations/exam-groups/{group.id}/', school['tokens']['admin'], school['SID_A'])
        assert not SchoolCalendarEntry.objects.filter(name='Exam Break').exists()

    @pytest.mark.parametrize('how', ['edit', 'delete'])
    def test_a_persons_change_wins(self, create, api, school, how):
        group = create()
        entry = SchoolCalendarEntry.objects.get(exam_group=group, start_date=date(2026, 12, 8))
        url = f'{ENTRIES}{entry.id}/'
        args = (school['tokens']['admin'], school['SID_A'])
        if how == 'edit':
            assert api.patch(url, {'name': 'Mine'}, *args).status_code == 200
        else:
            assert api.delete(url, *args).status_code == 204
            rows = api.get(f'{ENTRIES}?page_size=100', *args).json()['results']
            assert entry.id not in {r['id'] for r in rows}
        api.patch(f'/api/examinations/exam-groups/{group.id}/', {'end_date': str(END)}, *args)
        rows = SchoolCalendarEntry.objects.filter(exam_group=group, start_date=date(2026, 12, 8))
        assert [(r.name, r.is_active) for r in rows] == [('Mine', True) if how == 'edit' else ('Exam Break', False)]

    def test_preview_matches_and_saves_nothing(self, api, school):
        response = api.post('/api/examinations/exam-groups/off-day-preview/', {
            'academic_year': school['year'].id, 'exam_type': school['type'].id, 'end_date': str(END),
            'date_sheet': sheet(school, a=dec(4, 5, 7, 9, 11)),
        }, school['tokens']['admin'], school['SID_A'])
        assert response.status_code == 200, response.content[:300]
        data = response.json()
        assert [d['date'] for d in data['between']] == ['2026-12-08', '2026-12-10']
        assert data['between'][0]['sections'] == [school['a'].label]
        assert [d['date'] for d in data['after']] == ['2026-12-12'] and data['suggested'] is True
        assert not SchoolCalendarEntry.objects.filter(exam_group__isnull=False).exists()


class TestDayStatus:
    def day(self, api, school, day='2026-12-08', **params):
        query = ''.join(f'&{k}={v}' for k, v in params.items())
        response = api.get(f'{ENTRIES}day-status/?date_from={day}&date_to={day}{query}',
                           school['tokens']['admin'], school['SID_A'])
        assert response.status_code == 200, response.content[:300]
        return response.json()['days'][day]

    def test_only_the_section_that_is_off(self, create, api, school):
        create()  # on the 8th A is off and B sits a paper
        master = school['a'].class_obj_id
        assert self.day(api, school, session_class_id=school['a'].id, class_id=master)['is_off_day'] is True
        assert self.day(api, school, session_class_id=school['b'].id, class_id=master)['is_off_day'] is False
        assert self.day(api, school, session_class_id=school['whole'].id)['is_off_day'] is False

    def test_without_a_class_only_a_whole_school_day_counts(self, create, api, school):
        create()
        day = self.day(api, school)
        assert day['is_off_day'] is False and day['off_day_types'] == []
        assert day['off_session_class_ids'] == [school['a'].id]

    def test_a_staff_only_off_day_leaves_the_register_open(self, api, school):
        SchoolCalendarEntry.objects.create(
            school=school['sa'], academic_year=school['year'], name='Staff day', entry_kind='OFF_DAY',
            off_day_type='OTHER', start_date=date(2026, 12, 8), end_date=date(2026, 12, 8), affects_students=False)
        assert self.day(api, school)['is_off_day'] is False
        assert self.day(api, school, audience='staff')['is_off_day'] is True

    def test_sunday_and_holidays_still_close_everyone(self, api, school):
        assert self.day(api, school, day='2026-12-06')['off_day_types'] == ['SUNDAY']

    def test_a_childs_own_class_is_used(self, create, api, school):
        create()
        child = school['a_students'][0]
        assert StudentEnrollment.objects.filter(student=child, session_class=school['a']).exists()
        assert self.day(api, school, student_id=child.id)['is_off_day'] is True


class TestForm:
    def save(self, api, school, sections):
        response = api.post(ENTRIES, {
            'academic_year': school['year'].id, 'name': 'Trip', 'entry_kind': 'OFF_DAY', 'off_day_type': 'OTHER',
            'scope': 'CLASS', 'start_date': '2026-12-08', 'end_date': '2026-12-08', 'session_class_ids': sections,
        }, school['tokens']['admin'], school['SID_A'])
        assert response.status_code == 201, response.content[:300]
        return SchoolCalendarEntry.objects.get(name='Trip')

    def test_one_section(self, api, school):
        entry = self.save(api, school, [school['a'].id])
        assert list(entry.session_classes.all()) == [school['a']]
        assert list(entry.classes.all()) == [school['a'].class_obj]

    def test_changing_the_sections_removes_the_old_ones(self, api, school):
        entry = self.save(api, school, [school['a'].id])
        response = api.patch(f'{ENTRIES}{entry.id}/', {'session_class_ids': [school['whole'].id], 'scope': 'CLASS'},
                             school['tokens']['admin'], school['SID_A'])
        assert response.status_code == 200, response.content[:300]
        assert not entry.session_classes.exists() and list(entry.classes.all()) == [school['whole'].class_obj]

    def test_editing_the_title_keeps_the_sections(self, api, school):
        entry = self.save(api, school, [school['a'].id])
        api.patch(f'{ENTRIES}{entry.id}/', {'description': 'x'}, school['tokens']['admin'], school['SID_A'])
        assert list(entry.session_classes.all()) == [school['a']]


class TestNames:
    def test_entries_use_this_years_section_names(self, api, school):
        SessionClass.objects.filter(id=school['whole'].id).update(display_name='Junior 1')
        entry = SchoolCalendarEntry.objects.create(
            school=school['sa'], academic_year=school['year'], name='Names', entry_kind='OFF_DAY',
            off_day_type='OTHER', scope='CLASS', start_date=date(2026, 12, 8), end_date=date(2026, 12, 8))
        entry.classes.set([school['a'].class_obj_id, school['whole'].class_obj_id])
        token, sid = school['tokens']['admin'], school['SID_A']

        def names():
            month = api.get(f'{ENTRIES}month-view/?year=2026&month=12', token, sid).json()
            day = next(d for d in month['days'] if d['date'] == '2026-12-08')
            in_day = next(e for e in day['entries'] if e['id'] == entry.id)['class_names']
            assert in_day == api.get(f'{ENTRIES}{entry.id}/', token, sid).json()['class_names']
            return set(in_day)

        assert names() == {school['a'].label, school['b'].label, 'Junior 1'}
        entry.session_classes.set([school['b']])
        assert names() == {school['b'].label, 'Junior 1'}


class TestOneSectionOff:
    """Section A is off on Tuesday 8 December; section B, of the same class, is not."""
    DAY = date(2026, 12, 8)

    @pytest.fixture
    def entry(self, school):
        entry = SchoolCalendarEntry.objects.create(
            school=school['sa'], academic_year=school['year'], name='A only', entry_kind='OFF_DAY',
            off_day_type='OTHER', scope='CLASS', start_date=self.DAY, end_date=self.DAY)
        entry.classes.set([school['a'].class_obj_id])
        entry.session_classes.set([school['a']])
        return entry

    def test_the_list_filter(self, entry, api, school):
        def listed(section):
            rows = api.get(f"{ENTRIES}?session_class_id={school[section].id}", school['tokens']['admin'], school['SID_A'])
            return [e['id'] for e in rows.json()['results']]
        assert (listed('a'), listed('b'), listed('whole')) == ([entry.id], [], [])

    def test_clearing_every_section_is_refused(self, entry, api, school):
        response = api.patch(f'{ENTRIES}{entry.id}/', {'scope': 'CLASS', 'session_class_ids': []},
                             school['tokens']['admin'], school['SID_A'])
        assert response.status_code == 400

    def test_student_off_days(self, entry, school):
        off = StudentOffDays(school['sa'].id, START, END)
        cls = school['a'].class_obj_id
        assert off.is_off(self.DAY, cls, school['a'].id)
        assert not off.is_off(self.DAY, cls, school['b'].id)
        assert not off.is_off(self.DAY, cls)  # a caller that knows only the class
        assert self.DAY in off.dates(cls, school['a'].id) and self.DAY not in off.dates(cls)

    def test_teacher_performance(self, entry, school):
        cal, cls = load_calendar(school['sa'].id, START, END), school['a'].class_obj_id
        assert self.DAY not in cal.class_working_days(cls, section_id=school['a'].id)
        assert self.DAY in cal.class_working_days(cls, section_id=school['b'].id)

    def test_student_report(self, entry, school):
        report = StudentComprehensiveReportGenerator(school['sa'], {})
        holidays = [report._resolve_holiday_dates([(2026, 12)], school['a'].class_obj_id, school[n].id) for n in 'ab']
        assert holidays == [{self.DAY}, set()]

    def test_assistant_lesson_plan_days(self, entry, school):
        days = [working_days(school['sa'].id, school[n], START, END) for n in 'ab']
        assert self.DAY not in days[0] and self.DAY in days[1]

    def test_coverage_expects_the_open_sections_only(self, entry, school):
        year = school['year']
        SchoolCalendarEntry.objects.exclude(id=entry.id).delete()
        year.start_date, year.end_date = START, END
        AttendanceRecord.objects.create(
            school=school['sa'], student=school['a_students'][0], academic_year=year, date=START, status='PRESENT')

        def day():
            days = attendance_coverage(school['sa'].id, year, today=END)['days']
            return next(d for d in days if d['date'] == self.DAY)

        before = day()
        entry.session_classes.clear()  # now the whole class
        assert day()['classes_expected'] == before['classes_expected'] - 1 or day()['state'] == 'off'
        entry.is_active = False
        entry.save()
        assert day()['classes_expected'] == before['classes_expected'] + 1


def test_date_sheet_has_a_column_per_section(create, api, school):
    SessionClass.objects.filter(id=school['whole'].id).update(display_name='Junior 1')
    group = create()
    grid = _build_date_sheet_grid(group, school['sa'].id)
    labels = {c['key']: c['label'] for c in grid['columns']}
    assert sorted(labels.values()) == sorted([school['a'].label, school['b'].label, 'Junior 1'])
    row = next(r for r in grid['rows'] if r['date'] == '2026-12-09')
    cells = {labels[k]: v for k, v in row['cells'].items()}
    assert cells[school['a'].label] and not cells[school['b'].label]

    base, token, sid = f'/api/examinations/exam-groups/{group.id}/', school['tokens']['admin'], school['SID_A']
    sheet_rows = api.get(f'{base}date-sheet/', token, sid).json()['subjects']
    assert {c['class_name'] for s in sheet_rows for c in s['classes']} == set(labels.values())
    for path in ('download-date-sheet/', 'download-date-sheet-pdf/'):
        assert api.get(base + path, token, sid).status_code == 200
