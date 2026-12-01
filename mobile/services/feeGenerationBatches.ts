// Monthly fee generation run from the phone in short batches; port of the web's
// useBatchedMonthlyGeneration.js. Production runs no background worker, so one big request for a
// whole school can time out with nothing to show. Instead: fee records in batches
// (generate_monthly with batch_offset), then this month's Kuickpay numbers in batches
// (issue_kuickpay_bills). Every batch is safe to repeat, so a stopped run continues from where it
// stopped. Plain functions here; the hook in hooks/useFeeGeneration.ts holds the state.

import { MONTH_NAMES } from './feeGeneration';

export type Step = 'fees' | 'bills';
export type Phase = 'idle' | 'fees' | 'bills' | 'done' | 'error';
export type Counts = Record<string, number>;

export interface GenProgress {
  phase: Phase;
  fees: { done: number; total: number };
  bills: { done: number; total: number; enabled: boolean | null };
  result: Counts;
  billCounts: Counts;
  error: unknown;
  failedStep?: Step;
  // Only step 2 ran: records already existed but some had no Kuickpay number.
  issueOnly?: boolean;
}

export interface Resume { step: Step; offset: number }

export const RESULT_KEYS = ['created', 'updated', 'deleted_recreated', 'skipped', 'protected_conflict', 'no_fee_structure', 'not_enrolled'];

export const idleProgress = (): GenProgress => ({
  phase: 'idle', fees: { done: 0, total: 0 }, bills: { done: 0, total: 0, enabled: null }, result: {}, billCounts: {}, error: null,
});

export function addCounts(into: Counts, from: Record<string, unknown> | null | undefined, keys: string[] = Object.keys(from ?? {})): Counts {
  const out = { ...into };
  keys.forEach((k) => {
    const v = from?.[k];
    if (v != null) out[k] = (out[k] ?? 0) + Number(v);
  });
  return out;
}

// Waits before each retry. A phone drops its connection for a few seconds often (screen lock,
// switching apps, weak data); on the web one immediate retry was not enough (30 Nov 2026: Class 5
// stopped after its records were saved but before any Kuickpay number).
export const RETRY_DELAYS_MS = [2000, 5000, 10000];

// A 4xx is the server saying no (closed period, bad input): retrying cannot help.
export const isTransient = (err: unknown): boolean => {
  const status = (err as { response?: { status?: number } })?.response?.status;
  return !status || status >= 500;
};

const realSleep = (ms: number) => new Promise<void>((resolve) => setTimeout(resolve, ms));

export async function withRetries<T>(
  fn: () => Promise<T>,
  delays: number[] = RETRY_DELAYS_MS,
  waitActive: () => Promise<void> = () => Promise.resolve(),
  sleep: (ms: number) => Promise<void> = realSleep,
): Promise<T> {
  let lastErr: unknown;
  for (let attempt = 0; attempt <= delays.length; attempt += 1) {
    if (attempt > 0) await sleep(delays[attempt - 1]);
    // A backgrounded app's requests fail or hang: wait until the user is back in the app.
    await waitActive();
    try {
      return await fn();
    } catch (err) {
      if (!isTransient(err)) throw err;
      lastErr = err;
    }
  }
  throw lastErr;
}

// Thrown when the server answers but the offset does not move on: looping would never end.
export class NoProgressError extends Error {
  response = { status: 409, data: { detail: 'The server made no progress on this batch.' } };
  constructor() { super('The server made no progress on this batch.'); }
}

interface BatchBody { done: number; total: number; next_offset: number | null }
interface FeeBody extends BatchBody { result?: Record<string, unknown> }
interface BillBody extends BatchBody { enabled?: boolean; counts?: Record<string, unknown> }

export interface BatchApi {
  generateMonthly: (d: object) => Promise<{ data: FeeBody }>;
  issueKuickpayBills: (d: object) => Promise<{ data: BillBody }>;
}

export interface MonthlyPayload {
  month: number;
  year: number;
  class_id?: number;
  session_class_id?: number;
  academic_year?: number;
  [k: string]: unknown;
}

// The Kuickpay step covers the same month and scope as the records, nothing else.
export function billScope(p: MonthlyPayload) {
  return {
    year: p.year, month: p.month,
    ...(p.class_id ? { class_id: p.class_id } : {}),
    ...(p.session_class_id ? { session_class_id: p.session_class_id } : {}),
    ...(p.academic_year ? { academic_year: p.academic_year } : {}),
  };
}

function nextOffset(current: number, body: BatchBody): number | null {
  const next = body.next_offset;
  if (next == null) return null;
  if (next <= current) throw new NoProgressError();
  return next;
}

/**
 * Runs from `from` until done or a batch fails. `start` is the progress so far (a retry keeps the
 * totals added up). Resolves with the final progress and where to resume (null when done).
 * When `isAlive()` turns false (screen left) it stops quietly, keeping the resume point.
 */
export async function runGeneration(opts: {
  api: BatchApi;
  payload: MonthlyPayload;
  from: Resume;
  start: GenProgress;
  onUpdate?: (p: GenProgress) => void;
  onFeesSaved?: () => void;
  isAlive?: () => boolean;
  retryDelays?: number[];
  waitActive?: () => Promise<void>;
  sleep?: (ms: number) => Promise<void>;
}): Promise<{ progress: GenProgress; resume: Resume | null }> {
  const { api, payload, onUpdate, onFeesSaved } = opts;
  const alive = opts.isAlive ?? (() => true);
  const retry = <T,>(fn: () => Promise<T>) => withRetries(fn, opts.retryDelays ?? RETRY_DELAYS_MS, opts.waitActive, opts.sleep);
  let p: GenProgress = { ...opts.start };
  let resume: Resume = { ...opts.from };
  const set = (patch: Partial<GenProgress>) => { p = { ...p, ...patch }; onUpdate?.(p); };

  try {
    if (resume.step === 'fees') {
      set({ phase: 'fees', error: null, failedStep: undefined });
      let next: number | null = resume.offset;
      while (next != null) {
        resume = { step: 'fees', offset: next };
        if (!alive()) return { progress: p, resume };
        // Tells the server an earlier batch of this run already changed records (for its log/notice).
        const changedBefore = Boolean(p.result.created || p.result.updated);
        const offset: number = next;
        const body = (await retry(() => api.generateMonthly({ ...payload, batch_offset: offset, changed_before: changedBefore }))).data;
        set({ fees: { done: body.done, total: body.total }, result: addCounts(p.result, body.result, RESULT_KEYS) });
        next = nextOffset(offset, body);
      }
      onFeesSaved?.();
      resume = { step: 'bills', offset: 0 };
    }
    if (resume.step === 'bills') {
      set({ phase: 'bills', error: null, failedStep: undefined });
      const scope = billScope(payload);
      let next: number | null = resume.offset;
      while (next != null) {
        resume = { step: 'bills', offset: next };
        if (!alive()) return { progress: p, resume };
        const offset: number = next;
        const body = (await retry(() => api.issueKuickpayBills({ ...scope, batch_offset: offset }))).data;
        set({
          bills: { done: body.done, total: body.total, enabled: body.enabled ?? null },
          billCounts: addCounts(p.billCounts, body.counts),
        });
        // A school without Kuickpay answers enabled: false once; nothing more to do.
        next = body.enabled === false ? null : nextOffset(offset, body);
      }
    }
    set({ phase: 'done' });
    return { progress: p, resume: null };
  } catch (err) {
    set({ phase: 'error', error: err, failedStep: resume.step });
    return { progress: p, resume };
  }
}

// ─── What the progress card and the done panel say ─────────────────────────────────────────

export const pct = (done: number, total: number) => (total > 0 ? Math.min(100, Math.round((done / total) * 100)) : 0);

export type StepStatus = 'pending' | 'active' | 'done' | 'error';

export function stepStatuses(p: GenProgress): { fees: StepStatus; bills: StepStatus; showFees: boolean; showBills: boolean } {
  const failedAt = p.phase === 'error' ? p.failedStep : undefined;
  return {
    fees: p.phase === 'fees' ? 'active' : failedAt === 'fees' ? 'error' : 'done',
    bills: p.phase === 'bills' ? 'active' : failedAt === 'bills' ? 'error' : p.phase === 'done' ? 'done' : 'pending',
    showFees: !p.issueOnly,
    // A school without Kuickpay has no second step.
    showBills: p.bills.enabled !== false,
  };
}

// "120 of 450 students · 27%"
export function stepCount(done: number, total: number, status: StepStatus): string {
  if (total <= 0 || status === 'pending') return '';
  return `${done} of ${total} students · ${status === 'done' ? 100 : pct(done, total)}%`;
}

export function errorText(p: GenProgress): { title: string; detail: string } {
  const detail = (p.error as { response?: { data?: { detail?: string } } })?.response?.data?.detail;
  return {
    title: `Stopped at ${p.failedStep === 'bills' ? 'Kuickpay numbers' : 'fee records'}.`,
    detail: `${detail || 'The server did not answer.'} Everything done so far is saved.`,
  };
}

export interface Chip { label: string; value: number; tone: 'green' | 'blue' | 'amber' | 'red' | 'gray' }

// The counts after a run, zeros left out. Kuickpay chips only when the school has Kuickpay.
export function doneChips(p: GenProgress): { records: Chip[]; bills: Chip[] } {
  const r = p.result;
  const b = p.billCounts;
  const skippedBills = Object.entries(b).filter(([k]) => k.startsWith('skipped')).reduce((n, [, v]) => n + v, 0);
  const keep = (list: Chip[]) => list.filter((c) => c.value > 0);
  return {
    records: keep([
      { label: 'fee records created', value: r.created ?? 0, tone: 'green' },
      { label: 'updated', value: r.updated ?? 0, tone: 'blue' },
      { label: 'recreated', value: r.deleted_recreated ?? 0, tone: 'blue' },
      { label: 'already there', value: r.skipped ?? 0, tone: 'gray' },
      { label: 'protected, left unchanged', value: r.protected_conflict ?? 0, tone: 'amber' },
      { label: 'no fee structure', value: r.no_fee_structure ?? 0, tone: 'amber' },
      { label: 'not enrolled in optional fee', value: r.not_enrolled ?? 0, tone: 'gray' },
    ]),
    bills: p.bills.enabled === false ? [] : keep([
      { label: 'Kuickpay numbers issued', value: b.created ?? 0, tone: 'green' },
      { label: 'already had a number', value: b.unchanged ?? 0, tone: 'gray' },
      { label: 'skipped', value: skippedBills, tone: 'amber' },
      { label: 'failed', value: b.error ?? 0, tone: 'red' },
    ]),
  };
}

// The annual run is still one request; its answer becomes the same done panel (no Kuickpay step).
export function annualDoneProgress(result: Record<string, unknown> | undefined): GenProgress {
  return { ...idleProgress(), phase: 'done', issueOnly: false, bills: { done: 0, total: 0, enabled: false }, result: addCounts({}, result, RESULT_KEYS) };
}

export const monthLabel = (month: number, year: number) => `${MONTH_NAMES[month - 1]} ${year}`;

// "16 students have December 2026 records but no Kuickpay number."
export function missingNumbersText(missing: number, month: number, year: number): string {
  const one = missing === 1;
  return `${missing} student${one ? ' has' : 's have'} ${monthLabel(month, year)} record${one ? '' : 's'} but no Kuickpay number.`;
}
