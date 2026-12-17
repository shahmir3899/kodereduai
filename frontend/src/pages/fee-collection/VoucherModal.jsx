import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { useMutation, useQuery } from '@tanstack/react-query'
import Modal from '../../components/ui/Modal'
import Button from '../../components/ui/Button'
import { financeApi } from '../../services/api'
import { withRetries } from './useBatchedMonthlyGeneration'
import VoucherCard from './VoucherCard'
import { accountLabel, isWallet, studentsPerPage } from './voucherSettings'
import { schoolToday } from '../../utils/schoolTime'

const pad = (n) => String(n).padStart(2, '0')
const isoDate = (d) => `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`

// The school's due day in the voucher month; when that day has already passed (printing late),
// a week from today instead, so a parent is never handed a voucher that is already overdue.
export function defaultDueDate(year, month, dueDay, today) {
  const usual = `${year}-${pad(month)}-${pad(Math.min(Number(dueDay) || 10, 28))}`
  if (usual >= today) return { date: usual, late: false, usual }
  const t = new Date(`${today}T00:00:00`)
  t.setDate(t.getDate() + 7)
  return { date: isoDate(t), late: true, usual }
}

const MONTHS = ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October', 'November', 'December']

/**
 * Print fee vouchers for the students on screen (or the selected rows). What prints on them is the
 * school's choice in Settings > Finance; here it is only summed up, so there is one place to change it.
 */
const PAUSED_REASONS = {
  manual_partial_payment: 'part of the fee was paid in cash',
  student_not_active: 'student is not active',
  stale_ledger: 'fee records need a refresh',
  no_member_rows: 'no fee records',
  allocation_invariant_violation: 'payment records need checking',
}

export default function VoucherModal({ open, onClose, month: startMonth, year: startYear, studentIds, scopeParams, scopeLabel, canEditSettings }) {
  // Starts on the page's month but can be changed here: after generating next month's fees the page
  // filter still shows this month, and schools print next month's vouchers before it begins.
  const [month, setMonth] = useState(startMonth)
  const [year, setYear] = useState(startYear)
  // null = not touched for this print, so the school's defaults apply.
  const [onlyUnpaidChoice, setOnlyUnpaid] = useState(null)
  const [copiesChoice, setCopies] = useState(null)
  const [error, setError] = useState('')
  const [dueDate, setDueDate] = useState('')
  const [preview, setPreview] = useState(null)
  // Students without a Kuickpay number get one before printing (a generation run may have stopped
  // before step 2): { total, remaining } while issuing, null otherwise.
  const [issuing, setIssuing] = useState(null)

  const { data: settings, isLoading: settingsLoading } = useQuery({
    queryKey: ['voucherSettings'],
    queryFn: () => financeApi.getVoucherSettings().then((r) => r.data),
    enabled: open,
  })

  const onlyUnpaid = onlyUnpaidChoice ?? settings?.default_only_unpaid ?? true
  const copies = copiesChoice ?? settings?.default_copies ?? 'both'
  const studentOnly = copies === 'student'

  const today = schoolToday()
  const due = settings ? defaultDueDate(year, month, settings.due_day, today) : null
  useEffect(() => {
    if (due) setDueDate(due.date)
  }, [settings?.due_day, year, month]) // eslint-disable-line react-hooks/exhaustive-deps

  const voucherParams = () => {
    const params = { month, year, only_unpaid: onlyUnpaid ? 1 : 0, ...scopeParams }
    if (studentIds) params.student_ids = studentIds.join(',')
    if (dueDate) params.due_date = dueDate
    return params
  }

  // Returns how many are still missing (normally 0). Each call issues one batch on the server.
  const issueMissingNumbers = async (missing) => {
    let remaining = missing
    setIssuing({ total: missing, remaining })
    try {
      while (remaining > 0) {
        const res = await withRetries(() => financeApi.issueVoucherNumbers(voucherParams()))
        const next = res.data.remaining
        if (!res.data.enabled || next >= remaining) { remaining = next; break } // no progress: stop, never loop
        remaining = next
        setIssuing({ total: missing, remaining })
      }
    } finally {
      setIssuing(null)
    }
    return remaining
  }

  const previewMutation = useMutation({
    mutationFn: async () => {
      let data = (await financeApi.previewFeeVouchers(voucherParams())).data
      if (data.kuickpay?.missing_numbers > 0) {
        await issueMissingNumbers(data.kuickpay.missing_numbers)
        data = (await financeApi.previewFeeVouchers(voucherParams())).data
      }
      return data
    },
    onSuccess: (data) => {
      if (!data.count) setError('No vouchers: nobody in this list owes anything for this month.')
      setPreview(data)
    },
    onError: () => setError('Could not load the preview.'),
  })

  const printMutation = useMutation({
    // Student copies only: two students per strip, half the paper of School + Student copies.
    mutationFn: async () => {
      const params = { ...voucherParams(), ...(studentOnly && { copies: 'student' }) }
      const missing = (await financeApi.previewFeeVouchers(params)).data.kuickpay?.missing_numbers || 0
      if (missing > 0) await issueMissingNumbers(missing)
      const res = await financeApi.downloadFeeVouchers(params)
      return { blob: res.data, count: Number(res.headers?.['x-voucher-count'] ?? -1) }
    },
    onSuccess: ({ blob, count }) => {
      if (count === 0) {
        setError('No vouchers: nobody in this list owes anything for this month.')
        return
      }
      const url = URL.createObjectURL(new Blob([blob], { type: 'application/pdf' }))
      const a = document.createElement('a')
      a.href = url
      a.download = `fee-vouchers-${year}-${String(month).padStart(2, '0')}${studentOnly ? '-student-copies' : ''}.pdf`
      document.body.appendChild(a)
      a.click()
      a.remove()
      setTimeout(() => URL.revokeObjectURL(url), 10000)
      onClose()
    },
    onError: () => setError('Could not create the vouchers. Please try again.'),
  })

  const count = studentIds ? studentIds.length : null
  const accounts = (settings?.voucher_bank_account_ids || []).map((id) => settings.bank_accounts?.find((b) => b.id === id)).filter(Boolean)
  const payLines = []
  if (settings?.kuickpay_enabled && settings.print_kuickpay !== false) payLines.push('Kuickpay number')
  accounts.forEach((a) => payLines.push(`${isWallet(a) ? '' : 'Bank transfer: '}${accountLabel(a)}${a.qr ? ', with QR code' : ''}`))
  if (accounts.length && settings.transfer_proof_number) payLines.push(`Transfer screenshots go to ${settings.transfer_proof_number}`)
  if (!payLines.length) payLines.push('Pay at the school accounts office')
  else if (settings?.print_office_line) payLines.push('"You can also pay at the office"')

  return (
    <Modal
      open={open}
      onClose={onClose}
      title="Print fee vouchers"
      size="3xl"
      footer={<div className="flex flex-wrap justify-end gap-2 sm:gap-3">
        <Button variant="secondary" onClick={onClose}>Cancel</Button>
        <Button
          variant="secondary"
          onClick={() => { setError(''); previewMutation.mutate() }}
          disabled={previewMutation.isPending || settingsLoading}
        >
          {previewMutation.isPending ? 'Loading…' : 'Preview'}
        </Button>
        <Button
          onClick={() => { setError(''); printMutation.mutate() }}
          disabled={printMutation.isPending || settingsLoading}
        >
          {printMutation.isPending ? 'Preparing PDF…' : 'Download PDF'}
        </Button>
      </div>}
    >
      <div className="space-y-4 text-sm">
        <div className="rounded-lg bg-gray-50 p-3 dark:bg-gray-800">
          <div className="mb-2 flex flex-wrap items-end gap-2">
            <label className="block">
              <span className="label">Month</span>
              <select className="input" aria-label="Voucher month" value={month}
                onChange={(e) => { setMonth(Number(e.target.value)); setPreview(null); setError('') }}>
                {MONTHS.map((m, i) => <option key={m} value={i + 1}>{m}</option>)}
              </select>
            </label>
            <label className="block">
              <span className="label">Year</span>
              <select className="input" aria-label="Voucher year" value={year}
                onChange={(e) => { setYear(Number(e.target.value)); setPreview(null); setError('') }}>
                {[startYear - 1, startYear, startYear + 1].map((y) => <option key={y} value={y}>{y}</option>)}
              </select>
            </label>
          </div>
          <p><span className="text-gray-500">Students:</span> <strong>{count !== null ? `${count} selected` : scopeLabel}</strong></p>
          <p className="mt-1 text-xs text-gray-500">
            The total includes all unpaid dues from earlier months.
          </p>
        </div>

        <label className="block max-w-xs">
          <span className="label">Due date on these vouchers</span>
          <input type="date" className="input" value={dueDate} min={today}
            onChange={(e) => { setDueDate(e.target.value); setPreview(null) }} />
        </label>
        {due?.late && (
          <p className="rounded bg-amber-50 p-2 text-xs text-amber-800">
            The school's due date for this month ({due.usual}) has passed, so these vouchers are due a week from today. Change it above if needed.
          </p>
        )}

        <label className="block max-w-md">
          <span className="label">Copies</span>
          <select className="input" value={copies} onChange={(e) => setCopies(e.target.value)}>
            <option value="both">School and student copies ({studentsPerPage(settings?.strips_per_page, false)} students per A4 page)</option>
            <option value="student">Student copies only ({studentsPerPage(settings?.strips_per_page, true)} students per A4 page)</option>
          </select>
        </label>

        <label className="flex items-center gap-2">
          <input type="checkbox" checked={onlyUnpaid} onChange={(e) => { setOnlyUnpaid(e.target.checked); setPreview(null) }} />
          Only students who still owe money
        </label>

        {settings && (
          <div className="border-t pt-4 dark:border-gray-700">
            <h3 className="mb-1 font-semibold">Printed on these vouchers</h3>
            {settings.bank_accounts ? (
              <ul className="list-disc space-y-0.5 pl-5 text-gray-600 dark:text-gray-300">
                {payLines.map((line) => <li key={line}>{line}</li>)}
                {settings.voucher_note && <li className="break-words">Note: {settings.voucher_note}</li>}
              </ul>
            ) : (
              <p className="text-xs text-gray-500">The ways to pay and the note are set by the school admin.</p>
            )}
            {canEditSettings && (
              <Link to="/settings?tab=finance" className="mt-2 inline-block text-sm font-medium text-primary-600 hover:underline">
                Change in Settings
              </Link>
            )}
          </div>
        )}

        {issuing && (
          <div className="rounded-lg border border-primary-200 bg-primary-50/50 p-3" aria-live="polite">
            <div className="flex items-baseline justify-between gap-2 text-sm">
              <span className="font-medium text-gray-900">Issuing Kuickpay numbers before printing</span>
              <span className="text-xs tabular-nums text-gray-600">{issuing.total - issuing.remaining} of {issuing.total}</span>
            </div>
            <div className="mt-2 h-2 overflow-hidden rounded-full bg-gray-100" role="progressbar"
              aria-valuenow={Math.round(((issuing.total - issuing.remaining) / issuing.total) * 100)} aria-valuemin={0} aria-valuemax={100}>
              <div className="h-full rounded-full bg-primary-600 transition-all duration-500"
                style={{ width: `${Math.max(4, ((issuing.total - issuing.remaining) / issuing.total) * 100)}%` }} />
            </div>
          </div>
        )}

        {preview?.kuickpay?.not_payable?.length > 0 && (
          <p className="text-xs text-amber-700">
            {preview.kuickpay.not_payable.length} voucher{preview.kuickpay.not_payable.length === 1 ? '' : 's'} will show no Kuickpay number because the bill is paused
            ({[...new Set(preview.kuickpay.not_payable.map((p) => PAUSED_REASONS[p.reason] || p.reason))].join('; ')}). Those parents pay at the bank or office.
          </p>
        )}

        {preview?.count > 0 && (
          <div className="rounded-lg bg-gray-100 p-3" aria-label="Voucher preview">
            <p className="mb-2 text-xs text-gray-600">
              Preview: {preview.count} voucher{preview.count === 1 ? '' : 's'}, {studentsPerPage(preview.strips_per_page, studentOnly)} students per A4 page. First ones shown{studentOnly ? '.' : '; the PDF also has a student copy of each.'}
            </p>
            <div className="grid gap-2 sm:grid-cols-2">
              {preview.vouchers.slice(0, 2).map((v) => (
                <VoucherCard key={v.student_id} v={v} data={preview} copyLabel={studentOnly ? 'STUDENT COPY' : 'SCHOOL COPY'} />
              ))}
            </div>
          </div>
        )}

        {error && <p className="text-sm text-red-600">{error}</p>}
      </div>
    </Modal>
  )
}
