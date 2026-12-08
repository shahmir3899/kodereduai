from collections import defaultdict
from datetime import timedelta

from django.db.models import Q

from .models import SchoolCalendarEntry


def _normalize_class_ids(class_id=None, class_ids=None):
    ids = set()
    if class_id:
        ids.add(int(class_id))
    if class_ids:
        for value in class_ids:
            if value:
                ids.add(int(value))
    return ids


def entry_covers(entry, class_id, session_class_id=None):
    """Does a calendar entry apply to this class (or this section of it)?

    An entry narrowed to some sections of a class does not cover a caller that only knows the
    class: wrongly blocking the other section's register is worse than not blocking this one.
    Prefetch `classes` and `session_classes` when calling in a loop.
    """
    if entry.scope == SchoolCalendarEntry.Scope.SCHOOL:
        return True
    if not class_id or int(class_id) not in {c.id for c in entry.classes.all()}:
        return False
    sections = {s.id for s in entry.session_classes.all() if s.class_obj_id == int(class_id)}
    return not sections or (bool(session_class_id) and int(session_class_id) in sections)


def narrow_sections(school_id, academic_year_id, section_ids):
    """(class ids, section ids) to store on an entry that covers exactly these sections.

    A class whose every active section is listed is stored as the whole class, which is all that
    readers working at class level understand.
    """
    from .models import SessionClass

    wanted = {int(i) for i in section_ids}
    by_class = {}
    for pk, class_id in SessionClass.objects.filter(
        school_id=school_id, academic_year_id=academic_year_id, is_active=True, class_obj__isnull=False,
    ).values_list('id', 'class_obj_id'):
        by_class.setdefault(class_id, set()).add(pk)
    class_ids, narrowed = set(), set()
    for class_id, sections in by_class.items():
        picked = sections & wanted
        if picked:
            class_ids.add(class_id)
            if picked != sections:
                narrowed |= picked
    return class_ids, narrowed


def sections_by_class(school_id, academic_year_id):
    """{master class id: [its active sections that year]}, sections in grade order."""
    from .models import SessionClass

    out = {}
    for sc in SessionClass.objects.filter(
        school_id=school_id, academic_year_id=academic_year_id, is_active=True, class_obj__isnull=False,
    ).order_by('grade_level', 'display_name', 'section'):
        out.setdefault(sc.class_obj_id, []).append(sc)
    return out


def entry_class_names(entry, cache):
    """The sections an entry covers, named as its own academic year names them.

    Entries store master classes, whose names can differ from the year's ("Nursery" is "Junior 1").
    `cache` is a dict shared across a list of entries, so each year's sections are read once.
    """
    year_id = entry.academic_year_id
    if year_id not in cache:
        cache[year_id] = sections_by_class(entry.school_id, year_id)
    narrowed = {}
    for sc in entry.session_classes.all():
        narrowed.setdefault(sc.class_obj_id, []).append(sc)
    rows = []
    for cls in entry.classes.all():
        sections = narrowed.get(cls.id) or cache[year_id].get(cls.id)
        if sections:
            rows += [(sc.grade_level, sc.display_name, sc.section, sc.label) for sc in sections]
        else:  # a class with no section this year keeps its own name
            label = f'{cls.name} - {cls.section}' if cls.section else cls.name
            rows.append((cls.grade_level or 0, cls.name, cls.section or '', label))
    return [row[3] for row in sorted(rows)]


def off_day_types_for_date(school_id, target_date, class_id=None, class_ids=None, for_staff=False,
                           session_class_id=None):
    """Return off-day type labels for a date including derived Sunday.

    Args:
        for_staff: When True, only entries where affects_staff=True are returned.
                   When False (default/students), only entries where affects_students=True are returned.
                   Sundays are always included regardless.
    """
    labels = []
    if target_date.weekday() == 6:
        labels.append('SUNDAY')

    selected_class_ids = _normalize_class_ids(class_id=class_id, class_ids=class_ids)
    audience_filter = {'affects_staff': True} if for_staff else {'affects_students': True}
    entries = SchoolCalendarEntry.objects.filter(
        school_id=school_id,
        is_active=True,
        entry_kind=SchoolCalendarEntry.EntryKind.OFF_DAY,
        start_date__lte=target_date,
        end_date__gte=target_date,
        **audience_filter,
    )

    if selected_class_ids:
        entries = entries.filter(
            Q(scope=SchoolCalendarEntry.Scope.SCHOOL)
            | Q(scope=SchoolCalendarEntry.Scope.CLASS, classes__id__in=selected_class_ids)
        ).distinct()

    entries = entries.prefetch_related('classes', 'session_classes')

    for entry in entries:
        if entry.scope == SchoolCalendarEntry.Scope.SCHOOL:
            if entry.off_day_type:
                labels.append(entry.off_day_type)
            continue

        if not selected_class_ids:
            continue

        if any(entry_covers(entry, cid, session_class_id) for cid in selected_class_ids):
            if entry.off_day_type:
                labels.append(entry.off_day_type)

    return sorted(set(labels))


def is_off_day_for_date(school_id, target_date, class_id=None, class_ids=None, for_staff=False,
                        session_class_id=None):
    return len(off_day_types_for_date(
        school_id=school_id,
        target_date=target_date,
        class_id=class_id,
        class_ids=class_ids,
        for_staff=for_staff,
        session_class_id=session_class_id,
    )) > 0


def build_off_day_date_set(school_id, date_from, date_to, class_id=None, class_ids=None, for_staff=False):
    """Return a set of dates marked as OFF in the given date window."""
    off_dates = set()
    cursor = date_from
    while cursor <= date_to:
        if is_off_day_for_date(
            school_id=school_id,
            target_date=cursor,
            class_id=class_id,
            class_ids=class_ids,
            for_staff=for_staff,
        ):
            off_dates.add(cursor)
        cursor += timedelta(days=1)
    return off_dates


class StudentOffDays:
    """Students' off days over [date_from, date_to], for readers that ask about many sections.

    One query, then answered from memory. Same rule as entry_covers(): a class that is off only in
    some sections is off for those sections alone, never for a caller that knows just the class.
    """

    def __init__(self, school_id, date_from, date_to, academic_year_id=None):
        self.school, self.classes, self.sections = set(), defaultdict(set), defaultdict(set)
        if date_from > date_to:
            return
        cursor = date_from
        while cursor <= date_to:
            if cursor.weekday() == 6:
                self.school.add(cursor)
            cursor += timedelta(days=1)

        entries = SchoolCalendarEntry.objects.filter(
            school_id=school_id,
            is_active=True,
            entry_kind=SchoolCalendarEntry.EntryKind.OFF_DAY,
            affects_students=True,
            start_date__lte=date_to,
            end_date__gte=date_from,
        ).prefetch_related('classes', 'session_classes')
        if academic_year_id:
            entries = entries.filter(academic_year_id=academic_year_id)
        for entry in entries:
            start, end = max(entry.start_date, date_from), min(entry.end_date, date_to)
            days = {start + timedelta(days=i) for i in range((end - start).days + 1)}
            if entry.scope == SchoolCalendarEntry.Scope.SCHOOL:
                self.school |= days
                continue
            narrowed = {sc.id: sc.class_obj_id for sc in entry.session_classes.all()}
            for section_id in narrowed:
                self.sections[section_id] |= days
            for cls in entry.classes.all():
                if cls.id not in narrowed.values():
                    self.classes[cls.id] |= days

    def is_off(self, day, class_id=None, section_id=None):
        return (
            day in self.school
            or day in self.classes.get(class_id, ())
            or day in self.sections.get(section_id, ())
        )

    def dates(self, class_id=None, section_id=None):
        return (
            self.school
            | self.classes.get(int(class_id) if class_id else None, set())
            | self.sections.get(int(section_id) if section_id else None, set())
        )


def build_student_off_day_set(school_id, date_from, date_to, class_id=None, session_class_id=None):
    """Sundays plus student-affecting OFF_DAY entries in [date_from, date_to], in one query.

    build_off_day_date_set() costs several queries per day, which is far too slow
    for a term-long window on every report-card load.
    """
    return StudentOffDays(school_id, date_from, date_to).dates(class_id, session_class_id)
