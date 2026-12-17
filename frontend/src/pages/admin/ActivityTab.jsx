import { useQuery } from '@tanstack/react-query'
import { activityLogApi } from '../../services/api'
import Pagination from '../../components/Pagination'
import { RecordCard, CardGrid, ViewToggle } from '../../components/cards'
import { useViewPreference } from '../../hooks/useViewPreference'
import {
  ADMIN_PAGE_SIZE, countOf, Empty, ExportCsvButton, listOf, QueryError, TabHeader, TableSkeleton, TH, useListState,
} from './adminShared'

const ACTION_META = {
  activate: { label: 'Activated', color: 'bg-green-500' },
  bulk_activate: { label: 'Bulk Activated', color: 'bg-green-500' },
  deactivate: { label: 'Deactivated', color: 'bg-red-500' },
  bulk_deactivate: { label: 'Bulk Deactivated', color: 'bg-red-500' },
  delete: { label: 'Deleted', color: 'bg-red-500' },
  bulk_reassign_org: { label: 'Reassigned Organization', color: 'bg-purple-500' },
  reset_password_set: { label: 'Password Reset', color: 'bg-blue-500' },
  voucher_settings_update: { label: 'Voucher settings changed', color: 'bg-blue-500' },
  reset_password_email: { label: 'Reset Email Sent', color: 'bg-blue-500' },
}

// What a logged change looks like to a person; settings not named here show their own name.
const SETTING_LABEL = {
  due_day: 'Due day', voucher_bank_account_ids: 'Accounts printed', transfer_proof_number: 'Number for transfer screenshots', voucher_note: 'Note',
  print_kuickpay: 'Kuickpay number printed', print_office_line: 'Pay at the office line',
  default_copies: 'Copies', default_only_unpaid: 'Only unpaid students',
  'voucher_show.logo': 'Logo', 'voucher_show.contact': 'Phone and address', 'voucher_show.parent_name': 'Father/guardian name',
  'voucher_show.discount': 'Discount line', 'voucher_show.signature': 'Signature or stamp',
  voucher_stamp: 'Signature or stamp type', stamp_name: 'Name on the stamp',
}
const shown = (v) => (v === true ? 'on' : v === false ? 'off' : v === null || v === undefined || v === '' ? 'none' : String(v))

// Only { setting: [old, new] } logs are listed; a few older actions keep another shape under `changes`.
function changeLines(entry) {
  const changes = entry.metadata?.changes
  if (!changes || typeof changes !== 'object' || Array.isArray(changes)) return []
  return Object.entries(changes)
    .filter(([, v]) => Array.isArray(v) && v.length === 2 && v.every((x) => x === null || typeof x !== 'object'))
    .map(([key, [from, to]]) => `${SETTING_LABEL[key] || key.replace(/_/g, ' ')}: ${shown(from)} → ${shown(to)}`)
}

function Changes({ entry }) {
  const lines = changeLines(entry)
  if (!lines.length) return null
  return <ul className="mt-1 text-xs text-gray-500">{lines.map((line) => <li key={line} className="break-words">{line}</li>)}</ul>
}

const actionLabel = (action) => (ACTION_META[action]?.label || action.replace(/_/g, ' '))

const CSV_COLUMNS = [
  ['When', (e) => e.created_at], ['Action', (e) => actionLabel(e.action)], ['Target type', (e) => e.target_type],
  ['Target', (e) => e.target_repr], ['Admin', (e) => e.actor_username || 'system'],
  ['Changes', (e) => changeLines(e).join('; ')],
]

function ActionBadge({ action }) {
  const color = ACTION_META[action]?.color || 'bg-gray-400'
  return (
    <span className="inline-flex items-center gap-1.5">
      <span className={`w-2 h-2 rounded-full shrink-0 ${color}`} />
      {actionLabel(action)}
    </span>
  )
}

export default function ActivityTab() {
  const list = useListState()
  const [view, setView] = useViewPreference('admin-activity-log')
  const query = useQuery({ queryKey: ['adminActivityLog', list.params], queryFn: () => activityLogApi.getAll(list.params) })
  const entries = listOf(query.data)
  const count = countOf(query.data)

  return (
    <div className="card">
      <TabHeader title="Activity Log">
        <ViewToggle view={view} onChange={setView} />
        <ExportCsvButton filename="admin-activity" columns={CSV_COLUMNS}
          fetchPage={(p) => activityLogApi.getAll({ ...list.filters, ...p })} />
      </TabHeader>

      <input type="text" className="input mb-4" placeholder="Search by action, target, or admin username..."
        value={list.search} onChange={(e) => list.setSearch(e.target.value)} />

      {query.isLoading ? (
        <TableSkeleton />
      ) : query.isError ? (
        <QueryError query={query} what="the activity log" />
      ) : entries.length === 0 ? (
        <Empty text={list.debouncedSearch ? `No activity matches "${list.debouncedSearch}".` : 'No admin actions recorded yet.'} />
      ) : (
        <>
          {view === 'cards' ? (
            <CardGrid>
              {entries.map((entry) => (
                <RecordCard
                  key={entry.id}
                  title={<ActionBadge action={entry.action} />}
                  meta={entry.target_type}
                  fields={[
                    { label: 'Target', value: entry.target_repr },
                    { label: 'Admin', value: entry.actor_username || 'system' },
                    { label: 'When', value: new Date(entry.created_at).toLocaleString() },
                  ]}
                >
                  <Changes entry={entry} />
                </RecordCard>
              ))}
            </CardGrid>
          ) : (
            <div className="overflow-x-auto">
              <table className="min-w-full divide-y divide-gray-200">
                <thead className="bg-gray-50">
                  <tr><TH>Action</TH><TH>Target</TH><TH>Admin</TH><TH>When</TH></tr>
                </thead>
                <tbody className="divide-y divide-gray-100">
                  {entries.map((entry) => (
                    <tr key={entry.id} className="hover:bg-gray-50">
                      <td className="px-4 py-3 text-sm font-medium text-gray-900"><ActionBadge action={entry.action} /></td>
                      <td className="px-4 py-3 text-sm text-gray-500">
                        <span className="text-gray-700">{entry.target_type}</span> — {entry.target_repr}
                        <Changes entry={entry} />
                      </td>
                      <td className="px-4 py-3 text-sm text-gray-500">{entry.actor_username || 'system'}</td>
                      <td className="px-4 py-3 text-sm text-gray-500">{new Date(entry.created_at).toLocaleString()}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
          <Pagination page={list.page} totalPages={Math.ceil(count / ADMIN_PAGE_SIZE)} totalCount={count}
            onPageChange={list.setPage} itemLabel="entries" />
        </>
      )}
    </div>
  )
}
