// Why results can or cannot be announced yet. The phone says the same: mobile/services/marksStatus.ts.

const plural = (n, one, many = `${one}s`) => `${n} ${n === 1 ? one : many}`

/** One class's line; `canList` when it helps to list what is missing. */
export function marksStatus(exam) {
  const entered = exam.marks_entered_count || 0
  const expected = exam.marks_expected_count || 0
  if (exam.status === 'PUBLISHED') return { text: 'Results announced', tone: 'done', canList: false }
  if (exam.marks_entry_complete) return { text: 'Ready to announce', tone: 'ready', canList: false }
  if (!exam.subjects_count) return { text: 'No subjects in this exam', tone: 'waiting', canList: false }
  if (!expected) return { text: 'No students in this class', tone: 'waiting', canList: false }
  if (!entered) return { text: 'No marks entered yet', tone: 'waiting', canList: false }
  return { text: `${expected - entered} of ${expected} marks missing`, tone: 'waiting', canList: true }
}

/** "Ready: Class 1. Not ready: Prep, Class 5." for the classes not announced yet; '' when all are. */
export function groupReadyText(exams, labelOf) {
  const left = exams.filter((e) => e.status !== 'PUBLISHED')
  const names = (list) => list.map(labelOf).join(', ')
  const ready = left.filter((e) => e.marks_entry_complete)
  const waiting = left.filter((e) => !e.marks_entry_complete)
  return [ready.length && `Ready: ${names(ready)}.`, waiting.length && `Not ready: ${names(waiting)}.`].filter(Boolean).join(' ')
}

/** "3 students left: Ali (2 questions blank), Sara, Zain and 4 more" */
export function missingText({ missing_count: count, students }) {
  const names = students.map((s) => (s.questions_blank ? `${s.name} (${plural(s.questions_blank, 'question')} blank)` : s.name)).join(', ')
  const more = count - students.length
  return `${plural(count, 'student')} left: ${names}${more > 0 ? ` and ${more} more` : ''}`
}
