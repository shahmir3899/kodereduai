import { useCallback, useEffect, useRef, useState } from 'react';
import { AppState } from 'react-native';
import { useMutation, useQueryClient } from '@tanstack/react-query';
import { financeApi } from '../services/api';
import type { Preview } from '../services/feeGeneration';
import {
  idleProgress, isTransient, RETRY_DELAYS_MS, runGeneration, type BatchApi, type GenProgress, type MonthlyPayload, type Resume,
} from '../services/feeGenerationBatches';
import { useScopedQuery } from './useScopedQuery';

// Root 'feePayments' is a money root: never persisted, always stale, refreshed after a write.
export function useGenerationPreview(params: Record<string, unknown>, enabled: boolean) {
  return useScopedQuery('feePayments', ['preview', JSON.stringify(params)], async () =>
    (await financeApi.previewGeneration(params)).data as Preview, { enabled });
}

export function useGenerationActions() {
  const qc = useQueryClient();
  const refresh = () => ['feePayments', 'feeSummary', 'studentFees', 'finance'].forEach((root) => qc.invalidateQueries({ predicate: (q) => q.queryKey[0] === root }));
  return {
    monthly: useMutation({ mutationFn: (d: object) => financeApi.generateMonthly(d), onSuccess: refresh }),
    annual: useMutation({ mutationFn: (d: object) => financeApi.generateAnnualFees(d), onSuccess: refresh }),
    single: useMutation({ mutationFn: (d: object) => financeApi.generateSingleFee(d), onSuccess: refresh }),
  };
}

// The amount the fee structure gives one student for a category, so it is seen before the record is made.
// Always fetched fresh: a fee changed in Fee setup must show at once.
export function useResolvedFee(student: number | null, kind: 'MONTHLY' | 'ANNUAL', category: number | null, academicYearId?: number | null) {
  return useScopedQuery<{ amount: number | null; source: string | null }>('feePayments', ['resolve', student, kind, category, academicYearId ?? null], async () => {
    const d = (await financeApi.resolveFeeAmount({
      student_id: student, fee_type: kind,
      ...(kind === 'MONTHLY' ? { monthly_category: category } : { annual_category: category }),
      ...(academicYearId ? { academic_year: academicYearId } : {}),
    })).data as { amount?: string | number | null; source?: string | null };
    return { amount: d.amount == null ? null : Number(d.amount), source: d.source ?? null };
  }, { enabled: !!student && !!category, staleTime: 0, retry: false });
}

const MONEY_ROOTS = ['feePayments', 'feeSummary', 'studentFees', 'finance'];

// Resolves once the app is in the foreground: a backgrounded app's requests fail or hang.
function whenActive(): Promise<void> {
  if (AppState.currentState === 'active') return Promise.resolve();
  return new Promise((resolve) => {
    const sub = AppState.addEventListener('change', (s) => {
      if (s === 'active') { sub.remove(); resolve(); }
    });
  });
}

// Monthly generation for a class or the whole school, run from the phone in batches (see
// services/feeGenerationBatches.ts). `trigger` runs both steps, `issueOnly` only the Kuickpay one.
export function useBatchedMonthlyGeneration(opts: { retryDelays?: number[] } = {}) {
  const qc = useQueryClient();
  const [progress, setProgress] = useState<GenProgress>(idleProgress());
  const progressRef = useRef<GenProgress>(progress);
  const payloadRef = useRef<MonthlyPayload | null>(null);
  const resumeRef = useRef<Resume | null>(null);
  const aliveRef = useRef(true);
  const runningRef = useRef(false);
  const retryDelays = opts.retryDelays ?? RETRY_DELAYS_MS;

  useEffect(() => () => { aliveRef.current = false; }, []);

  const refresh = useCallback(() => MONEY_ROOTS.forEach((root) => qc.invalidateQueries({ predicate: (q) => q.queryKey[0] === root })), [qc]);

  const run = useCallback(async (from: Resume, start: GenProgress) => {
    const payload = payloadRef.current;
    if (!payload || runningRef.current) return;
    runningRef.current = true;
    const out = await runGeneration({
      api: financeApi as unknown as BatchApi,
      payload, from, start, retryDelays,
      waitActive: whenActive,
      isAlive: () => aliveRef.current,
      onFeesSaved: refresh,
      onUpdate: (p) => { progressRef.current = p; if (aliveRef.current) setProgress(p); },
    });
    runningRef.current = false;
    resumeRef.current = out.resume;
    if (out.progress.phase === 'done') refresh();
  }, [refresh, retryDelays]);

  const trigger = useCallback((payload: MonthlyPayload) => {
    payloadRef.current = payload;
    run({ step: 'fees', offset: 0 }, idleProgress());
  }, [run]);

  const issueOnly = useCallback((payload: MonthlyPayload) => {
    payloadRef.current = payload;
    run({ step: 'bills', offset: 0 }, { ...idleProgress(), issueOnly: true });
  }, [run]);

  const retry = useCallback(() => {
    if (resumeRef.current) run(resumeRef.current, progressRef.current);
  }, [run]);

  const reset = useCallback(() => {
    payloadRef.current = null;
    resumeRef.current = null;
    progressRef.current = idleProgress();
    setProgress(progressRef.current);
  }, []);

  // Stopped by a dropped connection while the app was in the background: carry on by itself when
  // the user comes back, instead of waiting for them to find Retry.
  useEffect(() => {
    if (progress.phase !== 'error' || !isTransient(progress.error)) return undefined;
    const sub = AppState.addEventListener('change', (s) => { if (s === 'active') retry(); });
    return () => sub.remove();
  }, [progress.phase, progress.error, retry]);

  const isRunning = progress.phase === 'fees' || progress.phase === 'bills';
  return { trigger, issueOnly, retry, reset, progress, isRunning };
}

// Whether a record already exists for this student, fee type, period and category (B2). Fetched fresh
// every time: it must reflect a record made a moment ago.
export function useDuplicateRecord(params: Record<string, unknown> | null) {
  return useScopedQuery<boolean>('feePayments', ['duplicate', JSON.stringify(params)], async () => {
    const d = (await financeApi.getFeePayments(params!)).data as { results?: unknown[] } | unknown[];
    const rows = Array.isArray(d) ? d : d?.results ?? [];
    return rows.length > 0;
  }, { enabled: !!params, staleTime: 0, retry: false });
}
