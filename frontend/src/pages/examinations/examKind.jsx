// Exam or Test, set on the exam type; every exam says which it is (`is_test`).

/** Options for an exam or exam type picker. Headings appear only when the list holds both kinds. */
export function KindOptions({ items }) {
  const option = (item) => <option key={item.id} value={item.id}>{item.name}</option>
  const tests = items.filter(item => item.is_test)
  if (!tests.length || tests.length === items.length) return items.map(option)
  return (
    <>
      <optgroup label="Exams">{items.filter(item => !item.is_test).map(option)}</optgroup>
      <optgroup label="Tests">{tests.map(option)}</optgroup>
    </>
  )
}

/**
 * Report card order, the same as the server's: tests first, then exams, each oldest to newest. The last ticked
 * one is the main exam, so a test never takes that place from an exam.
 */
export function sortForReportCard(exams) {
  const when = (e) => e.end_date || e.start_date || ''
  return [...exams].sort((a, b) => (
    Number(!!b.is_test) - Number(!!a.is_test)
    || when(a).localeCompare(when(b))
    || (a.start_date || '').localeCompare(b.start_date || '')
    || a.id - b.id
  ))
}

/** Ticks that still apply; with none left, the newest exam. Tests are only ever added by hand. */
export function normalizeExamIds(examIds, sortedExams) {
  const valid = examIds.filter(id => sortedExams.some(e => String(e.id) === id))
  if (valid.length) return valid
  const newest = sortedExams.filter(e => !e.is_test).pop()
  return newest ? [String(newest.id)] : []
}
