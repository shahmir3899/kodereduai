"""Off days made from an exam's date sheet.

During an exam a section comes in only for its own papers. On the school days between its first and
last paper it is off, and its attendance register must be closed, while every other section's stays
open. Principals used to enter those days by hand, class by class, and a slip blocked the register of
a class that was sitting a paper.

`sync_exam_off_days` makes the calendar match the date sheet. It works out every automatic exam of the
year again, so it can be called after any change to any paper, in any order.

What it never touches: days that have passed, days entered by hand, and automatic days a person has
edited or deleted (`is_locked`).
"""
import logging
import re
from collections import defaultdict
from datetime import timedelta

from django.db import transaction
from django.utils import timezone

from academic_sessions.calendar_rules import entry_covers, narrow_sections
from academic_sessions.models import SchoolCalendarEntry, SessionClass, StudentEnrollment

from .models import ExamGroup, ExamSubject

logger = logging.getLogger(__name__)

ENTRY_NAME = 'Exam Break'
TEST_WORDS = re.compile(r'\b(tests?|quiz(zes)?|monthly|weekly|assessments?)\b', re.IGNORECASE)


def looks_like_test(exam_type_name):
    """For a type made by a client that does not send `is_test` yet."""
    return bool(TEST_WORDS.search(exam_type_name or ''))


def default_auto_off_days(exam_type):
    # Tests run alongside normal lessons, so a day without one is an ordinary school day.
    return not (exam_type and exam_type.is_test)


class _Year:
    """What the school's year looks like to the planner: sections, papers, off days, registers."""

    def __init__(self, school_id, academic_year_id):
        self.school_id, self.year_id = school_id, academic_year_id
        self.today = timezone.localdate()
        self.sections = {}  # section id -> SessionClass
        self.by_class = defaultdict(set)  # master class id -> section ids
        for sc in SessionClass.objects.filter(
            school_id=school_id, academic_year_id=academic_year_id, is_active=True, class_obj__isnull=False,
        ):
            self.sections[sc.id] = sc
            self.by_class[sc.class_obj_id].add(sc.id)

        self.papers = defaultdict(set)  # section id -> dates of every paper, whichever exam it is in
        self.group_papers = defaultdict(lambda: defaultdict(set))  # group id -> section id -> dates
        for group_id, class_id, section_id, day in ExamSubject.objects.filter(
            school_id=school_id, is_active=True, exam__is_active=True, exam_date__isnull=False,
            exam__academic_year_id=academic_year_id,
        ).values_list('exam__exam_group_id', 'exam__class_obj_id', 'exam__session_class_id', 'exam_date'):
            for sid in self.covered(class_id, section_id):
                self.papers[sid].add(day)
                self.group_papers[group_id][sid].add(day)

        self.manual_off = list(SchoolCalendarEntry.objects.filter(
            school_id=school_id, is_active=True, entry_kind=SchoolCalendarEntry.EntryKind.OFF_DAY,
            affects_students=True, end_date__gte=self.today,
        ).exclude(exam_group__isnull=False, is_locked=False).prefetch_related('classes', 'session_classes'))

        from attendance.models import AttendanceRecord
        marked = defaultdict(set)
        for student_id, day in AttendanceRecord.objects.filter(
            school_id=school_id, date__gte=self.today,
        ).values_list('student_id', 'date'):
            marked[student_id].add(day)
        self.marked = defaultdict(set)  # section id -> days its register already has marks for
        for student_id, section_id in StudentEnrollment.objects.filter(
            school_id=school_id, academic_year_id=academic_year_id, student_id__in=marked,
        ).values_list('student_id', 'session_class_id'):
            self.marked[section_id] |= marked[student_id]

    def covered(self, class_id, section_id):
        """Sections an exam covers: its own, or every section of the class."""
        if section_id:
            return {section_id} & self.sections.keys()
        return self.by_class.get(class_id, set())

    def plan(self, papers, end_date):
        """(between, after): {date: section ids} with no paper between a section's first and last
        paper, and from its last paper to the end of the exam."""
        between, after = defaultdict(set), defaultdict(set)
        for sid, dates in papers.items():
            if not dates or sid not in self.sections:
                continue
            class_id, last = self.sections[sid].class_obj_id, max(dates)
            day = max(min(dates), self.today)
            while day <= max(last, end_date or last):
                if not (
                    day.weekday() == 6
                    or day in dates
                    or day in self.papers[sid]
                    or day in self.marked[sid]
                    or any(e.start_date <= day <= e.end_date and entry_covers(e, class_id, sid)
                           for e in self.manual_off)
                ):
                    (between if day < last else after)[day].add(sid)
                day += timedelta(days=1)
        return between, after

    def labels(self, section_ids):
        rows = [self.sections[sid] for sid in section_ids]
        return [sc.label for sc in sorted(rows, key=lambda sc: (sc.grade_level or 0, sc.label))]


def _sync_group(year, group):
    wanted = {}
    if group.auto_off_days and group.is_active:
        between, after = year.plan(year.group_papers.get(group.id, {}), group.end_date)
        wanted = {day: set(ids) for day, ids in between.items()}
        if group.off_after_last_paper:
            for day, ids in after.items():
                wanted.setdefault(day, set()).update(ids)

    existing = {}
    for entry in SchoolCalendarEntry.objects.filter(exam_group=group, start_date__gte=year.today):
        if entry.is_locked:
            # Also when its dates were changed by hand: that day is the person's to decide now.
            wanted.pop(entry.start_date, None)
        elif entry.start_date in wanted and entry.start_date not in existing:
            existing[entry.start_date] = entry
        else:
            entry.delete()

    for day, section_ids in wanted.items():
        entry = existing.get(day) or SchoolCalendarEntry.objects.create(
            school_id=year.school_id, academic_year_id=year.year_id, exam_group=group,
            name=ENTRY_NAME, entry_kind=SchoolCalendarEntry.EntryKind.OFF_DAY,
            off_day_type=SchoolCalendarEntry.OffDayType.EXAM_BREAK,
            scope=SchoolCalendarEntry.Scope.CLASS, start_date=day, end_date=day,
            affects_students=True, affects_staff=False,
        )
        class_ids, narrowed = narrow_sections(year.school_id, year.year_id, section_ids)
        entry.classes.set(class_ids)
        entry.session_classes.set(narrowed)


def sync_exam_off_days(school_id, academic_year_id):
    """Make the off days of every running or coming automatic exam match its date sheet."""
    if not (school_id and academic_year_id):
        return
    try:
        with transaction.atomic():
            groups = [
                g for g in ExamGroup.objects.select_for_update().filter(
                    school_id=school_id, academic_year_id=academic_year_id,
                ).order_by('id')
                if g.auto_off_days or g.off_day_entries.exists()
            ]
            if groups:
                year = _Year(school_id, academic_year_id)
                for group in groups:
                    _sync_group(year, group)
    except Exception:
        # The exam itself is already saved; a calendar problem must not tell the admin it was not.
        # The next change to any paper works everything out again.
        logger.exception('Exam off days could not be updated for school %s', school_id)


def preview_off_days(school_id, academic_year_id, rows, end_date):
    """Off days a date sheet would make, before the exam exists.

    `rows`: (master class id, section id or None, date). Returns {'between': [...], 'after': [...]},
    each a list of {date, sections: [labels]}.
    """
    year = _Year(school_id, academic_year_id)
    papers = defaultdict(set)
    for class_id, section_id, day in rows:
        for sid in year.covered(class_id, section_id):
            papers[sid].add(day)
    between, after = year.plan(papers, end_date)

    def listed(days):
        return [{'date': day.isoformat(), 'sections': year.labels(ids)} for day, ids in sorted(days.items())]
    return {'between': listed(between), 'after': listed(after)}
