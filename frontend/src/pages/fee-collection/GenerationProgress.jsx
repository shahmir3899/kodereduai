// Live progress for page-driven monthly generation (useBatchedMonthlyGeneration):
// step 1 fee records, step 2 Kuickpay numbers, then a summary.

const pct = (done, total) => (total > 0 ? Math.min(100, Math.round((done / total) * 100)) : 0)

function StepIcon({ status, number }) {
  if (status === 'done') {
    return (
      <span className="flex h-7 w-7 items-center justify-center rounded-full bg-green-500 text-white shadow-sm">
        <svg className="h-4 w-4" fill="none" viewBox="0 0 24 24" stroke="currentColor"><path strokeLinecap="round" strokeLinejoin="round" strokeWidth={3} d="M5 13l4 4L19 7" /></svg>
      </span>
    )
  }
  if (status === 'active') {
    return (
      <span className="relative flex h-7 w-7 items-center justify-center">
        <span className="absolute inset-0 animate-ping rounded-full bg-primary-300 opacity-60" />
        <span className="relative flex h-7 w-7 items-center justify-center rounded-full bg-primary-600 text-xs font-bold text-white">{number}</span>
      </span>
    )
  }
  if (status === 'error') {
    return <span className="flex h-7 w-7 items-center justify-center rounded-full bg-red-500 text-sm font-bold text-white">!</span>
  }
  return <span className="flex h-7 w-7 items-center justify-center rounded-full bg-gray-200 text-xs font-bold text-gray-500">{number}</span>
}

function Bar({ done, total, status }) {
  const value = status === 'done' ? 100 : pct(done, total)
  const tone = status === 'error' ? 'bg-red-500' : status === 'done' ? 'bg-green-500' : 'bg-primary-600'
  return (
    <div className="h-2.5 w-full overflow-hidden rounded-full bg-gray-100" role="progressbar" aria-valuenow={value} aria-valuemin={0} aria-valuemax={100}>
      <div className={`relative h-full rounded-full transition-all duration-500 ease-out ${tone}`} style={{ width: `${Math.max(value, status === 'active' ? 4 : 0)}%` }}>
        {status === 'active' && (
          <div className="absolute inset-0 animate-pulse bg-gradient-to-r from-transparent via-white/40 to-transparent" />
        )}
      </div>
    </div>
  )
}

function Step({ number, title, status, done, total, unit, note }) {
  return (
    <div className={`rounded-xl border p-3 sm:p-4 transition-colors ${status === 'active' ? 'border-primary-200 bg-primary-50/40' : 'border-gray-200 bg-white'}`}>
      <div className="flex items-center gap-3">
        <StepIcon status={status} number={number} />
        <div className="min-w-0 flex-1">
          <div className="flex items-baseline justify-between gap-2">
            <p className={`text-sm font-semibold ${status === 'pending' ? 'text-gray-400' : 'text-gray-900'}`}>{title}</p>
            {total > 0 && status !== 'pending' && (
              <p className="shrink-0 text-xs tabular-nums text-gray-600">
                <span className="font-semibold text-gray-900">{done}</span> of {total} {unit}
                <span className="ml-1.5 text-gray-400">{status === 'done' ? 100 : pct(done, total)}%</span>
              </p>
            )}
          </div>
          {note && <p className="text-xs text-gray-500 mt-0.5">{note}</p>}
        </div>
      </div>
      {status !== 'pending' && total > 0 && <div className="mt-3"><Bar done={done} total={total} status={status} /></div>}
    </div>
  )
}

function Chip({ label, value, tone = 'gray' }) {
  if (!value) return null
  const tones = {
    green: 'bg-green-50 text-green-800 ring-green-200',
    blue: 'bg-primary-50 text-primary-800 ring-primary-200',
    amber: 'bg-amber-50 text-amber-800 ring-amber-200',
    red: 'bg-red-50 text-red-700 ring-red-200',
    gray: 'bg-gray-50 text-gray-700 ring-gray-200',
  }
  return (
    <span className={`inline-flex items-center gap-1 rounded-full px-2.5 py-1 text-xs ring-1 ${tones[tone]}`}>
      <span className="font-semibold tabular-nums">{value}</span> {label}
    </span>
  )
}

export default function GenerationProgress({ progress, onRetry, onClose, onPrintVouchers, printLabel }) {
  if (!progress || progress.phase === 'idle') return null
  const { phase, fees, bills, result, billCounts, error } = progress
  const failedAt = phase === 'error' ? progress.failedStep : null

  const feeStatus = phase === 'fees' ? 'active' : failedAt === 'fees' ? 'error' : 'done'
  const billsOff = bills.enabled === false
  const billStatus = phase === 'bills' ? 'active'
    : failedAt === 'bills' ? 'error'
      : phase === 'done' ? 'done'
        : 'pending'
  const skippedBills = Object.entries(billCounts).filter(([k]) => k.startsWith('skipped')).reduce((n, [, v]) => n + v, 0)

  return (
    <div className="mt-4 space-y-3" aria-live="polite">
      {!progress.issueOnly && (
        <Step number={1} title="Creating fee records" status={feeStatus} done={fees.done} total={fees.total} unit="students" />
      )}
      {!billsOff && (
        <Step number={2} title="Issuing Kuickpay numbers" status={billStatus} done={bills.done} total={bills.total} unit="students"
          note={billStatus === 'active' ? 'Each student gets this month\'s number for the voucher.' : null} />
      )}

      {(phase === 'fees' || phase === 'bills') && (
        <p className="flex items-center gap-2 text-xs text-gray-500">
          <span className="inline-block h-3 w-3 animate-spin rounded-full border-2 border-primary-500 border-t-transparent" />
          Keep this page open until it finishes.
        </p>
      )}

      {phase === 'error' && (
        <div className="rounded-xl border border-red-200 bg-red-50 p-3 text-sm text-red-700">
          <p className="font-medium">Stopped at {failedAt === 'bills' ? 'Kuickpay numbers' : 'fee records'}.</p>
          <p className="mt-0.5 text-xs">{error?.response?.data?.detail || 'The server did not answer.'} Everything done so far is saved.</p>
          <button type="button" onClick={onRetry} className="mt-2 rounded-lg bg-red-600 px-3 py-1.5 text-xs font-semibold text-white hover:bg-red-700">
            Retry from here
          </button>
        </div>
      )}

      {phase === 'done' && (
        <div className="rounded-xl border border-green-200 bg-gradient-to-br from-green-50 to-white p-4">
          <p className="text-sm font-semibold text-green-800">All done</p>
          <div className="mt-2 flex flex-wrap gap-2">
            <Chip label="fee records created" value={result.created} tone="green" />
            <Chip label="updated" value={result.updated} tone="blue" />
            <Chip label="recreated" value={result.deleted_recreated} tone="blue" />
            <Chip label="already there" value={result.skipped} />
            <Chip label="protected, left unchanged" value={result.protected_conflict} tone="amber" />
            <Chip label="no fee structure" value={result.no_fee_structure} tone="amber" />
            <Chip label="not enrolled in optional fee" value={result.not_enrolled} />
          </div>
          {!billsOff && (
            <div className="mt-2 flex flex-wrap gap-2">
              <Chip label="Kuickpay numbers issued" value={billCounts.created} tone="green" />
              <Chip label="already had a number" value={billCounts.unchanged} />
              <Chip label="skipped" value={skippedBills} tone="amber" />
              <Chip label="failed" value={billCounts.error} tone="red" />
            </div>
          )}
          <div className="mt-3 flex flex-wrap gap-2">
            {onPrintVouchers && (
              <button type="button" onClick={onPrintVouchers} className="rounded-lg border border-green-600 bg-white px-4 py-1.5 text-sm font-semibold text-green-700 hover:bg-green-50">
                Print vouchers for {printLabel}
              </button>
            )}
            {onClose && (
              <button type="button" onClick={onClose} className="rounded-lg bg-green-600 px-4 py-1.5 text-sm font-semibold text-white hover:bg-green-700">
                Close
              </button>
            )}
          </div>
        </div>
      )}
    </div>
  )
}
