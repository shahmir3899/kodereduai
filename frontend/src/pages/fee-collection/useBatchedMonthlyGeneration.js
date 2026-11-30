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

async function withOneRetry(fn) {
  try {
    return await fn()
  } catch (err) {
    // A network blip or a slow request: try the same batch once more before asking the user.
    if (err?.response?.status && err.response.status < 500) throw err
    return fn()
  }
}

/**
 * Same surface as useBackgroundTask (trigger, isSubmitting, isSuccess, isError, error, data, reset)
 * plus `progress` and `retry`, so FeeGenerationSurface can use either.
 */
export function useBatchedMonthlyGeneration({ onDone } = {}) {
  const queryClient = useQueryClient()
  const [state, setState] = useState(IDLE)
  const stateRef = useRef(IDLE)
  const payloadRef = useRef(null)
  const resumeRef = useRef(null) // { step: 'fees'|'bills', offset }
  const aliveRef = useRef(true)

  useEffect(() => () => { aliveRef.current = false }, [])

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
          const res = await withOneRetry(() => financeApi.generateMonthly({ ...payload, batch_offset: next, changed_before: changedBefore }))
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
          const res = await withOneRetry(() => financeApi.issueKuickpayBills({ ...scope, batch_offset: next }))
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
  }, [onDone, queryClient, update])

  const trigger = useCallback((payload) => {
    payloadRef.current = payload
    stateRef.current = IDLE
    setState(IDLE)
    run('fees', 0)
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

  // Leaving mid-run would stop it (nothing on the server continues it), so ask first.
  useEffect(() => {
    if (!running) return undefined
    const warn = (e) => { e.preventDefault(); e.returnValue = '' }
    window.addEventListener('beforeunload', warn)
    return () => window.removeEventListener('beforeunload', warn)
  }, [running])

  return {
    trigger,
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
