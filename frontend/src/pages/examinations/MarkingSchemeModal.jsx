import { useEffect, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import Button from '../../components/ui/Button'
import Modal from '../../components/ui/Modal'
import Spinner from '../../components/ui/Spinner'
import { useToast } from '../../components/Toast'
import { examinationsApi, questionPaperApi } from '../../services/api'
import { schemeTotal } from './questionMarks'

/**
 * The questions marks are entered for.
 * - paperId: opened from a paper ("Use for marks entry"): choose which exams it is for.
 * - examSubject (+ classId): opened from Marks Entry, for that one exam subject; a paper can be picked to fill the list.
 */
export default function MarkingSchemeModal({ paperId = null, examSubject = null, classId = null, onClose }) {
  const queryClient = useQueryClient()
  const { showError, showSuccess } = useToast()
  const [rows, setRows] = useState(null)
  const [chosen, setChosen] = useState([]) // exam subject ids (from a paper)
  const [pickedPaper, setPickedPaper] = useState('')
  const [filling, setFilling] = useState(false)

  const { data: paperRes, isFetching: paperLoading, isError: paperFailed } = useQuery({
    queryKey: ['paperMarking', paperId],
    queryFn: () => questionPaperApi.getPaperMarking(paperId),
    enabled: !!paperId,
    staleTime: 0,
    refetchOnWindowFocus: false,
  })
  const { data: schemeRes, isFetching: schemeLoading, isError: schemeFailed } = useQuery({
    queryKey: ['markingScheme', String(examSubject?.id)],
    queryFn: () => examinationsApi.getMarkingScheme(examSubject.id),
    enabled: !!examSubject,
    staleTime: 0,
    refetchOnWindowFocus: false,
  })
  const { data: papersRes } = useQuery({
    queryKey: ['papersForMarking', classId, examSubject?.subject],
    queryFn: () => questionPaperApi.getExamPapers({ class_obj: classId, subject: examSubject.subject, page_size: 200 }),
    enabled: !!examSubject && !!classId,
  })
  // Only fresh data: the paper may have been edited since this was last opened.
  const paper = paperLoading ? null : paperRes?.data
  const scheme = schemeLoading ? null : schemeRes?.data
  const papers = papersRes?.data?.results || []
  const highest = scheme?.highest || {}

  useEffect(() => {
    if (rows) return
    if (paper) {
      const using = paper.targets.filter((t) => t.paper === paper.paper)
      const start = using.length ? using : paper.targets.filter((t) => t.exam === paper.exam)
      setChosen(start.map((t) => t.exam_subject))
      setRows(using[0]?.rows?.length ? using[0].rows : paper.rows)
    } else if (scheme) {
      setRows(scheme.rows)
      setPickedPaper(scheme.paper ? String(scheme.paper) : '')
    }
  }, [paper, scheme, rows])

  const fillFromPaper = async (id) => {
    setPickedPaper(id)
    if (!id) return
    setFilling(true)
    try {
      const { data } = await questionPaperApi.getPaperMarking(id)
      setRows(data.rows)
    } catch {
      showError('The paper could not be read.')
    }
    setFilling(false)
  }

  const finish = (message) => {
    queryClient.invalidateQueries({ queryKey: ['markingScheme'] })
    queryClient.invalidateQueries({ queryKey: ['paperMarking'] })
    queryClient.invalidateQueries({ queryKey: ['examSubjects'] })
    showSuccess(message)
    onClose()
  }
  const fail = (error) => showError(error?.response?.data?.detail || 'The questions could not be saved.')
  const save = useMutation({
    mutationFn: () => (paperId
      ? questionPaperApi.savePaperMarking(paperId, { rows, exam_subjects: chosen })
      : examinationsApi.saveMarkingScheme(examSubject.id, { rows, paper: pickedPaper || null })),
    onSuccess: () => finish('Questions saved for marks entry.'),
    onError: fail,
  })
  const remove = useMutation({
    mutationFn: () => examinationsApi.deleteMarkingScheme(examSubject.id),
    onSuccess: () => finish('Marks are now entered as totals only.'),
    onError: fail,
  })

  const edit = (index, patch) => setRows((prev) => prev.map((row, i) => (i === index ? { ...row, ...patch } : row)))
  const addRow = () => setRows((prev) => [
    ...prev, { key: `n${Date.now().toString(36)}${prev.length}`, label: String(prev.length + 1), title: '', max: '' },
  ])
  const total = schemeTotal(rows)
  let targets = []
  if (paper) targets = paper.targets.filter((t) => chosen.includes(t.exam_subject))
  else if (examSubject) targets = [{ exam_name: '', total_marks: examSubject.total_marks }]
  const wrong = targets.filter((t) => Number(t.total_marks) !== total)
  const badRow = (rows || []).some((row) => !(Number(row.max) > 0))
  const canSave = rows?.length > 0 && !badRow && targets.length > 0 && !save.isPending && !filling

  return (
    <Modal
      onClose={onClose}
      closeOnBackdrop={false}
      size="2xl"
      title={paperId ? 'Use for marks entry' : `Marks by question: ${examSubject.subject_name}`}
      footer={(
        <>
          {scheme?.rows?.length > 0 && Object.keys(highest).length === 0 && (
            <Button variant="secondary" disabled={remove.isPending} onClick={() => remove.mutate()}>Remove</Button>
          )}
          <Button variant="secondary" onClick={onClose}>Cancel</Button>
          <Button disabled={!canSave} onClick={() => save.mutate()}>{save.isPending ? 'Saving…' : 'Save'}</Button>
        </>
      )}
    >
      {(paperFailed || schemeFailed) ? (
        <p className="text-sm text-red-600">This could not be loaded. Please close it and try again.</p>
      ) : !rows ? <Spinner size="md" className="mx-auto" /> : (
        <div className="space-y-4">
          {paper && (
            <fieldset>
              <legend className="label">Which exams is this paper for?</legend>
              {paper.targets.length === 0 && <p className="text-sm text-amber-700">No exam has this class and subject yet. Create the exam first.</p>}
              {paper.targets.map((t) => (
                <label key={t.exam_subject} className="flex items-start gap-2 py-1 text-sm text-gray-700">
                  <input
                    type="checkbox"
                    className="mt-0.5 rounded border-gray-300"
                    checked={chosen.includes(t.exam_subject)}
                    onChange={(e) => setChosen((prev) => (e.target.checked ? [...prev, t.exam_subject] : prev.filter((id) => id !== t.exam_subject)))}
                  />
                  <span>
                    {t.exam_name}{t.section ? ` (${t.section})` : ''}, out of {t.total_marks}
                    {t.rows.length > 0 && t.paper !== paper.paper && <span className="text-amber-700"> · replaces its present questions</span>}
                  </span>
                </label>
              ))}
            </fieldset>
          )}
          {examSubject && papers.length > 0 && (
            <div>
              <label className="label" htmlFor="marking-paper">Take the questions from a paper</label>
              <select id="marking-paper" className="input w-full" value={pickedPaper} disabled={filling} onChange={(e) => fillFromPaper(e.target.value)}>
                <option value="">Choose a paper</option>
                {papers.map((p) => <option key={p.id} value={p.id}>{p.paper_title}</option>)}
              </select>
            </div>
          )}

          <div className="space-y-2">
            {rows.length > 0 && (
              <div className="flex gap-2 text-xs text-gray-500">
                <span className="w-16">Number</span><span className="flex-1">Question</span><span className="w-20">Marks</span><span className="w-8" />
              </div>
            )}
            {rows.map((row, index) => {
              const given = highest[row.key] !== undefined
              return (
                <div key={row.key} className="flex gap-2 items-center">
                  <input className="input w-16 px-2 py-1 text-sm" maxLength={12} value={row.label} aria-label={`Number of row ${index + 1}`} onChange={(e) => edit(index, { label: e.target.value })} />
                  <input className="input flex-1 min-w-0 px-2 py-1 text-sm" maxLength={120} value={row.title} aria-label={`Question in row ${index + 1}`} onChange={(e) => edit(index, { title: e.target.value })} />
                  <input type="number" min="0" step="0.5" className={`input w-20 px-2 py-1 text-sm ${Number(row.max) > 0 ? '' : 'border-red-400'}`} value={row.max ?? ''} aria-label={`Marks of row ${index + 1}`} onChange={(e) => edit(index, { max: e.target.value })} />
                  <button
                    type="button"
                    className="w-8 text-gray-500 hover:text-red-600 disabled:opacity-30"
                    disabled={given}
                    title={given ? 'Marks are already entered for this question' : 'Remove'}
                    aria-label={`Remove row ${index + 1}`}
                    onClick={() => setRows((prev) => prev.filter((_, i) => i !== index))}
                  >✕</button>
                </div>
              )
            })}
            <button type="button" className="text-sm text-primary-600 hover:underline" onClick={addRow}>+ Add a question (or Oral, Notebook…)</button>
          </div>

          {rows.length > 0 && targets.length > 0 && (
            <p role="status" className={`text-sm rounded-lg px-3 py-2 border ${wrong.length ? 'text-amber-800 bg-amber-50 border-amber-200' : 'text-green-800 bg-green-50 border-green-200'}`}>
              {wrong.length === 0
                ? `${total} marks: the questions add up to the exam total.`
                : `The questions add up to ${total}, but ${wrong[0].exam_name || 'the exam'} is out of ${Number(wrong[0].total_marks)}. You can save now; marks by question open when the two are equal.`}
            </p>
          )}
        </div>
      )}
    </Modal>
  )
}
