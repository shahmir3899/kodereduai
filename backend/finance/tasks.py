"""
Background tasks for finance operations.
"""

import logging
import time
from decimal import Decimal

from celery import shared_task
from django.utils import timezone

from . import ledger
from .generation_planner import plan_scope_records

logger = logging.getLogger(__name__)


def _normalize_decimal(value):
    return value if value is not None else Decimal('0')


# A row that took over a balance from another branch (branch transfer) is never
# regenerated or overwritten: treating it as "unchanged" makes every strategy skip it.
def _allocated_fee_row_ids(row_ids):
    """Ids of fee rows holding confirmed Kuickpay money. Those rows are never deleted or recreated."""
    from finance.models import KuickpayPaymentAllocation

    row_ids = list(row_ids)
    if not row_ids:
        return set()
    return set(
        KuickpayPaymentAllocation.objects.filter(fee_payment_ref__in=row_ids)
        .values_list('fee_payment_ref', flat=True)
    )


def _has_recorded_payment(row, allocated_ids):
    """delete_recreate re-inserts a row with amount_paid=0, so a row with any recorded payment
    must be left alone or the payment is destroyed."""
    return _normalize_decimal(row.amount_paid) > 0 or row.id in allocated_ids


def _is_annual_conflict(existing_payment, expected_amount_due):
    if existing_payment.carried_from_exit_id:
        return False
    return _normalize_decimal(existing_payment.amount_due) != _normalize_decimal(expected_amount_due)


def _is_monthly_conflict(existing_payment, expected_previous_balance, expected_base_monthly_fee, expected_amount_due):
    if existing_payment.carried_from_exit_id:
        return False
    return any([
        _normalize_decimal(existing_payment.previous_balance) != _normalize_decimal(expected_previous_balance),
        _normalize_decimal(existing_payment.base_monthly_fee) != _normalize_decimal(expected_base_monthly_fee),
        _normalize_decimal(existing_payment.amount_due) != _normalize_decimal(expected_amount_due),
    ])


@shared_task(bind=True, time_limit=600)
def generate_monthly_fees_task(
    self, school_id, month, year, class_id=None, session_class_id=None, academic_year_id=None,
    monthly_category_ids=None,
    conflict_strategy='skip',
    only_student_ids=None, activate_kuickpay=True, notify=True,
):
    """Bulk generate fee payment records for a month/year, per monthly category.

    ``only_student_ids`` limits the run to those students (within the same scope): the page-driven
    batched path uses it with ``activate_kuickpay``/``notify`` off and does both once, itself.
    """
    from core.task_utils import update_task_progress, mark_task_success, mark_task_failed

    task_id = self.request.id

    try:
        from datetime import date
        from django.db import IntegrityError, transaction
        from students.models import Student
        from finance.models import FeePayment, MonthlyClosing, MonthlyFeeCategory
        from academic_sessions.models import StudentEnrollment

        t0 = time.monotonic()

        # Block if period closed
        if MonthlyClosing.objects.filter(school_id=school_id, year=year, month=month).exists():
            mark_task_failed(task_id, f'Period {year}/{month:02d} is closed.')
            return {'error': f'Period {year}/{month:02d} is closed.'}

        # Resolve which categories to generate for
        if monthly_category_ids:
            categories = list(MonthlyFeeCategory.objects.filter(
                id__in=monthly_category_ids, school_id=school_id, is_active=True,
            ))
        else:
            categories = list(MonthlyFeeCategory.objects.filter(
                school_id=school_id, is_active=True,
            ))

        if not categories:
            result_data = {
                'created': 0, 'skipped': 0, 'no_fee_structure': 0,
                'month': month, 'year': year,
                'message': 'No active monthly fee categories found.',
            }
            mark_task_success(task_id, result_data=result_data)
            return result_data

        # Fetch students by that month's enrollment. The month cutoff (not a
        # bare is_active check) keeps billing a student who withdrew mid-year
        # for their departure month and earlier, not after (same cutoff
        # exams/attendance use).
        from academic_sessions.roster import filter_students_in_scope

        student_qs = filter_students_in_scope(
            Student.objects.filter(school_id=school_id, is_active=True),
            school_id,
            academic_year_id=academic_year_id,
            session_class_id=session_class_id,
            class_obj_id=class_id,
            year=year,
            month=month,
        )
        if only_student_ids is not None:
            student_qs = student_qs.filter(id__in=list(only_student_ids))
        students = list(student_qs)
        student_ids = [s.id for s in students]

        enrollment_by_student = {}
        if academic_year_id and student_ids:
            enrollment_qs = StudentEnrollment.objects.filter(
                school_id=school_id,
                academic_year_id=academic_year_id,
                is_active=True,
                student_id__in=student_ids,
            ).select_related('class_obj', 'session_class')
            enrollment_by_student = {e.student_id: e for e in enrollment_qs}

        from academic_sessions.roster import placement_class_id, placement_label

        def _class_obj_id_getter(student):
            return placement_class_id(enrollment_by_student.get(student.id), student)

        def _class_name_getter(student):
            return placement_label(enrollment_by_student.get(student.id), student)

        total = len(students) * len(categories)
        update_task_progress(task_id, current=0, total=total)

        created_count = 0
        updated_count = 0
        deleted_recreated_count = 0
        skipped_count = 0
        no_fee_count = 0
        not_enrolled_count = 0
        unchanged_existing_count = 0
        protected_conflict_count = 0
        conflicts_detected = 0
        progress = 0

        with transaction.atomic():
            # Two generations for the same month would race on the same rows; serialize them.
            ledger.lock_generation(school_id, year, month)
            for category in categories:
                cat_id = category.id

                # Locked (id order, no joins) so a payment recorded while this runs cannot be
                # overwritten by bulk_update below.
                existing_payments = {
                    fp.student_id: fp
                    for fp in FeePayment.objects.filter(
                        school_id=school_id,
                        month=month,
                        year=year,
                        fee_type='MONTHLY',
                        monthly_category_id=cat_id,
                        student_id__in=student_ids,
                    ).order_by('id').select_for_update()
                }
                existing_ids = set(existing_payments)
                allocated_row_ids = _allocated_fee_row_ids([fp.id for fp in existing_payments.values()])

                plan = plan_scope_records(
                    school_id=school_id,
                    students=students,
                    fee_type='MONTHLY',
                    existing_ids=set(),
                    monthly_category_id=cat_id,
                    class_obj_id_getter=_class_obj_id_getter,
                    class_name_getter=_class_name_getter,
                    year=year,
                    month=month,
                    academic_year_id=academic_year_id,
                )
                no_fee_count += plan['no_fee_structure']
                not_enrolled_count += plan['not_enrolled']

                # Latest earlier row per student, not only last calendar month, so a missing
                # intervening month cannot drop an unpaid balance. Locked: see above.
                prev_balances = ledger.carry_in_balances(
                    school_id, student_ids, cat_id, year, month, lock=True,
                )

                to_create = []
                to_update = []
                delete_ids = []
                handled_existing_ids = set()
                now_ts = timezone.now()

                for entry in plan['creatable']:
                    student = entry['student']
                    monthly_fee = entry['amount']
                    prev_balance = prev_balances.get(student.id, Decimal('0'))
                    amount_due = prev_balance + monthly_fee
                    existing_payment = existing_payments.get(student.id)

                    if existing_payment:
                        handled_existing_ids.add(student.id)
                        if not _is_monthly_conflict(existing_payment, prev_balance, monthly_fee, amount_due):
                            unchanged_existing_count += 1
                            skipped_count += 1
                            continue

                        conflicts_detected += 1
                        if conflict_strategy == 'skip':
                            skipped_count += 1
                            continue

                        if conflict_strategy == 'update':
                            if _normalize_decimal(existing_payment.amount_paid) > amount_due:
                                protected_conflict_count += 1
                                skipped_count += 1
                                continue

                            # Keep category immutable on update; only refresh computed amounts/status.
                            existing_payment.previous_balance = prev_balance
                            existing_payment.base_monthly_fee = monthly_fee
                            existing_payment.amount_due = amount_due
                            existing_payment.discount_amount = entry['discount']
                            existing_payment.discount_detail = entry['discount_detail']
                            existing_payment.updated_at = now_ts
                            existing_payment.compute_status()
                            to_update.append(existing_payment)
                            updated_count += 1
                            continue

                        if _has_recorded_payment(existing_payment, allocated_row_ids):
                            protected_conflict_count += 1
                            skipped_count += 1
                            continue

                        delete_ids.append(existing_payment.id)
                        deleted_recreated_count += 1

                    to_create.append(FeePayment(
                        school_id=school_id,
                        student=student,
                        fee_type='MONTHLY',
                        monthly_category_id=cat_id,
                        month=month,
                        year=year,
                        previous_balance=prev_balance,
                        base_monthly_fee=monthly_fee,
                        amount_due=amount_due,
                        discount_amount=entry['discount'],
                        discount_detail=entry['discount_detail'],
                        amount_paid=0,
                        academic_year_id=academic_year_id,
                    ))
                    created_count += 1

                remaining_existing_ids = existing_ids - handled_existing_ids
                if remaining_existing_ids:
                    unchanged_existing_count += len(remaining_existing_ids)
                    skipped_count += len(remaining_existing_ids)

                for _ in students:
                    progress += 1
                    if progress % 50 == 0 or progress == total:
                        update_task_progress(task_id, current=progress)

                if delete_ids:
                    FeePayment.objects.filter(id__in=delete_ids).delete()
                if to_create:
                    try:
                        FeePayment.objects.bulk_create(to_create, batch_size=1000)
                    except IntegrityError:
                        logger.warning(f"{task_id} concurrent monthly fee generation detected (category={cat_id}, month={month}, year={year})")
                        raise
                if to_update:
                    FeePayment.objects.bulk_update(
                        to_update,
                        ['previous_balance', 'base_monthly_fee', 'amount_due', 'discount_amount', 'discount_detail', 'status', 'payment_date', 'account', 'receipt_number', 'updated_at'],
                        batch_size=1000,
                    )

        result_data = {
            'created': created_count,
            'updated': updated_count,
            'deleted_recreated': deleted_recreated_count,
            'skipped': skipped_count,
            'no_fee_structure': no_fee_count,
            'not_enrolled': not_enrolled_count,
            'unchanged_existing': unchanged_existing_count,
            'protected_conflict': protected_conflict_count,
            'conflicts_detected': conflicts_detected,
            'month': month,
            'year': year,
            'message': (
                f'{created_count} fee record(s) generated, '
                f'{updated_count} updated, '
                f'{deleted_recreated_count} deleted and recreated, '
                f'{skipped_count} skipped.'
            ),
        }
        logger.info(f"{task_id} core generation took {time.monotonic() - t0:.2f}s")

        # Kuickpay: issue this cycle's bills and supersede last cycle's. Non-fatal for the same
        # reason as the notification below (generation already committed); kuickpay_sweep_task
        # repairs anything this misses. A school with no enabled Kuickpay mapping returns at once.
        try:
            if activate_kuickpay:
                from finance.kuickpay.bills import activate_bills_for_scope

                activate_bills_for_scope(school_id, year, month, student_ids=student_ids)
        except Exception as e:
            logger.error(f"Kuickpay bill activation failed for school {school_id} ({month}/{year}): {e}")

        # Event-driven fee-pending notifications: fire right after generation
        # instead of waiting on the old day-5/day-8 Celery Beat schedule.
        # Non-fatal — generation already succeeded, a notification hiccup
        # shouldn't turn that into a task failure.
        if notify and (created_count or updated_count):
            try:
                from schools.models import School
                from notifications.triggers import trigger_fee_pending_in_app

                school = School.objects.get(pk=school_id)
                trigger_fee_pending_in_app(school, month, year)
            except Exception as e:
                logger.error(f"Fee-pending notification failed for school {school_id} ({month}/{year}): {e}")

        mark_task_success(task_id, result_data=result_data)
        return result_data
    except Exception as e:
        logger.exception(f"Fee generation failed: {e}")
        mark_task_failed(task_id, str(e))
        raise


@shared_task(bind=True, time_limit=900)
def generate_annual_fees_task(
    self, school_id, year, annual_category_ids, class_id=None, session_class_id=None, academic_year_id=None,
    conflict_strategy='skip',
):
    """Bulk-generate annual fee records for selected categories."""
    from core.task_utils import update_task_progress, mark_task_success, mark_task_failed

    task_id = self.request.id

    try:
        from django.db import IntegrityError, transaction
        from students.models import Student
        from finance.models import AnnualFeeCategory, FeePayment
        from academic_sessions.models import StudentEnrollment

        t0 = time.monotonic()

        categories = list(AnnualFeeCategory.objects.filter(
            id__in=annual_category_ids,
            school_id=school_id,
            is_active=True,
        ))
        if not categories:
            result_data = {
                'created': 0,
                'skipped': 0,
                'no_fee_structure': 0,
                'year': year,
                'message': 'No valid annual categories found.',
            }
            mark_task_success(task_id, result_data=result_data)
            return result_data

        from academic_sessions.roster import filter_students_in_scope

        student_qs = filter_students_in_scope(
            Student.objects.filter(school_id=school_id, is_active=True),
            school_id,
            academic_year_id=academic_year_id,
            session_class_id=session_class_id,
            class_obj_id=class_id,
        )
        students = list(student_qs)
        student_ids = [s.id for s in students]

        enrollment_by_student = {}
        if academic_year_id and student_ids:
            enrollment_qs = StudentEnrollment.objects.filter(
                school_id=school_id,
                academic_year_id=academic_year_id,
                is_active=True,
                student_id__in=student_ids,
            ).select_related('class_obj', 'session_class')
            enrollment_by_student = {e.student_id: e for e in enrollment_qs}

        from academic_sessions.roster import placement_class_id, placement_label

        def _class_obj_id_getter(student):
            return placement_class_id(enrollment_by_student.get(student.id), student)

        def _class_name_getter(student):
            return placement_label(enrollment_by_student.get(student.id), student)

        total = len(students) * len(categories)
        update_task_progress(task_id, current=0, total=total)

        created_count = 0
        updated_count = 0
        deleted_recreated_count = 0
        skipped_count = 0
        no_fee_count = 0
        not_enrolled_count = 0
        unchanged_existing_count = 0
        protected_conflict_count = 0
        conflicts_detected = 0
        progress = 0

        with transaction.atomic():
            for category in categories:
                existing_payments = {
                    fp.student_id: fp
                    for fp in FeePayment.objects.filter(
                        school_id=school_id,
                        month=0,
                        year=year,
                        fee_type='ANNUAL',
                        annual_category_id=category.id,
                        student_id__in=student_ids,
                    ).order_by('id').select_for_update()
                }
                existing_ids = set(existing_payments)
                allocated_row_ids = _allocated_fee_row_ids([fp.id for fp in existing_payments.values()])

                plan = plan_scope_records(
                    school_id=school_id,
                    students=students,
                    fee_type='ANNUAL',
                    existing_ids=set(),
                    annual_category_id=category.id,
                    class_obj_id_getter=_class_obj_id_getter,
                    class_name_getter=_class_name_getter,
                    year=year,
                    academic_year_id=academic_year_id,
                )
                no_fee_count += plan['no_fee_structure']
                not_enrolled_count += plan['not_enrolled']

                to_create = []
                to_update = []
                delete_ids = []
                handled_existing_ids = set()
                now_ts = timezone.now()

                for entry in plan['creatable']:
                    student = entry['student']
                    amount = entry['amount']

                    existing_payment = existing_payments.get(student.id)
                    if existing_payment:
                        handled_existing_ids.add(student.id)
                        if not _is_annual_conflict(existing_payment, amount):
                            unchanged_existing_count += 1
                            skipped_count += 1
                            continue

                        conflicts_detected += 1
                        if conflict_strategy == 'skip':
                            skipped_count += 1
                            continue

                        if conflict_strategy == 'update':
                            if _normalize_decimal(existing_payment.amount_paid) > amount:
                                protected_conflict_count += 1
                                skipped_count += 1
                                continue

                            # Keep category immutable on update; only refresh computed amounts/status.
                            existing_payment.amount_due = amount
                            existing_payment.discount_amount = entry['discount']
                            existing_payment.discount_detail = entry['discount_detail']
                            existing_payment.updated_at = now_ts
                            existing_payment.compute_status()
                            to_update.append(existing_payment)
                            updated_count += 1
                            continue

                        if _has_recorded_payment(existing_payment, allocated_row_ids):
                            protected_conflict_count += 1
                            skipped_count += 1
                            continue

                        delete_ids.append(existing_payment.id)
                        deleted_recreated_count += 1

                    to_create.append(FeePayment(
                        school_id=school_id,
                        student=student,
                        fee_type='ANNUAL',
                        annual_category_id=category.id,
                        month=0,
                        year=year,
                        amount_due=amount,
                        discount_amount=entry['discount'],
                        discount_detail=entry['discount_detail'],
                        amount_paid=0,
                        academic_year_id=academic_year_id,
                    ))
                    created_count += 1

                for _ in students:
                    progress += 1
                    if progress % 50 == 0 or progress == total:
                        update_task_progress(task_id, current=progress)

                remaining_existing_ids = existing_ids - handled_existing_ids
                if remaining_existing_ids:
                    unchanged_existing_count += len(remaining_existing_ids)
                    skipped_count += len(remaining_existing_ids)

                if delete_ids:
                    FeePayment.objects.filter(id__in=delete_ids).delete()
                if to_create:
                    try:
                        FeePayment.objects.bulk_create(to_create, batch_size=1000)
                    except IntegrityError:
                        logger.warning(f"{task_id} concurrent annual fee generation detected (category={category.id}, year={year})")
                        raise
                if to_update:
                    FeePayment.objects.bulk_update(
                        to_update,
                        ['amount_due', 'discount_amount', 'discount_detail', 'status', 'payment_date', 'account', 'receipt_number', 'updated_at'],
                        batch_size=1000,
                    )

        result_data = {
            'created': created_count,
            'updated': updated_count,
            'deleted_recreated': deleted_recreated_count,
            'skipped': skipped_count,
            'no_fee_structure': no_fee_count,
            'not_enrolled': not_enrolled_count,
            'unchanged_existing': unchanged_existing_count,
            'protected_conflict': protected_conflict_count,
            'conflicts_detected': conflicts_detected,
            'year': year,
            'message': (
                f'{created_count} annual fee record(s) generated, '
                f'{updated_count} updated, '
                f'{deleted_recreated_count} deleted and recreated, '
                f'{skipped_count} skipped.'
            ),
        }
        logger.info(f"{task_id} core generation took {time.monotonic() - t0:.2f}s")
        mark_task_success(task_id, result_data=result_data)
        return result_data

    except Exception as e:
        logger.exception(f"Annual fee generation failed: {e}")
        mark_task_failed(task_id, str(e))
        raise


@shared_task(bind=True, time_limit=900)
def generate_onetime_fees_task(
    self,
    school_id,
    fee_types,
    year,
    month_for_monthly=0,
    class_id=None,
    student_ids=None,
    academic_year_id=None,
):
    """Bulk-generate one-time fee records (admission/books/fine/monthly fallback)."""
    from core.task_utils import update_task_progress, mark_task_success, mark_task_failed

    task_id = self.request.id

    try:
        from datetime import date
        from django.db import IntegrityError, transaction
        from students.models import Student
        from finance.models import FeePayment

        t0 = time.monotonic()

        from academic_sessions.roster import filter_students_in_scope

        student_qs = Student.objects.filter(school_id=school_id, is_active=True)
        if student_ids:
            student_qs = student_qs.filter(id__in=student_ids)
        # Class scope comes from that year's enrollment, not the Student.class_obj
        # snapshot, which is the student's *current* class.
        student_qs = filter_students_in_scope(
            student_qs,
            school_id,
            academic_year_id=academic_year_id,
            class_obj_id=None if student_ids else class_id,
        )
        students = list(student_qs)

        total = len(students) * len(fee_types)
        update_task_progress(task_id, current=0, total=total)

        created_count = 0
        skipped_count = 0
        no_fee_count = 0
        progress = 0
        today_month = timezone.localdate().month

        to_create = []
        with transaction.atomic():
            for fee_type in fee_types:
                month = month_for_monthly if (fee_type == 'MONTHLY' and month_for_monthly >= 1) else (today_month if fee_type == 'MONTHLY' else 0)

                existing_ids = set(
                    FeePayment.objects.filter(
                        school_id=school_id,
                        month=month,
                        year=year,
                        fee_type=fee_type,
                    ).values_list('student_id', flat=True)
                )

                plan = plan_scope_records(
                    school_id=school_id,
                    students=students,
                    fee_type=fee_type,
                    existing_ids=existing_ids,
                )
                skipped_count += plan['already_exist']
                no_fee_count += plan['no_fee_structure']

                for entry in plan['creatable']:
                    student = entry['student']
                    amount = entry['amount']
                    to_create.append(FeePayment(
                        school_id=school_id,
                        student=student,
                        fee_type=fee_type,
                        month=month,
                        year=year,
                        amount_due=amount,
                        amount_paid=0,
                        academic_year_id=academic_year_id,
                        base_monthly_fee=amount if fee_type == 'MONTHLY' else None,
                    ))
                    created_count += 1

                progress += len(students)
                if progress % 50 == 0 or progress == total:
                    update_task_progress(task_id, current=progress)

            if to_create:
                try:
                    FeePayment.objects.bulk_create(to_create, batch_size=1000)
                except IntegrityError:
                    logger.warning(f"{task_id} concurrent one-time fee generation detected (year={year})")
                    raise

        result_data = {
            'created': created_count,
            'skipped': skipped_count,
            'no_fee_structure': no_fee_count,
            'year': year,
            'message': f'{created_count} fee record(s) generated, {skipped_count} skipped.',
        }
        logger.info(f"{task_id} core generation took {time.monotonic() - t0:.2f}s")
        mark_task_success(task_id, result_data=result_data)
        return result_data

    except Exception as e:
        logger.exception(f"One-time fee generation failed: {e}")
        mark_task_failed(task_id, str(e))
        raise


@shared_task(bind=True, time_limit=900)
def kuickpay_sweep_task(self):
    """Beat: give every pilot-enabled school's students a bill for their latest cycle and re-sync
    suspended/active state with the ledger. Does nothing until a school's mapping is enabled."""
    from finance.kuickpay.bills import sweep_school
    from finance.models import KuickpaySchoolMapping

    summary = {}
    for school_id in KuickpaySchoolMapping.objects.filter(
        is_enabled=True, biller__is_enabled=True,
    ).values_list('school_id', flat=True):
        summary[school_id] = sweep_school(school_id)
    return summary


@shared_task(bind=True, time_limit=900)
def kuickpay_reconciliation_task(self):
    """Beat: raise an in-app alert to school admins when money or bills need attention
    (at most one alert per admin per day; the report itself is `manage.py kuickpay_reconcile`)."""
    from finance.kuickpay.reconciliation import send_alerts
    from finance.models import KuickpaySchoolMapping
    from schools.models import School

    sent = {}
    for school_id in KuickpaySchoolMapping.objects.filter(is_enabled=True).values_list('school_id', flat=True):
        sent[school_id] = send_alerts(School.objects.get(pk=school_id))
    return sent


@shared_task(bind=True, time_limit=900)
def kuickpay_post_pending_task(self):
    """Beat: finish crediting Kuickpay payments that were stored durably but not yet posted (a crash,
    a transient database error, or a closed accounting period). Idempotent."""
    from finance.kuickpay.services import post_pending

    return post_pending(older_than_seconds=60)
