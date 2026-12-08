import { changeText, departmentOptions, filterStaffMonth, percentText, staffMonthFileName, type StaffMonthRow } from '../services/staffMonth';

const row = (id: number, name: string, department: number | null, department_name = '') =>
  ({ staff_member: id, name, employee_id: `E${id}`, department, department_name }) as StaffMonthRow;
const rows = [row(1, 'Ali Khan', 5, 'Science'), row(2, 'Sara Ahmed', 6, 'Arts'), row(3, 'Usman Raza', null)];

test('filters by name, employee id and department', () => {
  expect(filterStaffMonth(rows, ' ali ', null).map((r) => r.staff_member)).toEqual([1]);
  expect(filterStaffMonth(rows, 'e3', null).map((r) => r.staff_member)).toEqual([3]);
  expect(filterStaffMonth(rows, '', 6).map((r) => r.staff_member)).toEqual([2]);
});

test('department list is unique, sorted and skips people without one', () => {
  expect(departmentOptions([...rows, row(4, 'X', 5, 'Science')])).toEqual([{ value: 6, label: 'Arts' }, { value: 5, label: 'Science' }]);
});

test('figures without data show a dash, not zero', () => {
  expect(percentText(null)).toBe('—');
  expect(percentText(0)).toBe('0%');
  expect(changeText(null)).toBe('—');
  expect(changeText(2.5)).toBe('▲ 2.5');
  expect(changeText(-2.5)).toBe('▼ 2.5');
  expect(staffMonthFileName(2026, 3)).toBe('staff-attendance-2026-03.pdf');
});
