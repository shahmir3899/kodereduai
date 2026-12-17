import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { financeApi } from '../../services/api'
import { useConfirmModal } from '../../components/ConfirmModal'
import { BillerFormModal, EnableControl, MappingFormModal } from './KuickpayForms'
import { RecordCard, CardGrid } from '../../components/cards'
import { QueryError } from './adminShared'

const fmt = (v) => (v ? new Date(v).toLocaleString() : '—')

function Pill({ ok, yes = 'Yes', no = 'No' }) {
  return (
    <span className={`px-2 py-0.5 rounded-full text-xs font-medium ${ok ? 'bg-green-100 text-green-700' : 'bg-gray-100 text-gray-600'}`}>
      {ok ? yes : no}
    </span>
  )
}

// One word per school for whether its parents can pay by Kuickpay, else what is in the way (the server decides).
const STATUS = {
  LIVE: ['Live', 'bg-green-100 text-green-700'],
  SCHOOL_OFF: ['School off', 'bg-gray-100 text-gray-600'],
  BILLER_OFF: ['Biller off', 'bg-amber-100 text-amber-800'],
  SERVER_OFF: ['Server off', 'bg-amber-100 text-amber-800'],
  DETAILS_MISSING: ['Details missing', 'bg-red-100 text-red-700'],
}

function SchoolStatus({ status }) {
  const [label, tone] = STATUS[status] || [status || 'Unknown', 'bg-gray-100 text-gray-600']
  return <span className={`px-2 py-0.5 rounded-full text-xs font-medium ${tone}`}>{label}</span>
}

function Table({ head, rows, empty }) {
  if (!rows.length) return <p className="text-sm text-gray-500">{empty}</p>
  return (
    <div className="overflow-x-auto">
      <table className="min-w-full text-sm">
        <thead>
          <tr className="text-left text-gray-500 border-b">{head.map((h) => <th key={h} className="py-2 pr-4 font-medium">{h}</th>)}</tr>
        </thead>
        <tbody>
          {rows.map((r, i) => (
            <tr key={i} className="border-b last:border-0">{r.map((c, j) => <td key={j} className="py-2 pr-4 whitespace-nowrap">{c}</td>)}</tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

// Setup lists: cards on phones, the table from sm up.
function ResponsiveList({ cards, table }) {
  return (
    <>
      <div className="sm:hidden">{cards}</div>
      <div className="hidden sm:block">{table}</div>
    </>
  )
}

function RowActions({ children }) {
  return <div className="flex items-center gap-3">{children}</div>
}

function EditButton({ onClick }) {
  return <button type="button" className="text-primary-600 hover:underline text-sm font-medium" onClick={onClick}>Edit</button>
}

function CardHeader({ title, action, onAction }) {
  return (
    <div className="flex items-center justify-between gap-3 mb-3">
      <h2 className="text-lg font-semibold text-gray-900">{title}</h2>
      <button type="button" className="btn btn-primary text-sm" onClick={onAction}>{action}</button>
    </div>
  )
}

// Billers and mappings are added, edited and switched on/off here; switching on runs server-side go-live checks.
export default function KuickpayTab() {
  const { confirm, ConfirmModalRoot } = useConfirmModal()
  // undefined = closed, null = new, object = editing
  const [billerForm, setBillerForm] = useState(undefined)
  const [mappingForm, setMappingForm] = useState(undefined)
  const statusQuery = useQuery({
    queryKey: ['kuickpayPlatformStatus'],
    queryFn: () => financeApi.getKuickpayStatus(),
    refetchInterval: 60 * 1000,
  })
  const { data, isLoading, isError } = statusQuery
  if (isLoading) return <p className="text-sm text-gray-500">Loading…</p>
  if (isError || !data?.data) return <QueryError query={statusQuery} what="Kuickpay status" />

  const { settings, endpoints, billers, mappings, summary, recent_transactions: txns, recent_callbacks: logs } = data.data
  const schemes = data.data.check_digit_schemes ?? ['NONE']
  const billerOff = (m) => !billers.find((b) => b.id === m.biller_id)?.is_enabled
  const mappingsEmpty = billers.length ? 'No schools mapped yet.' : 'Add a biller first, then map schools to it.'
  const stats = [
    ['Last request from Kuickpay', fmt(summary.last_request_at)],
    ['Failed logins', summary.failed_logins],
    ['Suspended bills', summary.suspended_bills],
    ['Payments needing attention', summary.transactions_needing_attention],
    ['Urgent payments', summary.urgent_transactions],
  ]

  return (
    <div className="space-y-6">
      <div className="card">
        <h2 className="text-lg font-semibold text-gray-900 mb-3">Connection</h2>
        <div className="flex flex-wrap gap-x-6 gap-y-2 text-sm">
          <span>Integration enabled: <Pill ok={settings.enabled} /></span>
          <span>Credentials set: <Pill ok={settings.credentials_set} /></span>
          <span>Amount unit: <strong>{settings.amount_unit || 'not set (payments refused)'}</strong></span>
          <span>Time zone: <strong>{settings.timezone}</strong></span>
          <span>HTTPS required: <Pill ok={settings.require_https} /></span>
        </div>
        <p className="text-xs text-gray-500 mt-3">URLs for Kuickpay: {endpoints.join(' and ')}. Credentials are never shown; change them in Render.</p>
      </div>

      <div className="grid grid-cols-2 md:grid-cols-5 gap-3">
        {stats.map(([label, value]) => (
          <div key={label} className="card"><p className="text-xs text-gray-500">{label}</p><p className="text-lg font-bold text-gray-900">{value}</p></div>
        ))}
      </div>

      <div className="card">
        <CardHeader title="Billers" action="Add biller" onAction={() => setBillerForm(null)} />
        <ResponsiveList
          cards={billers.length ? (
            <CardGrid>
              {billers.map((b) => (
                <RecordCard
                  key={b.id}
                  title={b.name}
                  meta={`Prefix ${b.prefix} · ${b.mode}`}
                  status={<Pill ok={b.is_enabled} yes="Enabled" no="Not enabled" />}
                  fields={[
                    { label: 'Length', value: b.consumer_number_length ?? 'not set' },
                    { label: 'Schools', value: b.schools },
                    { label: 'Open bills', value: b.open_bills },
                  ]}
                  actions={[{ label: 'Edit', tone: 'info', onClick: () => setBillerForm(b) }]}
                >
                  <EnableControl kind="biller" item={b} confirm={confirm} schoolCount={b.schools} />
                </RecordCard>
              ))}
            </CardGrid>
          ) : <p className="text-sm text-gray-500">No billers yet.</p>}
          table={(
            <Table
              empty="No billers yet."
              head={['Name', 'Prefix', 'Mode', 'Length', 'Schools', 'Open bills', 'Enabled', '']}
              rows={billers.map((b) => [b.name, b.prefix, b.mode, b.consumer_number_length ?? 'not set', b.schools, b.open_bills, <Pill key={b.id} ok={b.is_enabled} />, <RowActions key={`e${b.id}`}><EditButton onClick={() => setBillerForm(b)} /><EnableControl kind="biller" item={b} confirm={confirm} schoolCount={b.schools} /></RowActions>])}
            />
          )}
        />
        <p className="text-xs text-gray-500 mt-3">Enabling a Production biller first checks the server is ready (integration on, credentials and amount unit set, HTTPS required).</p>
      </div>

      <div className="card">
        <CardHeader title="School mappings" action="Add mapping" onAction={() => setMappingForm(null)} />
        <ResponsiveList
          cards={mappings.length ? (
            <CardGrid>
              {mappings.map((m) => (
                <RecordCard
                  key={m.id}
                  title={m.school}
                  meta={m.biller}
                  status={<SchoolStatus status={m.status} />}
                  fields={[
                    { label: 'Account for Kuickpay money', value: m.settlement_account },
                    { label: 'Due day', value: m.due_day },
                  ]}
                  actions={[{ label: 'Edit', tone: 'info', onClick: () => setMappingForm(m) }]}
                >
                  <EnableControl kind="mapping" item={m} confirm={confirm} billerOff={billerOff(m)} />
                </RecordCard>
              ))}
            </CardGrid>
          ) : <p className="text-sm text-gray-500">{mappingsEmpty}</p>}
          table={(
            <Table
              empty={mappingsEmpty}
              head={['School', 'Status', 'Biller', 'Account for Kuickpay money', 'Due day', '']}
              rows={mappings.map((m) => [m.school, <SchoolStatus key={m.id} status={m.status} />, m.biller, m.settlement_account, m.due_day, <RowActions key={`e${m.id}`}><EditButton onClick={() => setMappingForm(m)} /><EnableControl kind="mapping" item={m} confirm={confirm} billerOff={billerOff(m)} /></RowActions>])}
            />
          )}
        />
        <p className="text-xs text-gray-500 mt-3">A school can go live once it has a contact email (up to 30 characters) and a phone starting 92 or 03. Its biller must be enabled too. "Details missing" means the contact or the account for Kuickpay money still needs fixing.</p>
      </div>

      <div className="card">
        <h2 className="text-lg font-semibold text-gray-900 mb-3">Recent payments</h2>
        <Table
          empty="No payments received yet."
          head={['Received', 'Consumer no.', 'Auth ID', 'Amount', 'Status', 'Reason']}
          rows={txns.map((t) => [fmt(t.received_at), t.consumer_number, t.tran_auth_id, t.amount, t.urgent ? `${t.status} (urgent)` : t.status, t.reason || '—'])}
        />
      </div>

      <div className="card">
        <h2 className="text-lg font-semibold text-gray-900 mb-3">Recent requests from Kuickpay</h2>
        <Table
          empty="No requests received yet."
          head={['Received', 'Endpoint', 'Login', 'Consumer no.', 'Result', 'HTTP', 'ms']}
          rows={logs.map((c) => [fmt(c.received_at), c.endpoint, <Pill key={c.id} ok={c.auth_ok} yes="OK" no="Failed" />, c.consumer_number || '—', c.result_code || '—', c.http_status ?? '—', c.latency_ms ?? '—'])}
        />
      </div>

      {billerForm !== undefined && (
        <BillerFormModal
          key={billerForm?.id ?? 'new'}
          biller={billerForm}
          schemes={schemes}
          confirm={confirm}
          onClose={() => setBillerForm(undefined)}
          onAddNew={() => setBillerForm(null)}
        />
      )}
      {mappingForm !== undefined && (
        <MappingFormModal
          mapping={mappingForm}
          billers={billers}
          mappedSchoolIds={new Set(mappings.map((m) => m.school_id))}
          confirm={confirm}
          onClose={() => setMappingForm(undefined)}
        />
      )}
      <ConfirmModalRoot />
    </div>
  )
}
