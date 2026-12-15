import { useRef, useState } from 'react'
import Button from '../../components/ui/Button'
import { useMediaQuery } from '../../hooks/useMediaQuery'
import MarkInput from './MarkInput'
import { markError, questionName, rowState } from './questionMarks'

function MarkBox({ row, question, className = '', ...props }) {
  return (
    <MarkInput
      value={row.is_absent ? '' : row.question_marks?.[question.key] ?? ''}
      max={question.max}
      disabled={row.is_absent}
      aria-label={`${row.student_name}, question ${question.label}, out of ${question.max}`}
      className={`py-1 px-1 text-center ${row.is_absent ? 'bg-gray-100' : ''} ${className}`}
      {...props}
    />
  )
}

function RowTotal({ row, scheme, total, passing }) {
  const state = rowState(row.question_marks, scheme)
  if (row.is_absent) return <span className="text-sm text-gray-500">Absent</span>
  if (state.invalid) {
    // Said here as well as on the box, which has no room for it. A lone dot is the start of ".5".
    const wrong = scheme.find((q) => markError(row.question_marks?.[q.key], q.max) && String(row.question_marks[q.key]).trim() !== '.')
    return <span className="text-sm text-red-600">{wrong ? `${questionName(wrong)}: ${markError(row.question_marks[wrong.key], wrong.max)}` : 'Check marks'}</span>
  }
  const saved = row.saved_total !== ''
  if (state.left === scheme.length) {
    return <span className="text-sm text-gray-500 whitespace-nowrap">{saved ? <>{Number(row.saved_total)} <span className="text-xs">(total only)</span></> : '–'}</span>
  }
  const tone = !state.complete ? 'text-gray-500' : state.sum >= Number(passing || 0) ? 'text-green-700' : 'text-red-600'
  return (
    <span className="text-sm whitespace-nowrap">
      <strong className={tone}>{state.sum}</strong>
      <span className="text-gray-500"> / {total}</span>
      {!state.complete && (
        <span className="block text-xs text-amber-700">{state.left} left{saved ? `; saved total ${Number(row.saved_total)}` : ''}</span>
      )}
    </span>
  )
}

/**
 * Marks by question: a box per student and question on a computer, one student at a time on a phone.
 * A student's total counts only when every question has a mark (0 must be typed).
 */
export default function QuestionMarksGrid({ rows, scheme, total, passing, onMark, onAbsent, onRemarks }) {
  const wide = useMediaQuery('(min-width: 768px)')
  const [current, setCurrent] = useState(0)
  const boxRef = useRef(null)

  const onKeyDown = (event, r, c) => {
    const moves = { ArrowUp: [r - 1, c], ArrowDown: [r + 1, c], ArrowLeft: [r, c - 1], ArrowRight: [r, c + 1] }
    // Enter follows the marked sheet: the next question, then the next student.
    const target = event.key === 'Enter' ? (c + 1 < scheme.length ? [r, c + 1] : [r + 1, 0]) : moves[event.key]
    if (!target) return
    event.preventDefault()
    let [toRow] = target
    const step = Math.sign(toRow - r)
    while (step && rows[toRow]?.is_absent) toRow += step
    boxRef.current?.querySelector(`[data-cell="${toRow}-${target[1]}"]`)?.focus()
  }

  if (!wide) {
    const index = Math.min(current, rows.length - 1)
    const row = rows[index]
    const go = (next) => {
      setCurrent(next)
      boxRef.current?.scrollIntoView?.({ block: 'start' })
    }
    return (
      <div className="card space-y-4 scroll-mt-20" ref={boxRef}>
        <select className="input w-full text-sm" aria-label="Student" value={index} onChange={(e) => go(Number(e.target.value))}>
          {rows.map((r, i) => {
            const done = r.is_absent || rowState(r.question_marks, scheme).complete
            return <option key={r.student_id} value={i}>{done ? '✓ ' : ''}{r.student_roll ? `${r.student_roll}. ` : ''}{r.student_name}</option>
          })}
        </select>
        <div className="flex items-center justify-between gap-3">
          <RowTotal row={row} scheme={scheme} total={total} passing={passing} />
          <label className="flex items-center gap-2 text-sm text-gray-600 py-2">
            <input type="checkbox" checked={row.is_absent} onChange={(e) => onAbsent(row.student_id, e.target.checked)} className="rounded border-gray-300" />
            Absent
          </label>
        </div>
        {!row.is_absent && scheme.map((question) => (
          <div key={question.key} className="flex items-center gap-3">
            <div className="flex-1 min-w-0 text-sm">
              <span className="font-medium text-gray-900">{questionName(question)}</span>
              {question.title && <span className="block text-xs text-gray-500 truncate">{question.title}</span>}
            </div>
            <MarkBox row={row} question={question} className="w-20 py-2" onChange={(text) => onMark(row.student_id, question.key, text)} />
            <span className="text-sm text-gray-500 w-10">/ {question.max}</span>
          </div>
        ))}
        <input type="text" className="input w-full text-sm" value={row.remarks || ''} placeholder="Remarks (optional)"
          aria-label={`Remarks for ${row.student_name}`} onChange={(e) => onRemarks(row.student_id, e.target.value)} />
        <div className="flex gap-3">
          <Button type="button" variant="secondary" className="flex-1" disabled={index === 0} onClick={() => go(index - 1)}>Previous</Button>
          <Button type="button" variant="secondary" className="flex-1" disabled={index >= rows.length - 1} onClick={() => go(index + 1)}>Next</Button>
        </div>
        <p className="text-xs text-center text-gray-500">Student {index + 1} of {rows.length}. Save when you are done.</p>
      </div>
    )
  }

  return (
    <div className="overflow-x-auto border border-gray-200 rounded-xl shadow-sm bg-white" ref={boxRef}>
      <table className="min-w-full">
        <thead>
          <tr className="bg-gray-50 text-xs text-gray-500">
            <th className="px-3 py-3 text-left sticky left-0 bg-gray-50 z-10">Student</th>
            {scheme.map((question) => (
              <th key={question.key} className="px-1 py-3 text-center" title={question.title}>
                {questionName(question)}<span className="block font-normal">/ {question.max}</span>
              </th>
            ))}
            <th className="px-3 py-3 text-left">Total</th>
            <th className="px-3 py-3 text-center">Absent</th>
            <th className="px-3 py-3 text-left">Remarks</th>
          </tr>
        </thead>
        <tbody className="divide-y divide-gray-100">
          {rows.map((row, r) => (
            <tr key={row.student_id}>
              <th scope="row" className="px-3 py-1.5 text-left text-sm font-medium text-gray-900 sticky left-0 bg-white z-10 whitespace-nowrap max-w-[14rem] truncate">
                <span className="font-mono font-normal text-gray-500 mr-2">{row.student_roll}</span>{row.student_name}
              </th>
              {scheme.map((question, c) => (
                <td key={question.key} className="px-1 py-1.5 text-center">
                  <MarkBox row={row} question={question} className="w-14" data-cell={`${r}-${c}`}
                    onKeyDown={(e) => onKeyDown(e, r, c)} onChange={(text) => onMark(row.student_id, question.key, text)} />
                </td>
              ))}
              <td className="px-3 py-1.5"><RowTotal row={row} scheme={scheme} total={total} passing={passing} /></td>
              <td className="px-3 py-1.5 text-center">
                <input type="checkbox" checked={row.is_absent} aria-label={`${row.student_name} absent`}
                  onChange={(e) => onAbsent(row.student_id, e.target.checked)} className="rounded border-gray-300" />
              </td>
              <td className="px-3 py-1.5">
                <input type="text" className="input text-sm py-1 w-40" value={row.remarks || ''} placeholder="Optional..."
                  aria-label={`Remarks for ${row.student_name}`} onChange={(e) => onRemarks(row.student_id, e.target.value)} />
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}
