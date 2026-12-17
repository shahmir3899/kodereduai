"""Read-only status for the platform admin's Kuickpay tab (super admin only).

Reports whether each setting is present, never its value: credentials stay in the environment.
"""
from django.conf import settings
from django.db.models import Count
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from core.permissions import IsSuperAdmin
from finance.kuickpay.consumer_numbers import CHECK_DIGIT_SCHEMES
from finance.kuickpay.go_live import mapping_problems
from finance.models import (
    KuickpayBill, KuickpayBiller, KuickpayCallbackLog, KuickpaySchoolMapping, KuickpayTransaction,
)

RECENT = 20
# Money received but not yet in the ledger, so someone has to look at it.
ATTENTION_STATUSES = ('PENDING_PERIOD_LOCK', 'PENDING_RETRY', 'HELD', 'EXCEPTIONAL_EXPIRED')


def school_status(mapping):
    """One word for whether this school's parents can pay by Kuickpay, else the first thing in the way."""
    if mapping.is_enabled:
        if not settings.KUICKPAY_ENABLED:
            return 'SERVER_OFF'
        if not mapping.biller.is_enabled:
            return 'BILLER_OFF'
    if mapping_problems(mapping):
        return 'DETAILS_MISSING'
    return 'LIVE' if mapping.is_enabled else 'SCHOOL_OFF'


class KuickpayPlatformStatusView(APIView):
    permission_classes = [IsAuthenticated, IsSuperAdmin]

    def get(self, request):
        return Response({
            'settings': self._settings(),
            'endpoints': ['/api/v1/BillInquiry', '/api/v1/payment'],
            'billers': self._billers(),
            'mappings': self._mappings(),
            'summary': self._summary(),
            'recent_transactions': self._transactions(),
            'recent_callbacks': self._callbacks(),
            'check_digit_schemes': sorted(CHECK_DIGIT_SCHEMES),
        })

    @staticmethod
    def _settings():
        return {
            'enabled': bool(settings.KUICKPAY_ENABLED),
            'credentials_set': bool(settings.KUICKPAY_USERNAME and settings.KUICKPAY_PASSWORD),
            'amount_unit': settings.KUICKPAY_AMOUNT_UNIT or None,
            'timezone': settings.KUICKPAY_TIMEZONE,
            'require_https': bool(settings.KUICKPAY_REQUIRE_HTTPS),
        }

    @staticmethod
    def _billers():
        open_bills = dict(
            KuickpayBill.objects.filter(status__in=KuickpayBill.OPEN_STATUSES)
            .values_list('biller_id').annotate(n=Count('id'))
        )
        all_bills = dict(KuickpayBill.objects.values_list('biller_id').annotate(n=Count('id')))
        schools = dict(KuickpaySchoolMapping.objects.values_list('biller_id').annotate(n=Count('id')))
        return [{
            'id': b.id, 'name': b.name, 'prefix': b.prefix, 'mode': b.mode,
            'consumer_number_length': b.consumer_number_length,
            'check_digit_scheme': b.check_digit_scheme, 'is_enabled': b.is_enabled,
            'institution_id': b.institution_id, 'credentials_key': b.credentials_key,
            'schools': schools.get(b.id, 0), 'open_bills': open_bills.get(b.id, 0),
            'total_bills': all_bills.get(b.id, 0),
        } for b in KuickpayBiller.objects.all()]

    @staticmethod
    def _mappings():
        billed_schools = set(KuickpayBill.objects.values_list('school_id', flat=True).distinct())
        return [{
            'id': m.id, 'school_id': m.school_id, 'school': m.school.name,
            'biller': str(m.biller), 'biller_id': m.biller_id,
            'settlement_account': m.settlement_account.name, 'settlement_account_id': m.settlement_account_id,
            'due_day': m.due_day,
            'is_enabled': m.is_enabled, 'has_bills': m.school_id in billed_schools,
            'status': school_status(m),
        } for m in KuickpaySchoolMapping.objects.select_related('school', 'biller', 'settlement_account')]

    @staticmethod
    def _summary():
        last = KuickpayCallbackLog.objects.order_by('-received_at').first()
        return {
            'last_request_at': last.received_at if last else None,
            'failed_logins': KuickpayCallbackLog.objects.filter(auth_ok=False).count(),
            'suspended_bills': KuickpayBill.objects.filter(status=KuickpayBill.Status.SUSPENDED).count(),
            'transactions_needing_attention': KuickpayTransaction.objects.filter(
                status__in=ATTENTION_STATUSES).count(),
            'urgent_transactions': KuickpayTransaction.objects.filter(urgent=True).count(),
        }

    @staticmethod
    def _transactions():
        return [{
            'id': t.id, 'consumer_number': t.consumer_number, 'tran_auth_id': t.tran_auth_id,
            'tran_date': t.tran_date, 'amount': str(t.amount), 'status': t.status,
            'reason': t.reason, 'urgent': t.urgent, 'received_at': t.received_at,
        } for t in KuickpayTransaction.objects.order_by('-received_at')[:RECENT]]

    @staticmethod
    def _callbacks():
        return [{
            'id': c.id, 'endpoint': c.endpoint, 'received_at': c.received_at, 'auth_ok': c.auth_ok,
            'consumer_number': c.consumer_number, 'result_code': c.result_code,
            'http_status': c.http_status, 'latency_ms': c.latency_ms,
        } for c in KuickpayCallbackLog.objects.order_by('-received_at')[:RECENT]]
