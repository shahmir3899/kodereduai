// The Academic calendar card on the admin/principal Home (docs/DASHBOARD_PARITY_PLAN.md item 4). Same
// data as the web's AcademicCalendarWidget: the month view (sessions calendar-entries/month-view) and
// the active exam groups. On a phone a hover popover does not work, so the card is a month strip with
// dots, the entries of a tapped day, and "Coming up" (the next few entries from today). Pure logic.

import { DEFAULT_EVENT_COLOR, DEFAULT_OFF_COLOR } from './calendarAdmin';

// Matches the web's ENTRY_DOT.exam (Tailwind indigo-400).
export const EXAM_COLOR = '#818cf8';

export interface MonthViewEntry { id?: number; name: string; color?: string | null; entry_kind?: 'EVENT' | 'OFF_DAY' }
export interface MonthViewDay {
  date: string;
  is_off_day?: boolean;
  is_sunday?: boolean;
  events?: Array<{ id?: number; color?: string | null }>;
  entries?: MonthViewEntry[];
}
export interface ExamGroup { id?: number; name: string; start_date?: string | null; end_date?: string | null }

export type RowKind = 'OFF_DAY' | 'EVENT' | 'EXAM';
export interface DayRow { key: string; name: string; color: string; kind: RowKind }
export interface Cell { date: string; day: number; isToday: boolean; isOff: boolean; dots: string[]; rows: DayRow[] }

const pad = (n: number) => String(n).padStart(2, '0');
export const isoDate = (y: number, m: number, d: number) => `${y}-${pad(m)}-${pad(d)}`;

// Month arithmetic that rolls over the year (as the web widget's step).
export function stepMonth(year: number, month: number, delta: number): { year: number; month: number } {
  const index = year * 12 + (month - 1) + delta;
  return { year: Math.floor(index / 12), month: (index % 12) + 1 };
}

// Monday-first, like the web's DAY_LABELS.
export function monthMeta(year: number, month: number): { daysInMonth: number; startOffset: number } {
  const daysInMonth = new Date(year, month, 0).getDate();
  const startOffset = (new Date(year, month - 1, 1).getDay() + 6) % 7;
  return { daysInMonth, startOffset };
}

export const examGroupsOf = (data: unknown): ExamGroup[] => {
  const list = Array.isArray(data) ? data : (data as { results?: unknown[] })?.results ?? [];
  return (list as ExamGroup[]).filter((g) => g?.start_date && g?.end_date);
};

// Every entry on one date, one row each (a bare Sunday or off day still gets a row), then exams.
export function rowsFor(date: string, day: MonthViewDay | undefined, exams: ExamGroup[]): DayRow[] {
  const rows: DayRow[] = (day?.entries ?? []).map((e, i) => ({
    key: `e${e.id ?? `${e.name}-${i}`}`,
    name: e.name,
    color: e.color || (e.entry_kind === 'OFF_DAY' ? DEFAULT_OFF_COLOR : DEFAULT_EVENT_COLOR),
    kind: e.entry_kind === 'OFF_DAY' ? 'OFF_DAY' : 'EVENT',
  }));
  if (day?.is_off_day && rows.length === 0) rows.push({ key: 'off', name: day.is_sunday ? 'Sunday' : 'Off day', color: DEFAULT_OFF_COLOR, kind: 'OFF_DAY' });
  exams.filter((g) => g.start_date! <= date && date <= g.end_date!)
    .forEach((g, i) => rows.push({ key: `x${g.id ?? `${g.name}-${i}`}`, name: g.name, color: EXAM_COLOR, kind: 'EXAM' }));
  return rows;
}

export function monthCells(year: number, month: number, days: MonthViewDay[], exams: ExamGroup[], today: string): Cell[] {
  const byDate = new Map(days.map((d) => [d.date, d]));
  const { daysInMonth } = monthMeta(year, month);
  const cells: Cell[] = [];
  for (let d = 1; d <= daysInMonth; d += 1) {
    const date = isoDate(year, month, d);
    const info = byDate.get(date);
    const rows = rowsFor(date, info, exams);
    const isOff = !!info?.is_off_day;
    // Up to three event dots, as the web; one red dot for an off day and one indigo dot for an exam.
    const dots = [
      ...(isOff ? [DEFAULT_OFF_COLOR] : []),
      ...(info?.events ?? []).slice(0, 3).map((e) => e.color || DEFAULT_EVENT_COLOR),
      ...(rows.some((r) => r.kind === 'EXAM') ? [EXAM_COLOR] : []),
    ];
    cells.push({ date, day: d, isToday: date === today, isOff, dots, rows });
  }
  return cells;
}

export interface ComingItem { key: string; date: string; name: string; color: string; kind: RowKind }

// The next `limit` things from today: entries (each once, on its first day from today) and exam groups
// (from today if already running). Plain Sundays are left out: every week has one.
export function comingUp(days: MonthViewDay[], exams: ExamGroup[], today: string, limit = 5): ComingItem[] {
  const seen = new Set<string>();
  const items: ComingItem[] = [];
  [...days].filter((d) => d.date >= today).sort((a, b) => a.date.localeCompare(b.date)).forEach((d) => {
    (d.entries ?? []).forEach((e) => {
      const id = `e${e.id ?? e.name}`;
      if (seen.has(id)) return;
      seen.add(id);
      items.push({ key: id, date: d.date, name: e.name, kind: e.entry_kind === 'OFF_DAY' ? 'OFF_DAY' : 'EVENT',
        color: e.color || (e.entry_kind === 'OFF_DAY' ? DEFAULT_OFF_COLOR : DEFAULT_EVENT_COLOR) });
    });
  });
  exams.filter((g) => g.end_date! >= today).forEach((g) => {
    items.push({ key: `x${g.id ?? g.name}`, date: g.start_date! > today ? g.start_date! : today, name: g.name, kind: 'EXAM', color: EXAM_COLOR });
  });
  return items.sort((a, b) => a.date.localeCompare(b.date) || a.name.localeCompare(b.name)).slice(0, limit);
}

const MONTHS_SHORT = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
const WEEKDAYS = ['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat'];

// "Mon 8 Dec", or "Today".
export function shortDate(date: string, today: string): string {
  if (date === today) return 'Today';
  const [y, m, d] = date.split('-').map(Number);
  return `${WEEKDAYS[new Date(y, m - 1, d).getDay()]} ${d} ${MONTHS_SHORT[m - 1]}`;
}

export const KIND_LABEL: Record<RowKind, string> = { OFF_DAY: 'Off day', EVENT: 'Event', EXAM: 'Exam' };
