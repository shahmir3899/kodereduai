import { useState } from 'react'
import Modal from '../../components/ui/Modal'
import PageHeader from '../../components/ui/PageHeader'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { examinationsApi } from '../../services/api'
import { useConfirmModal } from '../../components/ConfirmModal'
import Spinner from '../../components/ui/Spinner'
import Badge from '../../components/ui/Badge'
import { useEscapeKey } from '../../hooks/useEscapeKey'
import { useAuth } from '../../contexts/AuthContext'
import { useToast } from '../../components/Toast'
import {
  deleteBlockedText, deleteMessage, editWarnings, examDetail, examsByYear, hasAnyExam, usageLine,
} from './examTypeUsage'

const EMPTY_FORM = { name: '', weight: '100.00', is_final: false, is_test: false }

function ExamTypeExamsModal({ type, onClose }) {
  const { data, isLoading, isError, refetch } = useQuery({
    queryKey: ['examTypes', 'exams', type.id],
    queryFn: () => examinationsApi.getExamTypeExams(type.id),
    staleTime: 0,
  })
  return (
    <Modal open onClose={onClose} title={`Exams using "${type.name}"`}>
      {isLoading && <div className="text-center py-8"><Spinner size="md" className="mx-auto" /></div>}
      {isError && (
        <p className="text-sm text-red-600">
          The exams could not be loaded. <button type="button" onClick={() => refetch()} className="underline">Try again</button>
        </p>
      )}
      <div className="space-y-4">
        {examsByYear(data?.data || []).map(({ year, rows }) => (
          <section key={year}>
            <h3 className="text-sm font-semibold text-gray-900">{year}</h3>
            <ul className="divide-y divide-gray-100">
              {rows.map((row, i) => (
                <li key={i} className="py-2 flex items-start justify-between gap-3">
                  <div className="min-w-0">
                    <p className="text-sm text-gray-900 break-words">{row.name}</p>
                    <p className="text-xs text-gray-500">{examDetail(row)}</p>
                  </div>
                  {row.removed && <Badge tone="neutral">Removed</Badge>}
                </li>
              ))}
            </ul>
          </section>
        ))}
      </div>
    </Modal>
  )
}

export default function ExamTypesPage() {
  const queryClient = useQueryClient()
  const toast = useToast()
  const { isSchoolAdmin } = useAuth()
  const { confirm, ConfirmModalRoot } = useConfirmModal()
  const [showModal, setShowModal] = useState(false)
  const [editId, setEditId] = useState(null)
  const [form, setForm] = useState(EMPTY_FORM)
  const [errors, setErrors] = useState({})
  const [examsOf, setExamsOf] = useState(null)

  const { data: res, isLoading } = useQuery({
    // Own key: ['examTypes'] is the pickers' list, without usage. Always refetched, because exams are
    // added and deleted on other pages.
    queryKey: ['examTypes', 'usage'],
    queryFn: () => examinationsApi.getExamTypes({ page_size: 9999, with_usage: true }),
    staleTime: 0,
  })

  const items = res?.data?.results || res?.data || []

  const createMut = useMutation({
    mutationFn: (data) => examinationsApi.createExamType(data),
    onSuccess: () => { queryClient.invalidateQueries({ queryKey: ['examTypes'] }); toast.showSuccess('Exam type added'); closeModal() },
    onError: (err) => setErrors(err.response?.data || { detail: 'Failed' }),
  })

  const updateMut = useMutation({
    mutationFn: ({ id, data }) => examinationsApi.updateExamType(id, data),
    onSuccess: () => { queryClient.invalidateQueries({ queryKey: ['examTypes'] }); toast.showSuccess('Exam type updated'); closeModal() },
    onError: (err) => setErrors(err.response?.data || { detail: 'Failed' }),
  })

  const deleteMut = useMutation({
    mutationFn: (id) => examinationsApi.deleteExamType(id),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ['examTypes'] }),
    onError: (err) => toast.showError(err.response?.data?.detail || 'Could not delete the exam type'),
  })

  const openCreate = () => { setForm(EMPTY_FORM); setEditId(null); setErrors({}); setShowModal(true) }
  const openEdit = (item) => {
    setForm({ name: item.name, weight: item.weight, is_final: !!item.is_final, is_test: !!item.is_test })
    setEditId(item.id); setErrors({}); setShowModal(true)
  }
  const closeModal = () => { setShowModal(false); setEditId(null); setForm(EMPTY_FORM); setErrors({}) }

  useEscapeKey(closeModal, showModal)

  const warnings = editId ? editWarnings(items.find(i => i.id === editId), form) : []

  const handleSubmit = (e) => {
    e.preventDefault()
    if (editId) updateMut.mutate({ id: editId, data: form })
    else createMut.mutate(form)
  }

  return (
    <div>
      <PageHeader title="Exam Types" subtitle="Say what is an exam (Mid-Term, Final) and what is a test (Monthly, Quiz)" className="mb-6" actions={<>
{isSchoolAdmin && <button onClick={openCreate} className="btn-primary text-sm px-4 py-2">+ Add Exam Type</button>}
</>} />

      {isLoading ? (
        <div className="text-center py-12">
          <Spinner size="md" className="mx-auto" />
        </div>
      ) : items.length === 0 ? (
        <div className="card p-4 sm:p-6">
          <div className="flex items-center gap-3 flex-wrap">
            <div className="flex items-center gap-2 px-3 py-1.5 rounded-full text-sm bg-blue-100 text-blue-700 ring-2 ring-blue-300">
              <span className="w-5 h-5 rounded-full flex items-center justify-center text-xs font-bold bg-blue-500 text-white">1</span>
              Create Exam Types
            </div>
            <svg className="w-4 h-4 text-gray-300 flex-shrink-0" fill="none" viewBox="0 0 24 24" stroke="currentColor"><path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M9 5l7 7-7 7" /></svg>
            <div className="flex items-center gap-2 px-3 py-1.5 rounded-full text-sm bg-gray-100 text-gray-400">
              <span className="w-5 h-5 rounded-full flex items-center justify-center text-xs font-bold bg-gray-300 text-white">2</span>
              Create Exams
            </div>
            <svg className="w-4 h-4 text-gray-300 flex-shrink-0" fill="none" viewBox="0 0 24 24" stroke="currentColor"><path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M9 5l7 7-7 7" /></svg>
            <div className="flex items-center gap-2 px-3 py-1.5 rounded-full text-sm bg-gray-100 text-gray-400">
              <span className="w-5 h-5 rounded-full flex items-center justify-center text-xs font-bold bg-gray-300 text-white">3</span>
              Enter Marks
            </div>
          </div>
          <p className="text-sm text-gray-500 mt-3">No exam types yet. Click "+ Add Exam Type" to define your first one.</p>
          <div className="bg-blue-50 border border-blue-200 rounded-lg p-3 mt-3">
            <p className="text-xs text-blue-700">
              <span className="font-semibold">Tip:</span> Common types: Unit Test, Mid-Term, Final, Assignment.
            </p>
          </div>
        </div>
      ) : (
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-4">
          {items.map(item => (
            <div key={item.id} className="card">
              <div className="flex items-start justify-between mb-2">
                <h3 className="font-semibold text-gray-900">{item.name}</h3>
                <div className="flex items-center gap-1.5">
                  {item.is_test && <Badge tone="neutral">Test</Badge>}
                  {item.is_final && <Badge tone="success">Final</Badge>}
                  <Badge tone="info">{item.weight}%</Badge>
                </div>
              </div>
              <p className="text-xs text-gray-500">Weight: {item.weight}% toward the overall grade</p>
              {hasAnyExam(item.usage) ? (
                <button type="button" onClick={() => setExamsOf(item)} className="mt-1 text-xs text-left text-primary-600 hover:underline">
                  {usageLine(item.usage)}
                </button>
              ) : item.usage && <p className="mt-1 text-xs text-gray-400">{usageLine(item.usage)}</p>}
              {isSchoolAdmin && (
                <div className="flex gap-2 mt-3 pt-2 border-t border-gray-100">
                  <button onClick={() => openEdit(item)} className="text-xs text-primary-600 hover:underline">Edit</button>
                  {deleteBlockedText(item.usage) ? (
                    <span className="text-xs text-gray-400">{deleteBlockedText(item.usage)}</span>
                  ) : (
                    <button
                      onClick={async () => { const ok = await confirm({ title: 'Delete Exam Type', message: deleteMessage(item.name, item.usage) }); if (ok) deleteMut.mutate(item.id) }}
                      className="text-xs text-red-600 hover:underline"
                    >Delete</button>
                  )}
                </div>
              )}
            </div>
          ))}
        </div>
      )}

      {isSchoolAdmin && showModal && (
        <Modal open onClose={closeModal} title={editId ? 'Edit Exam Type' : 'Add Exam Type'}>

            {(errors.detail || errors.non_field_errors) && (
              <div className="mb-4 p-3 bg-red-50 text-red-700 rounded-lg text-sm">
                {errors.detail || errors.non_field_errors}
              </div>
            )}

            <form onSubmit={handleSubmit} className="space-y-4">
              <div>
                <label className="label">Name *</label>
                <input
                  type="text" value={form.name}
                  onChange={e => setForm(p => ({ ...p, name: e.target.value }))}
                  className="input w-full" required placeholder="e.g. Mid-Term Exam"
                />
                {errors.name && <p className="text-xs text-red-600 mt-1">{errors.name}</p>}
              </div>
              <fieldset>
                <legend className="label">Kind *</legend>
                <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
                  {[
                    [false, 'Exam', 'Usually for all classes. Decides the report card.'],
                    [true, 'Test', 'For any class. On a report card only if you add it.'],
                  ].map(([isTest, label, hint]) => (
                    <label key={label} className={`flex items-start gap-2 p-3 rounded-lg border text-sm cursor-pointer ${form.is_test === isTest ? 'border-primary-500 bg-primary-50' : 'border-gray-200'}`}>
                      <input
                        type="radio" name="kind" checked={form.is_test === isTest} className="mt-0.5"
                        onChange={() => setForm(p => ({ ...p, is_test: isTest, is_final: isTest ? false : p.is_final }))}
                      />
                      <span>{label}<span className="block text-xs text-gray-500">{hint}</span></span>
                    </label>
                  ))}
                </div>
                {errors.is_test && <p className="text-xs text-red-600 mt-1">{errors.is_test}</p>}
              </fieldset>
              <div>
                <label className="label">Weight (%)</label>
                <input
                  type="number" step="0.01" min="0" max="100" value={form.weight}
                  onChange={e => setForm(p => ({ ...p, weight: e.target.value }))}
                  className="input w-32"
                />
                <p className="text-xs text-gray-400 mt-1">Weightage toward the overall grade (default 100%)</p>
              </div>
              {!form.is_test && <label className="flex items-start gap-2 text-sm text-gray-700 cursor-pointer">
                <input
                  type="checkbox" checked={form.is_final}
                  onChange={e => setForm(p => ({ ...p, is_final: e.target.checked }))}
                  className="mt-0.5"
                />
                <span>
                  Final exam
                  <span className="block text-xs text-gray-400">Only final exams decide promotion; report cards show the Promoted / Not Promoted choice for these.</span>
                </span>
              </label>}
              {warnings.length > 0 && (
                <div role="status" className="p-3 bg-amber-50 border border-amber-200 text-amber-800 rounded-lg text-xs space-y-1">
                  {warnings.map(w => <p key={w}>{w}</p>)}
                </div>
              )}
              <div className="flex justify-end gap-3 pt-2">
                <button type="button" onClick={closeModal} className="px-4 py-2 text-sm text-gray-600 hover:bg-gray-100 rounded-lg">Cancel</button>
                <button type="submit" disabled={createMut.isPending || updateMut.isPending} className="btn-primary px-4 py-2 text-sm disabled:opacity-50">
                  {createMut.isPending || updateMut.isPending ? 'Saving...' : editId ? 'Update' : 'Create'}
                </button>
              </div>
            </form>
          </Modal>
      )}

      {examsOf && <ExamTypeExamsModal type={examsOf} onClose={() => setExamsOf(null)} />}

      <ConfirmModalRoot />
    </div>
  )
}
