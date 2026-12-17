"""A student's current pending fee, computed without double counting.

Monthly rows are cumulative: FeePayment.amount_due = previous_balance + base fee
(see finance.views._get_previous_month_balance), so summing due - paid over every
month counts an unpaid January again in February, March and so on. The balance
a family owes today is therefore:

  * for each monthly fee category, the balance of its LATEST monthly row (it
    already contains everything carried forward), plus
  * for annual and the deprecated one-off fee types, each row's own balance.

Credits (ADVANCE rows, or paid above due) never offset another row's balance.

Rows handed over to another branch in a transfer (handed_over_to_exit) are no longer
owed here: the balance now lives on the destination branch's carried row. The latest
monthly row is still picked first, so an older row never takes its place.
"""
from decimal import Decimal

from django.db.models import Sum

from .models import FeePayment

ZERO = Decimal('0')


def _balance(payment):
    return (payment.amount_due or ZERO) - (payment.amount_paid or ZERO)


def student_pending_fees(student):
    """Return {'total': Decimal, 'items': [...]} for one student.

    Each item: {'fee_type', 'label', 'month', 'year', 'amount_due', 'amount_paid', 'balance'}
    and only rows that still owe money are listed.
    """
    payments = (
        FeePayment.objects
        .filter(student=student)
        .select_related('monthly_category', 'annual_category')
        .order_by('year', 'month', 'id')
    )

    latest_monthly = {}
    others = []
    for payment in payments:
        if payment.fee_type == 'MONTHLY':
            # Ordered by (year, month), so the last write per category is its latest row.
            latest_monthly[payment.monthly_category_id] = payment
        else:
            others.append(payment)

    items = []
    for payment in [*latest_monthly.values(), *others]:
        if payment.handed_over_to_exit_id:
            continue
        balance = _balance(payment)
        if balance <= ZERO:
            continue
        category = payment.monthly_category if payment.fee_type == 'MONTHLY' else payment.annual_category
        label = getattr(category, 'name', None) or payment.get_fee_type_display()
        items.append({
            'payment_id': payment.id,
            'category_id': payment.monthly_category_id if payment.fee_type == 'MONTHLY' else payment.annual_category_id,
            'fee_type': payment.fee_type,
            'label': label,
            'month': payment.month,
            'year': payment.year,
            'amount_due': payment.amount_due,
            'amount_paid': payment.amount_paid,
            'balance': balance,
        })

    return {'total': sum((i['balance'] for i in items), ZERO), 'items': items}


def student_fee_summary(student, segments=None):
    """Headline fee figures for one student, consistent with each other.

    ``total_paid`` is money actually received (a plain sum of amount_paid: it never
    double counts). ``pending`` is what is still owed today (student_pending_fees).
    ``total_due`` is therefore what has been charged: paid plus still pending. Summing
    amount_due over every row instead would count a carried-forward monthly balance
    again in each later month.

    For a student transferred between branches (``segments`` from students.timeline), what
    was PAID counts at every branch, while what is still OWED is only the current
    branch's: a carried balance was handed over, so it is owed once, to the new branch.
    """
    pending = student_pending_fees(student)['total']
    if segments is not None and len(segments) > 1:
        from students.timeline import fees_q
        rows = FeePayment.objects.filter(fees_q(segments))
    else:
        rows = FeePayment.objects.filter(student=student)
    paid = rows.aggregate(total=Sum('amount_paid'))['total'] or ZERO
    return {'total_paid': paid, 'pending': pending, 'total_due': paid + pending}


def family_fee_totals(student, segments):
    """Figures for the top of the parent and student Fees page, as strings.

    ``outstanding`` is what is owed today, whichever year the page shows; it is split into monthly
    and other fees because the web has a tab for each. ``years`` holds what was charged and paid in
    each calendar year. Charged leaves out money carried in: a month's amount_due already contains
    the earlier unpaid months, and a row taken over from another branch repeats that branch's bill.
    """
    from students.timeline import fees_q

    items = student_pending_fees(student)['items']
    monthly = sum((i['balance'] for i in items if i['fee_type'] == 'MONTHLY'), ZERO)
    outstanding = student_fee_summary(student, segments)['pending']

    years = {}
    for row in FeePayment.objects.filter(fees_q(segments)).values(
        'year', 'amount_due', 'amount_paid', 'previous_balance', 'carried_from_exit_id',
    ):
        totals = years.setdefault(row['year'], {'charged': ZERO, 'paid': ZERO})
        if not row['carried_from_exit_id']:
            totals['charged'] += (row['amount_due'] or ZERO) - (row['previous_balance'] or ZERO)
        totals['paid'] += row['amount_paid'] or ZERO

    return {
        'outstanding': str(outstanding),
        'outstanding_monthly': str(monthly),
        'outstanding_other': str(outstanding - monthly),
        'charged': str(sum((t['charged'] for t in years.values()), ZERO)),
        'paid': str(sum((t['paid'] for t in years.values()), ZERO)),
        'years': [
            {'year': year, 'charged': str(t['charged']), 'paid': str(t['paid'])}
            for year, t in sorted(years.items(), reverse=True)
        ],
    }
