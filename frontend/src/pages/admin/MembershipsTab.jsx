import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { membershipsApi } from '../../services/api'
import Modal from '../../components/ui/Modal'
import Pagination from '../../components/Pagination'
import { RecordCard, CardGrid, ViewToggle } from '../../components/cards'
import { useViewPreference } from '../../hooks/useViewPreference'
import {
  ADMIN_PAGE_SIZE, countOf, DefaultBadge, Empty, Field, listOf, ModalFooter, MutationError, QueryError,
  RoleBadge, RowButtons, TabHeader, TableSkeleton, TH, useListState, usePickerLists,
} from './adminShared'

const EMPTY_MEMBERSHIP = { user: '', school: '', role: 'STAFF', is_default: false }

export default function MembershipsTab({ confirm }) {
  const queryClient = useQueryClient()
  const list = useListState()
  const [view, setView] = useViewPreference('admin-memberships')
  const [form, setForm] = useState(null) // null = closed; { editing, values }
  const { allSchools, allUsers } = usePickerLists(!!form && !form.editing)

  const query = useQuery({ queryKey: ['adminMemberships', list.params], queryFn: () => membershipsApi.getAll(list.params) })
  const memberships = listOf(query.data)
  const count = countOf(query.data)

  const saveMutation = useMutation({
    mutationFn: ({ id, data }) => (id ? membershipsApi.update(id, data) : membershipsApi.create(data)),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['adminMemberships'] })
      setForm(null)
    },
  })
  const deleteMutation = useMutation({
    mutationFn: (id) => membershipsApi.delete(id),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['adminMemberships'] })
      queryClient.invalidateQueries({ queryKey: ['adminActivityLog'] })
    },
  })

  const openForm = (mem) => {
    saveMutation.reset()
    setForm({
      editing: mem,
      values: mem ? { user: String(mem.user), school: String(mem.school), role: mem.role, is_default: mem.is_default } : EMPTY_MEMBERSHIP,
    })
  }
  const setValue = (k, v) => setForm((f) => ({ ...f, values: { ...f.values, [k]: v } }))

  const save = () => {
    const { values, editing } = form
    saveMutation.mutate(editing
      ? { id: editing.id, data: { user: editing.user, school: editing.school, role: values.role, is_default: values.is_default } }
      : { data: { ...values, user: Number(values.user), school: Number(values.school) } })
  }

  const handleRemove = async (mem) => {
    const ok = await confirm({ title: 'Remove Membership', message: 'Remove this membership?', confirmLabel: 'Remove' })
    if (ok) deleteMutation.mutate(mem.id)
  }

  const rowActions = (mem) => [
    { label: 'Edit', tone: 'info', onClick: () => openForm(mem) },
    { label: 'Remove', tone: 'danger', disabled: deleteMutation.isPending, onClick: () => handleRemove(mem) },
  ]

  return (
    <div className="card">
      <TabHeader title="User-School Memberships">
        <ViewToggle view={view} onChange={setView} />
        <button onClick={() => openForm(null)} className="btn btn-primary">Add Membership</button>
      </TabHeader>

      <input type="text" className="input mb-4" placeholder="Search by user or school name..."
        value={list.search} onChange={(e) => list.setSearch(e.target.value)} />

      {query.isLoading ? (
        <TableSkeleton />
      ) : query.isError ? (
        <QueryError query={query} what="memberships" />
      ) : memberships.length === 0 ? (
        <Empty text={list.debouncedSearch ? `No memberships match "${list.debouncedSearch}".` : 'No memberships yet. Assign a user to a school.'} />
      ) : (
        <>
          {view === 'cards' ? (
            <CardGrid>
              {memberships.map((mem) => (
                <RecordCard
                  key={mem.id}
                  title={mem.user_full_name || mem.user_username}
                  meta={mem.school_name}
                  status={mem.is_default ? <DefaultBadge /> : null}
                  fields={[
                    { label: 'Role', value: <RoleBadge role={mem.role} /> },
                    { label: 'Username', value: mem.user_username },
                  ]}
                  actions={rowActions(mem)}
                />
              ))}
            </CardGrid>
          ) : (
            <div className="overflow-x-auto">
              <table className="min-w-full divide-y divide-gray-200">
                <thead className="bg-gray-50">
                  <tr>
                    <TH sortKey="user__username" activeSort={list.sort} onSort={list.onSort}>User</TH>
                    <TH sortKey="school__name" activeSort={list.sort} onSort={list.onSort}>School</TH>
                    <TH sortKey="role" activeSort={list.sort} onSort={list.onSort}>Role</TH>
                    <TH>Default</TH>
                    <TH>Actions</TH>
                  </tr>
                </thead>
                <tbody className="divide-y divide-gray-100">
                  {memberships.map((mem) => (
                    <tr key={mem.id} className="hover:bg-gray-50">
                      <td className="px-4 py-3">
                        <p className="font-medium text-gray-900">{mem.user_full_name || mem.user_username}</p>
                        <p className="text-sm text-gray-500">{mem.user_username}</p>
                      </td>
                      <td className="px-4 py-3 text-sm text-gray-500">{mem.school_name}</td>
                      <td className="px-4 py-3"><RoleBadge role={mem.role} /></td>
                      <td className="px-4 py-3 text-sm">{mem.is_default ? <DefaultBadge /> : <span className="text-gray-400">-</span>}</td>
                      <td className="px-4 py-3"><RowButtons actions={rowActions(mem)} /></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
          <Pagination page={list.page} totalPages={Math.ceil(count / ADMIN_PAGE_SIZE)} totalCount={count}
            onPageChange={list.setPage} itemLabel="memberships" />
        </>
      )}

      {form && (
        <Modal title={form.editing ? 'Edit Membership' : 'Add Membership'} onClose={() => setForm(null)} closeOnBackdrop={false}>
          <div className="space-y-4">
            {form.editing ? (
              <>
                <Field label="User">
                  <input type="text" className="input bg-gray-50 text-gray-500" value={form.editing.user_full_name || form.editing.user_username} disabled />
                </Field>
                <Field label="School">
                  <input type="text" className="input bg-gray-50 text-gray-500" value={form.editing.school_name} disabled />
                </Field>
              </>
            ) : (
              <>
                <Field label="User *">
                  <select className="input" value={form.values.user} onChange={(e) => setValue('user', e.target.value)}>
                    <option value="">Select a user...</option>
                    {allUsers.filter((u) => u.role !== 'SUPER_ADMIN').map((u) => (
                      <option key={u.id} value={u.id}>{u.first_name} {u.last_name} ({u.username})</option>
                    ))}
                  </select>
                </Field>
                <Field label="School *">
                  <select className="input" value={form.values.school} onChange={(e) => setValue('school', e.target.value)}>
                    <option value="">Select a school...</option>
                    {allSchools.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}
                  </select>
                </Field>
              </>
            )}
            <Field label="Role *">
              <select className="input" value={form.values.role} onChange={(e) => setValue('role', e.target.value)}>
                <option value="SCHOOL_ADMIN">School Admin</option>
                <option value="PRINCIPAL">Principal</option>
                <option value="STAFF">Staff</option>
              </select>
            </Field>
            <label className="flex items-center gap-2 text-sm text-gray-700 cursor-pointer">
              <input type="checkbox" checked={form.values.is_default} onChange={(e) => setValue('is_default', e.target.checked)}
                className="rounded border-gray-300" />
              Set as default school (loads on login)
            </label>
          </div>
          <MutationError mutation={saveMutation} fields={['user', 'school', 'non_field_errors']} />
          <ModalFooter
            onCancel={() => setForm(null)}
            onSubmit={save}
            disabled={!form.editing && (!form.values.user || !form.values.school)}
            loading={saveMutation.isPending}
            label={form.editing ? 'Save Changes' : 'Create Membership'}
          />
        </Modal>
      )}
    </div>
  )
}
