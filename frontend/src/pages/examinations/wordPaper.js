import { questionPaperApi } from '../../services/api'
import { capturedPaperToBlocks } from './blocks/blockDocument'
import { toPartsBlocks } from './blocks/partsDocument'

export const POLL_MS = 2500
const MAX_BYTES = 10 * 1024 * 1024
const GIVE_UP_MS = 10 * 60 * 1000

export const firstMessage = (error, fallback) => {
  const data = error?.response?.data
  if (typeof data?.detail === 'string') return data.detail
  const first = Object.values(data && typeof data === 'object' ? data : {})[0]
  const text = Array.isArray(first) ? first[0] : first
  return typeof text === 'string' ? text : fallback
}

/** Asked before "Read with AI" replaces what is on the review screen. */
export const AI_CONFIRM = { title: 'Read with AI?', message: 'The paper is read again from the file, so changes made on this screen are lost. It takes about a minute.', confirmLabel: 'Read with AI', variant: 'primary' }

/** Shown beside a grey "Read with AI". */
export const AI_OFF = 'AI reading is not available right now.'

export const isWordFile = (file) => /\.docx$/i.test(file?.name || '')

export const wordFileProblem = (file) => {
  if (!/\.(docx|pdf)$/i.test(file.name)) return 'Choose a Word .docx or PDF file. For an older Word file: File, Save As, "Word Document (.docx)".'
  if (file.size > MAX_BYTES) return 'The file is too big (10 MB at most).'
  return ''
}

/**
 * Saves what was read from a Word or PDF file as a paper. exams: the exam subjects it is for (2-A and 2-B are separate exams
 * of one paper). draftId / onDraft: the draft made by a save that then failed, so a retry fills it instead of leaving an
 * empty paper behind. Returns { id, markingError }.
 */
export async function saveWordPaper({ result, uploadId, kept, classId, subjectId, title, exams = [], draftId, onDraft }) {
  let id = draftId
  if (!id) {
    const draft = await questionPaperApi.ensureDraft({
      class_obj: classId,
      subject: subjectId,
      paper_title: title,
      ...(exams.length && { exam: exams[0].exam, exam_subject: exams[0].id }),
      ...(result.header?.duration_minutes && { duration_minutes: Math.round(result.header.duration_minutes) }),
    })
    id = draft.data.id
    onDraft?.(id)
  }
  const blocks = toPartsBlocks(capturedPaperToBlocks({ blocks: kept }))
  await questionPaperApi.saveDocument(id, {
    direction: result.direction || 'ltr',
    header: result.header?.duration_minutes ? {} : { hide_time: true }, // no time on the file: do not print the default
    blocks,
  })
  // Only links the upload to the paper; the paper itself is already saved.
  await questionPaperApi.confirmPaperUpload(uploadId, { exam_paper_id: id, confirmed_data: { blocks: kept } }).catch(() => {})
  let markingError = ''
  if (exams.length) {
    // The paper is saved either way; its questions can also be linked later with "Use for marks entry".
    try {
      const { data } = await questionPaperApi.getPaperMarking(id)
      await questionPaperApi.savePaperMarking(id, { rows: data.rows, exam_subjects: exams.map((s) => s.id) })
    } catch (error) {
      markingError = firstMessage(error, 'Please use "Use for marks entry" on its page.')
    }
  }
  return { id, markingError }
}

/**
 * Uploads one file and waits until it is read. Returns { result, uploadId, free } (null if stopped); throws an Error whose
 * message can be shown. free, also on the Error: it was read without AI, so "Read with AI" can be offered.
 */
export async function readWordPaper({ file, classId, subjectId, ai = false, isStopped = () => false }) {
  let groupId
  try {
    groupId = (await questionPaperApi.uploadWordPaper(file, classId, subjectId, ai)).data.group_id
  } catch (error) {
    throw new Error(firstMessage(error, 'The file could not be uploaded.'))
  }
  const end = Date.now() + GIVE_UP_MS
  while (!isStopped()) {
    let data = null
    try {
      data = (await questionPaperApi.getPaperGroupStatus(groupId, 1)).data
    } catch {
      // A lost connection: the server is still reading, so ask again.
    }
    const page = data?.pages?.[0]
    if (page?.status === 'FAILED') throw Object.assign(new Error(page.error_message || 'This file could not be read.'), { free: !!page.free })
    if (data?.result) return { result: data.result, uploadId: page?.upload_id, free: !!page?.free }
    if (Date.now() > end) throw new Error('Reading took too long. Please try again.')
    await new Promise((resolve) => { setTimeout(resolve, POLL_MS) })
  }
  return null
}
