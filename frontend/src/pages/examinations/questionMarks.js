// Marks per question (docs/WORD_PAPER_QUESTION_MARKS_PLAN.md). A scheme is [{key, label, title, max}]; a row's
// question_marks is {key: typed text}. The server checks the same rules (backend/examinations/marking.py).

export const isBlank = (value) => value === undefined || value === null || String(value).trim() === ''

/** Q1, Q2(a), but a row such as "Oral" by its own name. */
export const questionName = ({ label }) => (/^\p{N}/u.test(label) ? `Q${label}` : label)

const tidy = (number) => Math.round(number * 100) / 100

export function markError(value, max) {
  if (isBlank(value)) return ''
  const number = Number(value)
  if (!Number.isFinite(number)) return 'Type a number'
  if (number < 0 || number > Number(max)) return `0 to ${max}`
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
  const students = sheet.slice(4).filter((row) => Number(row?.[0])).map((row) => {
    const absent = ['Y', 'YES'].includes(text(row[marksCol + 1]).toUpperCase())
    return {
      student_id: Number(row[0]),
      student_roll: text(row[1]),
      student_name: text(row[2]),
      question_marks: absent ? {} : Object.fromEntries(keys.map((key, i) => [key, text(row[3 + i])])),
      marks_obtained: absent ? '' : text(row[marksCol]),
      is_absent: absent,
      remarks: text(row[marksCol + 2]),
    }
  })
  return { examSubjectId: text(meta[0]) === 'exam_subject_id' ? text(meta[1]) : '', keys, students }
}
