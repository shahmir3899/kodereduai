"""The staff attendance month view, on the shared seed_data school."""
import io
from datetime import date

import pytest

from academic_sessions.models import SchoolCalendarEntry
from hr.models import StaffAttendance, StaffMember

# November 2025: Sundays fall on 2, 9, 16, 23 and 30, so 25 working days.
URL = '/api/hr/attendance/month/'
NOV = f'{URL}?year=2025&month=11'

pytestmark = pytest.mark.django_db


@pytest.fixture
def marks(seed_data):
    ali, sara, _ = seed_data['staff']
    school = seed_data['school_a']

    def mark(staff, day, status, **extra):
        StaffAttendance.objects.create(school=school, staff_member=staff, date=day, status=status, **extra)

    mark(ali, date(2025, 11, 2), 'ON_LEAVE', notes='Auto-marked ON_LEAVE (OFF day: SUNDAY)')
    mark(ali, date(2025, 11, 3), 'PRESENT', check_in='08:05', check_out='14:00')
    mark(ali, date(2025, 11, 4), 'LATE')
    mark(ali, date(2025, 11, 5), 'HALF_DAY')
    mark(ali, date(2025, 11, 6), 'ABSENT')
    mark(ali, date(2025, 11, 7), 'ON_LEAVE')
    mark(ali, date(2025, 10, 1), 'PRESENT')
    mark(sara, date(2025, 11, 3), 'PRESENT')
    return seed_data


def _rows(resp):
    assert resp.status_code == 200, resp.content
    return {r['staff_member']: r for r in resp.json()['staff']}


def _get(api, seed, url, who='admin'):
    return api.get(url, seed['tokens'][who], seed['SID_A'])


def test_cells_counts_and_previous_month(api, marks):
    body = _get(api, marks, NOV).json()
    row = {r['staff_member']: r for r in body['staff']}[marks['staff'][0].id]
    assert len(row['cells']) == len(body['days']) == 30
    assert row['cells'][1:7] == ['OFF', 'PRESENT', 'LATE', 'HALF_DAY', 'ABSENT', 'ON_LEAVE']
    assert row['cells'][0] == 'UNMARKED'
    # the Sunday saved as ON_LEAVE is an off day, not leave
    assert row['on_leave'] == 1 and row['off_days'] == 5
    assert row['working_days'] == 25 and row['unmarked'] == 20
    assert row['attendance_rate'] == 10.0  # (1 + 1 + 0.5) / 25
    assert row['previous_rate'] == 3.7  # 1 of October's 27 working days
    assert row['rate_change'] == 6.3
    assert {'date': '2025-11-03', 'check_in': '08:05', 'check_out': '14:00', 'notes': ''} in row['details']


def test_rate_matches_the_summary_action(api, marks):
    month = _rows(_get(api, marks, NOV))[marks['staff'][1].id]
    resp = _get(api, marks, '/api/hr/attendance/summary/?date_from=2025-11-01&date_to=2025-11-30')
    summary = {r['staff_member']: r for r in resp.json()}[marks['staff'][1].id]
    assert month['attendance_rate'] == summary['attendance_rate']
    assert month['working_days'] == summary['working_days']


def test_unmarked_month_has_no_rate(api, marks):
    row = _rows(_get(api, marks, NOV))[marks['staff'][2].id]
    assert row['attendance_rate'] is None and row['previous_rate'] is None and row['rate_change'] is None


def test_school_holiday_is_off(api, marks):
    SchoolCalendarEntry.objects.create(
        school=marks['school_a'], academic_year=marks['academic_year'], name='Holiday',
        entry_kind='OFF_DAY', off_day_type=SchoolCalendarEntry.OffDayType.values[0], scope='SCHOOL',
        start_date=date(2025, 11, 10), end_date=date(2025, 11, 11), affects_staff=True, is_active=True,
    )
    row = _rows(_get(api, marks, NOV))[marks['staff'][0].id]
    assert row['cells'][9:11] == ['OFF', 'OFF'] and row['working_days'] == 23


def test_joined_mid_month_and_left_staff(api, marks):
    ali, sara, usman = marks['staff']
    StaffMember.objects.filter(id=usman.id).update(date_of_joining=date(2025, 11, 17))
    StaffMember.objects.filter(id=sara.id).update(is_active=False, date_of_leaving=date(2025, 11, 8))
    rows = _rows(_get(api, marks, NOV))
    assert rows[usman.id]['cells'][0] == 'NOT_EMPLOYED' and rows[usman.id]['cells'][16] == 'UNMARKED'
    assert rows[sara.id]['cells'][10] == 'NOT_EMPLOYED'  # still listed: she has marks in November
    assert sara.id not in _rows(_get(api, marks, f'{URL}?year=2025&month=12'))


def test_teacher_sees_only_their_own_row(api, marks):
    ali = marks['staff'][0]
    ali.user = marks['users']['teacher']
    ali.save(update_fields=['user'])
    assert set(_rows(_get(api, marks, NOV, 'teacher'))) == {ali.id}
    other = marks['staff'][1].id
    assert _rows(_get(api, marks, f'{NOV}&staff_member={other}', 'teacher')) == {}


def test_bad_months_and_values_are_refused(api, marks):
    for q in ('year=2025&month=13', 'year=2999&month=1', 'year=x&month=1', 'year=2025&month=1&department=a'):
        assert _get(api, marks, f'{URL}?{q}').status_code == 400, q


def test_query_count_does_not_grow_with_staff(api, marks, django_assert_max_num_queries):
    from hr.attendance_month import build_month

    for i in range(10):
        StaffMember.objects.create(
            school=marks['school_a'], first_name=f'Extra{i}', last_name='X', employee_id=f'EXTRA-{i}',
            employment_status='ACTIVE',
        )
    with django_assert_max_num_queries(9):
        data = build_month(marks['SID_A'], 2025, 11)
    assert len(data['staff']) >= 13


def test_exports(api, marks):
    from openpyxl import load_workbook

    export = NOV.replace('/month/', '/month_export/')
    pdf = _get(api, marks, f'{export}&file=pdf')
    assert pdf.status_code == 200 and pdf.content.startswith(b'%PDF')
    xlsx = _get(api, marks, f'{export}&file=xlsx&search=ali')
    assert xlsx.status_code == 200
    names = [c.value for c in load_workbook(io.BytesIO(xlsx.content)).active['A']]
    assert any('Ali' in str(n) for n in names) and not any('Sara' in str(n) for n in names)
    assert _get(api, marks, f'{export}&file=doc').status_code == 400
