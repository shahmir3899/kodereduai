import {
  addCounts, annualDoneProgress, billScope, doneChips, errorText, idleProgress, isTransient, missingNumbersText, NoProgressError,
  pct, runGeneration, stepCount, stepStatuses, withRetries, type BatchApi, type GenProgress,
} from '../services/feeGenerationBatches';

const payload = { month: 12, year: 2026, monthly_category_ids: [1], class_id: 3, academic_year: 7, conflict_strategy: 'skip' };
const noSleep = () => Promise.resolve();

function mockApi(fees: Array<unknown>, bills: Array<unknown>) {
  const queue = (items: Array<unknown>) => jest.fn(() => {
    const next = items.shift();
    if (next instanceof Error || (next && typeof next === 'object' && 'reject' in (next as object))) {
      return Promise.reject((next as { reject?: unknown }).reject ?? next);
    }
    return Promise.resolve({ data: next });
  });
  return { generateMonthly: queue(fees), issueKuickpayBills: queue(bills) } as unknown as BatchApi & {
    generateMonthly: jest.Mock; issueKuickpayBills: jest.Mock;
  };
}

const run = (api: BatchApi, extra: Partial<Parameters<typeof runGeneration>[0]> = {}) =>
  runGeneration({ api, payload, from: { step: 'fees', offset: 0 }, start: idleProgress(), retryDelays: [0, 0, 0], sleep: noSleep, ...extra });

describe('batched monthly generation', () => {
  it('runs fee batches until next_offset is null, then Kuickpay batches, and adds up the totals', async () => {
    const api = mockApi(
      [{ total: 30, done: 25, next_offset: 25, result: { created: 25 } }, { total: 30, done: 30, next_offset: null, result: { created: 4, skipped: 1 } }],
      [{ enabled: true, total: 29, done: 25, next_offset: 25, counts: { created: 25 } }, { enabled: true, total: 29, done: 29, next_offset: null, counts: { created: 3, unchanged: 1 } }],
    );
    const updates: GenProgress[] = [];
    const saved = jest.fn();
    const out = await run(api, { onUpdate: (p) => updates.push(p), onFeesSaved: saved });

    expect(out.resume).toBeNull();
    expect(out.progress.phase).toBe('done');
    expect(out.progress.result).toEqual({ created: 29, skipped: 1 });
    expect(out.progress.billCounts).toEqual({ created: 28, unchanged: 1 });
    expect(out.progress.bills).toEqual({ done: 29, total: 29, enabled: true });
    expect(api.generateMonthly).toHaveBeenNthCalledWith(1, expect.objectContaining({ batch_offset: 0, changed_before: false }));
    expect(api.generateMonthly).toHaveBeenNthCalledWith(2, expect.objectContaining({ batch_offset: 25, changed_before: true }));
    // The Kuickpay step gets the month and scope only, never the categories or strategy.
    expect(api.issueKuickpayBills).toHaveBeenNthCalledWith(1, { year: 2026, month: 12, class_id: 3, academic_year: 7, batch_offset: 0 });
    expect(saved).toHaveBeenCalledTimes(1);
    expect(updates.map((u) => u.phase)).toContain('fees');
    expect(updates.map((u) => u.phase)).toContain('bills');
  });

  it('stops at a refused batch and resumes from that batch, keeping the totals', async () => {
    const api = mockApi(
      [{ total: 50, done: 25, next_offset: 25, result: { created: 25 } }, { reject: { response: { status: 400, data: { detail: 'Period closed' } } } },
        { total: 50, done: 50, next_offset: null, result: { created: 25 } }],
      [{ enabled: false, total: 0, done: 0, next_offset: null, counts: {} }],
    );
    const first = await run(api);
    expect(first.progress.phase).toBe('error');
    expect(first.progress.failedStep).toBe('fees');
    expect(first.resume).toEqual({ step: 'fees', offset: 25 });
    expect(api.generateMonthly).toHaveBeenCalledTimes(2); // a 4xx is not retried
    expect(errorText(first.progress)).toEqual({ title: 'Stopped at fee records.', detail: 'Period closed Everything done so far is saved.' });

    const second = await run(api, { from: first.resume!, start: first.progress });
    expect(second.progress.phase).toBe('done');
    expect(api.generateMonthly).toHaveBeenLastCalledWith(expect.objectContaining({ batch_offset: 25 }));
    expect(second.progress.result.created).toBe(50);
  });

  it('resumes a failed Kuickpay step without making fee records again', async () => {
    const api = mockApi(
      [{ total: 10, done: 10, next_offset: null, result: { created: 10 } }],
      [{ enabled: true, total: 10, done: 5, next_offset: 5, counts: { created: 5 } }, { reject: { response: { status: 403 } } },
        { enabled: true, total: 10, done: 10, next_offset: null, counts: { created: 5 } }],
    );
    const first = await run(api);
    expect(first.progress.failedStep).toBe('bills');
    expect(first.resume).toEqual({ step: 'bills', offset: 5 });
    const second = await run(api, { from: first.resume!, start: first.progress });
    expect(api.generateMonthly).toHaveBeenCalledTimes(1);
    expect(second.progress.billCounts.created).toBe(10);
    expect(second.progress.phase).toBe('done');
  });

  it('skips the bills when Kuickpay is off for the school', async () => {
    const api = mockApi(
      [{ total: 5, done: 5, next_offset: null, result: { created: 5 } }],
      [{ enabled: false, total: 0, done: 0, next_offset: 3, counts: {} }],
    );
    const out = await run(api);
    expect(out.progress.phase).toBe('done');
    expect(api.issueKuickpayBills).toHaveBeenCalledTimes(1);
    expect(stepStatuses(out.progress).showBills).toBe(false);
    expect(doneChips(out.progress).bills).toEqual([]);
  });

  it('stops when a batch makes no progress instead of looping for ever', async () => {
    const api = mockApi([{ total: 50, done: 25, next_offset: 25, result: { created: 25 } }, { total: 50, done: 25, next_offset: 25, result: {} }], []);
    const out = await run(api);
    expect(out.progress.phase).toBe('error');
    expect(out.progress.error).toBeInstanceOf(NoProgressError);
    expect(api.generateMonthly).toHaveBeenCalledTimes(2);
    expect(isTransient(out.progress.error)).toBe(false);
  });

  it('rides out a dropped connection and a 502 without asking the user', async () => {
    const api = mockApi(
      [{ total: 16, done: 16, next_offset: null, result: { created: 16 } }],
      [{ reject: { message: 'Network Error' } }, { reject: { response: { status: 502 } } }, { enabled: true, total: 16, done: 16, next_offset: null, counts: { created: 16 } }],
    );
    const waitActive = jest.fn(() => Promise.resolve());
    const out = await run(api, { waitActive });
    expect(out.progress.phase).toBe('done');
    expect(api.issueKuickpayBills).toHaveBeenCalledTimes(3);
    expect(waitActive).toHaveBeenCalled();
  });

  it('issue-only runs just the Kuickpay step', async () => {
    const api = mockApi([], [{ enabled: true, total: 16, done: 16, next_offset: null, counts: { created: 16 } }]);
    const out = await run(api, { payload: billScope(payload), from: { step: 'bills', offset: 0 }, start: { ...idleProgress(), issueOnly: true } });
    expect(api.generateMonthly).not.toHaveBeenCalled();
    expect(out.progress.issueOnly).toBe(true);
    expect(stepStatuses(out.progress).showFees).toBe(false);
    expect(out.progress.billCounts.created).toBe(16);
  });

  it('stops quietly when the screen is left, keeping where to resume', async () => {
    const api = mockApi([{ total: 50, done: 25, next_offset: 25, result: { created: 25 } }], []);
    let alive = true;
    const out = await run(api, { isAlive: () => alive, onUpdate: (p) => { if (p.fees.done === 25) alive = false; } });
    expect(api.generateMonthly).toHaveBeenCalledTimes(1);
    expect(out.resume).toEqual({ step: 'fees', offset: 25 });
  });
});

describe('retries', () => {
  it('gives up after the last delay and throws the last error', async () => {
    const fn = jest.fn(() => Promise.reject({ response: { status: 503 } }));
    await expect(withRetries(fn, [0, 0], undefined, noSleep)).rejects.toEqual({ response: { status: 503 } });
    expect(fn).toHaveBeenCalledTimes(3);
  });
  it('treats no response and 5xx as passing, 4xx as final', () => {
    expect(isTransient({ message: 'Network Error' })).toBe(true);
    expect(isTransient({ response: { status: 500 } })).toBe(true);
    expect(isTransient({ response: { status: 400 } })).toBe(false);
  });
});

describe('progress and done panel text', () => {
  const base = idleProgress();
  it('counts and percentages', () => {
    expect(pct(10, 30)).toBe(33);
    expect(pct(5, 0)).toBe(0);
    expect(stepCount(120, 450, 'active')).toBe('120 of 450 students · 27%');
    expect(stepCount(120, 450, 'done')).toBe('120 of 450 students · 100%');
    expect(stepCount(0, 450, 'pending')).toBe('');
  });
  it('step states follow the phase', () => {
    expect(stepStatuses({ ...base, phase: 'fees' })).toMatchObject({ fees: 'active', bills: 'pending' });
    expect(stepStatuses({ ...base, phase: 'bills' })).toMatchObject({ fees: 'done', bills: 'active' });
    expect(stepStatuses({ ...base, phase: 'error', failedStep: 'bills' })).toMatchObject({ fees: 'done', bills: 'error' });
    expect(stepStatuses({ ...base, phase: 'error', failedStep: 'fees' })).toMatchObject({ fees: 'error', bills: 'pending' });
  });
  it('done chips leave out zeros and add up skipped Kuickpay reasons', () => {
    const chips = doneChips({ ...base, phase: 'done', bills: { done: 9, total: 9, enabled: true },
      result: { created: 5, skipped: 2, no_fee_structure: 1, updated: 0 },
      billCounts: { created: 4, skipped_paid: 2, skipped_zero: 1, error: 1 } });
    expect(chips.records.map((c) => `${c.value} ${c.label}`)).toEqual(['5 fee records created', '2 already there', '1 no fee structure']);
    expect(chips.bills.map((c) => `${c.value} ${c.label}`)).toEqual(['4 Kuickpay numbers issued', '3 skipped', '1 failed']);
  });
  it('an annual answer becomes the done panel without a Kuickpay step', () => {
    const p = annualDoneProgress({ created: 40, skipped: 3, extra: 'x' });
    expect(p.phase).toBe('done');
    expect(p.result).toEqual({ created: 40, skipped: 3 });
    expect(stepStatuses(p).showBills).toBe(false);
  });
  it('missing numbers line', () => {
    expect(missingNumbersText(16, 12, 2026)).toBe('16 students have December 2026 records but no Kuickpay number.');
    expect(missingNumbersText(1, 1, 2027)).toBe('1 student has January 2027 record but no Kuickpay number.');
  });
  it('the error box falls back when the server said nothing', () => {
    expect(errorText({ ...base, phase: 'error', failedStep: 'bills', error: { message: 'Network Error' } }))
      .toEqual({ title: 'Stopped at Kuickpay numbers.', detail: 'The server did not answer. Everything done so far is saved.' });
  });
  it('adds counts only for the keys asked', () => {
    expect(addCounts({ created: 1 }, { created: 2, junk: 5 }, ['created'])).toEqual({ created: 3 });
    expect(addCounts({}, null)).toEqual({});
  });
  it('bill scope keeps a section and drops what the Kuickpay step does not take', () => {
    expect(billScope({ month: 3, year: 2027, session_class_id: 9, monthly_category_ids: [1], conflict_strategy: 'update' }))
      .toEqual({ month: 3, year: 2027, session_class_id: 9 });
  });
});
