"""The one rule for a student's attendance percentage.

Present, late and leave all count as attended: late is at school, and leave is an approved
absence that must not lower the rate. The student and parent portals, the parent overview, the
student profile and the risk report all call this, because each used to hold its own copy and
they drifted: the phone counted a late day as missed, so a parent saw a lower figure than staff.
"""
from django.db.models import Count

ATTENDED_STATUSES = ('PRESENT', 'LATE', 'LEAVE')


def attendance_rate(attended, total):
    """Percentage to one decimal, or None when no day has been marked."""
    return round(attended / total * 100, 1) if total else None


def summarise(records):
    """Day counts and the rate for a queryset of AttendanceRecord."""
    counts = {row['status']: row['n'] for row in records.order_by().values('status').annotate(n=Count('id'))}
    total = sum(counts.values())
    return {
        'total_days': total,
        'present': counts.get('PRESENT', 0),
        'absent': counts.get('ABSENT', 0),
        'late': counts.get('LATE', 0),
        'leave': counts.get('LEAVE', 0),
        'rate': attendance_rate(sum(counts.get(s, 0) for s in ATTENDED_STATUSES), total),
    }
