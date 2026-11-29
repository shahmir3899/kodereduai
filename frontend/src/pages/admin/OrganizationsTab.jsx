import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { organizationsApi } from '../../services/api'
import Modal from '../../components/ui/Modal'
import Pagination from '../../components/Pagination'
import { RecordCard, CardGrid, ViewToggle } from '../../components/cards'
import { useViewPreference } from '../../hooks/useViewPreference'
import {
  ADMIN_PAGE_SIZE, countOf, Empty, Field, listOf, ModalFooter, MutationError, QueryError, RowButtons,
  StatusBadge, TabHeader, TableSkeleton, TH, useListState,
} from './adminShared'

const EMPTY_ORG = { name: '', slug: '', logo: '' }

export default function OrganizationsTab({ confirm }) {
  const queryClient = useQueryClient()
  const list = useListState()
  const [view, setView] = useViewPreference('admin-organizations')
  const [form, setForm] = useState(null) // null = closed; { editing, values }

  const query = useQuery({ queryKey: ['adminOrgs', list.params], queryFn: () => organizationsApi.getAll(list.params) })
  const orgs = listOf(query.data)
  const count = countOf(query.data)

  const refresh = (...keys) => ['adminOrgs', 'adminOrgsAll', ...keys].forEach((k) => queryClient.invalidateQueries({ queryKey: [k] }))

  const saveMutation = useMutation({
    mutationFn: ({ id, data }) => (id ? organizationsApi.update(id, data) : organizationsApi.create(data)),
    onSuccess: () => { refresh(); setForm(null) },
  })
  const deleteMutation = useMutation({
    mutationFn: (id) => organizationsApi.delete(id),
    onSuccess: () => refresh('adminActivityLog'),
  })

  const openForm = (org) => {
    saveMutation.reset()
    setForm({ editing: org, values: org ? { name: org.name, slug: org.slug, logo: org.logo || '' } : EMPTY_ORG })
  }
  const setValue = (k, v) => setForm((f) => ({ ...f, values: { ...f.values, [k]: v } }))

  const save = () => {
    const data = { ...form.values }
    if (!data.logo) delete data.logo
    saveMutation.mutate({ id: form.editing?.id, data })
  }

  const handleDelete = async (org) => {
    const ok = await confirm({ title: 'Delete Organization', message: `Delete "${org.name}"?` })
    if (ok) deleteMutation.mutate(org.id)
  }

  const rowActions = (org) => [
    { label: 'Edit', tone: 'info', onClick: () => openForm(org) },
    { label: 'Delete', tone: 'danger', disabled: deleteMutation.isPending, onClick: () => handleDelete(org) },
  ]

  return (
    <div className="card">
      <TabHeader title="Organizations">
        <ViewToggle view={view} onChange={setView} />
        <button onClick={() => openForm(null)} className="btn btn-primary">Add Organization</button>
      </TabHeader>

      <input type="text" className="input mb-4" placeholder="Search by name or slug..."
        value={list.search} onChange={(e) => list.setSearch(e.target.value)} />

      {query.isLoading ? (
        <TableSkeleton />
      ) : query.isError ? (
        <QueryError query={query} what="organizations" />
      ) : orgs.length === 0 ? (
        <Empty text={list.debouncedSearch ? `No organizations match "${list.debouncedSearch}".` : 'No organizations yet. Create one to group schools.'} />
      ) : (
        <>
          {view === 'cards' ? (
            <CardGrid>
              {orgs.map((org) => (
                <RecordCard
                  key={org.id}
                  title={org.name}
                  meta={org.slug}
                  status={<StatusBadge active={org.is_active} />}
                  fields={[{ label: 'Schools', value: org.school_count || 0 }]}
                  actions={rowActions(org)}
                />
              ))}
            </CardGrid>
          ) : (
            <div className="overflow-x-auto">
              <table className="min-w-full divide-y divide-gray-200">
                <thead className="bg-gray-50">
                  <tr>
                    <TH sortKey="name" activeSort={list.sort} onSort={list.onSort}>Name</TH>
                    <TH>Slug</TH>
                    <TH sortKey="school_count" activeSort={list.sort} onSort={list.onSort}>Schools</TH>
                    <TH>Status</TH>
                    <TH>Actions</TH>
                  </tr>
                </thead>
                <tbody className="divide-y divide-gray-100">
                  {orgs.map((org) => (
                    <tr key={org.id} className="hover:bg-gray-50">
                      <td className="px-4 py-3 font-medium text-gray-900">{org.name}</td>
                      <td className="px-4 py-3 text-sm text-gray-500">{org.slug}</td>
                      <td className="px-4 py-3 text-sm text-gray-900">{org.school_count || 0}</td>
                      <td className="px-4 py-3"><StatusBadge active={org.is_active} /></td>
                      <td className="px-4 py-3"><RowButtons actions={rowActions(org)} /></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
          <Pagination page={list.page} totalPages={Math.ceil(count / ADMIN_PAGE_SIZE)} totalCount={count}
            onPageChange={list.setPage} itemLabel="organizations" />
        </>
      )}

      {form && (
        <Modal title={form.editing ? 'Edit Organization' : 'Add Organization'} onClose={() => setForm(null)} closeOnBackdrop={false}>
          <div className="space-y-4">
            <Field label="Organization Name *">
              <input type="text" className="input" value={form.values.name} onChange={(e) => setValue('name', e.target.value)} required />
            </Field>
            <Field label="Slug">
              <input type="text" className="input" placeholder="auto-generated from name" value={form.values.slug}
                onChange={(e) => setValue('slug', e.target.value.toLowerCase())} />
              <p className="text-xs text-gray-400 mt-1">Leave empty to auto-generate from name</p>
            </Field>
            <Field label="Logo URL">
              <input type="url" className="input" placeholder="https://..." value={form.values.logo} onChange={(e) => setValue('logo', e.target.value)} />
            </Field>
          </div>
          <MutationError mutation={saveMutation} fields={['name', 'slug']} />
          <ModalFooter
            onCancel={() => setForm(null)}
            onSubmit={save}
            disabled={!form.values.name}
            loading={saveMutation.isPending}
            label={form.editing ? 'Save Changes' : 'Create Organization'}
          />
        </Modal>
      )}
    </div>
  )
}
