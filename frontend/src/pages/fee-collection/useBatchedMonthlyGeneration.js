import { useCallback, useEffect, useRef, useState } from 'react'
import { useQueryClient } from '@tanstack/react-query'
import { financeApi } from '../../services/api'

// Production runs no background worker, so bulk generation is driven from the page in short
// batches: fee records first, then this month's Kuickpay numbers. Every batch is safe to repeat,
// so a failed or interrupted run continues from where it stopped.
const RESULT_KEYS = ['created', 'updated', 'deleted_recreated', 'skipped', 'protected_conflict', 'no_fee_structure', 'not_enrolled']
const IDLE = { phase: 'idle', fees: { done: 0, total: 0 }, bills: { done: 0, total: 0, enabled: null }, result: {}, billCounts: {}, error: null }

function addCounts(into, from, keys = Object.keys(from || {})) {
  const out = { ...into }
  keys.forEach((k) => { if (from?.[k] != null) out[k] = (out[k] || 0) + Number(from[k]) })
  return out
}

// Waits before each retry. On a phone the connection often drops for a few seconds (screen lock,
// switching apps, weak data), so one immediate retry was not enough: Class 5 (30 Nov 2026) stopped
// after its fee records were saved but before any Kuickpay number was issued.
export const RETRY_DELAYS_MS = [2000, 5000, 10000]

// A 4xx is the server saying no (closed period, bad input): retrying cannot help.
export const isTransient = (err) => !err?.response?.status || err.response.status >= 500

function whenVisible() {
  if (typeof document === 'undefined' || document.visibilityState !== 'hidden') return Promise.resolve()
  return new Promise((resolve) => {
    const onChange = () => {
      if (document.visibilityState !== 'hidden') {
        document.removeEventListener('visibilitychange', onChange)
        resolve()
      }
    }
    document.addEventListener('visibilitychange', onChange)
  })
}

const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms))

export async function withRetries(fn, delays = RETRY_DELAYS_MS) {
  let lastErr
  for (let attempt = 0; attempt <= delays.length; attempt += 1) {
    if (attempt > 0) await sleep(delays[attempt - 1])
    // A hidden tab's requests are throttled or dropped: wait until the user is back on the page.
    await whenVisible()
    try {
      return await fn()
    } catch (err) {
      if (!isTransient(err)) throw err
      lastErr = err
    }
  }
  throw lastErr
}

/**
 * Same surface as useBackgroundTask (trigger, isSubmitting, isSuccess, isError, error, data, reset)
 * plus `progress` and `retry`, so FeeGenerationSurface can use either.
 */
export function useBatchedMonthlyGeneration({ onDone, retryDelays = RETRY_DELAYS_MS } = {}) {
  const queryClient = useQueryClient()
  const [state, setState] = useState(IDLE)
  const stateRef = useRef(IDLE)
  const payloadRef = useRef(null)
  const resumeRef = useRef(null) // { step: 'fees'|'bills', offset }
  const aliveRef = useRef(true)

  useEffect(() => {
    // Set on mount too: React StrictMode (dev server) unmounts and remounts once, which left this
    // false, so Generate did nothing there.
    aliveRef.current = true
    return () => { aliveRef.current = false }
  }, [])

  const update = useCallback((patch) => {
    stateRef.current = { ...stateRef.current, ...(typeof patch === 'function' ? patch(stateRef.current) : patch) }
    if (aliveRef.current) setState(stateRef.current)
  }, [])

  const run = useCallback(async (step, offset) => {
    const payload = payloadRef.current
    try {
      if (step === 'fees') {
        update({ phase: 'fees', error: null })
        let next = offset
        while (next != null && aliveRef.current) {
          resumeRef.current = { step: 'fees', offset: next }
          const changedBefore = Boolean(stateRef.current.result.created || stateRef.current.result.updated)
          const res = await withRetries(() => financeApi.generateMonthly({ ...payload, batch_offset: next, changed_before: changedBefore }), retryDelays)
          const body = res.data
          update((s) => ({ fees: { done: body.done, total: body.total }, result: addCounts(s.result, body.result, RESULT_KEYS) }))
          next = body.next_offset
        }
        queryClient.invalidateQueries({ queryKey: ['feePayments'] })
        queryClient.invalidateQueries({ queryKey: ['feeSummary'] })
        step = 'bills'
        offset = 0
      }
      if (step === 'bills' && aliveRef.current) {
        update({ phase: 'bills', error: null })
        const scope = {
          year: payload.year, month: payload.month,
          ...(payload.class_id && { class_id: payload.class_id }),
          ...(payload.session_class_id && { session_class_id: payload.session_class_id }),
          ...(payload.academic_year && { academic_year: payload.academic_year }),
        }
        let next = offset
        while (next != null && aliveRef.current) {
          resumeRef.current = { step: 'bills', offset: next }
          const res = await withRetries(() => financeApi.issueKuickpayBills({ ...scope, batch_offset: next }), retryDelays)
          const body = res.data
          update((s) => ({
            bills: { done: body.done, total: body.total, enabled: body.enabled },
            billCounts: addCounts(s.billCounts, body.counts),
          }))
          next = body.next_offset
        }
      }
      resumeRef.current = null
      update({ phase: 'done' })
      queryClient.invalidateQueries({ queryKey: ['feePayments'] })
      queryClient.invalidateQueries({ queryKey: ['feeSummary'] })
      queryClient.invalidateQueries({ queryKey: ['generate-preview'] })
      onDone?.(stateRef.current)
    } catch (err) {
      update({ phase: 'error', error: err, failedStep: resumeRef.current?.step || 'fees' })
    }
  }, [onDone, queryClient, retryDelays, update])

  const trigger = useCallback((payload) => {
    payloadRef.current = payload
    stateRef.current = IDLE
    setState(IDLE)
    run('fees', 0)
  }, [run])

  // Records already exist but some have no Kuickpay number: run step 2 only, records untouched.
  const issueOnly = useCallback((payload) => {
    payloadRef.current = payload
    stateRef.current = { ...IDLE, issueOnly: true }
    setState(stateRef.current)
    run('bills', 0)
  }, [run])

  const retry = useCallback(() => {
    const resume = resumeRef.current
    if (resume) run(resume.step, resume.offset)
  }, [run])

  const reset = useCallback(() => {
    payloadRef.current = null
    resumeRef.current = null
    stateRef.current = IDLE
    setState(IDLE)
  }, [])

  const running = state.phase === 'fees' || state.phase === 'bills'

  // Stopped by a dropped connection while the page was in the background: carry on by itself as
  // soon as the user comes back, instead of waiting for them to find Retry.
  useEffect(() => {
    if (state.phase !== 'error' || !isTransient(state.error)) return undefined
    const onVisible = () => { if (document.visibilityState === 'visible') retry() }
    document.addEventListener('visibilitychange', onVisible)
    return () => document.removeEventListener('visibilitychange', onVisible)
  }, [retry, state.error, state.phase])

  // Leaving mid-run would stop it (nothing on the server continues it), so ask first.
  useEffect(() => {
    if (!running) return undefined
    const warn = (e) => { e.preventDefault(); e.returnValue = '' }
    window.addEventListener('beforeunload', warn)
    return () => window.removeEventListener('beforeunload', warn)
  }, [running])

  return {
    trigger,
    issueOnly,
    retry,
    reset,
    progress: state,
    isRunning: running,
    isSubmitting: running,
    isPending: running,
    isSuccess: state.phase === 'done',
    isError: state.phase === 'error',
    error: state.error,
    data: state.phase === 'done' ? { data: { result: state.result } } : undefined,
  }
}
