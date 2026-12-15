import { useEffect, useMemo, useRef, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import Badge from '../../components/ui/Badge'
import Button from '../../components/ui/Button'
import Field from '../../components/ui/Field'
import { TONE } from '../../components/ui/statusTones'
import { useToast } from '../../components/Toast'
import { useConfirmModal } from '../../components/ConfirmModal'
import { useAcademicYear } from '../../contexts/AcademicYearContext'
import { useClassSubjects } from '../../hooks/useClassSubjects'
import { useSessionClasses } from '../../hooks/useSessionClasses'
import useTeacherScopedClasses from '../../hooks/useTeacherScopedClasses'
import { examinationsApi, lmsApi, questionPaperApi } from '../../services/api'
import { buildSessionLabeledMasterClassOptions } from '../../utils/classScope'
import BlockScanReview from './blocks/BlockScanReview'
import { usePaperAiOff } from '../../hooks/usePaperAiOff'
import { AI_CONFIRM, AI_OFF, firstMessage, readWordPaper, saveWordPaper } from './wordPaper'

export const MAX_FILES = 30

const STATE = {
  guessing: ['Looking', TONE.neutral],
  ready: ['Not read yet', TONE.neutral],
  waiting: ['Waiting', TONE.neutral],
  reading: ['Reading', TONE.info],
  read: ['Ready to check', TONE.warning],
  failed: ['Not read', TONE.danger],
  saved: ['Saved', TONE.success],
}

function Row({ row, classes, noTarget, already, twice, onChange, onRemove, onCheck, onReadWithAI, aiOff }) {
  const { subjects, isLoading } = useClassSubjects(row.classId)
  const [label, tone] = STATE[row.state]
  const open = row.state === 'ready' || row.state === 'failed'
  return (
    <li className="p-3 rounded-lg border border-gray-200 bg-white space-y-2">
      <div className="flex items-start gap-3">
        <p className="flex-1 min-w-0 text-sm font-medium text-gray-900 break-words">{row.file.name}</p>
        <Badge colors={tone}>{label}</Badge>
      </div>
      <div className="grid grid-cols-1 sm:grid-cols-[1fr_1fr_auto] gap-2 sm:items-center">
        <select className="input w-full" aria-label={`Class of ${row.file.name}`} value={row.classId} disabled={!open}
          onChange={(e) => onChange({ classId: e.target.value, subjectId: '' })}>
          <option value="">Select class</option>
          {classes.map((c) => <option key={c.id} value={String(c.id)}>{c.label}</option>)}
        </select>
        <select className="input w-full" aria-label={`Subject of ${row.file.name}`} value={row.subjectId}
          disabled={!open || !row.classId || isLoading} onChange={(e) => onChange({ subjectId: e.target.value })}>
          <option value="">{row.classId && isLoading ? 'Loading subjects...' : 'Select subject'}</option>
          {subjects.map((s) => <option key={s.id} value={String(s.id)}>{s.name}</option>)}
        </select>
        <div className="flex gap-3 justify-end">
          {row.state === 'read' && (
            <Button size="sm" onClick={() => onCheck(subjects.find((s) => String(s.id) === row.subjectId)?.name || '')}>Check and save</Button>
          )}
          {row.state === 'saved' && (
            <a className="text-sm text-blue-700 underline" href={`/examinations/papers/${row.paperId}`} target="_blank" rel="noreferrer">Open paper</a>
          )}
          {row.state === 'failed' && row.free && (
            <button type="button" className="text-sm text-blue-700 underline disabled:opacity-50" disabled={aiOff || !(row.classId && row.subjectId)} onClick={onReadWithAI}>Read with AI</button>
          )}
          {open && <button type="button" className="text-sm text-gray-600 underline" onClick={onRemove}>Remove</button>}
        </div>
      </div>
      {row.error && <p className="text-sm text-red-700">{row.error}</p>}
      {row.state === 'failed' && row.free && aiOff && <p className="text-sm text-gray-500">{AI_OFF}</p>}
      {open && !(row.classId && row.subjectId) && <p className="text-sm text-amber-700">Choose the class and subject.</p>}
      {row.state !== 'saved' && twice && <p className="text-sm text-amber-700">Another file here has the same class and subject.</p>}
      {row.state !== 'saved' && noTarget && <p className="text-sm text-amber-700">The exam does not have this subject, so the paper will not be linked to it.</p>}
      {row.state !== 'saved' && already && <p className="text-sm text-amber-700">The exam already has a paper for this subject: {already}</p>}
    </li>
  )
}

/**
 * Many Word papers at once (docs/PAPER_IMPORT_IMPROVEMENTS.md, C2): each file's class and subject are guessed and
 * confirmed here, the files are read one after another while this page is open, and each is checked before it is saved.
 */
export default function BulkWordPapers({ files, onDone }) {
  const queryClient = useQueryClient()
  const { showError, showSuccess } = useToast()
  const { confirm, ConfirmModalRoot } = useConfirmModal()
  const { activeAcademicYear } = useAcademicYear()
  const yearId = activeAcademicYear?.id
  const [rows, setRows] = useState(() => files.map((file, key) => ({ key, file, state: 'guessing', classId: '', subjectId: '' })))
  const [groupId, setGroupId] = useState('')
  const [running, setRunning] = useState(false)
  const [checking, setChecking] = useState(null) // { key, subjectName }
  const stopped = useRef(false)

  const patch = (key, change) => setRows((prev) => prev.map((row) => (row.key === key ? { ...row, ...change } : row)))

  useEffect(() => {
    let cancelled = false
    stopped.current = false
    const guessAll = async () => {
      for (let key = 0; key < files.length && !cancelled; key += 1) {
        let guess
        try {
          guess = (await questionPaperApi.inspectWordPaper(files[key])).data
        } catch (error) {
          guess = { error: firstMessage(error, '') }
        }
        if (cancelled) return
        patch(key, { state: 'ready', classId: String(guess.class_obj || ''), subjectId: String(guess.subject || ''), error: guess.error || '' })
      }
    }
    guessAll()
    return () => { cancelled = true; stopped.current = true }
  }, [files])

  const unfinished = running || rows.some((row) => row.state === 'read' || row.state === 'reading')
  useEffect(() => {
    if (!unfinished) return undefined
    const warn = (e) => { e.preventDefault(); e.returnValue = '' }
    window.addEventListener('beforeunload', warn)
    return () => window.removeEventListener('beforeunload', warn)
  }, [unfinished])

  const { sessionClasses } = useSessionClasses(yearId)
  const { classOptions } = useTeacherScopedClasses({
    academicYearId: yearId, queryKey: 'teacherWordPaperClasses', fetchClasses: () => lmsApi.getMyLessonPlanClasses(),
  })
  const classes = useMemo(() => {
    const mine = classOptions && new Set(classOptions.map((c) => String(c.class_obj || c.id)))
    return buildSessionLabeledMasterClassOptions({ sessionClasses, sessionScopedOnly: true }).filter((c) => !mine || mine.has(String(c.id)))
  }, [sessionClasses, classOptions])

  const { data: examSubjectsRes } = useQuery({
    queryKey: ['examSubjects', 'year', yearId],
    queryFn: () => examinationsApi.getExamSubjects({ academic_year: yearId, page_size: 9999 }),
    enabled: !!yearId,
  })
  const examSubjects = examSubjectsRes?.data?.results || []
  const groups = [...new Map(examSubjects.filter((s) => s.exam_group).map((s) => [s.exam_group, s.exam_group_name]))].sort((a, b) => b[0] - a[0])
  const targetsOf = (row) => examSubjects.filter((s) => String(s.exam_group) === groupId
    && String(s.class_obj) === row.classId && String(s.subject) === row.subjectId)

  const { data: statusRes } = useQuery({
    queryKey: ['examPaperStatus', 'group', groupId],
    queryFn: () => questionPaperApi.getExamPaperStatus({ group: groupId }),
    enabled: !!groupId,
  })
  const alreadyOf = (row) => (statusRes?.data || [])
    .find((s) => String(s.class_obj) === row.classId && String(s.subject) === row.subjectId)
    ?.papers.find((p) => p.state !== 'empty')?.title

  const complete = (row) => !!(row.classId && row.subjectId)
  const open = rows.filter((row) => row.state === 'ready' || row.state === 'failed')
  const guessing = rows.some((row) => row.state === 'guessing')
  const done = rows.filter((row) => ['read', 'saved', 'failed'].includes(row.state)).length

  const { aiOff, recheckAi } = usePaperAiOff()
  const readAll = async () => {
    const queue = open
    setRunning(true)
    queue.forEach((row) => patch(row.key, { state: 'waiting', error: '' }))
    for (const row of queue) {
      if (stopped.current) return
      patch(row.key, { state: 'reading' })
      try {
        const read = await readWordPaper({ ...row, isStopped: () => stopped.current })
        if (!read) return
        patch(row.key, { state: 'read', ...read })
      } catch (error) {
        if (stopped.current) return
        patch(row.key, { state: 'failed', error: error.message, free: error.free })
        recheckAi()
      }
    }
    setRunning(false)
  }

  const readWithAI = async (row) => {
    if (row.state === 'read' && !await confirm(AI_CONFIRM)) return
    setChecking(null)
    patch(row.key, { state: 'reading', error: '' })
    try {
      const read = await readWordPaper({ ...row, ai: true, isStopped: () => stopped.current })
      if (read) patch(row.key, { state: 'read', ...read })
    } catch (error) {
      // A reading without AI is still there to check.
      if (stopped.current) return
      patch(row.key, { state: row.state, error: error.message })
      recheckAi()
    }
  }

  // Named as the list names it. A class with several sections has the label "Class 4 (Sections: A, B)": too much for a title.
  const classNameOf = (row) => {
    const option = classes.find((c) => String(c.id) === row.classId)
    const sections = sessionClasses.filter((c) => String(c.class_obj) === row.classId && c.is_active !== false)
    return sections.length === 1 ? option?.label : option?.name
  }
  const titleOf = (row, subjectName) => [
    targetsOf(row)[0]?.exam_name, classNameOf(row), subjectName,
  ].filter(Boolean).join(' - ').slice(0, 250)

  const save = useMutation({
    mutationFn: ({ row, kept, title }) => saveWordPaper({
      ...row, kept, title, exams: targetsOf(row), onDraft: (draftId) => patch(row.key, { draftId }),
    }),
    onSuccess: ({ id, markingError }, { row }) => {
      patch(row.key, { state: 'saved', paperId: id, result: null, error: markingError ? `Saved, but not set up for marks entry. ${markingError}` : '' })
      setChecking(null)
      for (const name of ['examPapersList', 'examSubjects', 'examPaperStatus']) queryClient.invalidateQueries({ queryKey: [name] })
      showSuccess('The paper is saved.')
    },
    onError: (error) => showError(firstMessage(error, 'The paper could not be saved. Please try again.')),
  })

  const checkingRow = checking && rows.find((row) => row.key === checking.key)
  if (checkingRow) {
    const title = titleOf(checkingRow, checking.subjectName)
    const totals = new Set(targetsOf(checkingRow).map((s) => Number(s.total_marks)))
    return (
      <div className="card">
        <p className="text-sm font-medium text-gray-900 mb-3 break-words">{title}</p>
        <BlockScanReview
          word
          result={checkingRow.result}
          examTotal={totals.size === 1 ? [...totals][0] : null}
          saving={save.isPending}
          backLabel="Back to the files"
          onStartOver={() => setChecking(null)}
          aiOff={aiOff}
          onReadWithAI={checkingRow.free ? () => readWithAI(checkingRow) : null}
          onAccept={(kept) => save.mutate({ row: checkingRow, kept, title })}
        />
        <ConfirmModalRoot />
      </div>
    )
  }

  const leave = async () => {
    if (!unfinished || await confirm({ title: 'Leave these papers?', message: 'Papers that are not saved yet will have to be read again.' })) onDone()
  }

  return (
    <div className="card space-y-4">
      <Field label="Exam" hint="Each paper is linked to this exam by its class and subject.">
        <select className="input w-full" value={groupId} disabled={running} onChange={(e) => setGroupId(e.target.value)}>
          <option value="">No exam</option>
          {groups.map(([id, name]) => <option key={id} value={String(id)}>{name}</option>)}
        </select>
      </Field>
      {running && (
        <div role="status">
          <p className="text-sm text-gray-700">
            {done} of {rows.length} done. A file takes a few seconds, or about a minute if the AI reads it. Keep this page open; you can check papers meanwhile.
          </p>
          <progress className="w-full h-2" value={done} max={rows.length} aria-label="Files read" />
        </div>
      )}
      <ul className="space-y-2">
        {rows.map((row) => (
          <Row
            key={row.key}
            row={row}
            classes={classes}
            noTarget={!!(groupId && complete(row) && examSubjectsRes && targetsOf(row).length === 0)}
            already={groupId && complete(row) ? alreadyOf(row) : ''}
            twice={complete(row) && rows.some((r) => r.key !== row.key && r.classId === row.classId && r.subjectId === row.subjectId)}
            onChange={(change) => patch(row.key, change)}
            onRemove={() => setRows((prev) => prev.filter((r) => r.key !== row.key))}
            aiOff={aiOff}
            onReadWithAI={() => readWithAI(row)}
            onCheck={(subjectName) => setChecking({ key: row.key, subjectName })}
          />
        ))}
      </ul>
      <div className="flex flex-wrap justify-end gap-3">
        <Button type="button" variant="secondary" onClick={leave}>{rows.every((r) => r.state === 'saved') ? 'Done' : 'Cancel'}</Button>
        {open.length > 0 && (
          <Button type="button" disabled={running || guessing || !open.every(complete)} onClick={readAll}>
            Read {open.length} paper{open.length === 1 ? '' : 's'}
          </Button>
        )}
      </div>
      <ConfirmModalRoot />
    </div>
  )
}
