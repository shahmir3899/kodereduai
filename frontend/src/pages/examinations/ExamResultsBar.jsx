import { useMutation, useQueryClient } from '@tanstack/react-query'
import { examinationsApi } from '../../services/api'
import { useAuth } from '../../contexts/AuthContext'
import { useToast } from '../../components/Toast'
import { TONE } from '../../components/ui/statusTones'

/**
 * Marks Entry: how far the picked exam is, over all its subjects, and Announce results for admins and principals.
 * Announces this one exam (one class), not the other classes of the same exam.
 */
export default function ExamResultsBar({ exam, unsaved, confirm }) {
  const { isSchoolAdmin } = useAuth()
  const { showSuccess, showError } = useToast()
  const queryClient = useQueryClient()
  const refresh = () => ['exams', 'examGroups', 'examResults', 'reportCard']
    .forEach((key) => queryClient.invalidateQueries({ queryKey: [key] }))

  const announce = useMutation({
    mutationFn: () => examinationsApi.announceExamResults(exam.id),
    onSuccess: () => { showSuccess('Results announced.'); refresh() },
    onError: (err) => {
      showError(err.response?.data?.detail || 'Failed to announce results.')
      refresh() // the counts here may be old
    },
  })

  const announced = exam.status === 'PUBLISHED'
  const entered = exam.marks_entered_count ?? 0
  const expected = exam.marks_expected_count ?? 0
  const ready = !!exam.marks_entry_complete

  const onAnnounce = async () => {
    const ok = await confirm({
      title: 'Announce results?',
      message: `Results of ${exam.name}${exam.class_name ? ` for ${exam.class_name}` : ''} (all subjects) become visible, and parents and students are notified.`,
      variant: 'warning', confirmLabel: 'Announce Results',
    })
    if (ok) announce.mutate()
  }

  if (announced) {
    return (
      <div className="mt-3 flex flex-wrap items-center gap-2 text-sm" role="status">
        <span className={`px-2.5 py-0.5 rounded-full text-xs font-medium ${TONE.success}`}>Results announced</span>
        <span className="text-amber-800">Changes to these marks show to parents and students at once.</span>
      </div>
    )
  }
  return (
    <div className="mt-3 flex flex-wrap items-center justify-between gap-3">
      <p className="text-sm text-gray-600">
        <strong>{entered} of {expected}</strong> marks entered in all subjects of this exam
        {isSchoolAdmin && !ready && <span className="block text-xs text-gray-500">Announce Results opens when every mark is in.</span>}
        {isSchoolAdmin && ready && unsaved && <span className="block text-xs text-amber-700">Save your marks first, then announce.</span>}
      </p>
      {isSchoolAdmin && (
        <button type="button" onClick={onAnnounce} disabled={!ready || unsaved || announce.isPending}
          className="btn-primary px-4 py-2 text-sm disabled:opacity-50 disabled:cursor-not-allowed">
          {announce.isPending ? 'Announcing...' : 'Announce Results'}
        </button>
      )}
    </div>
  )
}
