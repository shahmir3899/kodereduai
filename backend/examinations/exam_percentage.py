"""The one rule for a student's overall percentage in one exam, as families see it.

Total marks obtained / total maximum, as on the report card. Averaging the subject percentages
instead gives a 10-mark test the same weight as a 100-mark paper, so the child card and the
Results page showed two figures for the same exam.

The risk and promotion reports keep their own scoring on purpose: changing it would change
decisions about students.
"""


def exam_total(marks):
    """``{'percentage', 'marks_obtained', 'total_marks'}`` over one student's marks in one exam.

    Absent and unmarked subjects are left out of both sides. The percentage is not rounded (grades
    need the exact figure) and is None when nothing has been marked.
    """
    obtained = maximum = 0.0
    for mark in marks:
        total = mark.exam_subject.total_marks
        if mark.is_absent or mark.marks_obtained is None or not total:
            continue
        obtained += float(mark.marks_obtained)
        maximum += float(total)
    return {
        'percentage': obtained / maximum * 100 if maximum else None,
        'marks_obtained': obtained,
        'total_marks': maximum,
    }
