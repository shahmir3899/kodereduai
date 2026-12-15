import { useState } from 'react'
import { markError } from './questionMarks'

/**
 * A box for one mark: any decimal up to 2 places, typed with a dot or a comma. A text box, not a number box: a number
 * box reports "2." and "2,5" as empty, so the mark looked typed but was never saved.
 */
export default function MarkInput({ value, max, disabled, onChange, tone = '', className = '', children, ...props }) {
  const [typing, setTyping] = useState(false)
  // A lone dot is the start of ".5", so it is not called wrong until the person leaves the box.
  const error = disabled || (typing && String(value).trim() === '.') ? '' : markError(value, max)
  return (
    <>
      <input
        type="text"
        inputMode="decimal"
        autoComplete="off"
        value={value}
        disabled={disabled}
        aria-invalid={error ? true : undefined}
        title={error || undefined}
        onChange={(e) => onChange(e.target.value.replace(',', '.'))}
        onFocus={(e) => { setTyping(true); e.target.select() }}
        onBlur={() => setTyping(false)}
        className={`input text-sm ${error ? 'border-red-500 bg-red-50' : tone} ${className}`}
        {...props}
      />
      {children?.(error)}
    </>
  )
}
