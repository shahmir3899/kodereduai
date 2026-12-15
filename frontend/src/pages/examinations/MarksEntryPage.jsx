import { useState, useEffect, useMemo, useRef } from 'react'
import { useSearchParams } from 'react-router-dom'
import { TONE } from '../../components/ui/statusTones'
import PageHeader from '../../components/ui/PageHeader'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { examinationsApi, studentsApi } from '../../services/api'
import { KindOptions } from './examKind'
import { useAcademicYear } from '../../contexts/AcademicYearContext'
import { useToast } from '../../components/Toast'
import ClassSelector from '../../components/ClassSelector'
import TeacherScopeSummary from '../../components/teacher/TeacherScopeSummary'
import TeacherScopeBadge, { TeacherScopeHint, useTeacherScopeLookup } from '../../components/teacher/TeacherScopeBadge'
// xlsx (~400 KB) is loaded when a marks file is uploaded, not when the page opens.
import { useSessionClasses } from '../../hooks/useSessionClasses'
import useTeacherScopedClasses from '../../hooks/useTeacherScopedClasses'
import useLeaveGuard from '../../hooks/useLeaveGuard'
import { getClassSelectorScope, getResolvedMasterClassId, resolveSessionClassId } from '../../utils/classScope'
import Spinner from '../../components/ui/Spinner'
import { useConfirmModal } from '../../components/ConfirmModal'
import MarkingSchemeModal from './MarkingSchemeModal'
import MarkInput from './MarkInput'
import QuestionMarksGrid from './QuestionMarksGrid'
import ExamResultsBar from './ExamResultsBar'
import {
  applyUploaded, keepQuestionMarks, losingMessage, markSaved, mergeFreshRows, parseMarksSheet, questionHint, questionPayload,
  rowsLosingQuestionMarks,
  savedFields, summarizeRows, totalPayload,
} from './questionMarks'

export default function MarksEntryPage() {
  const queryClient = useQueryClient()
  const { activeAcademicYear } = useAcademicYear()
  const fileInputRef = useRef(null)

  // Selection state
  const [selectedExamId, setSelectedExamId] = useState('')
  const [selectedSubjectId, setSelectedSubjectId] = useState('')
  const [selectedExamType, setSelectedExamType] = useState('')
  const [yearFilter, setYearFilter] = useState('')
  const [classFilter, setClassFilter] = useState('')

  const { sessionClasses } = useSessionClasses(yearFilter)
  const classSelectorScope = getClassSelectorScope(yearFilter)
  const resolvedClassFilter = getResolvedMasterClassId(classFilter, yearFilter, sessionClasses)
  const {
    isTeacher,
    showAllOption,
    classOptions: teacherClassOptions,
  } = useTeacherScopedClasses({
    academicYearId: yearFilter || undefined,
    selectedClass: classFilter,
    setSelectedClass: setClassFilter,
    autoSelectFirst: true,
    // Class teacher or subject teacher, per year: the server lets both enter marks for what they teach.
    queryKey: `myMarksEntryClasses-${yearFilter}`,
    fetchClasses: () => examinationsApi.getMyMarksClasses(yearFilter ? { academic_year: yearFilter } : undefined),
  })
  const { classifyScope, isTeacherEnabled } = useTeacherScopeLookup({ academicYearId: yearFilter || undefined })

  // Sync year filter with global session switcher. Another session has other exams, so start over.
  const yearRef = useRef('')
  useEffect(() => {
    if (!activeAcademicYear?.id) return
    const next = String(activeAcademicYear.id)
    if (yearRef.current && yearRef.current !== next) {
      setClassFilter('')
      setSelectedExamId('')
      setSelectedSubjectId('')
      setMarksData([])
    }
    yearRef.current = next
    setYearFilter(next)
  }, [activeAcademicYear?.id])

  // Marks grid state
  const [marksData, setMarksData] = useState([])
  const [saveMsg, setSaveMsg] = useState('')
  const { showSuccess, showError } = useToast()
  const [downloading, setDownloading] = useState(false)
  const [totalOnly, setTotalOnly] = useState(false)
  const [showScheme, setShowScheme] = useState(false)
  const { confirm, ConfirmModalRoot } = useConfirmModal()

  const sortByRollNumber = (rows) => {
    const parseRoll = (value) => {
      const text = String(value || '').trim()
      if (!text) return { empty: true, num: Number.POSITIVE_INFINITY, text: '' }
      const num = Number.parseInt(text, 10)
      if (Number.isNaN(num)) return { empty: false, num: Number.POSITIVE_INFINITY, text: text.toLowerCase() }
      return { empty: false, num, text: text.toLowerCase() }
    }

    return [...rows].sort((a, b) => {
      const ra = parseRoll(a.student_roll)
      const rb = parseRoll(b.student_roll)
      if (ra.empty !== rb.empty) return ra.empty ? 1 : -1
      if (ra.num !== rb.num) return ra.num - rb.num
      return ra.text.localeCompare(rb.text)
    })
  }

  // Queries
  const { data: examTypesRes } = useQuery({
    queryKey: ['examTypesForMarksEntry'],
    queryFn: () => examinationsApi.getExamTypes({ page_size: 9999, is_active: true }),
  })

  const { data: examsRes } = useQuery({
    // Opened afresh: it also says how many marks are in and whether the results are announced.
    queryKey: ['exams', yearFilter, classFilter, resolvedClassFilter, selectedExamType],
    queryFn: () => examinationsApi.getExams({
      academic_year: yearFilter || undefined,
      class_obj: resolvedClassFilter || undefined,
      exam_type: selectedExamType || undefined,
      include_marks_status: true,
      page_size: 9999,
    }),
    enabled: !!selectedExamType,
    staleTime: 0,
  })

  // None of these show the last exam's or subject's data while the new one loads: that put one subject's marks on
  // screen under another, and Save wrote them there.
  const { data: examSubjectsRes, isLoading: examSubjectsLoading, isError: examSubjectsFailed } = useQuery({
    queryKey: ['examSubjects', selectedExamId],
    queryFn: () => examinationsApi.getExamSubjects({ exam: selectedExamId, page_size: 9999 }),
    enabled: !!selectedExamId,
  })

  const { data: marksRes, isLoading: marksLoading, isError: marksFailed, refetch: refetchMarks } = useQuery({
    queryKey: ['marks', selectedSubjectId],
    queryFn: () => examinationsApi.getMarks({ exam_subject: selectedSubjectId, page_size: 9999 }),
    enabled: !!selectedSubjectId,
    staleTime: 0,
  })

  const examTypes = examTypesRes?.data?.results || examTypesRes?.data || []

  // With a section picked: whole-class exams and its own, not another section's.
  const sectionId = resolveSessionClassId(classFilter, yearFilter, sessionClasses)
  const exams = (examsRes?.data?.results || examsRes?.data || [])
    .filter((e) => !sectionId || !e.session_class || String(e.session_class) === sectionId)
  const examSubjects = examSubjectsRes?.data?.results || examSubjectsRes?.data || []
  const existingMarks = marksRes?.data?.results || marksRes?.data || []

  // Selected exam and subject details
  const selectedExam = exams.find(e => String(e.id) === selectedExamId)
  const selectedSubject = examSubjects.find(s => s.id === parseInt(selectedSubjectId))

  // Marks by question: open once the subject's questions add up to its total.
  const { data: schemeRes, isLoading: schemeLoading } = useQuery({
    queryKey: ['markingScheme', selectedSubjectId],
    queryFn: () => examinationsApi.getMarkingScheme(selectedSubjectId),
    enabled: !!selectedSubjectId && !!selectedSubject?.has_marking_scheme,
  })
  const scheme = selectedSubject?.has_marking_scheme ? schemeRes?.data : null
  const schemeRows = scheme?.rows || []
  const byQuestion = !!scheme?.ready && !totalOnly

  const inferSubjectIdFromExamName = (examName, subjects) => {
    const normalizedExamName = String(examName || '').toLowerCase()
    if (!normalizedExamName) return ''
    const match = subjects.find((subject) => normalizedExamName.includes(String(subject.subject_name || '').toLowerCase()))
    return match ? String(match.id) : ''
  }

  useEffect(() => {
    if (!selectedExamId || selectedSubjectId || examSubjectsLoading || examSubjects.length === 0) return

    // Standalone tests usually have a single subject; preselect it.
    if (examSubjects.length === 1) {
      setSelectedSubjectId(String(examSubjects[0].id))
      return
    }

    // If multiple subjects exist, attempt a best-effort name match.
    const inferredId = inferSubjectIdFromExamName(selectedExam?.name, examSubjects)
    if (inferredId) {
      setSelectedSubjectId(inferredId)
    }
  }, [selectedExamId, selectedSubjectId, selectedExam?.name, examSubjects, examSubjectsLoading])

  // Students currently enrolled in the exam's class for its year (a
  // section-only exam: that section only). is_active drops students who have
  // withdrawn or transferred -- marks can't be entered for them.
  const { data: classStudentsRes, isLoading: studentsLoading, isError: studentsFailed, refetch: refetchStudents } = useQuery({
    // A teacher's list depends on the subject too: the students list shows a subject teacher nobody.
    queryKey: ['classStudentsForMarks', selectedExam?.class_obj, selectedExam?.session_class, selectedExam?.academic_year, isTeacher ? selectedSubjectId : null],
    queryFn: () => (isTeacher ? examinationsApi.getMarksRoster(selectedSubjectId) : studentsApi.getStudents({
      ...(selectedExam?.session_class
        ? { session_class_id: selectedExam.session_class }
        : { class_id: selectedExam?.class_obj }),
      academic_year: selectedExam?.academic_year,
      is_active: true,
      page_size: 9999,
    })),
    enabled: !!selectedExam?.class_obj && !!selectedSubjectId,
    staleTime: 0,
  })
  const classStudents = classStudentsRes?.data?.results || classStudentsRes?.data || []

  // Initialize marks grid when subject is selected and marks load.
  // Rows come from the current roster with any saved marks filled in: building
  // it from saved marks alone kept students who had since left (and dropped
  // anyone without a saved row yet).
  const savedRows = () => {
    if (classStudents.length > 0) {
      const saved = new Map(existingMarks.map(m => [m.student, m]))
      return sortByRollNumber(classStudents.map(s => ({
        student_id: s.id,
        student_name: s.name,
        student_roll: s.roll_number || '',
        ...savedFields(saved.get(s.id)),
      })))
    }
    // No roster (legacy class without enrollments): saved marks only
    return sortByRollNumber(existingMarks.map(m => ({
      student_id: m.student,
      student_name: m.student_name,
      student_roll: m.student_roll_number,
      ...savedFields(m),
    })))
  }
  // Without both lists there is nothing to enter into: blank boxes for marks that failed to load would wipe them.
  const loadFailed = !!selectedSubjectId && ((marksFailed && !marksRes) || (studentsFailed && !classStudentsRes))

  useEffect(() => {
    if (!selectedSubjectId || !marksRes || !classStudentsRes) return
    const fresh = savedRows()
    setMarksData((now) => (now.some((m) => m.dirty) ? mergeFreshRows(now, fresh) : fresh))
  // Query responses (structurally shared, so stable until the data changes),
  // not the derived arrays, which are new on every render.
  }, [selectedSubjectId, marksRes, classStudentsRes])

  const counts = useMemo(() => summarizeRows(marksData, {
    byQuestion, scheme: schemeRows, total: selectedSubject?.total_marks, passing: selectedSubject?.passing_marks,
  }), [marksData, byQuestion, schemeRows, selectedSubject])
  const unsaved = marksData.some((m) => m.dirty)
  const canSave = counts.invalid === 0 && (byQuestion ? questionPayload(marksData, schemeRows).length > 0 : unsaved)

  const discardOk = async () => !unsaved || confirm({
    title: 'Leave without saving?', message: 'Marks you have typed but not saved will be lost.',
    confirmLabel: 'Leave', variant: 'danger',
  })
  useLeaveGuard(unsaved, discardOk)

  // Opened from an exam (?exam=): start on its class, type and exam, once.
  const [searchParams] = useSearchParams()
  const linkedExamId = searchParams.get('exam')
  const linkApplied = useRef('')
  const { data: linkedExamRes } = useQuery({
    queryKey: ['exams', 'linked', linkedExamId],
    queryFn: () => examinationsApi.getExam(linkedExamId),
    enabled: /^\d+$/.test(linkedExamId || ''),
  })
  useEffect(() => {
    const linked = linkedExamRes?.data
    if (!linked || linkApplied.current === linkedExamId || String(linked.academic_year) !== yearFilter) return
    const options = teacherClassOptions || sessionClasses
    const option = options.find((c) => (linked.session_class
      ? String(c.id) === String(linked.session_class)
      : String(c.class_obj ?? c.id) === String(linked.class_obj)))
    if (!option) return // the classes are still loading
    linkApplied.current = linkedExamId
    setClassFilter(String(option.id))
    setSelectedExamType(String(linked.exam_type))
    setSelectedExamId(String(linked.id))
    setSelectedSubjectId('')
    setMarksData([])
  }, [linkedExamRes, linkedExamId, yearFilter, teacherClassOptions, sessionClasses])

  // Bulk save mutation
  const bulkSaveMut = useMutation({
    mutationFn: ({ payload }) => examinationsApi.bulkEntryMarks(payload),
    onSuccess: (res, { sent }) => {
      // The server skips rows it rejects (e.g. above the maximum) and still answers 200. Those keep what was typed.
      const rejected = res?.data?.errors || []
      setMarksData((now) => markSaved(now, sent, new Set(rejected.map((e) => e.student_id))))
      queryClient.invalidateQueries({ queryKey: ['marks'] })
      // Entered marks decide whether Announce Results is on, and what results and report cards show.
      ;['exams', 'examGroups', 'examResults', 'reportCard', 'teacherExams'].forEach((key) => queryClient.invalidateQueries({ queryKey: [key] }))
      if (rejected.length) {
        const nameOf = new Map(sent.map((m) => [m.student_id, m.student_name]))
        const list = rejected.slice(0, 3).map((e) => `${nameOf.get(e.student_id) || 'Student'}: ${e.error}`).join(' ')
        const msg = `Error: ${rejected.length} row(s) not saved. ${list}${rejected.length > 3 ? ' …' : ''}`
        setSaveMsg(msg)
        showError(msg)
        return
      }
      setSaveMsg('Marks saved successfully!')
      // Toast too: the bottom Save button is far from the inline message at the top.
      showSuccess('Marks saved successfully!')
      setTimeout(() => setSaveMsg(''), 3000)
    },
    onError: (err) => {
      const msg = `Error: ${err.response?.data?.detail || 'Failed to save marks'}`
      setSaveMsg(msg)
      showError(msg)
    },
  })

  // Each choice clears the ones after it; marks typed and not saved are asked about first.
  const choose = async (level, value) => {
    if (!(await discardOk())) return
    if (level === 'class') setClassFilter(value)
    if (level === 'type') setSelectedExamType(value)
    if (level === 'exam') setSelectedExamId(value)
    else if (level !== 'subject') setSelectedExamId('')
    setSelectedSubjectId(level === 'subject' ? value : '')
    setMarksData([])
    setSaveMsg('')
    setTotalOnly(false)
  }

  const changeMode = async (nextTotalOnly) => {
    if (nextTotalOnly === totalOnly) return
    if (marksData.some((m) => m.dirty)) {
      const ok = await confirm({
        title: 'Switch without saving?', message: 'Marks you have typed but not saved will be lost.',
        confirmLabel: 'Switch', variant: 'danger',
      })
      if (!ok) return
      setMarksData(savedRows())
    }
    setTotalOnly(nextTotalOnly)
  }

  const updateQuestionMark = (studentId, key, value) => setMarksData((prev) => prev.map((m) => (
    m.student_id === studentId ? { ...m, dirty: true, question_marks: { ...m.question_marks, [key]: value } } : m
  )))
  const updateRemarks = (studentId, remarks) => setMarksData((prev) => prev.map((m) => (
    m.student_id === studentId ? { ...m, dirty: true, remarks } : m
  )))
  const updateAbsent = (studentId, absent) => setMarksData((prev) => prev.map((m) => (
    m.student_id === studentId
      ? { ...m, dirty: true, is_absent: absent, ...(absent && { marks_obtained: '', question_marks: {} }) }
      : m
  )))

  const updateMark = (idx, field, value) => {
    setMarksData(prev => prev.map((m, i) => {
      if (i !== idx) return m
      if (field === 'is_absent' && value) {
        return { ...m, dirty: true, is_absent: true, marks_obtained: '' }
      }
      return { ...m, dirty: true, [field]: value }
    }))
  }

  const send = (marks) => {
    const ids = new Set(marks.map((m) => m.student_id))
    bulkSaveMut.mutate({
      payload: { exam_subject_id: parseInt(selectedSubjectId), marks },
      sent: marksData.filter((m) => ids.has(m.student_id)),
    })
  }
  const handleSave = async () => {
    if (!canSave) return
    if (byQuestion) return send(questionPayload(marksData, schemeRows))
    const losing = rowsLosingQuestionMarks(marksData.filter((m) => m.dirty))
    if (losing.length) {
      const ok = await confirm({
        title: 'Delete question marks?', message: losingMessage(losing),
        confirmLabel: 'Delete and save totals', cancelLabel: 'Keep question marks', variant: 'danger',
      })
      if (!ok) {
        setMarksData(keepQuestionMarks(marksData, losing, savedRows()))
        showSuccess('Question marks kept, with the old totals. Nothing was saved.')
        return
      }
    }
    send(totalPayload(marksData))
  }
  const saveLabel = bulkSaveMut.isPending ? 'Saving...'
    : counts.invalid ? `Fix ${counts.invalid} student${counts.invalid === 1 ? "'s" : "s'"} marks to save` : 'Save All Marks'

  // Download Excel template
  const handleDownloadTemplate = async () => {
    if (!selectedSubjectId) return
    setDownloading(true)
    try {
      const res = await examinationsApi.downloadMarksTemplate(selectedSubjectId, byQuestion)
      const blob = new Blob([res.data], {
        type: 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
      })
      const url = window.URL.createObjectURL(blob)
      const link = document.createElement('a')
      link.href = url
      // Extract filename from Content-Disposition or use default
      const disposition = res.headers?.['content-disposition']
      const filenameMatch = disposition?.match(/filename="?([^"]+)"?/)
      link.download = filenameMatch?.[1] || `Marks_Template.xlsx`
      document.body.appendChild(link)
      link.click()
      link.remove()
      window.URL.revokeObjectURL(url)
    } catch {
      setSaveMsg('Error: Failed to download template')
      setTimeout(() => setSaveMsg(''), 3000)
    }
    setDownloading(false)
  }

  // Upload filled template
  const handleUploadTemplate = (e) => {
    const file = e.target.files?.[0]
    if (!file) return
    // Reset input so same file can be re-uploaded
    e.target.value = ''

    const reader = new FileReader()
    reader.onload = async (evt) => {
      try {
        const xlsxModule = await import('xlsx')
        const XLSX = xlsxModule.default || xlsxModule
        const workbook = XLSX.read(evt.target.result, { type: 'binary' })
        const sheet = workbook.Sheets[workbook.SheetNames[0]]
        const { examSubjectId, keys, students: uploadedMarks } = parseMarksSheet(XLSX.utils.sheet_to_json(sheet, { header: 1, defval: '' }))
        const refuse = (message) => {
          setSaveMsg(`Error: ${message}`)
          setTimeout(() => setSaveMsg(''), 5000)
        }
        if (uploadedMarks.length === 0) return refuse('No data rows found in the uploaded file')
        if (examSubjectId && examSubjectId !== String(selectedSubjectId)) return refuse('This template is for another exam or subject')
        if (keys.length && (!scheme?.ready || keys.some((key) => !schemeRows.some((q) => q.key === key)))) {
          return refuse('The questions have changed since this template was downloaded. Download it again')
        }
        if (scheme?.ready) setTotalOnly(keys.length === 0)

        if (uploadedMarks.length > 0) {
          // Merge with existing marksData (update by student_id, keep new entries)
          if (marksData.length > 0) {
            const uploadMap = new Map(uploadedMarks.map(m => [m.student_id, m]))
            setMarksData(prev => sortByRollNumber(prev.map(existing => {
              const uploaded = uploadMap.get(existing.student_id)
              return uploaded ? applyUploaded(existing, uploaded, keys) : existing
            })))
          } else {
            setMarksData(sortByRollNumber(uploadedMarks.map((m) => ({ ...savedFields(null), ...m, dirty: true }))))
          }
          setSaveMsg(`Imported ${uploadedMarks.length} rows from Excel. Review and click "Save All Marks".`)
          setTimeout(() => setSaveMsg(''), 5000)
        }
      } catch {
        setSaveMsg('Error: Failed to parse the uploaded file. Make sure it is a valid Excel file.')
        setTimeout(() => setSaveMsg(''), 4000)
      }
    }
    reader.readAsBinaryString(file)
  }

  return (
    <div>
      <PageHeader title="Marks Entry" subtitle="Enter marks for students in a spreadsheet-style grid" className="mb-6" />

      <div className="mb-4">
        <TeacherScopeSummary compact />
      </div>

      {/* Selection Bar */}
      <div className="card mb-4">
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3">
          <div>
            <label className="block text-xs font-medium text-gray-500 mb-1">Class</label>
            <ClassSelector
              value={classFilter}
              onChange={e => choose('class', e.target.value)}
              className="input w-full text-sm"
              showAllOption={showAllOption}
              scope={classSelectorScope}
              academicYearId={yearFilter || undefined}
              classes={teacherClassOptions || undefined}
            />
          </div>
          <div>
            <label className="block text-xs font-medium text-gray-500 mb-1">Exam Type</label>
            <select
              value={selectedExamType}
              onChange={e => choose('type', e.target.value)}
              className="input w-full text-sm"
            >
              <option value="">Select exam type...</option>
              <KindOptions items={examTypes} />
            </select>
          </div>
          <div>
            <label className="block text-xs font-medium text-gray-500 mb-1">Exam</label>
            <select
              value={selectedExamId}
              onChange={e => choose('exam', e.target.value)}
              className="input w-full text-sm"
              disabled={!selectedExamType}
            >
              <option value="">Select exam...</option>
              <KindOptions items={exams} />
            </select>
          </div>
          <div>
            <label className="block text-xs font-medium text-gray-500 mb-1">Subject</label>
            <select value={selectedSubjectId} onChange={e => choose('subject', e.target.value)} className="input w-full text-sm" disabled={!selectedExamId}>
              <option value="">Select subject...</option>
              {examSubjects.map(s => <option key={s.id} value={s.id}>{s.subject_name} ({s.total_marks})</option>)}
            </select>
          </div>
        </div>
        <TeacherScopeHint
          className="mt-3"
          classId={resolvedClassFilter || selectedExam?.class_obj}
          subjectId={selectedSubject?.subject}
          academicYearId={yearFilter || undefined}
          fallbackText="Choose a class and subject to confirm whether marks entry is available through class-wide or subject-only access."
        />
        {selectedExamId && examSubjects.length === 0 && !examSubjectsLoading && !examSubjectsFailed && (
          <div className="mt-3 flex items-center gap-2 p-3 bg-amber-50 border border-amber-200 rounded-lg">
            <svg className="w-4 h-4 text-amber-600 flex-shrink-0" fill="none" stroke="currentColor" viewBox="0 0 24 24">
              <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M12 9v2m0 4h.01M21 12a9 9 0 11-18 0 9 9 0 0118 0z" />
            </svg>
            <span className="text-sm text-amber-700">
              This exam has no subjects. Go to <strong>Exams</strong> page and re-create it after assigning subjects to the class.
            </span>
          </div>
        )}
        {selectedExam && <ExamResultsBar key={selectedExam.id} exam={selectedExam} unsaved={unsaved} confirm={confirm} />}
        {selectedSubject && (
          <div className="mt-3 pt-3 border-t border-gray-200 flex flex-wrap items-center gap-4 text-xs text-gray-600">
            {isTeacherEnabled && (
              <TeacherScopeBadge scope={classifyScope({ classId: selectedExam?.class_obj, subjectId: selectedSubject?.subject })} />
            )}
            <span>Total Marks: <strong>{selectedSubject.total_marks}</strong></span>
            <span>Passing: <strong>{selectedSubject.passing_marks}</strong></span>
            {selectedSubject.exam_date && <span>Date: <strong>{selectedSubject.exam_date}</strong></span>}
            <div className="flex-1" />
            <button
              onClick={() => setShowScheme(true)}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 text-xs bg-white text-gray-700 border border-gray-300 rounded-lg hover:bg-gray-50"
            >
              {selectedSubject.has_marking_scheme ? 'Edit questions' : 'Set up marks by question'}
            </button>
            {/* Template Download/Upload buttons */}
            <button
              onClick={handleDownloadTemplate}
              disabled={downloading}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 text-xs bg-green-50 text-green-700 border border-green-200 rounded-lg hover:bg-green-100 disabled:opacity-50"
            >
              <svg className="w-3.5 h-3.5" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M12 10v6m0 0l-3-3m3 3l3-3m2 8H7a2 2 0 01-2-2V5a2 2 0 012-2h5.586a1 1 0 01.707.293l5.414 5.414a1 1 0 01.293.707V19a2 2 0 01-2 2z" />
              </svg>
              {downloading ? 'Downloading...' : 'Download Template'}
            </button>
            <button
              onClick={() => fileInputRef.current?.click()}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 text-xs bg-blue-50 text-blue-700 border border-blue-200 rounded-lg hover:bg-blue-100"
            >
              <svg className="w-3.5 h-3.5" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M4 16v1a3 3 0 003 3h10a3 3 0 003-3v-1m-4-8l-4-4m0 0L8 8m4-4v12" />
              </svg>
              Upload Filled Template
            </button>
            <input
              ref={fileInputRef}
              type="file"
              accept=".xlsx,.xls"
              onChange={handleUploadTemplate}
              className="hidden"
            />
          </div>
        )}
      </div>

      {scheme && !scheme.ready && (
        <p className="mb-4 text-sm text-amber-800 bg-amber-50 border border-amber-200 rounded-lg px-3 py-2" role="status">
          The questions of this paper do not add up to the exam total of {scheme.total_marks}, so marks by question are not open yet. Use Edit questions to fix it.
        </p>
      )}

      {showScheme && selectedSubject && (
        <MarkingSchemeModal examSubject={selectedSubject} classId={selectedExam?.class_obj} onClose={() => setShowScheme(false)} />
      )}
      <ConfirmModalRoot />

      {/* Marks Grid */}
      {!selectedSubjectId ? (
        <div className="card p-4 sm:p-6">
          <div className="flex items-center gap-3 flex-wrap">
            {/* Step 1: Class */}
            <div className={`flex items-center gap-2 px-3 py-1.5 rounded-full text-sm ${
              classFilter ? TONE.success : 'bg-blue-100 text-blue-700 ring-2 ring-blue-300'
            }`}>
              <span className={`w-5 h-5 rounded-full flex items-center justify-center text-xs font-bold ${
                classFilter ? 'bg-green-500 text-white' : 'bg-blue-500 text-white'
              }`}>{classFilter ? '\u2713' : '1'}</span>
              Select Class
            </div>
            <svg className="w-4 h-4 text-gray-300 flex-shrink-0" fill="none" viewBox="0 0 24 24" stroke="currentColor"><path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M9 5l7 7-7 7" /></svg>
            {/* Step 2: Exam Type */}
            <div className={`flex items-center gap-2 px-3 py-1.5 rounded-full text-sm ${
              selectedExamType ? TONE.success : classFilter ? 'bg-blue-100 text-blue-700 ring-2 ring-blue-300' : 'bg-gray-100 text-gray-400'
            }`}>
              <span className={`w-5 h-5 rounded-full flex items-center justify-center text-xs font-bold ${
                selectedExamType ? 'bg-green-500 text-white' : classFilter ? 'bg-blue-500 text-white' : 'bg-gray-300 text-white'
              }`}>{selectedExamType ? '\u2713' : '2'}</span>
              Select Exam Type
            </div>
            <svg className="w-4 h-4 text-gray-300 flex-shrink-0" fill="none" viewBox="0 0 24 24" stroke="currentColor"><path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M9 5l7 7-7 7" /></svg>
            {/* Step 3: Exam */}
            <div className={`flex items-center gap-2 px-3 py-1.5 rounded-full text-sm ${
              selectedExamId ? TONE.success : selectedExamType ? 'bg-blue-100 text-blue-700 ring-2 ring-blue-300' : 'bg-gray-100 text-gray-400'
            }`}>
              <span className={`w-5 h-5 rounded-full flex items-center justify-center text-xs font-bold ${
                selectedExamId ? 'bg-green-500 text-white' : selectedExamType ? 'bg-blue-500 text-white' : 'bg-gray-300 text-white'
              }`}>{selectedExamId ? '\u2713' : '3'}</span>
              Select Exam
            </div>
            <svg className="w-4 h-4 text-gray-300 flex-shrink-0" fill="none" viewBox="0 0 24 24" stroke="currentColor"><path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M9 5l7 7-7 7" /></svg>
            {/* Step 4: Subject */}
            <div className={`flex items-center gap-2 px-3 py-1.5 rounded-full text-sm ${
              selectedExamId ? 'bg-blue-100 text-blue-700 ring-2 ring-blue-300' : 'bg-gray-100 text-gray-400'
            }`}>
              <span className={`w-5 h-5 rounded-full flex items-center justify-center text-xs font-bold ${
                selectedExamId ? 'bg-blue-500 text-white' : 'bg-gray-300 text-white'
              }`}>4</span>
              Select Subject
            </div>
            <svg className="w-4 h-4 text-gray-300 flex-shrink-0" fill="none" viewBox="0 0 24 24" stroke="currentColor"><path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M9 5l7 7-7 7" /></svg>
            {/* Step 5: Enter */}
            <div className="flex items-center gap-2 px-3 py-1.5 rounded-full text-sm bg-gray-100 text-gray-400">
              <span className="w-5 h-5 rounded-full flex items-center justify-center text-xs font-bold bg-gray-300 text-white">5</span>
              Enter Marks
            </div>
          </div>
          <p className="text-sm text-gray-500 mt-3">
            {!classFilter
              ? 'Start by selecting a class to see available exam types.'
              : !selectedExamType
                ? 'Now select an exam type.'
                : !selectedExamId
                  ? 'Now pick an exam from the selected exam type.'
                  : 'Select a subject to start entering marks.'}
          </p>
          <div className="bg-blue-50 border border-blue-200 rounded-lg p-3 mt-3">
            <p className="text-xs text-blue-700">
              <span className="font-semibold">Tip:</span> Use the Excel import button to bulk-upload marks from a spreadsheet.
            </p>
          </div>
        </div>
      ) : (marksLoading || studentsLoading || schemeLoading) ? (
        <div className="text-center py-12">
          <Spinner size="md" className="mx-auto" />
        </div>
      ) : loadFailed ? (
        <div className="card text-center py-8" role="alert">
          <p className="text-gray-900 font-medium">The marks could not be loaded.</p>
          <p className="text-sm text-gray-500 mt-1">Check your internet connection and try again.</p>
          <button type="button" className="btn-primary px-6 py-2 text-sm mt-4" onClick={() => { refetchMarks(); refetchStudents() }}>Retry</button>
        </div>
      ) : marksData.length === 0 ? (
        <div className="card text-center py-8 text-gray-500">
          <p>No students found for this class.</p>
          <p className="text-xs mt-2">Ensure students are enrolled in the class, or use the template to import marks.</p>
          <div className="flex justify-center gap-3 mt-4">
            <button
              onClick={handleDownloadTemplate}
              disabled={downloading}
              className="inline-flex items-center gap-1.5 px-4 py-2 text-sm bg-green-50 text-green-700 border border-green-200 rounded-lg hover:bg-green-100 disabled:opacity-50"
            >
              <svg className="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M12 10v6m0 0l-3-3m3 3l3-3m2 8H7a2 2 0 01-2-2V5a2 2 0 012-2h5.586a1 1 0 01.707.293l5.414 5.414a1 1 0 01.293.707V19a2 2 0 01-2 2z" />
              </svg>
              {downloading ? 'Downloading...' : 'Download Template'}
            </button>
            <button
              onClick={() => fileInputRef.current?.click()}
              className="inline-flex items-center gap-1.5 px-4 py-2 text-sm bg-blue-50 text-blue-700 border border-blue-200 rounded-lg hover:bg-blue-100"
            >
              <svg className="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M4 16v1a3 3 0 003 3h10a3 3 0 003-3v-1m-4-8l-4-4m0 0L8 8m4-4v12" />
              </svg>
              Upload Filled Template
            </button>
          </div>
        </div>
      ) : (
        <>
          {/* Save bar */}
          <div className="flex flex-wrap items-center justify-between gap-3 mb-3">
            <div className="flex items-center gap-2 flex-wrap">
              {scheme?.ready && (
                <div className="inline-flex rounded-lg border border-gray-300 overflow-hidden text-sm" role="group" aria-label="How to enter marks">
                  {[[false, 'By question'], [true, 'Total only']].map(([value, label]) => (
                    <button
                      key={label}
                      type="button"
                      aria-pressed={totalOnly === value}
                      onClick={() => changeMode(value)}
                      className={`px-3 py-1.5 ${totalOnly === value ? 'bg-primary-600 text-white' : 'bg-white text-gray-700 hover:bg-gray-50'}`}
                    >{label}</button>
                  ))}
                </div>
              )}
              <p className="text-sm text-gray-600">
                {counts.entered} entered · {counts.absent} absent · {counts.missing} to do{counts.failing > 0 && ` · ${counts.failing} failing`}
              </p>
              {isTeacherEnabled && (
                <TeacherScopeBadge scope={classifyScope({ classId: selectedExam?.class_obj, subjectId: selectedSubject?.subject })} />
              )}
            </div>
            <div className="flex items-center gap-3">
              {saveMsg && (
                <span className={`text-sm ${saveMsg.startsWith('Error') ? 'text-red-600' : 'text-green-600'}`}>{saveMsg}</span>
              )}
              <button
                onClick={handleSave}
                disabled={!canSave || bulkSaveMut.isPending}
                className="btn-primary px-6 py-2 text-sm disabled:opacity-50"
              >{saveLabel}</button>
            </div>
          </div>

          {byQuestion && (
            <QuestionMarksGrid
              key={selectedSubjectId}
              rows={marksData}
              scheme={schemeRows}
              total={scheme.total_marks}
              passing={selectedSubject?.passing_marks}
              onMark={updateQuestionMark}
              onAbsent={updateAbsent}
              onRemarks={updateRemarks}
            />
          )}

          {/* Desktop Table */}
          {!byQuestion && <div className="hidden md:block overflow-x-auto">
            <table className="min-w-full bg-white rounded-xl shadow-sm border border-gray-200">
              <thead>
                <tr className="bg-gray-50 text-xs text-gray-500 uppercase">
                  <th className="px-3 py-3 text-left w-12">#</th>
                  <th className="px-3 py-3 text-left">Roll No</th>
                  <th className="px-3 py-3 text-left">Student Name</th>
                  <th className="px-3 py-3 text-center w-28">Marks ({selectedSubject?.total_marks})</th>
                  <th className="px-3 py-3 text-center w-20">Absent</th>
                  <th className="px-3 py-3 text-left">Remarks</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-gray-100">
                {marksData.map((m, idx) => {
                  const marks = parseFloat(m.marks_obtained)
                  const isPass = !m.is_absent && !isNaN(marks) && marks >= parseFloat(selectedSubject?.passing_marks || 0)
                  const isFail = !m.is_absent && !isNaN(marks) && marks < parseFloat(selectedSubject?.passing_marks || 0)
                  return (
                    <tr key={idx} className={`${m.is_absent ? 'bg-red-50/50' : 'hover:bg-gray-50'}`}>
                      <td className="px-3 py-1.5 text-sm text-gray-400">{idx + 1}</td>
                      <td className="px-3 py-1.5 text-sm font-mono text-gray-600">{m.student_roll}</td>
                      <td className="px-3 py-1.5 text-sm font-medium text-gray-900">{m.student_name}</td>
                      <td className="px-3 py-1.5 text-center">
                        <MarkInput
                          value={m.marks_obtained}
                          max={selectedSubject?.total_marks}
                          onChange={text => updateMark(idx, 'marks_obtained', text)}
                          disabled={m.is_absent}
                          tone={m.is_absent ? 'bg-gray-100 text-gray-400' : isPass ? 'border-green-300 bg-green-50' : isFail ? 'border-red-300 bg-red-50' : ''}
                          className="py-1 w-24 text-center"
                          aria-label={`Marks for ${m.student_name}`}
                        >
                          {error => error && <p className="text-xs text-red-600 mt-0.5">{error}</p>}
                        </MarkInput>
                        {questionHint(m) && <p className="text-xs text-gray-500 mt-0.5">{questionHint(m)}</p>}
                      </td>
                      <td className="px-3 py-1.5 text-center">
                        <input
                          type="checkbox"
                          checked={m.is_absent}
                          onChange={e => updateMark(idx, 'is_absent', e.target.checked)}
                          className="rounded border-gray-300"
                        />
                      </td>
                      <td className="px-3 py-1.5">
                        <input
                          type="text"
                          value={m.remarks}
                          onChange={e => updateMark(idx, 'remarks', e.target.value)}
                          className="input text-sm py-1 w-full"
                          placeholder="Optional..."
                        />
                      </td>
                    </tr>
                  )
                })}
              </tbody>
            </table>
          </div>}

          {/* Mobile Cards */}
          {!byQuestion && <div className="md:hidden space-y-2">
            {marksData.map((m, idx) => {
              const value = m.is_absent || m.marks_obtained === '' ? null : Number(m.marks_obtained)
              const tone = value === null ? ''
                : value >= Number(selectedSubject?.passing_marks || 0) ? 'border-green-300 bg-green-50' : 'border-red-300 bg-red-50'
              return (
              <div key={idx} className={`card ${m.is_absent ? 'bg-red-50/30 border-red-200' : ''}`}>
                <div className="flex items-center justify-between mb-2">
                  <div>
                    <p className="font-medium text-gray-900 text-sm">{m.student_name}</p>
                    <p className="text-xs text-gray-500">Roll: {m.student_roll}</p>
                  </div>
                  <label className="flex items-center gap-1.5 text-xs text-gray-500">
                    <input type="checkbox" checked={m.is_absent} onChange={e => updateMark(idx, 'is_absent', e.target.checked)} className="rounded border-gray-300" />
                    Absent
                  </label>
                </div>
                <div className="grid grid-cols-2 gap-2">
                  <div>
                    <label className="text-xs text-gray-500">Marks (/{selectedSubject?.total_marks})</label>
                    <MarkInput
                      value={m.marks_obtained} max={selectedSubject?.total_marks} onChange={text => updateMark(idx, 'marks_obtained', text)}
                      disabled={m.is_absent} tone={tone} className="py-1 w-full"
                      aria-label={`Marks for ${m.student_name}`}
                    >
                      {error => error && <p className="text-xs text-red-600 mt-0.5">{error}</p>}
                    </MarkInput>
                    {questionHint(m) && <p className="text-xs text-gray-500 mt-0.5">{questionHint(m)}</p>}
                  </div>
                  <div>
                    <label className="text-xs text-gray-500">Remarks</label>
                    <input type="text" value={m.remarks} onChange={e => updateMark(idx, 'remarks', e.target.value)} className="input text-sm py-1 w-full" />
                  </div>
                </div>
              </div>
              )
            })}
          </div>}

          {/* Bottom save */}
          <div className="flex justify-end mt-4">
            <button onClick={handleSave} disabled={!canSave || bulkSaveMut.isPending} className="btn-primary px-6 py-2 text-sm disabled:opacity-50">
              {saveLabel}
            </button>
          </div>
        </>
      )}
    </div>
  )
}
