"""Moving a school's Kuickpay mapping to another biller (for example UAT -> PROD).

Bills store their own biller, so old bills stay valid on their old numbers whatever the mapping says.
The only choice is what happens to the school's current open bills:

* ``keep``    - they keep their numbers; the new biller's numbers start with the next monthly cycle.
* ``reissue`` - every untouched open bill gets a fresh number from the new biller now. The old bill is
  superseded exactly like a cycle change, so the expired-payment rule (services.py) covers a parent
  who pays the old number: before the switch -> applied to the new bill, after -> held, never credited.

"Untouched" means no Kuickpay transaction at all for that student's bills that is still unposted,
and none on the bill itself. A bill with any payment keeps its number: moving money between numbers
is not something this switch should ever do.
"""
from django.db import transaction
from django.utils import timezone

from finance.kuickpay import consumer_numbers, payable
from finance.kuickpay.bills import OPEN, _create_with_unique_number
from finance.models import KuickpayBill, KuickpayTransaction

KEEP = 'keep'
REISSUE = 'reissue'
CHOICES = (KEEP, REISSUE)


def current_bill_groups(school_id):
    """The school's open bills split into (untouched, with_payment)."""
    bills = list(KuickpayBill.objects.filter(school_id=school_id, status__in=OPEN).order_by('id'))
    paid_bill_ids = set(
        KuickpayTransaction.objects.filter(bill__in=bills).values_list('bill_id', flat=True)
    )
    students_with_unposted = set(
        KuickpayTransaction.objects.filter(
            bill__school_id=school_id, status__in=payable.UNPOSTED_STATUSES,
        ).values_list('bill__student_ref', flat=True)
    )
    untouched, with_payment = [], []
    for bill in bills:
        touched = bill.id in paid_bill_ids or bill.student_ref in students_with_unposted
        (with_payment if touched else untouched).append(bill)
    return untouched, with_payment


def preview(school_id):
    untouched, with_payment = current_bill_groups(school_id)
    return {
        'open_bills': len(untouched) + len(with_payment),
        'untouched': len(untouched),
        'with_payment': len(with_payment),
    }


def reissue_untouched(school_id, new_biller, *, now=None):
    """Give every untouched open bill a new number from ``new_biller``. Caller holds the transaction.

    Returns (reissued, kept) counts. Raises ConsumerNumberError (nothing changed) when the biller
    cannot issue enough numbers.
    """
    now = now or timezone.now()
    with transaction.atomic():
        # Same lock order as bill activation: the school's bill rows first.
        list(KuickpayBill.objects.select_for_update().filter(school_id=school_id).order_by('id'))
        untouched, with_payment = current_bill_groups(school_id)
        fmt = consumer_numbers.format_for_biller(new_biller)
        free = fmt.capacity - KuickpayBill.objects.filter(biller=new_biller).count()
        if len(untouched) > free:
            raise consumer_numbers.ConsumerNumberExhausted(
                f'The new biller can issue only {free} more numbers; {len(untouched)} are needed.')
        for old in untouched:
            # Supersede first: the one-open-bill constraint is checked per statement.
            old.status = KuickpayBill.Status.SUPERSEDED
            old.superseded_at = now
            old.save(update_fields=['status', 'superseded_at'])
            new = _create_with_unique_number(
                school_id=old.school_id, biller=new_biller, student_id=old.student_id,
                student_ref=old.student_ref, year=old.year, month=old.month, activated_at=now,
                activation_snapshot=old.activation_snapshot,
            )
            old.superseded_by = new
            old.save(update_fields=['superseded_by'])
            payable.sync_bill_state(new, now=now)
    return len(untouched), len(with_payment)
