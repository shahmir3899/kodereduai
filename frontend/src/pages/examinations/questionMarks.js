// Marks per question (docs/WORD_PAPER_QUESTION_MARKS_PLAN.md). A scheme is [{key, label, title, max}]; a row's
// question_marks is {key: typed text}. The server checks the same rules (backend/examinations/marking.py).

export const isBlank = (value) => value === undefined || value === null || String(value).trim() === ''

/** Q1, Q2(a), but a row such as "Oral" by its own name. */
export const questionName = ({ label }) => (/^\p{N}/u.test(label) ? `Q${label}` : label)

const tidy = (number) => Math.round(number * 100) / 100

/** Why a typed mark cannot be saved, '' when it can. Any decimal up to 2 places: 2.1, 2.25, .5. The phone says the same. */
export function markError(value, max) {
  if (isBlank(value)) return ''
  const text = String(value).trim()
  if (!/^(\d+\.?\d*|\.\d+)$/.test(text)) return 'Enter a number'
  if (/\.\d{3}/.test(text)) return 'Use at most 2 decimals'
  if (Number(text) > Number(max)) return `Max ${Number(max)}`
  return ''
}

export const schemeTotal = (rows) => tidy((rows || []).reduce((sum, row) => sum + (Number(row.max) || 0), 0))

/** {sum, left, complete, invalid} of one student's question marks. */
export function rowState(questionMarks, scheme) {
  let sum = 0
  let left = 0
  let invalid = false
  scheme.forEach(({ key, max }) => {
    const value = questionMarks?.[key]
    if (isBlank(value)) left += 1
    else if (markError(value, max)) invalid = true
    else sum += Number(value)
  })
  return { sum: tidy(sum), left, complete: left === 0 && !invalid, invalid }
}

/** What to send for the By question grid: the rows that changed, plus any whose saved total no longer matches. */
export function questionPayload(rows, scheme) {
  return rows
    .filter((row) => {
      if (row.dirty) return true
      const state = rowState(row.question_marks, scheme)
      return !row.is_absent && state.complete && (isBlank(row.saved_total) || Number(row.saved_total) !== state.sum)
    })
    .map((row) => ({
      student_id: row.student_id,
      is_absent: row.is_absent,
      remarks: row.remarks,
      ...(row.is_absent
        ? { marks_obtained: null }
        : {
          question_marks: Object.fromEntries(scheme
            .filter(({ key }) => !isBlank(row.question_marks?.[key]))
            .map(({ key }) => [key, Number(row.question_marks[key])])),
        }),
    }))
}

/** Students whose question marks a Total only save would remove: their total was changed, or they were marked absent. */
export const rowsLosingQuestionMarks = (rows) => rows.filter((row) => (
  row.has_question_marks && (row.is_absent || isBlank(row.marks_obtained) !== isBlank(row.saved_total)
    || Number(row.marks_obtained) !== Number(row.saved_total))
))

const short = (value) => (isBlank(value) ? 'no mark' : String(Number(value)))

/** Under a student's Total only box: their marks were given by question. */
export const questionHint = (row) => (!row.has_question_marks ? ''
  : isBlank(row.saved_total) ? 'Some questions marked' : `By question: ${short(row.saved_total)}`)

/** What a Total only save is about to delete, with each old and new total. */
export function losingMessage(losing) {
  const list = losing.slice(0, 5).map((row) => `${row.student_name}: ${short(row.saved_total)} → ${row.is_absent ? 'absent' : short(row.marks_obtained)}`)
  if (losing.length > 5) list.push(`and ${losing.length - 5} more`)
  const decimal = losing.find((row) => !isBlank(row.saved_total) && !Number.isInteger(Number(row.saved_total)))
  return [
    ...list, '',
    'Their marks for each question will be deleted and cannot be brought back.',
    ...(decimal ? [`You don't need to round: ${short(decimal.saved_total)} is fine as a total.`] : []),
  ].join('\n')
}

/** "Keep question marks": those students as they are saved, though a remark just typed stays. */
export function keepQuestionMarks(rows, losing, saved) {
  const ids = new Set(losing.map((row) => row.student_id))
  const was = new Map(saved.map((row) => [row.student_id, row]))
  return rows.map((row) => {
    const base = ids.has(row.student_id) && was.get(row.student_id)
    return base ? { ...base, remarks: row.remarks, dirty: row.remarks !== base.remarks } : row
  })
}

/**
 * The marks template as an array of rows (xlsx `header: 1`) -> {examSubjectId, keys, students}. Read by position, not by
 * heading: an empty first student used to shift every column. `keys` is [] for a template with totals only.
 */
export function parseMarksSheet(sheet) {
  const meta = sheet[2] || []
  const keys = []
  for (let col = 3; String(meta[col] ?? '').startsWith('question:'); col += 1) keys.push(String(meta[col]).slice('question:'.length))
  const marksCol = 3 + keys.length
  const text = (value) => (isBlank(value) ? '' : String(value).trim())
  // A total worked out by Excel can arrive as 4.800000000000001.
  const mark = (value) => (typeof value === 'number' ? String(Number(value.toFixed(6))) : text(value).replace(',', '.'))
  const students = sheet.slice(4).filter((row) => Number(row?.[0])).map((row) => {
    const absent = ['Y', 'YES'].includes(text(row[marksCol + 1]).toUpperCase())
    return {
      student_id: Number(row[0]),
      student_roll: text(row[1]),
      student_name: text(row[2]),
      question_marks: absent ? {} : Object.fromEntries(keys.map((key, i) => [key, mark(row[3 + i])])),
      marks_obtained: absent ? '' : mark(row[marksCol]),
      is_absent: absent,
      remarks: text(row[marksCol + 2]),
    }
  })
  return { examSubjectId: text(meta[0]) === 'exam_subject_id' ? text(meta[1]) : '', keys, students }
}

// ── The marks grid (MarksEntryPage) ──

// A saved mark (or none yet) as the editable part of a grid row.
export const savedFields = (m) => ({
  marks_obtained: m && m.marks_obtained !== null ? String(m.marks_obtained) : '',
  saved_total: m && m.marks_obtained !== null ? String(m.marks_obtained) : '',
  question_marks: Object.fromEntries(Object.entries(m?.question_marks || {}).map(([key, value]) => [key, String(value)])),
  has_question_marks: Object.keys(m?.question_marks || {}).length > 0,
  is_absent: m ? m.is_absent : false,
  remarks: m?.remarks || '',
  dirty: false,
})

/** Fresh rows from the server, but a row with something typed and not saved yet keeps what was typed. */
export function mergeFreshRows(current, fresh) {
  const typed = new Map(current.filter((row) => row.dirty).map((row) => [row.student_id, row]))
  return fresh.map((row) => {
    const mine = typed.get(row.student_id)
    return mine ? { ...mine, saved_total: row.saved_total, has_question_marks: row.has_question_marks } : row
  })
}

/**
 * What to send for the Total only grid: only the rows that changed. Sending the whole class undid marks another person
 * had entered since this page was opened.
 */
export const totalPayload = (rows) => rows.filter((row) => row.dirty).map((row) => ({
  student_id: row.student_id,
  marks_obtained: row.is_absent || isBlank(row.marks_obtained) ? null : parseFloat(row.marks_obtained),
  is_absent: row.is_absent,
  remarks: row.remarks,
}))

/** After a save: the rows that were sent and not refused are clean, unless typed in again meanwhile. */
export function markSaved(rows, sent, rejectedIds) {
  const done = new Set(sent.filter((row) => !rejectedIds.has(row.student_id)))
  return rows.map((row) => (done.has(row) ? { ...row, dirty: false } : row))
}

const same = (a, b) => (isBlank(a) && isBlank(b)) || (!isBlank(a) && !isBlank(b) && Number(a) === Number(b))

/** A row with an uploaded sheet's values; the very same row when nothing in it differs, so it is not sent again. */
export function applyUploaded(row, uploaded, keys) {
  const next = {
    ...row,
    dirty: true,
    ...(keys.length ? { question_marks: uploaded.question_marks } : { marks_obtained: uploaded.marks_obtained }),
    is_absent: uploaded.is_absent,
    remarks: uploaded.remarks || row.remarks,
  }
  const unchanged = next.is_absent === row.is_absent && next.remarks === row.remarks && (keys.length
    ? keys.every((key) => same(next.question_marks[key], row.question_marks?.[key]))
    : same(next.marks_obtained, row.marks_obtained))
  return unchanged ? row : next
}

/** {entered, absent, missing, failing, invalid} for the line above the grid. */
export function summarizeRows(rows, { byQuestion, scheme = [], total, passing }) {
  const counts = { entered: 0, absent: 0, missing: 0, failing: 0, invalid: 0 }
  rows.forEach((row) => {
    if (row.is_absent) { counts.absent += 1; return }
    let value = row.marks_obtained
    if (byQuestion) {
      const state = rowState(row.question_marks, scheme)
      if (state.invalid) counts.invalid += 1
      value = state.complete ? state.sum : state.left === scheme.length ? row.saved_total : ''
    } else if (markError(value, total)) counts.invalid += 1
    if (isBlank(value)) { counts.missing += 1; return }
    counts.entered += 1
    if (Number(value) < Number(passing || 0)) counts.failing += 1
  })
  return counts
}
