import { useEffect, useMemo, useState } from 'react'
import Badge from '../../components/ui/Badge'
import { TONE } from '../../components/ui/statusTones'
import Button from '../../components/ui/Button'
import PageHeader from '../../components/ui/PageHeader'
import LoadingState from '../../components/ui/LoadingState'
import EmptyState from '../../components/ui/EmptyState'
import { useNavigate } from 'react-router-dom'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { questionPaperApi, lmsApi } from '../../services/api'
import ClassSelector from '../../components/ClassSelector'
import { useToast } from '../../components/Toast'
import { useConfirmModal } from '../../components/ConfirmModal'
import { useAcademicYear } from '../../contexts/AcademicYearContext'
import { useAuth } from '../../contexts/AuthContext'
import { useSessionClasses } from '../../hooks/useSessionClasses'
import { useClassSubjects } from '../../hooks/useClassSubjects'
import useTeacherScopedClasses from '../../hooks/useTeacherScopedClasses'
import { getClassSelectorScope, getResolvedMasterClassId } from '../../utils/classScope'
import { useDebounce } from '../../hooks/useDebounce'
import { printAnswerKey, printPaper } from './blocks/printPaper'
import { RecordCard, CardGrid, ViewToggle } from '../../components/cards'
import { useViewPreference } from '../../hooks/useViewPreference'

const STATUS_OPTIONS = [
  { value: '', label: 'All Statuses' },
  { value: 'DRAFT', label: 'Draft' },
  { value: 'READY', label: 'Ready' },
  { value: 'PUBLISHED', label: 'Published' },
]

const STATUS_STYLE = {
  DRAFT: TONE.warning,
  READY: TONE.info,
  PUBLISHED: TONE.success,
}

// A linked paper whose questions do not add up to what its exam is out of; an empty draft has no total yet.
const totalWarning = (paper) => (paper.exam_total_marks != null && paper.uses_blocks
  && Number(paper.exam_total_marks) !== Number(paper.total_marks)
  ? `Exam is out of ${Number(paper.exam_total_marks)}` : '')

export default function ExamPapersPage() {
  const navigate = useNavigate()
  const queryClient = useQueryClient()
  const { activeAcademicYear } = useAcademicYear()
  const { showError, showSuccess, showWarning } = useToast()
  const { confirm, ConfirmModalRoot } = useConfirmModal()

  const [filterClassId, setFilterClassId] = useState('')
  const [filterSubjectId, setFilterSubjectId] = useState('')
  const [filterStatus, setFilterStatus] = useState('')
  const [search, setSearch] = useState('')
  // Who made it. Teachers see every paper of the classes and subjects they teach (shared with co-teachers) and can
  // narrow to their own; school-wide roles pick a maker. The server's role scope decides what is visible at all.
  const { effectiveRole } = useAuth()
  const isTeacher = effectiveRole === 'TEACHER'
  const [mineOnly, setMineOnly] = useState(false)
  const [madeBy, setMadeBy] = useState('')
  const debouncedSearch = useDebounce(search, 300)
  const [page, setPage] = useState(1)
  const [view, setView] = useViewPreference('exam-papers')
  // Tracks which paper/format is generating so only that row's button shows
  // a loading state — generation embeds a full-page letterhead image and can
  // take several seconds, and with no feedback users assumed the click did nothing.
  const [downloadingKey, setDownloadingKey] = useState(null)
  const [selectedIds, setSelectedIds] = useState(() => new Set())

  const classSelectorScope = getClassSelectorScope(activeAcademicYear?.id)
  const { sessionClasses } = useSessionClasses(activeAcademicYear?.id)
  const resolvedClassId = getResolvedMasterClassId(filterClassId, activeAcademicYear?.id, sessionClasses)
  const { subjects: classSubjects, isLoading: classSubjectsLoading } = useClassSubjects(resolvedClassId)

  const {
    showAllOption,
    classOptions: teacherClassOptions,
  } = useTeacherScopedClasses({
    academicYearId: activeAcademicYear?.id,
    selectedClass: filterClassId,
    setSelectedClass: (value) => {
      setFilterClassId(value)
      setFilterSubjectId('')
      setPage(1)
    },
    // All my classes first (user decision 2026-11-23); the class box narrows it.
    autoSelectFirst: false,
    queryKey: 'teacherExamPaperListClasses',
    // Same combined class-teacher-OR-subject-teacher scope as
    // QuestionPaperBuilderPage — this list page shares the same
    // _can_manage_exam_papers backend permission, so it needs the same fix.
    fetchClasses: () => lmsApi.getMyLessonPlanClasses(),
  })

  const queryParams = useMemo(() => ({
    page,
    page_size: 20,
    ...(resolvedClassId && { class_obj: resolvedClassId }),
    ...(filterSubjectId && { subject: filterSubjectId }),
    ...(filterStatus && { status: filterStatus }),
    ...(debouncedSearch.trim() && { search: debouncedSearch.trim() }),
    ...(mineOnly && { mine: 1 }),
    ...(!isTeacher && madeBy && { made_by: madeBy }),
  }), [debouncedSearch, filterStatus, filterSubjectId, page, resolvedClassId, mineOnly, isTeacher, madeBy])

  const { data: makersRes } = useQuery({
    queryKey: ['examPaperMakers'],
    queryFn: () => questionPaperApi.getExamPaperMakers(),
    enabled: !isTeacher,
  })
  const makers = makersRes?.data || []

  const { data, isLoading, isFetching } = useQuery({
    queryKey: ['examPapersList', queryParams],
    queryFn: () => questionPaperApi.getExamPapers(queryParams),
  })

  const papers = data?.data?.results || data?.data || []
  const count = data?.data?.count || papers.length
  const totalPages = Math.max(1, Math.ceil(count / 20))

  // Selection is page-scoped — ids from a page that's no longer loaded (filter/page
  // change) would silently vanish from a bulk action, so drop the whole selection
  // whenever the underlying query changes rather than trying to reconcile it.
  useEffect(() => {
    setSelectedIds(new Set())
  }, [queryParams])

  const deleteMutation = useMutation({
    mutationFn: (id) => questionPaperApi.deleteExamPaper(id),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['examPapersList'] })
      showSuccess('Paper deleted.')
    },
    onError: (err) => showError(err.response?.data?.detail || 'Failed to delete paper.'),
  })

  const bulkDeleteMutation = useMutation({
    mutationFn: (ids) => questionPaperApi.bulkDeleteExamPapers(ids),
    onSuccess: (res) => {
      queryClient.invalidateQueries({ queryKey: ['examPapersList'] })
      const { deleted = [], skipped = [] } = res?.data || {}
      setSelectedIds(new Set())
      if (deleted.length) showSuccess(`Deleted ${deleted.length} paper${deleted.length === 1 ? '' : 's'}.`)
      if (skipped.length) showWarning(`${skipped.length} paper${skipped.length === 1 ? '' : 's'} could not be deleted (no permission or not found).`)
    },
    onError: (err) => showError(err.response?.data?.detail || 'Failed to delete selected papers.'),
  })

  const toggleSelectOne = (id) => {
    setSelectedIds((current) => {
      const next = new Set(current)
      if (next.has(id)) next.delete(id)
      else next.add(id)
      return next
    })
  }

  const allOnPageSelected = papers.length > 0 && papers.every((paper) => selectedIds.has(paper.id))

  const toggleSelectAllOnPage = () => {
    setSelectedIds((current) => {
      if (allOnPageSelected) {
        const next = new Set(current)
        papers.forEach((paper) => next.delete(paper.id))
        return next
      }
      const next = new Set(current)
      papers.forEach((paper) => next.add(paper.id))
      return next
    })
  }

  const handleDeleteOne = async (paper) => {
    const ok = await confirm({
      title: 'Delete paper?',
      message: `Delete "${paper.paper_title}"? This can't be undone from here.`,
    })
    if (ok) deleteMutation.mutate(paper.id)
  }

  const handleBulkDelete = async () => {
    const ids = Array.from(selectedIds)
    const ok = await confirm({
      title: 'Delete selected papers?',
      message: `Delete ${ids.length} selected paper${ids.length === 1 ? '' : 's'}? This can't be undone from here.`,
    })
    if (ok) bulkDeleteMutation.mutate(ids)
  }

  const handleDownload = async (paper, format) => {
    const key = `${paper.id}-${format}`
    setDownloadingKey(key)
    try {
      if (format === 'key') {
        // The answer key (step 7b) prints on the device like the paper; the server refuses it to anyone who may not edit it.
        await printAnswerKey(paper.id, paper.paper_title)
        return
      }
      if (format === 'pdf') {
        // Every paper is printed by the browser from the server's page (old ones are converted there); the
        // PDF is made on the device. The server PDF was removed in Paper Builder v2 Phase 7.
        await printPaper(paper.id, paper.paper_title)
        return
      }
      const res = await questionPaperApi.generateDOCX(paper.id)
      const mimeType = 'application/vnd.openxmlformats-officedocument.wordprocessingml.document'
      const blob = new Blob([res.data], { type: mimeType })
      const url = window.URL.createObjectURL(blob)
      const link = document.createElement('a')
      link.href = url
      link.download = `${paper.paper_title || 'paper'}.${format}`
      document.body.appendChild(link)
      link.click()
      link.remove()
      window.URL.revokeObjectURL(url)
    } catch (err) {
      if (format === 'key' && err.response?.status === 403) {
        showError('Only the school admin, the principal and this class’s teachers can see the answer key.')
        return
      }
      showError(err.response?.data?.detail || `Failed to generate ${format === 'key' ? 'the answer key' : format.toUpperCase()}. Please try again.`)
    } finally {
      setDownloadingKey((current) => (current === key ? null : current))
    }
  }

  return (
    <div className="min-h-screen bg-gray-50">
      <div className="bg-white border-b border-gray-200 px-6 py-5">
        <PageHeader className="max-w-6xl mx-auto" title="Question Papers" subtitle="Every saved paper you may see: edit drafts, open ready and published papers, print or download them." actions={<>
          <Button type="button" variant="secondary" onClick={() => navigate('/academics/papers/from-word')}>Upload paper</Button>
<Button
 type="button"
 onClick={() => navigate('/academics/paper-builder')}
 
 >
            + New Paper
          </Button>
</>} />
      </div>

      <div className="max-w-6xl mx-auto px-6 py-6 space-y-4">
        <div className="bg-white border border-gray-200 rounded-lg p-4 grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-6 gap-3">
          <div>
            <label className="block text-xs font-medium text-gray-600 mb-1">Class</label>
            <ClassSelector
              value={filterClassId}
              onChange={(e) => {
                setFilterClassId(e.target.value)
                setFilterSubjectId('')
                setPage(1)
              }}
              className="input w-full"
              scope={classSelectorScope}
              academicYearId={activeAcademicYear?.id}
              showAllOption={showAllOption || isTeacher}
              classes={teacherClassOptions || undefined}
            />
          </div>

          <div>
            <label className="block text-xs font-medium text-gray-600 mb-1">Subject</label>
            <select
              value={filterSubjectId}
              onChange={(e) => {
                setFilterSubjectId(e.target.value)
                setPage(1)
              }}
              disabled={!resolvedClassId || classSubjectsLoading}
              className="input w-full"
            >
              <option value="">
                {!resolvedClassId
                  ? 'Select class first'
                  : classSubjectsLoading
                    ? 'Loading subjects...'
                    : 'All Subjects'}
              </option>
              {classSubjects.map((subject) => (
                <option key={subject.id} value={subject.id}>
                  {subject.code ? `${subject.code} - ` : ''}{subject.name}
                </option>
              ))}
            </select>
          </div>

          <div>
            <label className="block text-xs font-medium text-gray-600 mb-1">Status</label>
            <select
              value={filterStatus}
              onChange={(e) => {
                setFilterStatus(e.target.value)
                setPage(1)
              }}
              className="input w-full"
            >
              {STATUS_OPTIONS.map((status) => (
                <option key={status.value || 'all'} value={status.value}>
                  {status.label}
                </option>
              ))}
            </select>
          </div>

          {isTeacher ? (
            <label className="flex items-center gap-2 text-sm text-gray-700 sm:pt-5">
              <input type="checkbox" checked={mineOnly} onChange={(e) => { setMineOnly(e.target.checked); setPage(1) }} className="rounded border-gray-300" />
              Mine only
            </label>
          ) : (
            <div>
              <label htmlFor="papers-made-by" className="block text-xs font-medium text-gray-600 mb-1">Made by</label>
              <select id="papers-made-by" value={madeBy} onChange={(e) => { setMadeBy(e.target.value); setPage(1) }} className="input w-full">
                <option value="">Anyone</option>
                {makers.map((maker) => <option key={maker.id} value={maker.id}>{maker.name}</option>)}
              </select>
            </div>
          )}

          <div>
            <label className="block text-xs font-medium text-gray-600 mb-1">Search</label>
            <input
              type="text"
              value={search}
              onChange={(e) => {
                setSearch(e.target.value)
                setPage(1)
              }}
              placeholder="Search by paper title"
              className="input w-full"
            />
          </div>
        </div>

        <div className="flex items-center justify-between">
          <p className="text-sm text-gray-500">
            {isLoading ? 'Loading papers...' : `${count} paper${count === 1 ? '' : 's'} found`}
            {isFetching && !isLoading && <span className="ml-2 text-blue-600 text-xs">Refreshing…</span>}
          </p>
          {!isLoading && papers.length > 0 && <ViewToggle view={view} onChange={setView} />}
        </div>

        <div className="bg-white border border-gray-200 rounded-lg overflow-hidden">
          {isLoading ? (
            <LoadingState label="Loading papers..." />
          ) : papers.length === 0 ? (
            <EmptyState title="No papers found for the selected filters." />
          ) : view === 'cards' ? (
            <CardGrid className="p-3">
              {papers.map((paper) => (
                <RecordCard
                  key={paper.id}
                  highlighted={selectedIds.has(paper.id)}
                  leading={
                    <input
                      type="checkbox"
                      checked={selectedIds.has(paper.id)}
                      onChange={() => toggleSelectOne(paper.id)}
                      aria-label={`Select ${paper.paper_title}`}
                      className="rounded border-gray-300 mt-1"
                    />
                  }
                  title={paper.paper_title}
                  meta={`${paper.class_name} · ${paper.subject_name}`}
                  status={
                    <Badge colors={STATUS_STYLE[paper.status] || TONE.neutral}>
                      {paper.status}
                    </Badge>
                  }
                  fields={[
                    { label: 'Duration · Marks', value: `${paper.duration_minutes} min · ${paper.total_marks} marks` },
                    ...(totalWarning(paper) ? [{ label: 'Check the marks', value: <span className="text-amber-700">{totalWarning(paper)}</span> }] : []),
                    { label: 'Questions', value: paper.question_count || 0 },
                    { label: 'Made by', value: paper.made_by_name || '—' },
                    { label: 'Updated', value: paper.updated_at ? new Date(paper.updated_at).toLocaleString() : '—' },
                  ]}
                  actions={[
                    { label: paper.status === 'DRAFT' ? 'Edit' : 'Open', tone: 'info', onClick: () => navigate(`/examinations/papers/${paper.id}`) },
                    { label: 'Responses', tone: 'success', onClick: () => navigate(`/academics/papers/${paper.id}/responses`) },
                    { label: downloadingKey === `${paper.id}-pdf` ? 'Generating…' : 'PDF', tone: 'muted', disabled: downloadingKey === `${paper.id}-pdf`, onClick: () => handleDownload(paper, 'pdf') },
                    { label: downloadingKey === `${paper.id}-docx` ? 'Generating…' : 'DOCX', tone: 'muted', disabled: downloadingKey === `${paper.id}-docx`, onClick: () => handleDownload(paper, 'docx') },
                    { label: downloadingKey === `${paper.id}-key` ? 'Generating…' : 'Answer key', tone: 'muted', disabled: downloadingKey === `${paper.id}-key`, onClick: () => handleDownload(paper, 'key') },
                    { label: 'Delete', tone: 'danger', disabled: deleteMutation.isPending, onClick: () => handleDeleteOne(paper) },
                  ]}
                />
              ))}
            </CardGrid>
          ) : (
            <div className="overflow-x-auto">
              <table className="min-w-full divide-y divide-gray-200">
                <thead className="bg-gray-50">
                  <tr>
                    <th className="px-4 py-3 text-left w-10">
                      <input
                        type="checkbox"
                        checked={allOnPageSelected}
                        onChange={toggleSelectAllOnPage}
                        aria-label="Select all papers on this page"
                        className="rounded border-gray-300"
                      />
                    </th>
                    <th className="px-4 py-3 text-left text-xs font-medium text-gray-500 uppercase">Title</th>
                    <th className="px-4 py-3 text-left text-xs font-medium text-gray-500 uppercase">Class / Subject</th>
                    <th className="px-4 py-3 text-center text-xs font-medium text-gray-500 uppercase">Questions</th>
                    <th className="px-4 py-3 text-left text-xs font-medium text-gray-500 uppercase">Made by</th>
                    <th className="px-4 py-3 text-center text-xs font-medium text-gray-500 uppercase">Status</th>
                    <th className="px-4 py-3 text-left text-xs font-medium text-gray-500 uppercase">Updated</th>
                    <th className="px-4 py-3 text-right text-xs font-medium text-gray-500 uppercase">Actions</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-gray-100">
                  {papers.map((paper) => (
                    <tr key={paper.id} className="hover:bg-gray-50">
                      <td className="px-4 py-3">
                        <input
                          type="checkbox"
                          checked={selectedIds.has(paper.id)}
                          onChange={() => toggleSelectOne(paper.id)}
                          aria-label={`Select ${paper.paper_title}`}
                          className="rounded border-gray-300"
                        />
                      </td>
                      <td className="px-4 py-3">
                        <div className="font-medium text-gray-900">{paper.paper_title}</div>
                        <div className="text-xs text-gray-500">{paper.duration_minutes} min • {paper.total_marks} marks</div>
                        {totalWarning(paper) && <div className="text-xs text-amber-700">{totalWarning(paper)}</div>}
                      </td>
                      <td className="px-4 py-3 text-sm text-gray-700">{paper.class_name} • {paper.subject_name}</td>
                      <td className="px-4 py-3 text-sm text-center text-gray-700">{paper.question_count || 0}</td>
                      <td className="px-4 py-3 text-sm text-gray-700">{paper.made_by_name || '—'}</td>
                      <td className="px-4 py-3 text-center">
                        <Badge colors={STATUS_STYLE[paper.status] || TONE.neutral}>
                          {paper.status}
                        </Badge>
                      </td>
                      <td className="px-4 py-3 text-sm text-gray-600">{paper.updated_at ? new Date(paper.updated_at).toLocaleString() : '—'}</td>
                      <td className="px-4 py-3 text-right">
                        <div className="inline-flex gap-2">
                          <button
                            type="button"
                            onClick={() => navigate(`/examinations/papers/${paper.id}`)}
                            className="px-3 py-1.5 rounded border border-blue-200 text-blue-700 text-xs hover:bg-blue-50"
                          >
                            {paper.status === 'DRAFT' ? 'Edit' : 'Open'}
                          </button>
                          <button
                            type="button"
                            onClick={() => navigate(`/academics/papers/${paper.id}/responses`)}
                            className="px-3 py-1.5 rounded border border-emerald-200 text-emerald-700 text-xs hover:bg-emerald-50"
                          >
                            Responses
                          </button>
                          <button
                            type="button"
                            onClick={() => handleDownload(paper, 'pdf')}
                            disabled={downloadingKey === `${paper.id}-pdf`}
                            className="px-3 py-1.5 rounded border border-gray-300 text-gray-700 text-xs hover:bg-gray-100 disabled:opacity-50 disabled:cursor-wait"
                          >
                            {downloadingKey === `${paper.id}-pdf` ? 'Generating…' : 'PDF'}
                          </button>
                          <button
                            type="button"
                            onClick={() => handleDownload(paper, 'docx')}
                            disabled={downloadingKey === `${paper.id}-docx`}
                            className="px-3 py-1.5 rounded border border-gray-300 text-gray-700 text-xs hover:bg-gray-100 disabled:opacity-50 disabled:cursor-wait"
                          >
                            {downloadingKey === `${paper.id}-docx` ? 'Generating…' : 'DOCX'}
                          </button>
                          <button
                            type="button"
                            onClick={() => handleDownload(paper, 'key')}
                            disabled={downloadingKey === `${paper.id}-key`}
                            className="px-3 py-1.5 rounded border border-gray-300 text-gray-700 text-xs hover:bg-gray-100 disabled:opacity-50 disabled:cursor-wait"
                          >
                            {downloadingKey === `${paper.id}-key` ? 'Generating…' : 'Answer key'}
                          </button>
                          <button
                            type="button"
                            onClick={() => handleDeleteOne(paper)}
                            disabled={deleteMutation.isPending}
                            className="px-3 py-1.5 rounded border border-red-200 text-red-700 text-xs hover:bg-red-50 disabled:opacity-50"
                          >
                            Delete
                          </button>
                        </div>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>

        {totalPages > 1 && (
          <div className="flex items-center justify-center gap-2">
            <button
              type="button"
              onClick={() => setPage((current) => Math.max(1, current - 1))}
              disabled={page === 1}
              className="px-3 py-1.5 border border-gray-300 rounded text-sm text-gray-700 hover:bg-gray-50 disabled:opacity-40"
            >
              Prev
            </button>
            <span className="text-sm text-gray-600">Page {page} of {totalPages}</span>
            <button
              type="button"
              onClick={() => setPage((current) => Math.min(totalPages, current + 1))}
              disabled={page === totalPages}
              className="px-3 py-1.5 border border-gray-300 rounded text-sm text-gray-700 hover:bg-gray-50 disabled:opacity-40"
            >
              Next
            </button>
          </div>
        )}
      </div>

      {selectedIds.size > 0 && (
        <div className="fixed bottom-4 left-1/2 -translate-x-1/2 z-40 bg-white rounded-xl shadow-2xl border border-gray-200 px-4 sm:px-6 py-3 flex items-center gap-3">
          <span className="text-sm font-medium text-gray-700">{selectedIds.size} selected</span>
          <button
            type="button"
            onClick={handleBulkDelete}
            disabled={bulkDeleteMutation.isPending}
            className="px-3 py-1.5 text-red-600 border border-red-300 rounded-lg text-sm hover:bg-red-50 disabled:opacity-50"
          >
            {bulkDeleteMutation.isPending ? 'Deleting…' : `Delete Selected (${selectedIds.size})`}
          </button>
          <Button variant="secondary" size="sm"
 type="button"
 onClick={() => setSelectedIds(new Set())}>
            Clear
          </Button>
        </div>
      )}

      <ConfirmModalRoot />
    </div>
  )
}
