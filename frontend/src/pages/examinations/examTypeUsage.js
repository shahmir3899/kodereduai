// Wording for where an exam type is used. The phone has the same text in mobile/services/examSetup.ts.
// `usage` is missing from an older server: every helper then says nothing, and the page looks as before.

const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']
const count = (n, one, many = `${one}s`) => `${n} ${n === 1 ? one : many}`

// 'YYYY-MM-DD' is split by hand: new Date() would shift it a day in some timezones.
const monthYear = (iso) => `${MONTHS[Number(iso.slice(5, 7)) - 1]} ${iso.slice(0, 4)}`
const day = (iso) => `${Number(iso.slice(8, 10))} ${monthYear(iso)}`

export const hasAnyExam = (usage) => !!usage && usage.exam_count + usage.removed_count > 0

export function usageLine(usage) {
  if (!usage) return ''
  if (!hasAnyExam(usage)) return 'Not used yet'
  if (!usage.exam_count) return `Only used by ${count(usage.removed_count, 'removed exam')}`
  return [
    `Used by ${count(usage.exam_count, 'exam')} in ${count(usage.year_count, 'year')}`,
    usage.latest_date && `latest ${monthYear(usage.latest_date)}`,
    usage.removed_count > 0 && `${usage.removed_count} removed`,
  ].filter(Boolean).join(' · ')
}

// '' = it can be deleted.
export function deleteBlockedText(usage) {
  if (!usage || usage.can_delete) return ''
  return usage.exam_count ? "In use, can't be deleted" : "Used by removed exams, can't be deleted"
}

export function deleteMessage(name, usage) {
  const n = usage?.question_count
  return `Delete "${name}"?${n ? ` ${count(n, 'question')} in the question bank will lose this label.` : ''}`
}

/** What saving this form would change on existing exams. `saved` is the type as the server has it. */
export function editWarnings(saved, form) {
  const n = saved?.usage?.exam_count
  if (!n) return []
  const out = []
  if (String(form.weight).trim() !== '' && Number(form.weight) !== Number(saved.weight)) {
    out.push(`${count(n, 'exam')} ${n === 1 ? 'uses' : 'use'} this type. Report cards that use Weighted Average will change, including past years.`)
  }
  if (!!form.is_test !== !!saved.is_test) {
    out.push(`${count(n, 'exam')} ${n === 1 ? 'uses' : 'use'} this type. ${n === 1 ? 'It' : 'They'} will move to the ${form.is_test ? 'Tests' : 'Exams'} tab.`)
  }
  if (!!form.is_final !== !!saved.is_final) {
    out.push(form.is_final
      ? 'Report cards whose main exam is this type will show the promotion status.'
      : 'Report cards whose main exam is this type will stop showing the promotion status.')
  }
  const name = form.name.trim()
  if (name && name !== saved.name) {
    out.push(n === 1 ? 'The new name will show on the exam that uses it.' : `The new name will show on all ${n} exams.`)
  }
  return out
}

export function examDetail(row) {
  const dates = !row.start_date && !row.end_date ? 'No dates'
    : !row.start_date || !row.end_date || row.start_date === row.end_date ? day(row.start_date || row.end_date)
      : `${day(row.start_date)} to ${day(row.end_date)}`
  return `${dates} · ${row.class_count ? count(row.class_count, 'class', 'classes') : 'no classes left'}`
}

/** [{year, rows}] in the order the server sent them (newest year first). */
export function examsByYear(rows) {
  const groups = []
  rows.forEach((row) => {
    const last = groups[groups.length - 1]
    if (last?.year === row.academic_year_name) last.rows.push(row)
    else groups.push({ year: row.academic_year_name, rows: [row] })
  })
  return groups
}
