import { describe, expect, it, vi, afterEach } from 'vitest'
import { act, fireEvent, render, screen } from '@testing-library/react'
import { applyEvent, beginTurn, estimateTokens, formatTokens, initialState, waitSecondsLeft } from '../assistantState'
import { TokenMeter, WaitNotice } from '../TokenMeter'

describe('per-minute wait state', () => {
  it('a wait event remembers the question and when Try again unlocks', () => {
    const s = applyEvent(beginTurn(initialState, 'fees for class 5'), { type: 'wait', seconds: 42 }, 1000)
    expect(s.wait).toEqual({ until: 43000, text: 'fees for class 5' })
    expect(waitSecondsLeft(s.wait, 1000)).toBe(42)
    expect(waitSecondsLeft(s.wait, 50000)).toBe(0)
  })

  it('the final keeps the wait and carries the user token figures; a new turn clears the wait', () => {
    let s = applyEvent(beginTurn(initialState, 'q'), { type: 'wait', seconds: 10 }, 0)
    s = applyEvent(s, { type: 'final', content: 'busy', retry_after: 10, tokens: { turn: 900, today: 5000, daily_cap: 50000 } }, 0)
    expect(s.wait.until).toBe(10000)
    expect(s.tokens.turn).toBe(900)
    expect(beginTurn(s, 'again').wait).toBeNull()
  })

  it('a final with retry_after alone still starts the countdown', () => {
    const s = applyEvent(beginTurn(initialState, 'q'), { type: 'final', content: 'busy', retry_after: 5 }, 0)
    expect(s.wait).toEqual({ until: 5000, text: 'q' })
  })

  it('estimates and formats tokens', () => {
    expect(estimateTokens('abcdefgh')).toBe(2)
    expect(formatTokens(1234)).toBe('1.2k')
    expect(formatTokens(950)).toBe('950')
  })
})

describe('WaitNotice', () => {
  afterEach(() => vi.useRealTimers())

  it('keeps Try again greyed out until the countdown ends, then sends the same question', () => {
    vi.useFakeTimers()
    vi.setSystemTime(0)
    const onRetry = vi.fn()
    render(<WaitNotice wait={{ until: 3000, text: 'fees for class 5' }} onRetry={onRetry} />)
    const button = screen.getByRole('button', { name: 'Try again' })
    expect(button).toBeDisabled()
    expect(screen.getByTestId('wait-seconds').textContent).toBe('0:03')
    act(() => { vi.advanceTimersByTime(3000) })
    expect(button).not.toBeDisabled()
    fireEvent.click(button)
    expect(onRetry).toHaveBeenCalledWith('fees for class 5')
  })
})

describe('TokenMeter', () => {
  it('shows only the user own figures', () => {
    render(<TokenMeter draft={'x'.repeat(40)} tokens={{ turn: 1500, today: 12000, daily_cap: 50000 }} />)
    expect(screen.getByTestId('token-meter').textContent).toBe('This message ~10 tokens · last answer 1.5k · today 12k / 50k')
  })
})
