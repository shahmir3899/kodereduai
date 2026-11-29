// Pieces shared by the Platform Administration tabs (pages/admin/*Tab.jsx).
import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { TONE } from '../../components/ui/statusTones'
import { schoolsApi, usersApi, organizationsApi } from '../../services/api'
import { useToast } from '../../components/Toast'
import { useDebounce } from '../../hooks/useDebounce'
import { schoolUrl } from '../../config/domain'

export const ADMIN_PAGE_SIZE = 20
// The API caps page_size at 2000 (core.pagination.FlexiblePageNumberPagination.max_page_size).
const EXPORT_PAGE_SIZE = 2000

// DRF `ordering` string cycles: '' (default) -> 'field' (asc) -> '-field' (desc) -> ''.
export const toggleOrdering = (current, key) => {
  if (current === key) return `-${key}`
  if (current === `-${key}`) return ''
  return key
}

export const sortStateFor = (ordering) => ordering
  ? { key: ordering.startsWith('-') ? ordering.slice(1) : ordering, dir: ordering.startsWith('-') ? 'desc' : 'asc' }
  : null

/** Search + page + sort state for one paginated admin list. */
export function useListState() {
  const [search, setSearchRaw] = useState('')
  const [page, setPage] = useState(1)
  const [ordering, setOrdering] = useState('')
  const debouncedSearch = useDebounce(search, 300)
  return {
    search, page, setPage, ordering, debouncedSearch,
    setSearch: (v) => { setSearchRaw(v); setPage(1) },
    sort: sortStateFor(ordering),
    onSort: (key) => { setOrdering(toggleOrdering(ordering, key)); setPage(1) },
    params: { page, page_size: ADMIN_PAGE_SIZE, search: debouncedSearch || undefined, ordering: ordering || undefined },
    // Same filters, no paging: what the CSV export fetches.
    filters: { search: debouncedSearch || undefined, ordering: ordering || undefined },
  }
}

export const listOf = (res) => res?.data?.results || res?.data || []
export const countOf = (res) => res?.data?.count ?? listOf(res).length

/**
 * All schools/users/orgs, unpaginated, for the pickers inside modals. Lazy: only fetched while
 * a modal that needs them is open, so they don't run on every dashboard visit.
 */
export function usePickerLists(enabled) {
  const schools = useQuery({ queryKey: ['adminSchoolsAll'], queryFn: () => schoolsApi.getAllSchools({ page_size: EXPORT_PAGE_SIZE }), enabled })
  const users = useQuery({ queryKey: ['adminUsersAll'], queryFn: () => usersApi.getUsers({ page_size: EXPORT_PAGE_SIZE }), enabled })
  const orgs = useQuery({ queryKey: ['adminOrgsAll'], queryFn: () => organizationsApi.getAll({ page_size: EXPORT_PAGE_SIZE }), enabled })
  return { allSchools: listOf(schools.data), allUsers: listOf(users.data), allOrgs: listOf(orgs.data) }
}

// ── CSV export ─────────────────────────────────────────────────────────────────

const csvCell = (v) => {
  const s = v == null ? '' : String(v)
  // Leading = + - @ would run as a formula when the file is opened in Excel.
  const safe = /^[=+\-@]/.test(s) ? `'${s}` : s
  return /[",\n\r]/.test(safe) ? `"${safe.replace(/"/g, '""')}"` : safe
}

async function fetchAllPages(fetchPage) {
  const rows = []
  for (let page = 1; ; page += 1) {
    const res = await fetchPage({ page, page_size: EXPORT_PAGE_SIZE })
    rows.push(...listOf(res))
    if (!res?.data?.next) return rows
  }
}

/** columns: [[header, row => value]]. fetchPage gets {page, page_size} and adds the tab's filters. */
export function ExportCsvButton({ filename, columns, fetchPage }) {
  const [busy, setBusy] = useState(false)
  const { showError, showSuccess } = useToast()

  const run = async () => {
    setBusy(true)
    try {
      const rows = await fetchAllPages(fetchPage)
      const lines = [columns.map(([h]) => csvCell(h)).join(',')]
      rows.forEach((r) => lines.push(columns.map(([, get]) => csvCell(get(r))).join(',')))
      // BOM so Excel opens Urdu names as UTF-8.
      const blob = new Blob(['﻿' + lines.join('\r\n')], { type: 'text/csv;charset=utf-8' })
      const url = URL.createObjectURL(blob)
      const a = document.createElement('a')
      a.href = url
      a.download = `${filename}-${new Date().toISOString().slice(0, 10)}.csv`
      a.click()
      URL.revokeObjectURL(url)
      showSuccess(`Exported ${rows.length} rows`)
    } catch {
      showError('Export failed. Try again.')
    } finally {
      setBusy(false)
    }
  }

  return (
    <button type="button" onClick={run} disabled={busy} className="btn btn-secondary disabled:opacity-60">
      {busy ? 'Exporting...' : 'Export CSV'}
    </button>
  )
}

// ── Small UI pieces ────────────────────────────────────────────────────────────

export function TabHeader({ title, children }) {
  return (
    <div className="flex items-center justify-between mb-4 gap-3 flex-wrap">
      <h2 className="text-lg font-semibold text-gray-900">{title}</h2>
      <div className="flex items-center gap-2 flex-wrap">{children}</div>
    </div>
  )
}

export function QueryError({ query, what }) {
  return (
    <div className="p-4 bg-red-50 border border-red-200 rounded-lg text-sm text-red-700 flex items-center justify-between gap-3 flex-wrap">
      <span>Could not load {what}.{query.error?.response?.status ? ` (error ${query.error.response.status})` : ''}</span>
      <button type="button" onClick={() => query.refetch()} disabled={query.isFetching} className="btn btn-secondary text-sm disabled:opacity-60">
        {query.isFetching ? 'Retrying...' : 'Try again'}
      </button>
    </div>
  )
}

export function TH({ children, sortKey, activeSort, onSort }) {
  if (!sortKey) {
    return <th className="px-4 py-3 text-left text-xs font-medium text-gray-500 uppercase">{children}</th>
  }
  const isActive = activeSort?.key === sortKey
  return (
    <th
      onClick={() => onSort(sortKey)}
      className="px-4 py-3 text-left text-xs font-medium text-gray-500 uppercase cursor-pointer select-none hover:text-gray-700"
    >
      <span className="inline-flex items-center gap-1">
        {children}
        <span className={`text-[10px] ${isActive ? 'text-gray-700' : 'text-gray-300'}`}>
          {isActive ? (activeSort.dir === 'asc' ? '▲' : '▼') : '⇅'}
        </span>
      </span>
    </th>
  )
}

export function TableSkeleton({ rows = 5 }) {
  return (
    <div className="space-y-3 animate-pulse">
      {Array.from({ length: rows }).map((_, i) => (
        <div key={i} className="p-3 border border-gray-200 rounded-lg flex items-center gap-4">
          <div className="h-4 bg-gray-200 rounded w-1/4" />
          <div className="h-4 bg-gray-200 rounded w-1/6" />
          <div className="h-4 bg-gray-200 rounded w-1/6 hidden sm:block" />
          <div className="h-4 bg-gray-200 rounded w-16 hidden sm:block ml-auto" />
        </div>
      ))}
    </div>
  )
}

export function Empty({ text }) {
  return <div className="text-center py-8 text-gray-500">{text}</div>
}

export function StatusBadge({ active }) {
  return (
    <span className={`px-2 py-0.5 rounded-full text-xs font-medium ${active ? TONE.success : TONE.danger}`}>
      {active ? 'Active' : 'Inactive'}
    </span>
  )
}

export function RoleBadge({ role, display }) {
  const cls = role === 'SUPER_ADMIN' ? TONE.accent : role === 'SCHOOL_ADMIN' ? TONE.info : TONE.neutral
  return (
    <span className={`px-2 py-1 rounded-full text-xs font-medium ${cls}`}>
      {display || (role === 'SCHOOL_ADMIN' ? 'School Admin' : role === 'STAFF' ? 'Staff' : role)}
    </span>
  )
}

export function DefaultBadge() {
  return <span className="px-2 py-0.5 bg-yellow-100 text-yellow-800 text-xs rounded-full font-medium">Default</span>
}

export function Field({ label, children }) {
  return (
    <div>
      <label className="label">{label}</label>
      {children}
    </div>
  )
}

export function MutationError({ mutation, fields = [] }) {
  if (!mutation.error) return null
  const data = mutation.error.response?.data
  const msg = fields.map((f) => data?.[f]?.[0]).find(Boolean)
    || data?.non_field_errors?.[0]
    || data?.detail
    || 'An error occurred'
  return <div className="mt-4 p-3 bg-red-50 border border-red-200 text-red-700 rounded-lg text-sm">{msg}</div>
}

export function FormError({ text }) {
  return text ? <div className="mt-4 p-3 bg-red-50 border border-red-200 text-red-700 rounded-lg text-sm">{text}</div> : null
}

export function ModalFooter({ onCancel, onSubmit, disabled, loading, label }) {
  return (
    <div className="flex justify-end space-x-3 mt-6">
      <button onClick={onCancel} disabled={loading} className="btn btn-secondary">Cancel</button>
      <button onClick={onSubmit} disabled={disabled || loading} className="btn btn-primary disabled:opacity-60">
        {loading && <span className="inline-block w-4 h-4 border-2 border-white border-t-transparent rounded-full animate-spin mr-2 align-middle" />}
        {loading ? 'Saving...' : label}
      </button>
    </div>
  )
}

export function OpenSchoolLink({ subdomain, label = 'Open school' }) {
  return (
    <a href={schoolUrl(subdomain)} target="_blank" rel="noopener noreferrer" className="text-xs sm:text-sm text-blue-600 hover:underline">
      {label}
    </a>
  )
}

const ROW_TONE_CLASSES = {
  info: 'text-blue-600 hover:text-blue-700',
  muted: 'text-gray-600 hover:text-gray-800',
  danger: 'text-red-600 hover:text-red-700',
  success: 'text-green-600 hover:text-green-700',
}

/** Table-row version of the RecordCard actions, so both views run the same handlers. */
export function RowButtons({ actions }) {
  return (
    <div className="flex gap-3">
      {actions.map((a) => (
        <button key={a.label} type="button" onClick={a.onClick} disabled={a.disabled}
          className={`text-sm font-medium disabled:opacity-50 ${ROW_TONE_CLASSES[a.tone] || ROW_TONE_CLASSES.info}`}>
          {a.label}
        </button>
      ))}
    </div>
  )
}
