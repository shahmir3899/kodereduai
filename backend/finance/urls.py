"""
URL configuration for finance app.
"""

from django.urls import path, include
from rest_framework.routers import DefaultRouter

from .kuickpay.platform import KuickpayPlatformStatusView
from .kuickpay.platform_admin import (
    KuickpayBankAccountsView, KuickpayBillerAdminViewSet, KuickpayMappingAdminViewSet,
)
from .views import (
    AccountViewSet, TransferViewSet,
    FeeStructureViewSet, FeePaymentViewSet,
    ExpenseCategoryViewSet, IncomeCategoryViewSet, AnnualFeeCategoryViewSet, MonthlyFeeCategoryViewSet,
    ExpenseViewSet, OtherIncomeViewSet,
    FinanceReportsView, FinanceAIChatView,
    FeePredictorView,
    DiscountViewSet, ScholarshipViewSet, StudentDiscountViewSet, StudentFeeEnrollmentViewSet,
    PaymentGatewayConfigViewSet, OnlinePaymentViewSet,
    FeeBreakdownView, FeeVoucherSettingsView, VoucherSampleView, VoucherQRView,
    JazzCashCallbackView, EasypaisaCallbackView, PaymentStatusView,
)

# Super-admin Kuickpay setup (write side of the platform admin tab); kept off the main router
# so it never shows up among the school-scoped finance endpoints.
kuickpay_admin_router = DefaultRouter()
kuickpay_admin_router.register(r'billers', KuickpayBillerAdminViewSet, basename='kuickpay-admin-biller')
kuickpay_admin_router.register(r'mappings', KuickpayMappingAdminViewSet, basename='kuickpay-admin-mapping')

router = DefaultRouter()
router.register(r'accounts', AccountViewSet, basename='account')
router.register(r'transfers', TransferViewSet, basename='transfer')
router.register(r'fee-structures', FeeStructureViewSet, basename='fee-structure')
router.register(r'fee-payments', FeePaymentViewSet, basename='fee-payment')
router.register(r'expense-categories', ExpenseCategoryViewSet, basename='expense-category')
router.register(r'income-categories', IncomeCategoryViewSet, basename='income-category')
router.register(r'annual-categories', AnnualFeeCategoryViewSet, basename='annual-category')
router.register(r'monthly-categories', MonthlyFeeCategoryViewSet, basename='monthly-category')
router.register(r'expenses', ExpenseViewSet, basename='expense')
router.register(r'other-income', OtherIncomeViewSet, basename='other-income')
router.register(r'discounts', DiscountViewSet, basename='discount')
router.register(r'scholarships', ScholarshipViewSet, basename='scholarship')
router.register(r'student-discounts', StudentDiscountViewSet, basename='student-discount')
router.register(r'fee-enrollments', StudentFeeEnrollmentViewSet, basename='fee-enrollment')
router.register(r'gateway-config', PaymentGatewayConfigViewSet, basename='gateway-config')
router.register(r'online-payments', OnlinePaymentViewSet, basename='online-payment')

urlpatterns = [
    path('kuickpay-status/', KuickpayPlatformStatusView.as_view(), name='kuickpay-platform-status'),
    path('kuickpay-admin/bank-accounts/', KuickpayBankAccountsView.as_view(), name='kuickpay-admin-bank-accounts'),
    path('kuickpay-admin/', include(kuickpay_admin_router.urls)),
    path('reports/', FinanceReportsView.as_view(), name='finance-reports'),
    path('ai-chat/', FinanceAIChatView.as_view(), name='finance-ai-chat'),
    path('fee-predictor/', FeePredictorView.as_view(), name='fee-predictor'),
    path('voucher-settings/', FeeVoucherSettingsView.as_view(), name='voucher-settings'),
    path('voucher-settings/sample/', VoucherSampleView.as_view(), name='voucher-sample'),
    path('voucher-settings/qr/', VoucherQRView.as_view(), name='voucher-qr'),
    path('fee-breakdown/<int:student_id>/', FeeBreakdownView.as_view(), name='fee-breakdown'),
    # Payment gateway callbacks (public — no auth, verified by signature)
    path('callbacks/jazzcash/', JazzCashCallbackView.as_view(), name='jazzcash-callback'),
    path('callbacks/easypaisa/', EasypaisaCallbackView.as_view(), name='easypaisa-callback'),

    # Payment status check
    path('payment-status/<str:order_id>/', PaymentStatusView.as_view(), name='payment-status'),

    path('', include(router.urls)),
]
