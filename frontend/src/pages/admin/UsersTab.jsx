import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { usersApi, membershipsApi } from '../../services/api'
import Modal from '../../components/ui/Modal'
import Pagination from '../../components/Pagination'
import AvatarUpload from '../../components/AvatarUpload'
import { PasswordInput } from '../../components'
import { RecordCard, CardGrid, ViewToggle } from '../../components/cards'
import { useViewPreference } from '../../hooks/useViewPreference'
import { usePasswordPolicy } from '../../hooks/usePasswordPolicy'
import {
  ADMIN_PAGE_SIZE, countOf, Empty, ExportCsvButton, Field, FormError, listOf, ModalFooter, MutationError,
  QueryError, RoleBadge, RowButtons, StatusBadge, TabHeader, TableSkeleton, TH, useListState, usePickerLists,
} from './adminShared'

const EMPTY_USER = { username: '', email: '', password: '', confirm_password: '', first_name: '', last_name: '', role: 'SCHOOL_ADMIN', schools: [], phone: '' }
const EMPTY_RESET = { mode: 'set', new_password: '', confirm_password: '' }

const CSV_COLUMNS = [
  ['ID', (u) => u.id], ['Username', (u) => u.username], ['First name', (u) => u.first_name],
  ['Last name', (u) => u.last_name], ['Email', (u) => u.email], ['Phone', (u) => u.phone],
  ['Role', (u) => u.role_display || u.role], ['School', (u) => u.school_name],
  ['Active', (u) => (u.is_active ? 'Yes' : 'No')],
]

const fullName = (u) => `${u.first_name || ''} ${u.last_name || ''}`.trim() || u.username

export default function UsersTab({ confirm }) {
  const queryClient = useQueryClient()
  const list = useListState()
  const [view, setView] = useViewPreference('admin-users')
  const [form, setForm] = useState(null) // null = closed; { editing, values }
  const [formError, setFormError] = useState('')
  const [resetUser, setResetUser] = useState(null)
  const [resetForm, setResetForm] = useState(EMPTY_RESET)
  const [resetError, setResetError] = useState('')
  const { validate: validatePassword } = usePasswordPolicy()
  const { allSchools } = usePickerLists(!!form)

  const query = useQuery({ queryKey: ['adminUsers', list.params], queryFn: () => usersApi.getUsers(list.params) })
  const users = listOf(query.data)
  const count = countOf(query.data)

  const refresh = (...keys) => ['adminUsers', 'adminUsersAll', ...keys].forEach((k) => queryClient.invalidateQueries({ queryKey: [k] }))

  const createMutation = useMutation({
    mutationFn: async ({ selectedSchools, ...userData }) => {
      // First selected school is the primary one.
      if (selectedSchools.length > 0) userData.school = selectedSchools[0]
      const response = await usersApi.createUser(userData)
      if (selectedSchools.length > 0) {
        await Promise.all(selectedSchools.map((schoolId, i) =>
          membershipsApi.create({ user: response.data.id, school: Number(schoolId), role: userData.role, is_default: i === 0 })
            .catch(() => {}), // the backend may have created the primary membership already
        ))
      }
      return response
    },
    onSuccess: () => { refresh('adminMemberships'); setForm(null) },
  })
  const updateMutation = useMutation({
    mutationFn: ({ id, data }) => usersApi.updateUser(id, data),
    onSuccess: () => { refresh(); setForm(null) },
  })
  const toggleMutation = useMutation({
    mutationFn: ({ id, isActive }) => usersApi.updateUser(id, { is_active: !isActive }),
    onSuccess: () => refresh('adminActivityLog'),
  })
  const uploadPhotoMutation = useMutation({
    mutationFn: (file) => usersApi.uploadPhoto(form.editing.id, file),
    onSuccess: (response) => {
      refresh()
      setForm((f) => f && { ...f, editing: { ...f.editing, profile_photo_url: response.data.profile_photo_url } })
    },
  })
  const removePhotoMutation = useMutation({
    mutationFn: () => usersApi.removePhoto(form.editing.id),
    onSuccess: () => {
      refresh()
      setForm((f) => f && { ...f, editing: { ...f.editing, profile_photo_url: '' } })
    },
  })
  const resetMutation = useMutation({
    mutationFn: ({ id, data }) => usersApi.resetPassword(id, data),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ['adminActivityLog'] }),
  })

  const saveMutation = form?.editing ? updateMutation : createMutation

  const openForm = (user) => {
    createMutation.reset()
    updateMutation.reset()
    setFormError('')
    setForm(user
      ? {
        editing: user,
        values: {
          ...EMPTY_USER, username: user.username, email: user.email || '', first_name: user.first_name || '',
          last_name: user.last_name || '', role: user.role, phone: user.phone || '',
        },
      }
      : { editing: null, values: EMPTY_USER })
  }
  const setValue = (k, v) => setForm((f) => ({ ...f, values: { ...f.values, [k]: v } }))

  const save = () => {
    setFormError('')
    const v = form.values
    if (form.editing) {
      updateMutation.mutate({
        id: form.editing.id,
        data: { email: v.email, first_name: v.first_name, last_name: v.last_name, role: v.role, phone: v.phone },
      })
      return
    }
    const pwdError = validatePassword(v.password, v.confirm_password)
    if (pwdError) { setFormError(pwdError); return }
    const { schools: selectedSchools, ...rest } = v
    createMutation.mutate({ ...rest, selectedSchools })
  }

  const handleToggle = async (user) => {
    if (user.is_active) {
      const ok = await confirm({
        title: 'Deactivate User',
        message: `Deactivate "${fullName(user)}"? They will not be able to log in until reactivated.`,
        variant: 'warning',
        confirmLabel: 'Deactivate',
      })
      if (!ok) return
    }
    toggleMutation.mutate({ id: user.id, isActive: user.is_active })
  }

  const closeReset = () => {
    setResetUser(null)
    setResetForm(EMPTY_RESET)
    setResetError('')
    resetMutation.reset()
  }
  const submitReset = () => {
    setResetError('')
    if (resetForm.mode === 'set') {
      const pwdError = validatePassword(resetForm.new_password, resetForm.confirm_password)
      if (pwdError) { setResetError(pwdError); return }
    }
    resetMutation.mutate({
      id: resetUser.id,
      data: resetForm.mode === 'set'
        ? { mode: 'set', new_password: resetForm.new_password, confirm_password: resetForm.confirm_password }
        : { mode: 'email' },
    })
  }

  const rowActions = (user) => [
    { label: 'Edit', tone: 'info', onClick: () => openForm(user) },
    { label: 'Reset Password', tone: 'muted', onClick: () => setResetUser(user) },
    ...(user.role !== 'SUPER_ADMIN' ? [{
      label: toggleMutation.isPending ? 'Saving...' : user.is_active ? 'Deactivate' : 'Activate',
      tone: user.is_active ? 'danger' : 'success',
      disabled: toggleMutation.isPending,
      onClick: () => handleToggle(user),
    }] : []),
  ]

  const v = form?.values

  return (
    <div className="card">
      <TabHeader title="Users">
        <ViewToggle view={view} onChange={setView} />
        <ExportCsvButton filename="users" columns={CSV_COLUMNS} fetchPage={(p) => usersApi.getUsers({ ...list.filters, ...p })} />
        <button onClick={() => openForm(null)} className="btn btn-primary">Add User</button>
      </TabHeader>

      <input type="text" className="input mb-4" placeholder="Search by name, username, or email..."
        value={list.search} onChange={(e) => list.setSearch(e.target.value)} />

      {query.isLoading ? (
        <TableSkeleton />
      ) : query.isError ? (
        <QueryError query={query} what="users" />
      ) : users.length === 0 ? (
        <Empty text={list.debouncedSearch ? `No users match "${list.debouncedSearch}".` : 'No users yet.'} />
      ) : (
        <>
          {view === 'cards' ? (
            <CardGrid>
              {users.map((user) => (
                <RecordCard
                  key={user.id}
                  title={fullName(user)}
                  meta={user.email || user.username}
                  status={<StatusBadge active={user.is_active} />}
                  fields={[
                    { label: 'Role', value: <RoleBadge role={user.role} display={user.role_display} /> },
                    { label: 'School', value: user.school_name || '-' },
                  ]}
                  actions={rowActions(user)}
                />
              ))}
            </CardGrid>
          ) : (
            <div className="overflow-x-auto">
              <table className="min-w-full divide-y divide-gray-200">
                <thead className="bg-gray-50">
                  <tr>
                    <TH sortKey="username" activeSort={list.sort} onSort={list.onSort}>User</TH>
                    <TH>Role</TH>
                    <TH>School</TH>
                    <TH>Status</TH>
                    <TH>Actions</TH>
                  </tr>
                </thead>
                <tbody className="divide-y divide-gray-100">
                  {users.map((user) => (
                    <tr key={user.id} className="hover:bg-gray-50">
                      <td className="px-4 py-3">
                        <p className="font-medium text-gray-900">{user.first_name} {user.last_name}</p>
                        <p className="text-sm text-gray-500">{user.email || user.username}</p>
                      </td>
                      <td className="px-4 py-3"><RoleBadge role={user.role} display={user.role_display} /></td>
                      <td className="px-4 py-3 text-sm text-gray-500">{user.school_name || '-'}</td>
                      <td className="px-4 py-3"><StatusBadge active={user.is_active} /></td>
                      <td className="px-4 py-3"><RowButtons actions={rowActions(user)} /></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
          <Pagination page={list.page} totalPages={Math.ceil(count / ADMIN_PAGE_SIZE)} totalCount={count}
            onPageChange={list.setPage} itemLabel="users" />
        </>
      )}

      {form && (
        <Modal title={form.editing ? 'Edit User' : 'Add User'} onClose={() => setForm(null)} closeOnBackdrop={false}>
          <div className="space-y-4">
            {form.editing && (
              <div className="flex justify-center">
                <AvatarUpload
                  photoUrl={form.editing.profile_photo_url}
                  displayName={`${v.first_name} ${v.last_name}`.trim() || form.editing.username}
                  onUpload={(file) => uploadPhotoMutation.mutate(file)}
                  onRemove={() => removePhotoMutation.mutate()}
                  uploading={uploadPhotoMutation.isPending}
                  removing={removePhotoMutation.isPending}
                />
              </div>
            )}
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 sm:gap-4">
              <Field label="First Name">
                <input type="text" className="input" value={v.first_name} onChange={(e) => setValue('first_name', e.target.value)} />
              </Field>
              <Field label="Last Name">
                <input type="text" className="input" value={v.last_name} onChange={(e) => setValue('last_name', e.target.value)} />
              </Field>
            </div>
            <Field label="Username *">
              <input type="text" className={`input ${form.editing ? 'bg-gray-50 text-gray-500' : ''}`} value={v.username}
                onChange={(e) => setValue('username', e.target.value)} disabled={!!form.editing} required />
              {form.editing && <p className="text-xs text-gray-400 mt-1">Username cannot be changed</p>}
            </Field>
            <Field label="Email">
              <input type="email" className="input" value={v.email} onChange={(e) => setValue('email', e.target.value)} />
            </Field>
            <Field label="Role *">
              <select className="input" value={v.role} onChange={(e) => setValue('role', e.target.value)}>
                <option value="SCHOOL_ADMIN">School Admin</option>
                <option value="PRINCIPAL">Principal</option>
                <option value="STAFF">Staff</option>
                <option value="SUPER_ADMIN">Super Admin</option>
              </select>
            </Field>
            {!form.editing && (
              <>
                <Field label="Password *">
                  <PasswordInput className="input" value={v.password} onChange={(e) => setValue('password', e.target.value)}
                    placeholder="Min 8 characters" required />
                </Field>
                <Field label="Confirm Password *">
                  <PasswordInput className="input" value={v.confirm_password} onChange={(e) => setValue('confirm_password', e.target.value)}
                    placeholder="Confirm" required />
                </Field>
                {v.role !== 'SUPER_ADMIN' && (
                  <Field label="Schools * (select one or more)">
                    <div className="space-y-2 max-h-40 overflow-y-auto border border-gray-300 rounded-lg p-3">
                      {allSchools.length === 0 ? (
                        <p className="text-sm text-gray-400">No schools available</p>
                      ) : allSchools.map((school) => {
                        const id = String(school.id)
                        return (
                          <label key={school.id} className="flex items-center gap-2 text-sm text-gray-700 cursor-pointer">
                            <input type="checkbox" className="rounded border-gray-300" checked={v.schools.includes(id)}
                              onChange={(e) => setValue('schools', e.target.checked ? [...v.schools, id] : v.schools.filter((s) => s !== id))} />
                            {school.name}
                          </label>
                        )
                      })}
                    </div>
                    {v.schools.length > 1 && (
                      <p className="text-xs text-blue-600 mt-1">Memberships will be auto-created for all {v.schools.length} selected schools</p>
                    )}
                  </Field>
                )}
              </>
            )}
            <Field label="Phone">
              <input type="text" className="input" value={v.phone} onChange={(e) => setValue('phone', e.target.value)} />
            </Field>
          </div>
          <FormError text={formError} />
          <MutationError mutation={saveMutation} fields={['username', 'email', 'password', 'confirm_password']} />
          <ModalFooter
            onCancel={() => setForm(null)}
            onSubmit={save}
            disabled={!form.editing && (!v.username || !v.password || !v.confirm_password || (v.role !== 'SUPER_ADMIN' && v.schools.length === 0))}
            loading={saveMutation.isPending}
            label={form.editing ? 'Save Changes' : 'Create User'}
          />
        </Modal>
      )}

      {resetUser && (
        <Modal title={`Reset Password: ${resetUser.username}`} onClose={closeReset}>
          {resetMutation.isSuccess ? (
            <div>
              <p className="text-sm text-green-700 bg-green-50 border border-green-200 rounded-lg p-3">
                {resetMutation.data?.data?.message || 'Password reset successfully.'}
              </p>
              <div className="flex justify-end mt-6">
                <button onClick={closeReset} className="btn btn-primary">Done</button>
              </div>
            </div>
          ) : (
            <>
              <div className="space-y-4">
                <div className="flex gap-2">
                  {[['set', 'Set new password'], ['email', 'Send reset email']].map(([mode, label]) => (
                    <button key={mode} type="button" onClick={() => setResetForm({ ...resetForm, mode })}
                      className={`flex-1 px-3 py-2 rounded-lg text-sm font-medium border ${
                        resetForm.mode === mode ? 'bg-primary-50 border-primary-500 text-primary-700' : 'border-gray-300 text-gray-600'
                      }`}>
                      {label}
                    </button>
                  ))}
                </div>
                {resetForm.mode === 'set' ? (
                  <>
                    <Field label="New Password *">
                      <PasswordInput className="input" value={resetForm.new_password}
                        onChange={(e) => setResetForm({ ...resetForm, new_password: e.target.value })} placeholder="Min 8 characters" required />
                    </Field>
                    <Field label="Confirm New Password *">
                      <PasswordInput className="input" value={resetForm.confirm_password}
                        onChange={(e) => setResetForm({ ...resetForm, confirm_password: e.target.value })} placeholder="Confirm" required />
                    </Field>
                  </>
                ) : (
                  <p className="text-sm text-gray-600">
                    {resetUser.email
                      ? `A password reset link will be emailed to ${resetUser.email}.`
                      : 'This user has no email on file, so a reset link cannot be sent. Use "Set new password" instead.'}
                  </p>
                )}
              </div>
              <FormError text={resetError} />
              <MutationError mutation={resetMutation} fields={['new_password', 'confirm_password']} />
              <ModalFooter
                onCancel={closeReset}
                onSubmit={submitReset}
                disabled={
                  (resetForm.mode === 'set' && (!resetForm.new_password || !resetForm.confirm_password))
                  || (resetForm.mode === 'email' && !resetUser.email)
                }
                loading={resetMutation.isPending}
                label={resetForm.mode === 'set' ? 'Reset Password' : 'Send Reset Email'}
              />
            </>
          )}
        </Modal>
      )}
    </div>
  )
}
