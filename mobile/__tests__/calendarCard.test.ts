import { comingUp, EXAM_COLOR, examGroupsOf, monthCells, monthMeta, rowsFor, shortDate, stepMonth } from '../services/calendarCard';
import { DEFAULT_EVENT_COLOR, DEFAULT_OFF_COLOR } from '../services/calendarAdmin';

const days = [
  { date: '2026-12-06', is_off_day: true, is_sunday: true, events: [], entries: [] },
  { date: '2026-12-10', is_off_day: false, events: [{ id: 1, color: '#14b8a6' }], entries: [{ id: 1, name: 'Sports day', color: '#14b8a6', entry_kind: 'EVENT' as const }] },
  { date: '2026-12-25', is_off_day: true, events: [], entries: [{ id: 2, name: 'Quaid Day', entry_kind: 'OFF_DAY' as const }] },
  { date: '2026-12-26', is_off_day: true, events: [], entries: [{ id: 2, name: 'Quaid Day', entry_kind: 'OFF_DAY' as const }] },
];
const exams = [{ id: 9, name: 'Mid-terms', start_date: '2026-12-14', end_date: '2026-12-18' }, { id: 8, name: 'Old test', start_date: '2026-11-01', end_date: '2026-11-03' }];

describe('calendar card', () => {
  it('steps months across the year boundary', () => {
    expect(stepMonth(2026, 12, 1)).toEqual({ year: 2027, month: 1 });
    expect(stepMonth(2027, 1, -1)).toEqual({ year: 2026, month: 12 });
    expect(stepMonth(2026, 6, 0)).toEqual({ year: 2026, month: 6 });
  });
  it('lays the month out Monday first', () => {
    expect(monthMeta(2026, 12)).toEqual({ daysInMonth: 31, startOffset: 1 }); // 1 Dec 2026 is a Tuesday
    expect(monthMeta(2027, 2)).toEqual({ daysInMonth: 28, startOffset: 0 }); // 1 Feb 2027 is a Monday
  });
  it('gives one row per entry, a bare Sunday its own row, and exams', () => {
    expect(rowsFor('2026-12-06', days[0], exams)).toEqual([{ key: 'off', name: 'Sunday', color: DEFAULT_OFF_COLOR, kind: 'OFF_DAY' }]);
    expect(rowsFor('2026-12-25', days[2], exams)[0]).toMatchObject({ name: 'Quaid Day', color: DEFAULT_OFF_COLOR, kind: 'OFF_DAY' });
    expect(rowsFor('2026-12-15', undefined, exams)).toEqual([{ key: 'x9', name: 'Mid-terms', color: EXAM_COLOR, kind: 'EXAM' }]);
  });
  it('marks every day with its dots', () => {
    const cells = monthCells(2026, 12, days, exams, '2026-12-01');
    expect(cells).toHaveLength(31);
    expect(cells[0]).toMatchObject({ date: '2026-12-01', isToday: true, dots: [] });
    expect(cells[5]).toMatchObject({ isOff: true, dots: [DEFAULT_OFF_COLOR] });
    expect(cells[9].dots).toEqual(['#14b8a6']);
    expect(cells[13].dots).toEqual([EXAM_COLOR]);
  });
  it('lists what is coming up: each entry once, exams from today, no plain Sundays', () => {
    const up = comingUp(days, exams, '2026-12-08');
    expect(up.map((u) => `${u.date} ${u.name}`)).toEqual(['2026-12-10 Sports day', '2026-12-14 Mid-terms', '2026-12-25 Quaid Day']);
    expect(comingUp(days, exams, '2026-12-16').find((u) => u.kind === 'EXAM')?.date).toBe('2026-12-16');
    expect(comingUp(days, exams, '2026-12-01', 2)).toHaveLength(2);
  });
  it('reads exam groups from a page or a list, skipping ones without dates', () => {
    expect(examGroupsOf({ results: [...exams, { name: 'x' }] })).toHaveLength(2);
    expect(examGroupsOf(exams)).toHaveLength(2);
    expect(examGroupsOf(null)).toEqual([]);
  });
  it('short dates', () => {
    expect(shortDate('2026-12-01', '2026-12-01')).toBe('Today');
    expect(shortDate('2026-12-25', '2026-12-01')).toBe('Fri 25 Dec');
  });
  it('event colour defaults', () => {
    expect(rowsFor('2026-12-10', { date: '2026-12-10', entries: [{ name: 'X' }] }, [])[0].color).toBe(DEFAULT_EVENT_COLOR);
  });
});
