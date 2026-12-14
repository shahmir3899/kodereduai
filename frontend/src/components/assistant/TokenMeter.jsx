import { useEffect, useState } from 'react'
import { estimateTokens, formatTokens, waitSecondsLeft } from './assistantState'

/**
 * Shown when Aura is at its per-minute model limit. Try again stays greyed out until the countdown ends, because
 * sending earlier only hits the same limit again.
 */
export function WaitNotice({ wait, onRetry, disabled }) {
  const [now, setNow] = useState(() => Date.now())
  useEffect(() => {
    if (!wait) return undefined
    setNow(Date.now())
    const timer = setInterval(() => setNow(Date.now()), 1000)
    return () => clearInterval(timer)
  }, [wait])
  if (!wait) return null
  const left = waitSecondsLeft(wait, now)
  return (
    <div role="status" className="flex items-center gap-2 rounded-lg bg-amber-50 px-3 py-2 text-xs text-amber-900">
      <span className="flex-1">
        {left > 0 ? <>Aura is at its limit for this minute. Ready in <b data-testid="wait-seconds">0:{String(left).padStart(2, '0')}</b></> : 'Aura is ready again.'}
      </span>
      <button
        type="button"
        onClick={() => onRetry(wait.text)}
        disabled={left > 0 || disabled || !wait.text}
        className="shrink-0 rounded-full bg-amber-600 px-3 py-1 font-medium text-white disabled:cursor-not-allowed disabled:bg-slate-300 disabled:text-slate-500"
      >
        Try again
      </button>
    </div>
  )
}

/** The signed-in user's own token figures only: this draft, the last answer, and today against their allowance. */
export function TokenMeter({ draft, tokens }) {
  const parts = [`This message ~${formatTokens(estimateTokens(draft))} tokens`]
  if (tokens?.turn) parts.push(`last answer ${formatTokens(tokens.turn)}`)
  if (tokens && tokens.today != null) {
    parts.push(tokens.daily_cap ? `today ${formatTokens(tokens.today)} / ${formatTokens(tokens.daily_cap)}` : `today ${formatTokens(tokens.today)}`)
  }
  return (
    <p className="truncate px-3 pb-1 text-[11px] text-slate-500" data-testid="token-meter" title="Your own AI token use">
      {parts.join(' · ')}
    </p>
  )
}
