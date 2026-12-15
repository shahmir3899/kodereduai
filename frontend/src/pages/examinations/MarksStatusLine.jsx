import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { examinationsApi } from '../../services/api'
import { marksStatus, missingText } from './marksStatus'

const TONES = { ready: 'text-green-700', waiting: 'text-amber-700' }

/** Under a class exam: whether its results can be announced, and if not, which subjects and students are left. */
export default function MarksStatusLine({ exam, className = '' }) {
  const [open, setOpen] = useState(false)
  const status = marksStatus(exam)
  // The ['exams'] root: saving or clearing marks refreshes this together with the counts next to it.
  const { data, isLoading, isError, refetch } = useQuery({
    queryKey: ['exams', 'marksMissing', exam.id],
    queryFn: () => examinationsApi.getMarksMissing(exam.id),
    enabled: open && status.canList,
    staleTime: 0,
  })
  if (!exam.is_active || status.tone === 'done') return null
  const subjects = data?.data?.subjects || []
  return (
    <div className={`text-xs ${className}`}>
      <p className={TONES[status.tone]}>
        {status.text}
        {status.canList && (
          <button type="button" onClick={() => setOpen((o) => !o)} aria-expanded={open} className="ml-2 py-1 text-primary-600 hover:underline">
            {open ? 'Hide' : "See what's missing"}
          </button>
        )}
      </p>
      {open && status.canList && (
        <div className="mt-1 p-2 rounded-lg bg-amber-50 border border-amber-200 text-left text-gray-700 whitespace-normal break-words max-w-md">
          {isLoading ? 'Loading...'
            : isError ? <>Could not load this. <button type="button" onClick={() => refetch()} className="text-primary-600 hover:underline">Try again</button></>
            : subjects.length === 0 ? 'Nothing is missing any more. Reload the page.'
            : (
              <ul className="space-y-1">
                {subjects.map((s) => <li key={s.exam_subject}><strong>{s.subject_name}</strong>: {missingText(s)}</li>)}
              </ul>
            )}
        </div>
      )}
    </div>
  )
}
