import { useEffect, useMemo, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import Button from '../../components/ui/Button'
import Field from '../../components/ui/Field'
import PageHeader from '../../components/ui/PageHeader'
import Spinner from '../../components/ui/Spinner'
import ClassSelector from '../../components/ClassSelector'
import { useToast } from '../../components/Toast'
import { useConfirmModal } from '../../components/ConfirmModal'
import { useAcademicYear } from '../../contexts/AcademicYearContext'
import { useClassSubjects } from '../../hooks/useClassSubjects'
import { useSessionClasses } from '../../hooks/useSessionClasses'
import useTeacherScopedClasses from '../../hooks/useTeacherScopedClasses'
import { examinationsApi, lmsApi, questionPaperApi } from '../../services/api'
import { getClassSelectorScope, getResolvedMasterClassId } from '../../utils/classScope'
import BlockScanReview from './blocks/BlockScanReview'
import BulkWordPapers, { MAX_FILES } from './BulkWordPapers'
import { usePaperAiOff } from '../../hooks/usePaperAiOff'
import { AI_CONFIRM, AI_OFF, POLL_MS, firstMessage, isWordFile, saveWordPaper, wordFileProblem } from './wordPaper'

/**
 * Upload a finished Word or PDF paper (docs/WORD_PAPER_QUESTION_MARKS_PLAN.md, batch 1): choose class, subject, exam and the
 * file -> the server reads its questions and marks -> check them (BlockScanReview) -> a saved paper, opened in the editor.
 */
export default function WordPaperPage() {
  const navigate = useNavigate()
  const queryClient = useQueryClient()
  const { showError, showSuccess } = useToast()
  const { confirm, ConfirmModalRoot } = useConfirmModal()
  const { activeAcademicYear } = useAcademicYear()
  const yearId = activeAcademicYear?.id

  const [classId, setClassId] = useState('')
  const [subjectId, setSubjectId] = useState('')
  const [examIds, setExamIds] = useState([]) // sections (2-A, 2-B) have separate exams but sit the same paper
  const [typedTitle, setTypedTitle] = useState(null) // null = follow "Exam - Class - Subject"
  const [file, setFile] = useState(null)
  const [manyFiles, setManyFiles] = useState(null)
  const [groupId, setGroupId] = useState(null)
  const [offerAI, setOfferAI] = useState(false) // the file could not be read without it
  // The reading without AI, to go back to when the AI cannot read the file.
  const [freeGroupId, setFreeGroupId] = useState(null)
  // The draft made by a save that then failed: a retry fills it instead of leaving an empty paper behind.
  const [draftId, setDraftId] = useState(null)

  const chooseClass = (value) => {
    setClassId(value)
    setSubjectId('')
    setExamIds([])
  }

  const { sessionClasses } = useSessionClasses(yearId)
  const masterClassId = getResolvedMasterClassId(classId, yearId, sessionClasses)
  const { subjects, isLoading: subjectsLoading } = useClassSubjects(masterClassId)
  const { classOptions } = useTeacherScopedClasses({
    academicYearId: yearId,
    selectedClass: classId,
    setSelectedClass: chooseClass,
    autoSelectFirst: true,
    queryKey: 'teacherWordPaperClasses',
    // Class teacher or subject teacher, as in the Paper Builder.
    fetchClasses: () => lmsApi.getMyLessonPlanClasses(),
  })

  const { data: examSubjectsRes } = useQuery({
    queryKey: ['examSubjects', 'class', yearId, masterClassId],
    queryFn: () => examinationsApi.getExamSubjects({ academic_year: yearId, class_obj: masterClassId, page_size: 9999 }),
    enabled: !!yearId && !!masterClassId,
  })
  const examOptions = (examSubjectsRes?.data?.results || []).filter((s) => String(s.subject) === String(subjectId))
  const chosenExams = examOptions.filter((s) => examIds.includes(s.exam))
  // One total to check against: exams that differ are checked one by one in Marks Entry.
  const examTotals = new Set(chosenExams.map((s) => Number(s.total_marks)))
  const examTotal = examTotals.size === 1 ? [...examTotals][0] : null

  const className = useMemo(() => {
    const own = sessionClasses.find((c) => String(c.id) === String(classId))
    const option = (classOptions || []).find((c) => String(c.id) === String(classId))
    return own?.display_name || own?.label || own?.class_obj_name || option?.name || option?.label || ''
  }, [sessionClasses, classOptions, classId])
  const subject = subjects.find((s) => String(s.id) === String(subjectId))
  const title = typedTitle ?? [chosenExams[0]?.exam_name, className, subject?.name].filter(Boolean).join(' - ')

  const { aiOff, recheckAi } = usePaperAiOff()
  const upload = useMutation({
    mutationFn: (ai = false) => questionPaperApi.uploadWordPaper(file, masterClassId, subjectId, ai),
    onSuccess: (res, ai) => {
      setFreeGroupId(ai ? groupId : null)
      setGroupId(res.data.group_id)
    },
    onError: (error) => {
      showError(firstMessage(error, 'The file could not be uploaded. Please try again.'))
      recheckAi()
    },
  })

  const { data: statusRes, isError: statusFailed, refetch } = useQuery({
    queryKey: ['paperGroupStatus', groupId, 1],
    queryFn: () => questionPaperApi.getPaperGroupStatus(groupId, 1),
    enabled: !!groupId,
    // Stop asking once the file is read: the review below must not be redrawn while it is being edited.
    refetchInterval: (query) => (['EXTRACTED', 'FAILED', 'CONFIRMED'].includes(query.state.data?.data?.pages?.[0]?.status) ? false : POLL_MS),
    refetchOnWindowFocus: false,
  })
  const page = statusRes?.data?.pages?.[0]
  const result = groupId ? statusRes?.data?.result : null

  const startAgain = () => {
    setGroupId(null)
    setFreeGroupId(null)
    setOfferAI(false)
    setFile(null)
    setDraftId(null) // the class or exam may change too
  }

  const resetUpload = upload.reset
  useEffect(() => {
    if (groupId && page?.status === 'FAILED') {
      showError(page.error_message || 'This file could not be read.')
      if (page.free) setOfferAI(true)
      recheckAi()
      setGroupId(freeGroupId)
      setFreeGroupId(null)
      resetUpload() // so "Read with AI" can be tried again
    }
  }, [groupId, freeGroupId, page?.status, page?.error_message, page?.free, showError, resetUpload, recheckAi])

  const save = useMutation({
    mutationFn: (kept) => saveWordPaper({
      result, uploadId: page.upload_id, kept, classId: masterClassId, subjectId, title, exams: chosenExams, draftId, onDraft: setDraftId,
    }),
    onSuccess: ({ id, markingError }) => {
      queryClient.invalidateQueries({ queryKey: ['examPapersList'] })
      queryClient.invalidateQueries({ queryKey: ['examSubjects'] })
      if (markingError) showError(`The paper is saved, but not set up for marks entry. ${markingError}`)
      else showSuccess('The paper is saved. Check how it looks before you print it.')
      navigate(`/examinations/papers/${id}`)
    },
    onError: (error) => showError(firstMessage(error, 'The paper could not be saved. Please try again.')),
  })

  const chooseFiles = (list) => {
    const files = [...(list || [])]
    if (!files.length) return
    const problems = files.map(wordFileProblem)
    const bad = problems.findIndex(Boolean)
    if (bad >= 0) showError(files.length > 1 ? `${files[bad].name}: ${problems[bad]}` : problems[bad])
    else if (files.length > MAX_FILES) showError(`Choose ${MAX_FILES} files at most at a time.`)
    else if (files.length > 1) setManyFiles(files)
    else {
      setFile(files[0])
      setOfferAI(false)
    }
  }

  const readWithAI = async () => {
    if (await confirm(AI_CONFIRM)) upload.mutate(true)
  }

  const wait = upload.variables ? 'This takes about a minute.' : isWordFile(file) ? 'This takes a few seconds.' : 'This can take a minute.'
  const reading = upload.isPending || (!!groupId && !result)
  const ready = masterClassId && subjectId && title.trim() && file

  return (
    <div className="max-w-4xl mx-auto px-4 sm:px-6 py-6">
      <PageHeader title="Upload Paper" subtitle="Turn a finished Word or PDF paper into a saved paper with its questions and marks" className="mb-6" />

      {manyFiles ? (
        <BulkWordPapers files={manyFiles} onDone={() => setManyFiles(null)} />
      ) : result && !reading ? (
        <div className="card">
          <p className="text-sm font-medium text-gray-900 mb-3 break-words">{title}</p>
          <BlockScanReview
            key={groupId}
            word
            result={result}
            examTotal={examTotal}
            saving={save.isPending}
            onStartOver={startAgain}
            aiOff={aiOff}
            onReadWithAI={page?.free ? readWithAI : null}
            onAccept={(kept) => save.mutate(kept)}
          />
        </div>
      ) : reading ? (
        <div className="card text-center py-12 space-y-3" role="status">
          <Spinner size="md" className="mx-auto" />
          <p className="text-sm font-medium text-gray-900">Reading {file?.name}</p>
          <p className="text-sm text-gray-500">{wait} Please keep this page open.</p>
          {statusFailed && <Button variant="secondary" onClick={() => refetch()}>Check again</Button>}
        </div>
      ) : (
        <form className="card space-y-4" onSubmit={(e) => { e.preventDefault(); if (ready) upload.mutate(false) }}>
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
            <Field label="Class" required>
              <ClassSelector
                value={classId}
                onChange={(e) => chooseClass(e.target.value)}
                className="input w-full"
                scope={getClassSelectorScope(yearId)}
                academicYearId={yearId}
                classes={classOptions || undefined}
              />
            </Field>
            <Field label="Subject" required>
              <select className="input w-full" value={subjectId} onChange={(e) => setSubjectId(e.target.value)} disabled={!masterClassId || subjectsLoading}>
                <option value="">{!masterClassId ? 'Select class first' : subjectsLoading ? 'Loading subjects...' : 'Select subject'}</option>
                {subjects.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}
              </select>
            </Field>
          </div>
          <fieldset>
            <legend className="label">Exams</legend>
            {!subjectId ? <p className="text-sm text-gray-500">Select the class and subject first.</p>
              : examOptions.length === 0 ? <p className="text-sm text-gray-500">No exam has this subject yet. You can link the paper later.</p>
                : examOptions.map((s) => (
                  <label key={s.id} className="flex items-start gap-2 py-1 text-sm text-gray-700">
                    <input
                      type="checkbox"
                      className="mt-0.5 rounded border-gray-300"
                      checked={examIds.includes(s.exam)}
                      onChange={(e) => setExamIds((prev) => (e.target.checked ? [...prev, s.exam] : prev.filter((x) => x !== s.exam)))}
                    />
                    {s.exam_name}, out of {Number(s.total_marks)} marks
                  </label>
                ))}
            <p className="mt-1 text-xs text-gray-500">Marks of the chosen exams can then be entered question by question.</p>
          </fieldset>
          <Field label="Paper title" required>
            <input className="input w-full" maxLength={250} value={title} onChange={(e) => setTypedTitle(e.target.value || null)} />
          </Field>
          <Field label="Word or PDF file" required hint="A .docx or .pdf file, 10 MB and 15 PDF pages at most. Choose several to upload them together. The file itself is not kept; only its questions and pictures are.">
            <input
              type="file"
              accept=".docx,.pdf,application/pdf,application/vnd.openxmlformats-officedocument.wordprocessingml.document"
              className="block w-full text-sm"
              multiple
              onChange={(e) => chooseFiles(e.target.files)}
            />
          </Field>
          <p className="text-sm text-gray-500">
            If you have both, upload the Word file: its wording is copied exactly. A PDF in Urdu, or a scanned one, is read by AI, so proofread it.
          </p>
          {offerAI && (
            <div className="flex flex-wrap items-center gap-3 p-3 rounded-lg bg-amber-50 border border-amber-200" role="alert">
              <p className="flex-1 min-w-[12rem] text-sm text-amber-800">This file could not be read without AI.{aiOff && ` ${AI_OFF}`}</p>
              <Button type="button" size="sm" disabled={!ready || aiOff} onClick={() => upload.mutate(true)}>Read with AI</Button>
            </div>
          )}
          <div className="flex justify-end gap-3">
            <Button type="button" variant="secondary" onClick={() => navigate('/academics/papers')}>Cancel</Button>
            <Button type="submit" disabled={!ready}>Read the paper</Button>
          </div>
        </form>
      )}
      <ConfirmModalRoot />
    </div>
  )
}
