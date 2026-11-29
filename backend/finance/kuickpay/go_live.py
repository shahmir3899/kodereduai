"""Checks before a biller or school mapping is switched on from the platform admin's Kuickpay tab.

Each function returns a list of plain-language problems; empty means it may go live. Switching off is
never blocked: taking a school offline must always be possible.
"""
from django.conf import settings
from django.core.exceptions import ValidationError

from finance.kuickpay.consumer_numbers import ConsumerNumberConfigError, format_for_biller
from finance.models import KuickpayBiller


def biller_problems(biller):
    problems = []
    if biller.consumer_number_length is None:
        problems.append('Consumer number length is not set. Enter the length Kuickpay confirmed.')
    else:
        try:
            format_for_biller(biller)
        except ConsumerNumberConfigError as exc:
            problems.append(str(exc))
    if biller.mode == KuickpayBiller.Mode.PROD:
        # A production biller answers real bank requests, so the integration itself must be ready.
        if not settings.KUICKPAY_ENABLED:
            problems.append('The Kuickpay integration is switched off on the server (EDU_KUICKPAY_ENABLED).')
        if not (settings.KUICKPAY_USERNAME and settings.KUICKPAY_PASSWORD):
            problems.append('Kuickpay username and password are not set on the server (Render environment).')
        if not settings.KUICKPAY_AMOUNT_UNIT:
            problems.append('Amount unit is not set on the server (EDU_KUICKPAY_AMOUNT_UNIT); payments would be refused.')
        if not settings.KUICKPAY_REQUIRE_HTTPS:
            problems.append('HTTPS is not required on the server (EDU_KUICKPAY_REQUIRE_HTTPS).')
    return problems


def mapping_problems(mapping):
    """The model's own go-live validation (Bank account of this school, school contact details)."""
    was = mapping.is_enabled
    mapping.is_enabled = True
    try:
        mapping.clean()
    except ValidationError as exc:
        return [m for msgs in exc.message_dict.values() for m in msgs] if hasattr(exc, 'error_dict') else exc.messages
    finally:
        mapping.is_enabled = was
    return []
