import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { schoolsApi } from '../../services/api'
import Modal from '../../components/ui/Modal'
import Pagination from '../../components/Pagination'
import { RecordCard, CardGrid, ViewToggle } from '../../components/cards'
import { useViewPreference } from '../../hooks/useViewPreference'
import { schoolHost, linkBaseDomain } from '../../config/domain'
import {
  ADMIN_PAGE_SIZE, countOf, Empty, ExportCsvButton, Field, listOf, ModalFooter, MutationError,
  OpenSchoolLink, QueryError, StatusBadge, TabHeader, TableSkeleton, TH, useListState, usePickerLists,
} from './adminShared'

const EMPTY_SCHOOL = { name: '', subdomain: '', contact_email: '', contact_phone: '', address: '', organization: '' }

const CSV_COLUMNS = [
  ['ID', (s) => s.id], ['Name', (s) => s.name], ['Subdomain', (s) => s.subdomain],
  ['Organization', (s) => s.organization_name], ['Contact email', (s) => s.contact_email],
  ['Contact phone', (s) => s.contact_phone], ['Students', (s) => s.student_count],
  ['Users', (s) => s.user_count], ['Active', (s) => (s.is_active ? 'Yes' : 'No')],
]

export default function SchoolsTab({ confirm }) {
  const queryClient = useQueryClient()
  const list = useListState()
  const [view, setView] = useViewPreference('admin-schools')
  const [form, setForm] = useState(null) // null = closed; { editing, values }
  const [selected, setSelected] = useState(new Set())
  const [reassignOpen, setReassignOpen] = useState(false)
  const [reassignOrgId, setReassignOrgId] = useState('')
  const { allOrgs } = usePickerLists(!!form || reassignOpen)

  const query = useQuery({ queryKey: ['adminSchools', list.params], queryFn: () => schoolsApi.getAllSchools(list.params) })
  const schools = listOf(query.data)
  const count = countOf(query.data)
  const allOnPageSelected = schools.length > 0 && schools.every((s) => selected.has(s.id))

  const refresh = (...extra) => {
    ['adminSchools', 'adminSchoolsAll', ...extra].forEach((k) => queryClient.invalidateQueries({ queryKey: [k] }))
  }

  const saveMutation = useMutation({
    mutationFn: ({ id, data }) => (id ? schoolsApi.updateSchool(id, data) : schoolsApi.createSchool(data)),
    onSuccess: () => { refresh(); setForm(null) },
  })
  const toggleMutation = useMutation({
    mutationFn: ({ id, isActive }) => (isActive ? schoolsApi.deactivateSchool(id) : schoolsApi.activateSchool(id)),
    onSuccess: () => refresh('platformStats', 'adminActivityLog'),
  })
  const bulkToggleMutation = useMutation({
    mutationFn: ({ ids, isActive }) => schoolsApi.bulkToggleSchools(ids, isActive),
    onSuccess: () => { refresh('platformStats', 'adminActivityLog'); setSelected(new Set()) },
  })
  const bulkReassignMutation = useMutation({
    mutationFn: ({ ids, orgId }) => schoolsApi.bulkReassignOrg(ids, orgId),
    onSuccess: () => {
      refresh('adminActivityLog')
      setSelected(new Set())
      setReassignOpen(false)
      setReassignOrgId('')
    },
  })

  const openForm = (school) => {
    saveMutation.reset()
    setForm(school
      ? {
        editing: school,
        values: {
          name: school.name, subdomain: school.subdomain, contact_email: school.contact_email || '',
          contact_phone: school.contact_phone || '', address: school.address || '', organization: school.organization || '',
        },
      }
      : { editing: null, values: EMPTY_SCHOOL })
  }
  const setValue = (k, v) => setForm((f) => ({ ...f, values: { ...f.values, [k]: v } }))

  const save = () => {
    const data = { ...form.values }
    if (!data.organization) data.organization = null
    saveMutation.mutate({ id: form.editing?.id, data })
  }

  const handleToggle = async (school) => {
    if (school.is_active) {
      const ok = await confirm({
        title: 'Deactivate School',
        message: `Deactivate "${school.name}"? All its users will lose access until it's reactivated.`,
        variant: 'warning',
        confirmLabel: 'Deactivate',
      })
      if (!ok) return
    }
    toggleMutation.mutate({ id: school.id, isActive: school.is_active })
  }

  const handleBulkToggle = async (isActive) => {
    if (!isActive) {
      const ok = await confirm({
        title: 'Deactivate Schools',
        message: `Deactivate ${selected.size} selected school(s)? Their users will lose access until reactivated.`,
        variant: 'warning',
        confirmLabel: 'Deactivate',
      })
      if (!ok) return
    }
    bulkToggleMutation.mutate({ ids: Array.from(selected), isActive })
  }

  const toggleSelect = (id) => setSelected((prev) => {
    const next = new Set(prev)
    if (next.has(id)) next.delete(id)
    else next.add(id)
    return next
  })
  const toggleSelectAllOnPage = () => setSelected((prev) => {
    const next = new Set(prev)
    schools.forEach((s) => (allOnPageSelected ? next.delete(s.id) : next.add(s.id)))
    return next
  })

  const toggleLabel = (school) => (toggleMutation.isPending ? 'Saving...' : school.is_active ? 'Deactivate' : 'Activate')
  const checkbox = (school) => (
    <input type="checkbox" checked={selected.has(school.id)} onChange={() => toggleSelect(school.id)}
      className="rounded border-gray-300 shrink-0" aria-label={`Select ${school.name}`} />
  )

  return (
    <div className="card">
      <TabHeader title="Schools">
        <ViewToggle view={view} onChange={setView} />
        <ExportCsvButton filename="schools" columns={CSV_COLUMNS}
          fetchPage={(p) => schoolsApi.getAllSchools({ ...list.filters, ...p })} />
        <button onClick={() => openForm(null)} className="btn btn-primary">Add School</button>
      </TabHeader>

      <input type="text" className="input mb-4" placeholder="Search by name, subdomain, or contact email..."
        value={list.search} onChange={(e) => list.setSearch(e.target.value)} />

      {selected.size > 0 && (
        <div className="flex items-center gap-3 flex-wrap mb-4 p-3 bg-blue-50 border border-blue-200 rounded-lg">
          <span className="text-sm font-medium text-blue-800">{selected.size} selected</span>
          <button onClick={() => handleBulkToggle(true)} disabled={bulkToggleMutation.isPending}
            className="text-sm text-green-700 hover:text-green-800 font-medium disabled:opacity-50">Activate</button>
          <button onClick={() => handleBulkToggle(false)} disabled={bulkToggleMutation.isPending}
            className="text-sm text-red-700 hover:text-red-800 font-medium disabled:opacity-50">Deactivate</button>
          <button onClick={() => setReassignOpen(true)} className="text-sm text-blue-700 hover:text-blue-800 font-medium">Reassign to org...</button>
          {view === 'cards' && (
            <button onClick={toggleSelectAllOnPage} className="text-sm text-blue-700 hover:text-blue-800 font-medium">
              {allOnPageSelected ? 'Unselect page' : 'Select page'}
            </button>
          )}
          <button onClick={() => setSelected(new Set())} className="text-sm text-gray-500 hover:text-gray-700 font-medium ml-auto">Clear selection</button>
        </div>
      )}

      {query.isLoading ? (
        <TableSkeleton />
      ) : query.isError ? (
        <QueryError query={query} what="schools" />
      ) : schools.length === 0 && list.debouncedSearch ? (
        <Empty text={`No schools match "${list.debouncedSearch}".`} />
      ) : schools.length === 0 ? (
        <FirstSchoolSteps />
      ) : (
        <>
          {view === 'cards' ? (
            <CardGrid>
              {schools.map((school) => (
                <RecordCard
                  key={school.id}
                  leading={checkbox(school)}
                  title={school.name}
                  meta={schoolHost(school.subdomain)}
                  status={<StatusBadge active={school.is_active} />}
                  highlighted={selected.has(school.id)}
                  fields={[
                    { label: 'Organization', value: school.organization_name || '-' },
                    { label: 'Contact', value: school.contact_email || '-' },
                    { label: 'Students', value: school.student_count || 0 },
                    { label: 'Users', value: school.user_count || 0 },
                  ]}
                  actions={[
                    { label: 'Edit', tone: 'info', onClick: () => openForm(school) },
                    { label: toggleLabel(school), tone: school.is_active ? 'danger' : 'success', disabled: toggleMutation.isPending, onClick: () => handleToggle(school) },
                  ]}
                >
                  <OpenSchoolLink subdomain={school.subdomain} />
                </RecordCard>
              ))}
            </CardGrid>
          ) : (
            <div className="overflow-x-auto">
              <table className="min-w-full divide-y divide-gray-200">
                <thead className="bg-gray-50">
                  <tr>
                    <th className="px-4 py-3 text-left">
                      <input type="checkbox" checked={allOnPageSelected} onChange={toggleSelectAllOnPage}
                        className="rounded border-gray-300" aria-label="Select all on this page" />
                    </th>
                    <TH sortKey="name" activeSort={list.sort} onSort={list.onSort}>School</TH>
                    <TH>Subdomain</TH>
                    <TH>Organization</TH>
                    <TH sortKey="student_count" activeSort={list.sort} onSort={list.onSort}>Students</TH>
                    <TH sortKey="user_count" activeSort={list.sort} onSort={list.onSort}>Users</TH>
                    <TH>Status</TH>
                    <TH>Actions</TH>
                  </tr>
                </thead>
                <tbody className="divide-y divide-gray-100">
                  {schools.map((school) => (
                    <tr key={school.id} className="hover:bg-gray-50">
                      <td className="px-4 py-3">{checkbox(school)}</td>
                      <td className="px-4 py-3">
                        <p className="font-medium text-gray-900">{school.name}</p>
                        <p className="text-sm text-gray-500">{school.contact_email || '-'}</p>
                      </td>
                      <td className="px-4 py-3 text-sm"><OpenSchoolLink subdomain={school.subdomain} label={schoolHost(school.subdomain)} /></td>
                      <td className="px-4 py-3 text-sm text-gray-500">{school.organization_name || '-'}</td>
                      <td className="px-4 py-3 text-sm text-gray-900">{school.student_count || 0}</td>
                      <td className="px-4 py-3 text-sm text-gray-900">{school.user_count || 0}</td>
                      <td className="px-4 py-3"><StatusBadge active={school.is_active} /></td>
                      <td className="px-4 py-3 flex gap-3">
                        <OpenSchoolLink subdomain={school.subdomain} />
                        <button onClick={() => openForm(school)} className="text-sm text-blue-600 hover:text-blue-700 font-medium">Edit</button>
                        <button onClick={() => handleToggle(school)} disabled={toggleMutation.isPending}
                          className={`text-sm font-medium disabled:opacity-50 ${school.is_active ? 'text-red-600 hover:text-red-700' : 'text-green-600 hover:text-green-700'}`}>
                          {toggleLabel(school)}
                        </button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
          <Pagination page={list.page} totalPages={Math.ceil(count / ADMIN_PAGE_SIZE)} totalCount={count}
            onPageChange={list.setPage} itemLabel="schools" />
        </>
      )}

      {form && (
        <Modal title={form.editing ? 'Edit School' : 'Add School'} onClose={() => setForm(null)} closeOnBackdrop={false}>
          <div className="space-y-4">
            <Field label="School Name *">
              <input type="text" className="input" value={form.values.name} onChange={(e) => setValue('name', e.target.value)} required />
            </Field>
            <Field label="Subdomain">
              <div className="flex flex-col sm:flex-row">
                <input type="text" className={`input rounded-b-none sm:rounded-b-lg sm:rounded-r-none ${form.editing ? 'bg-gray-50 text-gray-500' : ''}`}
                  placeholder="focus" value={form.values.subdomain}
                  onChange={(e) => setValue('subdomain', e.target.value.toLowerCase())} disabled={!!form.editing} required />
                <span className="inline-flex items-center px-3 py-2 bg-gray-100 border border-t-0 sm:border-t sm:border-l-0 border-gray-300 rounded-b-lg sm:rounded-b-none sm:rounded-r-lg text-sm text-gray-500">
                  .{linkBaseDomain()}
                </span>
              </div>
              {form.editing && <p className="text-xs text-gray-400 mt-1">Subdomain cannot be changed after creation</p>}
            </Field>
            <Field label="Organization">
              <select className="input" value={form.values.organization} onChange={(e) => setValue('organization', e.target.value)}>
                <option value="">None (standalone)</option>
                {allOrgs.map((org) => <option key={org.id} value={org.id}>{org.name}</option>)}
              </select>
            </Field>
            <Field label="Contact Email">
              <input type="email" className="input" value={form.values.contact_email} onChange={(e) => setValue('contact_email', e.target.value)} />
            </Field>
            <Field label="Contact Phone">
              <input type="text" className="input" value={form.values.contact_phone} onChange={(e) => setValue('contact_phone', e.target.value)} />
            </Field>
            <Field label="Address">
              <textarea className="input" rows={2} value={form.values.address} onChange={(e) => setValue('address', e.target.value)} />
            </Field>
          </div>
          <MutationError mutation={saveMutation} fields={['subdomain', 'name']} />
          <ModalFooter
            onCancel={() => setForm(null)}
            onSubmit={save}
            disabled={!form.values.name || (!form.editing && !form.values.subdomain)}
            loading={saveMutation.isPending}
            label={form.editing ? 'Save Changes' : 'Create School'}
          />
        </Modal>
      )}

      {reassignOpen && (
        <Modal title={`Reassign ${selected.size} School(s)`} onClose={() => { setReassignOpen(false); setReassignOrgId('') }}>
          <Field label="Organization">
            <select className="input" value={reassignOrgId} onChange={(e) => setReassignOrgId(e.target.value)}>
              <option value="">None (standalone)</option>
              {allOrgs.map((org) => <option key={org.id} value={org.id}>{org.name}</option>)}
            </select>
          </Field>
          <MutationError mutation={bulkReassignMutation} fields={['organization_id']} />
          <ModalFooter
            onCancel={() => { setReassignOpen(false); setReassignOrgId('') }}
            onSubmit={() => bulkReassignMutation.mutate({ ids: Array.from(selected), orgId: reassignOrgId })}
            loading={bulkReassignMutation.isPending}
            label="Reassign"
          />
        </Modal>
      )}
    </div>
  )
}

function FirstSchoolSteps() {
  const arrow = <svg className="w-4 h-4 text-gray-300 flex-shrink-0" fill="none" viewBox="0 0 24 24" stroke="currentColor"><path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M9 5l7 7-7 7" /></svg>
  return (
    <div className="card p-4 sm:p-6">
      <div className="flex items-center gap-3 flex-wrap">
        <div className="flex items-center gap-2 px-3 py-1.5 rounded-full text-sm bg-blue-100 text-blue-700 ring-2 ring-blue-300">
          <span className="w-5 h-5 rounded-full flex items-center justify-center text-xs font-bold bg-blue-500 text-white">1</span>
          Add School
        </div>
        {arrow}
        <div className="flex items-center gap-2 px-3 py-1.5 rounded-full text-sm bg-gray-100 text-gray-400">
          <span className="w-5 h-5 rounded-full flex items-center justify-center text-xs font-bold bg-gray-300 text-white">2</span>
          Create Admin User
        </div>
        {arrow}
        <div className="flex items-center gap-2 px-3 py-1.5 rounded-full text-sm bg-gray-100 text-gray-400">
          <span className="w-5 h-5 rounded-full flex items-center justify-center text-xs font-bold bg-gray-300 text-white">✓</span>
          All Set!
        </div>
      </div>
      <p className="text-sm text-gray-500 mt-3">No schools yet. Click "Add School" to create your first one.</p>
      <div className="bg-blue-50 border border-blue-200 rounded-lg p-3 mt-3">
        <p className="text-xs text-blue-700">
          <span className="font-semibold">Info:</span> Each school automatically gets access to all platform features. No module configuration needed.
        </p>
      </div>
    </div>
  )
}
