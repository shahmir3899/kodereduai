import { useEffect, useMemo, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import Button from '../../components/ui/Button'
import Field from '../../components/ui/Field'
import PageHeader from '../../components/ui/PageHeader'
import Spinner from '../../components/ui/Spinner'
import ClassSelector from '../../components/ClassSelector'
import { useToast } from '../../components/Toast'
import { useAcademicYear } from '../../contexts/AcademicYearContext'
import { useClassSubjects } from '../../hooks/useClassSubjects'
import { useSessionClasses } from '../../hooks/useSessionClasses'
import useTeacherScopedClasses from '../../hooks/useTeacherScopedClasses'
import { examinationsApi, lmsApi, questionPaperApi } from '../../services/api'
import { getClassSelectorScope, getResolvedMasterClassId } from '../../utils/classScope'
import BlockScanReview from './blocks/BlockScanReview'
import { capturedPaperToBlocks } from './blocks/blockDocument'
import { toPartsBlocks } from './blocks/partsDocument'

const POLL_MS = 2500
const MAX_BYTES = 10 * 1024 * 1024

const firstMessage = (error, fallback) => {
  const data = error?.response?.data
  if (typeof data?.detail === 'string') return data.detail
  const first = Object.values(data && typeof data === 'object' ? data : {})[0]
  const text = Array.isArray(first) ? first[0] : first
  return typeof text === 'string' ? text : fallback
}

/**
 * Upload a finished Word paper (docs/WORD_PAPER_QUESTION_MARKS_PLAN.md, batch 1): choose class, subject, exam and the
 * file -> the server reads its questions and marks -> check them (BlockScanReview) -> a saved paper, opened in the editor.
 */
export default function WordPaperPage() {
  const navigate = useNavigate()
  const queryClient = useQueryClient()
  const { showError, showSuccess } = useToast()
  const { activeAcademicYear } = useAcademicYear()
  const yearId = activeAcademicYear?.id

  const [classId, setClassId] = useState('')
  const [subjectId, setSubjectId] = useState('')
  const [examIds, setExamIds] = useState([]) // sections (2-A, 2-B) have separate exams but sit the same paper
  const [typedTitle, setTypedTitle] = useState(null) // null = follow "Exam - Class - Subject"
  const [file, setFile] = useState(null)
  const [groupId, setGroupId] = useState(null)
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

  const upload = useMutation({
    mutationFn: () => questionPaperApi.uploadWordPaper(file, masterClassId, subjectId),
    onSuccess: (res) => setGroupId(res.data.group_id),
    onError: (error) => showError(firstMessage(error, 'The file could not be uploaded. Please try again.')),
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
    setFile(null)
    setDraftId(null) // the class or exam may change too
  }

  useEffect(() => {
    if (groupId && page?.status === 'FAILED') {
      showError(page.error_message || 'This Word file could not be read.')
      setGroupId(null)
    }
  }, [groupId, page?.status, page?.error_message, showError])

  const save = useMutation({
    mutationFn: async (kept) => {
      let id = draftId
      if (!id) {
        const draft = await questionPaperApi.ensureDraft({
          class_obj: masterClassId,
          subject: subjectId,
          paper_title: title,
          ...(chosenExams.length && { exam: chosenExams[0].exam }),
          ...(result.header?.duration_minutes && { duration_minutes: Math.round(result.header.duration_minutes) }),
        })
        id = draft.data.id
        setDraftId(id)
      }
      const blocks = toPartsBlocks(capturedPaperToBlocks({ blocks: kept }))
      await questionPaperApi.saveDocument(id, { direction: result.direction || 'ltr', header: {}, blocks })
      // Only links the upload to the paper; the paper itself is already saved.
      await questionPaperApi.confirmPaperUpload(page.upload_id, { exam_paper_id: id, confirmed_data: { blocks: kept } }).catch(() => {})
      let markingError = ''
      if (chosenExams.length) {
        // The paper is saved either way; its questions can also be linked later with "Use for marks entry".
        try {
          const { data } = await questionPaperApi.getPaperMarking(id)
          await questionPaperApi.savePaperMarking(id, { rows: data.rows, exam_subjects: chosenExams.map((s) => s.id) })
        } catch (error) {
          markingError = firstMessage(error, 'Please use "Use for marks entry" on this page.')
        }
      }
      return { id, markingError }
    },
    onSuccess: ({ id, markingError }) => {
      queryClient.invalidateQueries({ queryKey: ['examPapersList'] })
      queryClient.invalidateQueries({ queryKey: ['examSubjects'] })
      if (markingError) showError(`The paper is saved, but not set up for marks entry. ${markingError}`)
      else showSuccess('The paper is saved. Check how it looks before you print it.')
      navigate(`/examinations/papers/${id}`)
    },
    onError: (error) => showError(firstMessage(error, 'The paper could not be saved. Please try again.')),
  })

  const chooseFile = (chosen) => {
    if (!chosen) return
    if (!chosen.name.toLowerCase().endsWith('.docx')) {
      showError('Choose a Word .docx file. In Word: File, Save As, "Word Document (.docx)".')
      return
    }
    if (chosen.size > MAX_BYTES) {
      showError('The Word file is too big (10 MB at most).')
      return
    }
    setFile(chosen)
  }

  const reading = upload.isPending || (!!groupId && !result)
  const ready = masterClassId && subjectId && title.trim() && file

  return (
    <div className="max-w-4xl mx-auto px-4 sm:px-6 py-6">
      <PageHeader title="Upload Word Paper" subtitle="Turn a finished Word paper into a saved paper with its questions and marks" className="mb-6" />

      {result ? (
        <div className="card">
          <p className="text-sm font-medium text-gray-900 mb-3 break-words">{title}</p>
          <BlockScanReview
            word
            result={result}
            examTotal={examTotal}
            saving={save.isPending}
            onStartOver={startAgain}
            onAccept={(kept) => save.mutate(kept)}
          />
        </div>
      ) : reading ? (
        <div className="card text-center py-12 space-y-3" role="status">
          <Spinner size="md" className="mx-auto" />
          <p className="text-sm font-medium text-gray-900">Reading {file?.name}</p>
          <p className="text-sm text-gray-500">This takes about a minute. Please keep this page open.</p>
          {statusFailed && <Button variant="secondary" onClick={() => refetch()}>Check again</Button>}
        </div>
      ) : (
        <form className="card space-y-4" onSubmit={(e) => { e.preventDefault(); if (ready) upload.mutate() }}>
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
          <Field label="Word file" required hint="A .docx file, 10 MB at most. The file itself is not kept; only its questions and pictures are.">
            <input
              type="file"
              accept=".docx,application/vnd.openxmlformats-officedocument.wordprocessingml.document"
              className="block w-full text-sm"
              onChange={(e) => chooseFile(e.target.files?.[0])}
            />
          </Field>
          <p className="text-sm text-gray-500">
            Best for typed papers. If the pages are mostly pictures or drawings, the photo scan in the Paper Builder works better.
          </p>
          <div className="flex justify-end gap-3">
            <Button type="button" variant="secondary" onClick={() => navigate('/academics/papers')}>Cancel</Button>
            <Button type="submit" disabled={!ready}>Read the paper</Button>
          </div>
        </form>
      )}
    </div>
  )
}
