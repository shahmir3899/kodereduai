"""
One month of staff attendance: a row per person, a cell per day, and the change from the month before.

Everything is read in a handful of queries whatever the headcount. The per-day calendar helpers behind the
`summary` action cost queries per person per day, far too slow for a whole school and two months.
"""

import io
from calendar import month_name, monthrange
from collections import defaultdict
from datetime import date, timedelta
from xml.sax.saxutils import escape

from django.db.models import Q

from academic_sessions.calendar_rules import entry_covers
from academic_sessions.models import SchoolCalendarEntry
from core.school_time import school_today

from .models import StaffAttendance, StaffMember

STATUS_KEYS = {'PRESENT': 'present', 'ABSENT': 'absent', 'LATE': 'late', 'HALF_DAY': 'half_day', 'ON_LEAVE': 'on_leave'}
LETTERS = {
    'PRESENT': 'P', 'ABSENT': 'A', 'LATE': 'L', 'HALF_DAY': 'H', 'ON_LEAVE': 'V',
    'OFF': 'Off', 'UNMARKED': '', 'FUTURE': '', 'NOT_EMPLOYED': '-',
}
LEGEND = 'P present, A absent, L late, H half day, V on leave, Off holiday, - not employed, blank not marked'
TOTAL_COLUMNS = [
    ('P', 'present'), ('A', 'absent'), ('L', 'late'), ('H', 'half_day'), ('V', 'on_leave'),
]


def _days(start, end):
    return [start + timedelta(days=i) for i in range((end - start).days + 1)]


class _StaffOffDays:
    """Same rule as off_day_types_for_date(for_staff=True), answered from one query."""

    def __init__(self, school_id, start, end):
        self.start, self.end = start, end
        self.school = {d for d in _days(start, end) if d.weekday() == 6}
        self.class_entries = []
        entries = SchoolCalendarEntry.objects.filter(
            school_id=school_id, is_active=True, affects_staff=True,
            entry_kind=SchoolCalendarEntry.EntryKind.OFF_DAY,
            start_date__lte=end, end_date__gte=start,
        ).prefetch_related('classes', 'session_classes')
        for entry in entries:
            if not entry.off_day_type:
                continue
            if entry.scope == SchoolCalendarEntry.Scope.SCHOOL:
                self.school |= self._span(entry)
            else:
                self.class_entries.append(entry)

    def _span(self, entry):
        return set(_days(max(entry.start_date, self.start), min(entry.end_date, self.end)))

    def dates(self, class_ids):
        out = set(self.school)
        for entry in self.class_entries:
            if any(entry_covers(entry, cid) for cid in class_ids):
                out |= self._span(entry)
        return out


def _summarise(staff, days, off, records, today):
    cells = []
    counts = {key: 0 for key in STATUS_KEYS.values()}
    working = off_days = unmarked = 0
    for day in days:
        record = records.get(day)
        if day in off:
            # Off days are saved as ON_LEAVE by the marking screens; counting those would inflate leave.
            cell = 'OFF'
            off_days += 1
        elif record:
            cell = record.status
            counts[STATUS_KEYS[cell]] += 1
            working += 1
        elif (staff.date_of_joining and day < staff.date_of_joining) or (
            staff.date_of_leaving and day > staff.date_of_leaving
        ):
            cell = 'NOT_EMPLOYED'
        elif day > today:
            cell = 'FUTURE'
        else:
            cell = 'UNMARKED'
            unmarked += 1
            working += 1
        cells.append(cell)
    # Same formula as the summary action, over the working days so far.
    points = counts['present'] + counts['late'] + counts['half_day'] * 0.5
    rate = round(points / working * 100, 1) if working else None
    return cells, {**counts, 'working_days': working, 'off_days': off_days, 'unmarked': unmarked, 'attendance_rate': rate}


def _time(value):
    return value.strftime('%H:%M') if value else None


def build_month(school_id, year, month, *, user=None, staff_id=None, department_id=None, search=''):
    """`user` limits the answer to that person's own row."""
    start = date(year, month, 1)
    end = date(year, month, monthrange(year, month)[1])
    prev_end = start - timedelta(days=1)
    prev_start = prev_end.replace(day=1)
    today = school_today(school_id)

    # Someone who has since left still shows in the months they have marks for.
    marked = StaffAttendance.objects.filter(school_id=school_id, date__range=(start, end)).values('staff_member_id')
    current = Q(is_active=True, employment_status__in=['ACTIVE', 'ON_LEAVE']) & (
        Q(date_of_joining__isnull=True) | Q(date_of_joining__lte=end)
    ) & (Q(date_of_leaving__isnull=True) | Q(date_of_leaving__gte=start))
    staff_qs = StaffMember.objects.filter(Q(school_id=school_id) & (current | Q(id__in=marked)))
    if user is not None:
        staff_qs = staff_qs.filter(user=user)
    if staff_id:
        staff_qs = staff_qs.filter(id=staff_id)
    if department_id:
        staff_qs = staff_qs.filter(department_id=department_id)
    staff_list = list(staff_qs.select_related('department').order_by('first_name', 'last_name', 'id'))
    if search:
        term = search.strip().lower()
        staff_list = [s for s in staff_list if term in f'{s.full_name} {s.employee_id or ""}'.lower()]

    records = defaultdict(dict)
    for rec in StaffAttendance.objects.filter(
        school_id=school_id, staff_member_id__in=[s.id for s in staff_list], date__range=(prev_start, end),
    ):
        records[rec.staff_member_id][rec.date] = rec

    from academics.models import ClassSubject

    class_ids = defaultdict(set)
    user_ids = [s.user_id for s in staff_list if s.user_id]
    for uid, class_id in ClassSubject.objects.filter(
        school_id=school_id, is_active=True, teacher__user_id__in=user_ids,
    ).values_list('teacher__user_id', 'class_obj_id'):
        class_ids[uid].add(class_id)

    off_days = _StaffOffDays(school_id, prev_start, end)
    this_days, prev_days = _days(start, end), _days(prev_start, prev_end)

    rows = []
    totals = {key: 0 for key in [*STATUS_KEYS.values(), 'working_days', 'unmarked']}
    prev_totals = {key: 0 for key in totals}
    for s in staff_list:
        off = off_days.dates(class_ids[s.user_id] if s.user_id else ())
        own = records[s.id]
        cells, summary = _summarise(s, this_days, off, own, today)
        _, prev = _summarise(s, prev_days, off, own, today)
        # A month nobody marked is "no data", not 0%.
        prev_rate = prev['attendance_rate'] if any(prev[k] for k in STATUS_KEYS.values()) else None
        has_marks = any(summary[k] for k in STATUS_KEYS.values())
        if not has_marks:
            summary['attendance_rate'] = None
        rate = summary['attendance_rate']
        # People never marked in a month would drag the school's rate down, so only their unmarked days count.
        for key in totals:
            totals[key] += summary[key] if has_marks or key == 'unmarked' else 0
            prev_totals[key] += prev[key] if prev_rate is not None else 0
        rows.append({
            'staff_member': s.id,
            'name': s.full_name,
            'employee_id': s.employee_id,
            'department': s.department_id,
            'department_name': s.department.name if s.department else '',
            'cells': cells,
            'details': [
                {'date': d.isoformat(), 'check_in': _time(own[d].check_in), 'check_out': _time(own[d].check_out),
                 'notes': own[d].notes}
                for d in this_days if d in own and (own[d].check_in or own[d].check_out or own[d].notes)
            ],
            **summary,
            'previous_rate': prev_rate,
            'rate_change': round(rate - prev_rate, 1) if rate is not None and prev_rate is not None else None,
            'previous': {k: prev[k] for k in STATUS_KEYS.values()} if prev_rate is not None else None,
        })

    def overall(t):
        marked_any = any(t[k] for k in STATUS_KEYS.values())
        points = t['present'] + t['late'] + t['half_day'] * 0.5
        return round(points / t['working_days'] * 100, 1) if marked_any and t['working_days'] else None

    rate, prev_rate = overall(totals), overall(prev_totals)
    return {
        'year': year,
        'month': month,
        'label': f'{month_name[month]} {year}',
        'previous_label': f'{month_name[prev_start.month]} {prev_start.year}',
        'days': [
            {'day': d.day, 'weekday': d.strftime('%a'), 'is_off': d in off_days.school} for d in this_days
        ],
        'staff': rows,
        'totals': {
            **totals,
            'attendance_rate': rate,
            'previous_rate': prev_rate,
            'rate_change': round(rate - prev_rate, 1) if rate is not None and prev_rate is not None else None,
        },
    }


def _pct(value):
    return '-' if value is None else f'{value:g}%'


def _change(value):
    return '-' if value is None else f'{value:+g}'


def render_xlsx(school_name, data):
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter

    wb = Workbook()
    ws = wb.active
    ws.title = data['label']
    ws.append([f"{school_name} - Staff Attendance - {data['label']}"])
    ws['A1'].font = Font(bold=True, size=14)
    ws.append([LEGEND])
    ws.append([])
    ws.append([
        'Staff member', 'Employee ID', 'Department', *[d['day'] for d in data['days']],
        'Present', 'Absent', 'Late', 'Half day', 'On leave', 'Not marked', 'Working days', 'Rate %',
        f"{data['previous_label']} %", 'Change',
    ])
    header = ws.max_row
    for cell in ws[header]:
        cell.font = Font(bold=True)
        cell.fill = PatternFill('solid', fgColor='F3F4F6')
    for r in data['staff']:
        ws.append([
            r['name'], r['employee_id'], r['department_name'], *[LETTERS[c] for c in r['cells']],
            r['present'], r['absent'], r['late'], r['half_day'], r['on_leave'], r['unmarked'], r['working_days'],
            r['attendance_rate'], r['previous_rate'], r['rate_change'],
        ])
    n_days = len(data['days'])
    for i in range(1, ws.max_column + 1):
        width = {1: 26, 2: 14, 3: 18}.get(i, 5 if i <= 3 + n_days else 13)
        ws.column_dimensions[get_column_letter(i)].width = width
        if i > 3:
            for row in range(header, ws.max_row + 1):
                ws.cell(row=row, column=i).alignment = Alignment(horizontal='center')
    ws.freeze_panes = ws.cell(row=header + 1, column=2)
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


def render_pdf(school_name, data):
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.lib.units import inch
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    tint = {
        'PRESENT': '#dcfce7', 'ABSENT': '#fee2e2', 'LATE': '#fef3c7', 'HALF_DAY': '#ffedd5', 'ON_LEAVE': '#dbeafe',
        'OFF': '#e5e7eb',
    }
    buffer = io.BytesIO()
    doc = SimpleDocTemplate(
        buffer, pagesize=landscape(A4), topMargin=0.4 * inch, bottomMargin=0.4 * inch,
        leftMargin=0.3 * inch, rightMargin=0.3 * inch, title=f"Staff attendance {data['label']}",
    )
    styles = getSampleStyleSheet()
    name_style = styles['BodyText'].clone('staffName', fontSize=7, leading=8)
    t = data['totals']
    elements = [
        Paragraph(escape(school_name), styles['Heading2']),
        Paragraph(
            f"Staff Attendance - {data['label']} - attendance {_pct(t['attendance_rate'])} "
            f"({data['previous_label']}: {_pct(t['previous_rate'])})", styles['Normal'],
        ),
        Paragraph(LEGEND, name_style),
        Spacer(1, 6),
    ]
    n_days = len(data['days'])
    rows = [[
        'Staff member', *[f"{d['day']}\n{d['weekday'][0]}" for d in data['days']],
        *[label for label, _ in TOTAL_COLUMNS], 'Rate', 'Change',
    ]]
    style = [
        ('FONTSIZE', (0, 0), (-1, -1), 6), ('LEADING', (0, 0), (-1, -1), 7),
        ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
        ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#f3f4f6')),
        ('GRID', (0, 0), (-1, -1), 0.25, colors.HexColor('#d1d5db')),
        ('ALIGN', (1, 0), (-1, -1), 'CENTER'), ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('LEFTPADDING', (1, 0), (-1, -1), 1), ('RIGHTPADDING', (1, 0), (-1, -1), 1),
    ]
    for i, r in enumerate(data['staff'], start=1):
        rows.append([
            Paragraph(escape(r['name']), name_style), *[LETTERS[c] for c in r['cells']],
            *[r[key] for _, key in TOTAL_COLUMNS], _pct(r['attendance_rate']), _change(r['rate_change']),
        ])
        for j, c in enumerate(r['cells'], start=1):
            if c in tint:
                style.append(('BACKGROUND', (j, i), (j, i), colors.HexColor(tint[c])))
    # Inches: at most 1.45 + 31 * 0.235 + 5 * 0.24 + 2 * 0.43 = 10.8 of the 11.09 usable.
    widths = [1.45] + [0.235] * n_days + [0.24] * len(TOTAL_COLUMNS) + [0.43, 0.43]
    table = Table(rows, colWidths=[w * inch for w in widths], repeatRows=1)
    table.setStyle(TableStyle(style))
    elements.append(table)
    doc.build(elements)
    return buffer.getvalue()
