"""Daily attendance summary shared by the daily_report endpoint and the admin-dashboard bootstrap."""

from django.db.models import Count, Q

from academic_sessions.calendar_rules import entry_class_names, entry_covers, is_off_day_for_date, off_day_types_for_date

from .models import AttendanceRecord
from .serializers import AttendanceRecordSerializer


def _class_off_days(school_id, date_obj, students_qs, academic_year_id=None):
    """(ids of students whose class or section is off, [{reason, classes}]) for a working day."""
    from academic_sessions.models import SchoolCalendarEntry

    entries = list(
        SchoolCalendarEntry.objects.filter(
            school_id=school_id,
            is_active=True,
            entry_kind=SchoolCalendarEntry.EntryKind.OFF_DAY,
            scope=SchoolCalendarEntry.Scope.CLASS,
            affects_students=True,
            start_date__lte=date_obj,
            end_date__gte=date_obj,
        ).order_by('id').prefetch_related('classes', 'session_classes')
    )
    if not entries:
        return set(), []

    from academic_sessions.placement_service import DatedPlacements
    from academic_sessions.roster import placement_class_id, placements_for
    from academic_sessions.utils import resolve_current_academic_year_id

    # Where each student sat on *this date*: the section they have since moved to may have been
    # off when they were not.
    students = {s.id: s for s in students_qs}
    year_id = int(academic_year_id) if academic_year_id else resolve_current_academic_year_id(school_id)
    dated = DatedPlacements(school_id, students, date_obj, date_obj)
    enrollments = placements_for(school_id, ((sid, year_id) for sid in students))

    off_ids, seat_is_off = set(), {}
    for sid, student in students.items():
        seat = dated.get(sid, date_obj) or enrollments.get((sid, year_id))
        key = (placement_class_id(seat, student), seat.session_class_id if seat else None)
        if key not in seat_is_off:
            seat_is_off[key] = any(entry_covers(entry, *key) for entry in entries)
        if seat_is_off[key]:
            off_ids.add(sid)

    names = {}
    return off_ids, [{'reason': e.name, 'classes': entry_class_names(e, names)} for e in entries]


def daily_attendance_summary(school_id, date_obj, academic_year_id=None):
    from students.models import Student

    students_qs = Student.objects.filter(school_id=school_id, is_active=True)
    if academic_year_id:
        # Expected on *this date*, not "enrolled today": a student admitted later wasn't
        # expected yet, and one who has since left still counts on the days before leaving.
        from academic_sessions.leaving import expected_student_ids

        students_qs = students_qs.filter(
            id__in=expected_student_ids(school_id, date_obj, academic_year_id),
        )
    else:
        students_qs = students_qs.filter(Q(admission_date__isnull=True) | Q(admission_date__lte=date_obj))
    enrolled_ids = set(students_qs.values_list('id', flat=True).distinct())

    is_off_day = is_off_day_for_date(school_id, date_obj)
    if is_off_day:
        off_ids, off_classes, countable_ids = enrolled_ids, [], enrolled_ids
    else:
        # A class on its exam break is not expected, so it belongs in neither the total the
        # dashboard measures against nor "not marked". Marks made before the class was declared
        # off are left out too, as the absentee reports do.
        off_ids, off_classes = _class_off_days(school_id, date_obj, students_qs, academic_year_id)
        countable_ids = enrolled_ids - off_ids

    # Only the enrolled students: the total is the enrolled set, so counting every record on the
    # date (deactivated students, other years) pushed present above the total (Rate 125%).
    records = AttendanceRecord.objects.filter(
        school_id=school_id,
        date=date_obj,
        student_id__in=countable_ids,
    ).select_related('student', 'student__class_obj', 'academic_year')

    Status = AttendanceRecord.AttendanceStatus
    counts = records.aggregate(
        present_count=Count('id', filter=Q(status=Status.PRESENT)),
        absent_count=Count('id', filter=Q(status=Status.ABSENT)),
        leave_count=Count('id', filter=Q(status=Status.LEAVE)),
    )
    absent_records = records.filter(status=Status.ABSENT)

    # Counted against the enrolled set rather than total - present - absent: LEAVE is a
    # marked state, and a record for a since-deactivated student must not skew the figure.
    marked_ids = set(records.values_list('student_id', flat=True))
    not_marked = 0 if is_off_day else len(countable_ids - marked_ids)

    return {
        'date': date_obj,
        'is_off_day': is_off_day,
        'off_day_types': off_day_types_for_date(school_id, date_obj),
        'total_students': len(enrolled_ids),
        'expected_count': len(enrolled_ids - off_ids),
        'off_count': len(off_ids),
        'off_classes': off_classes,
        'present_count': counts.get('present_count') or 0,
        'absent_count': counts.get('absent_count') or 0,
        'leave_count': counts.get('leave_count') or 0,
        'not_marked_count': not_marked,
        'absent_students': AttendanceRecordSerializer(absent_records, many=True).data,
    }
