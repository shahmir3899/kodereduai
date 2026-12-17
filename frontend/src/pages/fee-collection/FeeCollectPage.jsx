import { schoolNowDate, schoolToday } from '../../utils/schoolTime'
import { useState, useEffect, useMemo } from 'react'
import PageHeader from '../../components/ui/PageHeader'
import { useSearchParams } from 'react-router-dom'
import { useAuth } from '../../contexts/AuthContext'
import { useAcademicYear } from '../../contexts/AcademicYearContext'
import { useSessionClasses } from '../../hooks/useSessionClasses'
import { useFeeCollection } from './useFeeCollection'
import FeeFilters from './FeeFilters'
import { totalAfterPayment } from './feeUtils'
import FeeSummaryCards from './FeeSummaryCards'
import FeeTable from './FeeTable'
import BulkActionsBar from './BulkActionsBar'
import {
  PaymentModal, GenerateModal, CreateSingleFeeModal,
} from './FeeModals'
// jsPDF/autotable load on the export click, not when the page opens.
import { useToast } from '../../components/Toast'
import { useConfirmModal } from '../../components/ConfirmModal'
import {
  buildSessionClassOptions,
  getClassSelectorScope,
  resolveSessionClassId,
  resolveClassIdToMasterClassId,
} from '../../utils/classScope'
import Button from '../../components/ui/Button'
import VoucherModal from './VoucherModal'
import useResetStaleClassFilter from '../../hooks/useResetStaleClassFilter'
import { useDebounce } from '../../hooks/useDebounce'

export default function FeeCollectPage() {
  const { user, activeSchool, effectiveRole, isSchoolAdmin, isPrincipal, isSuperAdmin } = useAuth()
  const { activeAcademicYear } = useAcademicYear()
  const { showWarning } = useToast()
  // Finance manager is read-only in finance and a teacher may only update a single record
  // (FinanceRoleAccessPermission): bulk update/delete and delete are admin/principal only.
  const canManageFeeRecords = isSuperAdmin || isSchoolAdmin || isPrincipal
  const canWrite = canManageFeeRecords || effectiveRole === 'TEACHER'
  const isTeacher = effectiveRole === 'TEACHER'
  const now = schoolNowDate()
  const [searchParams] = useSearchParams()

  // Filter state — initialize from URL params if present
  const [month, setMonth] = useState(() => {
    const p = searchParams.get('month')
    return p ? parseInt(p) : now.getMonth() + 1
  })
  const [year, setYear] = useState(() => {
    const p = searchParams.get('year')
    return p ? parseInt(p) : now.getFullYear()
  })
  const [classFilter, setClassFilter] = useState(() => searchParams.get('class') || '')
  const [statusFilter, setStatusFilter] = useState(() => searchParams.get('status') || '')
  const [searchQuery, setSearchQuery] = useState('')
  const debouncedSearch = useDebounce(searchQuery, 300)
  const [feeTypeFilter, setFeeTypeFilter] = useState('MONTHLY')
  const [annualCategoryFilter, setAnnualCategoryFilter] = useState('')
  const [monthlyCategoryFilter, setMonthlyCategoryFilter] = useState('')
  const { sessionClasses, isLoading: sessionClassesLoading } = useSessionClasses(activeAcademicYear?.id)
  const classSelectorScope = getClassSelectorScope(activeAcademicYear?.id)
  const resolvedClassFilter = resolveClassIdToMasterClassId(classFilter, activeAcademicYear?.id, sessionClasses)
  const selectedSessionClassId = resolveSessionClassId(classFilter, activeAcademicYear?.id, sessionClasses)

  // Modal state
  const [showPaymentModal, setShowPaymentModal] = useState(null)
  const [showGenerateModal, setShowGenerateModal] = useState(false)
  const [showVoucherModal, setShowVoucherModal] = useState(false)
  const [showCreateFeeModal, setShowCreateFeeModal] = useState(false)

  // Form state
  const [paymentForm, setPaymentForm] = useState({
    amount_paid: '', payment_method: 'CASH', receipt_number: '', notes: '',
    payment_date: schoolToday(), account: ''
  })

  // Selection state
  const [selectedIds, setSelectedIds] = useState(new Set())

  // Inline editing state
  const [editingCell, setEditingCell] = useState(null)
  const [editValue, setEditValue] = useState('')

  // Confirm modal hook
  const { confirm, ConfirmModalRoot } = useConfirmModal()

  // Data hook
  const data = useFeeCollection({
    month, year, classFilter: resolvedClassFilter, statusFilter, searchQuery: debouncedSearch, feeTypeFilter,
    annualCategoryFilter,
    monthlyCategoryFilter,
    sessionClassId: selectedSessionClassId,
    academicYearId: activeAcademicYear?.id,
  })

  const classFilterOptions = useMemo(() => {
    if (!activeAcademicYear?.id) return data.classList
    if (!sessionClasses?.length) return []
    const allowedMasterClassIds = new Set((data.classList || []).map((c) => Number(c.id)))
    const scopedSessionClasses = sessionClasses.filter((sc) => {
      const masterClassId = Number(sc.class_obj)
      return allowedMasterClassIds.has(masterClassId)
    })
    return buildSessionClassOptions(scopedSessionClasses)
  }, [activeAcademicYear?.id, data.classList, sessionClasses])

  useResetStaleClassFilter(classFilter, setClassFilter, classFilterOptions, sessionClassesLoading)

  const selectedClassLabel = useMemo(() => {
    if (!classFilter) return 'All Classes'
    const option = classFilterOptions.find((c) => String(c.id) === String(classFilter))
    if (option?.label) return option.label
    const fallback = data.classList.find((c) => String(c.id) === String(classFilter))
    if (!fallback) return 'All Classes'
    return `${fallback.name}${fallback.section ? ` - ${fallback.section}` : ''}`
  }, [classFilter, classFilterOptions, data.classList])

  useEffect(() => {
    if (!isTeacher) return
    if (classFilter) return
    if (!classFilterOptions?.length) return
    setClassFilter(String(classFilterOptions[0].id))
  }, [isTeacher, classFilter, classFilterOptions])

  // Deep-link: auto-scroll to specific student from URL
  const urlStudentId = searchParams.get('student')
  useEffect(() => {
    if (urlStudentId && data.paymentList.length > 0) {
      // Find the student's payment and auto-open payment modal
      const payment = data.paymentList.find(p => String(p.student_id || p.student) === urlStudentId)
      if (payment && payment.status !== 'PAID' && payment.status !== 'ADVANCE') {
        const balance = Math.max(0, Number(payment.amount_due) - Number(payment.amount_paid))
        setShowPaymentModal(payment)
        setPaymentForm(f => ({ ...f, amount_paid: String(balance) }))
      }
    }
  }, [urlStudentId, data.paymentList])

  // --- Handlers ---

  const handleRecordPayment = (e) => {
    e.preventDefault()
    if (!paymentForm.account) {
      showWarning('Please select an account')
      return
    }
    const { receipt_number, notes, ...rest } = paymentForm
    const formData = {
      ...rest,
      amount_paid: totalAfterPayment(showPaymentModal, paymentForm.amount_paid),
      account: parseInt(paymentForm.account),
      // Left blank on a second instalment: keep the first one's receipt number and notes.
      ...(receipt_number.trim() && { receipt_number: receipt_number.trim() }),
      ...(notes.trim() && { notes: notes.trim() }),
    }
    data.paymentMutation.mutate({ id: showPaymentModal.id, data: formData }, {
      onSuccess: () => {
        setShowPaymentModal(null)
        setPaymentForm({ amount_paid: '', payment_method: 'CASH', receipt_number: '', notes: '', payment_date: schoolToday(), account: '' })
      },
    })
  }

  const handleInlineUpdate = (id, field, value) => {
    const parsedValue = parseFloat(value)
    if (isNaN(parsedValue) || parsedValue < 0) {
      setEditingCell(null)
      return
    }
    const payment = data.paymentList.find(p => p.id === id)

    // amount_due/previous_balance edits: direct override on fee record
    if (field === 'amount_due' || field === 'previous_balance') {
      data.paymentMutation.mutate({ id, data: { [field]: parsedValue } })
      setEditingCell(null)
      return
    }

    if (parsedValue > 0 && (!payment || !payment.account)) {
      setEditingCell(null)
      showWarning('Account required — opening payment form')
      if (payment) {
        const balance = Number(payment.amount_due) - Number(payment.amount_paid)
        handleOpenPayment(payment, balance)
      }
      return
    }
    const today = schoolToday()
    data.paymentMutation.mutate({ id, data: { [field]: parsedValue, payment_date: payment?.payment_date || today, ...(payment?.account && { account: payment.account }) } })
    setEditingCell(null)
  }

  const handleOpenPayment = (payment, balance) => {
    setShowPaymentModal(payment)
    setPaymentForm(f => ({ ...f, amount_paid: String(balance) }))
  }

  const handleToggleSelect = (id) => {
    setSelectedIds(prev => {
      const next = new Set(prev)
      if (next.has(id)) next.delete(id)
      else next.add(id)
      return next
    })
  }

  const handleToggleSelectAll = (checked) => {
    if (checked) setSelectedIds(new Set(data.paymentList.map(p => p.id)))
    else setSelectedIds(new Set())
  }

  const handleBulkUpdate = (amount, accountId, paymentMethod = 'CASH') => {
    const today = schoolToday()
    const records = [...selectedIds].map(id => ({
      id, amount_paid: amount,
      payment_date: today,
      payment_method: paymentMethod,
      ...(accountId && { account: accountId }),
    }))
    data.bulkUpdateMutation.mutate({ records }, {
      onSuccess: () => setSelectedIds(new Set()),
    })
  }

  const handlePayFull = (accountId, paymentMethod = 'CASH') => {
    data.bulkUpdateMutation.mutate(
      { pay_full: true, ids: [...selectedIds], account: accountId, payment_method: paymentMethod },
      { onSuccess: () => setSelectedIds(new Set()) },
    )
  }

  const handleBulkDelete = async () => {
    const ok = await confirm({ title: 'Delete Fees', message: `Delete ${selectedIds.size} selected fee records? This cannot be undone.` })
    if (ok) data.bulkDeleteMutation.mutate({ ids: [...selectedIds] }, {
      onSuccess: () => setSelectedIds(new Set()),
    })
  }

  const handleDeleteSingle = async (id) => {
    const ok = await confirm({ title: 'Delete Fee', message: 'Delete this fee record? This cannot be undone.' })
    if (ok) data.deleteFeePaymentMutation.mutate(id)
  }

  // Vouchers follow what is on screen: selected rows first, else the rows a search/status filter
  // left, else the whole class (sent as a class scope so a big class does not mean a huge URL).
  const voucherStudentIds = useMemo(() => {
    const idOf = (p) => p.student || p.student_id
    if (selectedIds.size > 0) {
      return [...new Set(data.paymentList.filter((p) => selectedIds.has(p.id)).map(idOf).filter(Boolean))]
    }
    if (searchQuery || statusFilter) {
      return [...new Set(data.paymentList.map(idOf).filter(Boolean))]
    }
    return null
  }, [selectedIds, data.paymentList, searchQuery, statusFilter])

  const voucherScopeParams = useMemo(() => ({
    ...(resolvedClassFilter && { class_id: resolvedClassFilter }),
    ...(selectedSessionClassId && { session_class_id: selectedSessionClassId }),
    ...(activeAcademicYear?.id && { academic_year: activeAcademicYear.id }),
  }), [resolvedClassFilter, selectedSessionClassId, activeAcademicYear?.id])

  const handleExportPDF = async () => {
    const { exportFeePDF } = await import('./feeExport')
    await exportFeePDF({
      paymentList: data.paymentList,
      month, year,
      schoolName: activeSchool?.name || user?.school_name,
      schoolLogo: activeSchool?.logo || activeSchool?.logo_url,
      schoolAddress: activeSchool?.address,
      schoolContact: [activeSchool?.contact_email, activeSchool?.contact_phone].filter(Boolean).join(' | '),
      selectedClassLabel,
      feeTypeFilter,
      statusFilter,
    })
  }

  return (
    <div>
      {/* Header */}
      <PageHeader title="Collect Payments" subtitle="Record student fee payments" className="mb-6" actions={<>
{canManageFeeRecords && (
            <>
              <Button
 onClick={() => {
 data.createFeePaymentMutation.reset()
 setShowCreateFeeModal(true)
 }}
 
 >
                Generate Single Fee Record
              </Button>
              <Button onClick={() => setShowGenerateModal(true)}>
                Generate Multiple Fee Records
              </Button>
            </>
          )}
          {/* Always rendered (disabled while empty): mounting it only after the records load shifted the
              right-aligned buttons to the left, so an early click on "Generate Single Fee Record" hit its neighbour. */}
          <Button
            variant="secondary"
            onClick={() => setShowVoucherModal(true)}
            disabled={data.paymentList.length === 0}
          >
            Print Vouchers
          </Button>
          <button
            onClick={handleExportPDF}
            disabled={data.paymentList.length === 0}
            className="px-4 py-2 bg-green-600 text-white rounded-lg hover:bg-green-700 text-sm whitespace-nowrap disabled:opacity-50 disabled:cursor-not-allowed disabled:hover:bg-green-600"
          >
            Export PDF
          </button>
</>} />

      {/* Sticky Toolbar: Filters (Export lives in the header with the other actions to free filter width) */}
      <div className="mb-4 rounded-xl border border-gray-200 bg-white/95 p-2 shadow-sm backdrop-blur supports-[backdrop-filter]:bg-white/80 sm:p-3 lg:sticky lg:top-0 lg:z-20">
        <div className="flex flex-col gap-3 xl:flex-row xl:items-end">
          <div className="min-w-0 flex-1">
          <FeeFilters
            month={month} setMonth={setMonth}
            year={year} setYear={setYear}
            classFilter={classFilter} setClassFilter={setClassFilter}
            statusFilter={statusFilter} setStatusFilter={setStatusFilter}
            searchQuery={searchQuery} setSearchQuery={setSearchQuery}
            feeTypeFilter={feeTypeFilter} setFeeTypeFilter={setFeeTypeFilter}
            annualCategoryFilter={annualCategoryFilter} setAnnualCategoryFilter={setAnnualCategoryFilter}
            monthlyCategoryFilter={monthlyCategoryFilter} setMonthlyCategoryFilter={setMonthlyCategoryFilter}
            annualCategories={data.annualCategories}
            monthlyCategories={data.monthlyCategories}
            classOptions={classFilterOptions}
            selectorScope={classSelectorScope}
            academicYearId={activeAcademicYear?.id}
            allowAllClasses={!isTeacher}
          />
          </div>
        </div>
      </div>

      <FeeSummaryCards 
        summaryData={data.filteredSummaryData} 
        onFilterUnpaid={() => setStatusFilter(statusFilter === 'UNPAID' ? '' : 'UNPAID')}
        onFilterPaid={() => setStatusFilter(statusFilter === 'PAID' ? '' : 'PAID')}
      />

      {showVoucherModal && (
        <VoucherModal
          open
          onClose={() => setShowVoucherModal(false)}
          month={month}
          year={year}
          studentIds={voucherStudentIds}
          scopeParams={voucherScopeParams}
          scopeLabel={selectedClassLabel}
          canEditSettings={canManageFeeRecords}
        />
      )}

      {/* Fee Table */}
      <FeeTable
        paymentList={data.paymentList}
        isLoading={data.isLoading}
        month={month} year={year}
        feeTypeFilter={feeTypeFilter}
        selectedIds={selectedIds}
        onToggleSelect={canManageFeeRecords ? handleToggleSelect : undefined}
        onToggleSelectAll={canManageFeeRecords ? handleToggleSelectAll : undefined}
        editingCell={editingCell} setEditingCell={canWrite ? setEditingCell : () => {}}
        editValue={editValue} setEditValue={setEditValue}
        onInlineUpdate={canWrite ? handleInlineUpdate : undefined}
        onRecordPayment={canWrite ? handleOpenPayment : undefined}
        onDelete={canManageFeeRecords ? handleDeleteSingle : undefined}
        canWrite={canWrite}
      />

      {/* Bulk Actions */}
      {canManageFeeRecords && (
        <BulkActionsBar
          selectedCount={selectedIds.size}
          onBulkUpdate={handleBulkUpdate}
          onPayFull={handlePayFull}
          onBulkDelete={handleBulkDelete}
          isPending={data.bulkUpdateMutation.isPending || data.bulkDeleteMutation.isPending}
          accountsList={data.accountsList}
          showWarning={showWarning}
        />
      )}

      {/* Modals */}
      <PaymentModal
        payment={showPaymentModal}
        form={paymentForm} setForm={setPaymentForm}
        onSubmit={handleRecordPayment}
        onClose={() => setShowPaymentModal(null)}
        isPending={data.paymentMutation.isPending}
        error={data.paymentMutation.isError ? data.paymentMutation.error : null}
        accountsList={data.accountsList}
      />

      <GenerateModal
        show={showGenerateModal}
        onClose={() => setShowGenerateModal(false)}
        month={month} year={year}
        classList={data.classList}
        mutation={data.generateMutation}
        annualMutation={data.generateAnnualMutation}
        academicYearId={activeAcademicYear?.id}
        annualCategories={data.annualCategories}
        monthlyCategories={data.monthlyCategories}
        isTeacher={isTeacher}
        onMonthlyDone={({ month: m, year: y }) => { setMonth(m); setYear(y) }}
        onPrintVouchers={() => setShowVoucherModal(true)}
      />

      <CreateSingleFeeModal
        show={showCreateFeeModal}
        onClose={() => {
          setShowCreateFeeModal(false)
          data.createFeePaymentMutation.reset()
        }}
        onSubmit={(payload) => {
          data.createFeePaymentMutation.mutate(payload, {
            onSuccess: () => {
              window.setTimeout(() => {
                setShowCreateFeeModal(false)
                data.createFeePaymentMutation.reset()
              }, 1200)
            },
          })
        }}
        isPending={data.createFeePaymentMutation.isPending}
        error={data.createFeePaymentMutation.isError ? data.createFeePaymentMutation.error : null}
        isSuccess={data.createFeePaymentMutation.isSuccess}
        classList={data.classList}
        activeSchoolId={activeSchool?.id}
        academicYearId={activeAcademicYear?.id}
        accountsList={data.accountsList}
      />

      <ConfirmModalRoot />
    </div>
  )
}
