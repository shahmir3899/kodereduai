import { useState } from 'react'
import { useMutation } from '@tanstack/react-query'
import Modal from '../../components/ui/Modal'
import { examinationsApi } from '../../services/api'

// An exam with marks can't be deleted (it would take the marks with it), so clearing them is a separate,
// deliberate step: typing the exam name guards against a wrong click, and the server logs who cleared what.
export default function ClearMarksModal({ exam, onClose, onCleared }) {
  const [typed, setTyped] = useState('')
  const [error, setError] = useState('')
  const matches = typed.trim() === exam.name.trim()
  const clearMut = useMutation({
    mutationFn: () => examinationsApi.clearExamMarks(exam.id, typed.trim()),
    onSuccess: (res) => onCleared(res.data?.marks_removed ?? 0),
    onError: (err) => setError(err.response?.data?.detail || 'Could not clear the marks.'),
  })

  return (
    <Modal open onClose={onClose} title="Clear all marks" size="sm">
      <p className="text-sm text-gray-600 dark:text-gray-300 mb-3">
        This removes every mark in <strong>{exam.name}</strong>
        {exam.marks_entered_count ? ` (${exam.marks_entered_count} entered)` : ''}. It can't be undone.
        After that, the exam can be deleted.
      </p>
      <label className="block text-sm text-gray-700 dark:text-gray-200 mb-1">Type the exam name to confirm</label>
      <input
        value={typed}
        onChange={(e) => { setTyped(e.target.value); setError('') }}
        placeholder={exam.name}
        className="input w-full mb-2"
        autoFocus
      />
      {error && <p className="text-sm text-red-600 mb-2">{error}</p>}
      <div className="flex gap-3 mt-3">
        <button onClick={onClose} className="flex-1 px-4 py-2 border border-gray-300 dark:border-gray-600 rounded-lg text-sm">
          Cancel
        </button>
        <button
          onClick={() => clearMut.mutate()}
          disabled={!matches || clearMut.isPending}
          className="flex-1 px-4 py-2 rounded-lg text-sm bg-red-600 text-white hover:bg-red-700 disabled:opacity-50"
        >
          {clearMut.isPending ? 'Clearing...' : 'Clear all marks'}
        </button>
      </div>
    </Modal>
  )
}
