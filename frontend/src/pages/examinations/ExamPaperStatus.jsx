import { Link } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import Badge from '../../components/ui/Badge'
import Modal from '../../components/ui/Modal'
import Spinner from '../../components/ui/Spinner'
import { TONE } from '../../components/ui/statusTones'
import { questionPaperApi } from '../../services/api'

const STATE = {
  ready: ['Ready', TONE.success],
  draft: ['Draft', TONE.info],
  empty: ['Empty draft', TONE.warning],
  missing: ['No paper', TONE.danger],
}

/** kind: 'group' or 'for_exam'. Roles that do not work with papers get no rows: the server refuses them. */
export const useExamPaperStatus = (kind, id) => useQuery({
  queryKey: ['examPaperStatus', kind, String(id)],
  queryFn: () => questionPaperApi.getExamPaperStatus({ [kind]: id }),
  retry: false,
})

export function PaperCell({ row }) {
  if (!row) return '—'
  const [label, tone] = STATE[row.state]
  const paper = row.papers[0]
  const badge = <Badge colors={tone}>{label}</Badge>
  const differs = paper && row.state !== 'empty' && Number(paper.total_marks) !== Number(row.total_marks)
  return (
    <span className="inline-flex flex-wrap items-center justify-end gap-x-2 gap-y-1">
      {differs && <span className="text-xs text-amber-700">{Number(paper.total_marks)} marks, exam is out of {Number(row.total_marks)}</span>}
      {row.papers.length > 1 && <span className="text-xs text-gray-500">{row.papers.length} papers</span>}
      {paper ? <Link to={`/examinations/papers/${paper.id}`} title={paper.title}>{badge}</Link> : badge}
    </span>
  )
}

/** Which subjects of an exam have a paper, class by class. */
export default function ExamPaperStatusModal({ group, onClose }) {
  const { data, isLoading, isError } = useExamPaperStatus('group', group.id)
  const rows = data?.data || []
  const exams = [...new Map(rows.map((row) => [row.exam, row.class_name]))]
  const missing = rows.filter((row) => row.state === 'missing' || row.state === 'empty').length

  let body
  if (isLoading) body = <Spinner size="sm" className="mx-auto" />
  else if (isError) body = <p className="text-sm text-red-700">The papers could not be loaded.</p>
  else if (rows.length === 0) body = <p className="text-sm text-gray-500">This exam has no subjects yet.</p>
  else {
    body = (
      <div className="space-y-4">
        <p className="text-sm text-gray-700">{missing ? `${missing} of ${rows.length} subjects still need a paper.` : 'Every subject has a paper.'}</p>
        {exams.map(([exam, className]) => (
          <section key={exam}>
            <h3 className="text-sm font-medium text-gray-900 mb-1">{className}</h3>
            <ul className="border border-gray-200 rounded-lg divide-y divide-gray-100">
              {rows.filter((row) => row.exam === exam).map((row) => (
                <li key={row.exam_subject} className="flex items-center justify-between gap-3 px-3 py-2 text-sm">
                  <span className="text-gray-700">{row.subject_name}</span>
                  <PaperCell row={row} />
                </li>
              ))}
            </ul>
          </section>
        ))}
      </div>
    )
  }
  return <Modal open onClose={onClose} title={`Papers: ${group.name}`} size="lg">{body}</Modal>
}
