// Pure logic for the staff attendance month (admin and principal); the numbers come from the server.
export type StaffCell =
  | 'PRESENT' | 'ABSENT' | 'LATE' | 'HALF_DAY' | 'ON_LEAVE' | 'OFF' | 'UNMARKED' | 'FUTURE' | 'NOT_EMPLOYED';

export interface StaffMonthDetail { date: string; check_in: string | null; check_out: string | null; notes: string }
export interface StaffMonthRow {
  staff_member: number; name: string; employee_id?: string | null; department: number | null; department_name: string;
  cells: StaffCell[]; details: StaffMonthDetail[];
  present: number; absent: number; late: number; half_day: number; on_leave: number; unmarked: number;
  working_days: number; off_days: number;
  attendance_rate: number | null; previous_rate: number | null; rate_change: number | null;
}
export interface StaffMonth {
  year: number; month: number; label: string; previous_label: string;
  staff: StaffMonthRow[];
  totals: { attendance_rate: number | null; previous_rate: number | null; rate_change: number | null; unmarked: number };
}

export const CELL_TEXT: Record<StaffCell, string> = {
  PRESENT: 'P', ABSENT: 'A', LATE: 'L', HALF_DAY: 'H', ON_LEAVE: 'V', OFF: 'Off', UNMARKED: '', FUTURE: '', NOT_EMPLOYED: '–',
};

export const percentText = (v: number | null | undefined) => (v == null ? '—' : `${v}%`);

export function changeText(v: number | null | undefined): string {
  if (v == null) return '—';
  return v === 0 ? '0' : `${v > 0 ? '▲' : '▼'} ${Math.abs(v)}`;
}

export function filterStaffMonth(rows: StaffMonthRow[], term: string, department: number | null): StaffMonthRow[] {
  const t = term.trim().toLowerCase();
  return rows.filter((r) => (department == null || r.department === department)
    && (!t || `${r.name} ${r.employee_id ?? ''}`.toLowerCase().includes(t)));
}

export function departmentOptions(rows: StaffMonthRow[]): { value: number; label: string }[] {
  const names = new Map<number, string>();
  rows.forEach((r) => { if (r.department != null) names.set(r.department, r.department_name); });
  return [...names].map(([value, label]) => ({ value, label })).sort((a, b) => a.label.localeCompare(b.label));
}

export const staffMonthFileName = (year: number, month1: number) =>
  `staff-attendance-${year}-${String(month1).padStart(2, '0')}.pdf`;
