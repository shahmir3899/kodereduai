"""How an exam's class is named and ordered: as its academic year names it, in class order.

Exams hang off master classes, whose names can differ from the year's ("Nursery" is "Junior 1" this year).
Every exam list, date sheet and message goes through here, so the web and the phone cannot disagree.
"""
from django.db.models import IntegerField, OuterRef, Subquery
from django.db.models.functions import Coalesce

from academic_sessions.calendar_rules import sections_by_class


def exam_class_label(exam, year_sections):
    """The class of an exam as its academic year names it. `year_sections`: calendar_rules.sections_by_class."""
    if exam.session_class_id:
        return exam.session_class.label
    cls = exam.class_obj
    sections = year_sections.get(cls.id)
    if not sections:
        return f'{cls.name} - {cls.section}' if cls.section else cls.name
    if len(sections) == 1:
        return sections[0].label
    names = {sc.display_name for sc in sections}  # one paper for all sections of the class
    return names.pop() if len(names) == 1 else ', '.join(sc.label for sc in sections)


def exam_class_key(exam, year_sections):
    """Sort key: level, then section, then name, the order of every class picker (classOrdering.js)."""
    cls = exam.class_obj
    sections = [exam.session_class] if exam.session_class_id else year_sections.get(cls.id) or []
    first = sections[0] if sections else cls
    section = first.section if len(sections) == 1 or not sections else ''
    return (first.grade_level or 0, section, exam_class_label(exam, year_sections), exam.id)


def exam_class_labels(exams):
    """{exam id: label} for exams that may come from different years."""
    years = {}
    for exam in exams:
        key = (exam.school_id, exam.academic_year_id)
        if key not in years:
            years[key] = sections_by_class(*key)
    return {exam.id: exam_class_label(exam, years[exam.school_id, exam.academic_year_id]) for exam in exams}


def class_order():
    """`order_by` terms that put an Exam queryset in the same order as exam_class_key. Needs
    annotate_session_class_display on the queryset first (it names the only section of a class)."""
    from academic_sessions.models import SessionClass

    year_grade = SessionClass.objects.filter(
        class_obj_id=OuterRef('class_obj_id'), academic_year_id=OuterRef('academic_year_id'), is_active=True,
    ).order_by('grade_level').values('grade_level')[:1]
    return [
        Coalesce('session_class__grade_level', Subquery(year_grade, output_field=IntegerField()),
                 'class_obj__grade_level'),
        Coalesce('session_class__section', 'session_display_section', 'class_obj__section'),
        Coalesce('session_class__display_name', 'session_display_name', 'class_obj__name'),
    ]


def section_exam_target(school_id, academic_year_id, session_class_id):
    """(section, whether its exam is for that section only), or (None, False) when it is not a section of the year.

    The only section of a class gets an ordinary whole-class exam, as in the exam wizard.
    """
    from academic_sessions.models import SessionClass

    sections = SessionClass.objects.filter(
        school_id=school_id, academic_year_id=academic_year_id, is_active=True, class_obj__isnull=False)
    section = sections.filter(id=session_class_id).select_related('class_obj').first()
    if not section:
        return None, False
    return section, sections.filter(class_obj_id=section.class_obj_id).count() > 1
