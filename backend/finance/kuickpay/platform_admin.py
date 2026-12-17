"""Write endpoints for the platform admin's Kuickpay tab (super admin only).

Billers and school mappings can be added, edited and switched on/off here. Switching on only goes
through the set-enabled actions, which run the go-live checks (finance.kuickpay.go_live); the edit
serializers keep is_enabled read-only. The Kuickpay username/password never pass through this API:
they live in the environment, so no serializer has a field that could accept them.
"""
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import transaction
from django.utils import timezone
from rest_framework import mixins, serializers, viewsets
from rest_framework.decorators import action
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from core.audit import log_admin_action
from core.permissions import IsSuperAdmin
from finance.kuickpay import go_live, switch
from finance.kuickpay.consumer_numbers import (
    CHECK_DIGIT_SCHEMES, MAX_TOTAL_LENGTH, ConsumerNumberConfigError, ConsumerNumberError, format_for_biller,
)
from finance.models import Account, KuickpayBiller, KuickpaySchoolMapping
from finance.vouchers import due_day_for, set_due_day

# Issued consumer numbers embed these, so changing one after bills exist would leave live
# numbers that no longer match their biller.
LOCKED_WHEN_BILLED = ('prefix', 'mode', 'consumer_number_length', 'check_digit_scheme')


def _changes(instance, attrs):
    """{field: [old, new]} for the fields this save actually changes."""
    out = {}
    for field, new in attrs.items():
        old = getattr(instance, field, None) if instance else None
        old_v = getattr(old, 'pk', old)
        new_v = getattr(new, 'pk', new)
        if old_v != new_v:
            out[field] = [old_v, new_v]
    return out


def _raise_model_errors(exc):
    errors = exc.message_dict if hasattr(exc, 'error_dict') else {'non_field_errors': exc.messages}
    if '__all__' in errors:
        errors['non_field_errors'] = errors.pop('__all__')
    raise serializers.ValidationError(errors)


class KuickpayBillerWriteSerializer(serializers.ModelSerializer):
    check_digit_scheme = serializers.ChoiceField(choices=sorted(CHECK_DIGIT_SCHEMES), default='NONE')
    consumer_number_length = serializers.IntegerField(
        min_value=1, max_value=MAX_TOTAL_LENGTH, required=False, allow_null=True,
    )

    class Meta:
        model = KuickpayBiller
        fields = [
            'id', 'name', 'prefix', 'mode', 'consumer_number_length', 'check_digit_scheme',
            'institution_id', 'credentials_key', 'is_enabled',
        ]
        read_only_fields = ['id', 'is_enabled']

    def validate(self, attrs):
        instance = self.instance
        if instance is not None:
            billed = instance.bills.count()
            if billed:
                locked = {
                    f: (f'This biller already has {billed} bills and their numbers carry its '
                        'prefix, so this cannot change. Add a new biller instead.')
                    for f in LOCKED_WHEN_BILLED
                    if f in attrs and attrs[f] != getattr(instance, f)
                }
                if locked:
                    raise serializers.ValidationError(locked)

        merged = KuickpayBiller(**{
            f: attrs.get(f, getattr(instance, f) if instance else KuickpayBiller._meta.get_field(f).get_default())
            for f in ('prefix', 'consumer_number_length', 'check_digit_scheme')
        })
        # A null length is allowed (not confirmed by Kuickpay yet); a set one must be issuable.
        if merged.consumer_number_length is not None:
            try:
                format_for_biller(merged)
            except ConsumerNumberConfigError as exc:
                raise serializers.ValidationError({'consumer_number_length': str(exc)})
        return attrs


class KuickpayMappingWriteSerializer(serializers.ModelSerializer):
    # Only asked when the biller changes and the school has open bills (see finance.kuickpay.switch).
    current_bills = serializers.ChoiceField(choices=switch.CHOICES, required=False, write_only=True)

    class Meta:
        model = KuickpaySchoolMapping
        fields = ['id', 'school', 'biller', 'settlement_account', 'due_day',
                  'is_enabled', 'current_bills']
        read_only_fields = ['id', 'is_enabled']
        extra_kwargs = {'due_day': {'min_value': 1, 'max_value': 28}}

    def validate(self, attrs):
        instance = self.instance
        attrs.pop('current_bills', None)
        choice = self.initial_data.get('current_bills')
        self.switch_choice = None
        if instance is not None:
            if 'school' in attrs and attrs['school'].pk != instance.school_id:
                raise serializers.ValidationError(
                    {'school': 'The school of a mapping cannot change. Create a mapping for the other school.'})
            if 'biller' in attrs and attrs['biller'].pk != instance.biller_id:
                counts = switch.preview(instance.school_id)
                if counts['open_bills']:
                    if choice not in switch.CHOICES:
                        raise serializers.ValidationError({'current_bills': (
                            f"This school has {counts['open_bills']} current bills. Choose whether they keep "
                            'their numbers or get new ones from the new biller.')})
                    self.switch_choice = choice
                if self.switch_choice == switch.REISSUE:
                    try:
                        format_for_biller(attrs['biller'])
                    except ConsumerNumberConfigError as exc:
                        raise serializers.ValidationError({'biller': f'The new biller cannot issue numbers yet: {exc}'})

        candidate = KuickpaySchoolMapping(
            pk=instance.pk if instance else None,
            is_enabled=instance.is_enabled if instance else False,
            **{f: attrs.get(f, getattr(instance, f, None))
               for f in ('school', 'biller', 'settlement_account', 'due_day') if f in attrs or instance},
        )
        try:
            candidate.clean()
        except DjangoValidationError as exc:
            _raise_model_errors(exc)
        return attrs


class _AuditedWriteViewSet(mixins.CreateModelMixin, mixins.UpdateModelMixin, viewsets.GenericViewSet):
    permission_classes = [IsAuthenticated, IsSuperAdmin]
    http_method_names = ['post', 'patch']
    audit_name = ''

    def perform_create(self, serializer):
        changes = _changes(None, serializer.validated_data)
        obj = serializer.save()
        log_admin_action(self.request, f'{self.audit_name}_create', obj,
                         metadata={'changes': changes}, school_id=getattr(obj, 'school_id', None))

    def perform_update(self, serializer):
        changes = _changes(serializer.instance, serializer.validated_data)
        with transaction.atomic():
            obj = serializer.save()
            extra = self.after_update(serializer, obj, changes)
        if changes:
            log_admin_action(self.request, f'{self.audit_name}_update', obj,
                             metadata={'changes': changes, **extra}, school_id=getattr(obj, 'school_id', None))

    def after_update(self, serializer, obj, changes):
        return {}


class _EnableActionMixin:
    """POST {id}/set-enabled/ {enabled: bool}. Switching on runs go-live checks; off is never blocked."""

    def go_live_problems(self, obj):
        raise NotImplementedError

    def on_enabled(self, obj, now):
        pass

    @action(detail=True, methods=['post'], url_path='set-enabled')
    def set_enabled(self, request, pk=None):
        obj = self.get_object()
        enabled = request.data.get('enabled')
        if not isinstance(enabled, bool):
            raise serializers.ValidationError({'enabled': 'Send true or false.'})
        if enabled == obj.is_enabled:
            return Response(self.get_serializer(obj).data)
        if enabled:
            problems = self.go_live_problems(obj)
            if problems:
                raise serializers.ValidationError({'problems': problems})
        obj.is_enabled = enabled
        fields = ['is_enabled', 'updated_at']
        if enabled:
            fields += self.on_enabled(obj, timezone.now()) or []
        obj.save(update_fields=fields)
        log_admin_action(request, f"{self.audit_name}_{'enable' if enabled else 'disable'}", obj,
                         metadata={'changes': {'is_enabled': [not enabled, enabled]}},
                         school_id=getattr(obj, 'school_id', None))
        return Response(self.get_serializer(obj).data)


class KuickpayBillerAdminViewSet(_EnableActionMixin, _AuditedWriteViewSet):
    queryset = KuickpayBiller.objects.all()
    serializer_class = KuickpayBillerWriteSerializer
    audit_name = 'kuickpay_biller'

    def go_live_problems(self, obj):
        return go_live.biller_problems(obj)


class KuickpayMappingAdminViewSet(_EnableActionMixin, _AuditedWriteViewSet):
    queryset = KuickpaySchoolMapping.objects.select_related('school', 'biller', 'settlement_account')
    serializer_class = KuickpayMappingWriteSerializer
    audit_name = 'kuickpay_mapping'
    http_method_names = ['get', 'post', 'patch']

    def go_live_problems(self, obj):
        return go_live.mapping_problems(obj)

    def on_enabled(self, obj, now):
        obj.enabled_at = now
        return ['enabled_at']

    @action(detail=True, methods=['get'], url_path='switch-preview')
    def switch_preview(self, request, pk=None):
        """How many of the school's current bills a biller switch would reissue or keep."""
        return Response(switch.preview(self.get_object().school_id))

    def perform_create(self, serializer):
        # One due day per school: a new mapping takes the one its paper vouchers already use, and a
        # day typed here is saved on the school too.
        attrs = serializer.validated_data
        typed = 'due_day' in attrs
        if not typed:
            attrs['due_day'] = due_day_for(attrs['school'])
        with transaction.atomic():
            super().perform_create(serializer)
            if typed:
                set_due_day(serializer.instance.school_id, serializer.instance.due_day)

    def after_update(self, serializer, obj, changes):
        if 'due_day' in changes:
            set_due_day(obj.school_id, obj.due_day)
        choice = serializer.switch_choice
        if choice is None:
            return {}
        if choice == switch.KEEP:
            kept = switch.preview(obj.school_id)['open_bills']
            return {'current_bills': choice, 'reissued': 0, 'kept': kept}
        try:
            reissued, kept = switch.reissue_untouched(obj.school_id, obj.biller)
        except ConsumerNumberError as exc:
            # Raising inside the view's transaction rolls the mapping change back too.
            raise serializers.ValidationError({'biller': str(exc)})
        return {'current_bills': choice, 'reissued': reissued, 'kept': kept}


class KuickpayBankAccountsView(APIView):
    """A school's own Bank accounts: the only ones KuickpaySchoolMapping.clean() accepts."""
    permission_classes = [IsAuthenticated, IsSuperAdmin]

    def get(self, request):
        school_id = request.query_params.get('school')
        if not (school_id or '').isdigit():
            return Response({'detail': 'school is required.'}, status=400)
        accounts = Account.objects.filter(
            school_id=int(school_id), account_type=Account.AccountType.BANK, is_active=True,
        ).order_by('name')
        return Response([{'id': a.id, 'name': a.name} for a in accounts])
