import * as XLSX from 'xlsx';
import {
  buildStudentsSheetData, exportFilterLine, fetchAllStudents, groupByClass, renderStudentListHtml, STUDENT_SHEET_HEADER, studentsFileName,
} from '../services/studentListExport';
import { studentsSheetBytes } from '../services/studentListExcel';
import type { StudentRow } from '../services/students';

const s = (id: number, name: string, cls: string, roll: string | null, extra: Partial<StudentRow> = {}): StudentRow =>
  ({ id, name, class_name: cls, roll_number: roll, parent_name: `P${id}`, parent_phone: `+92300000000${id}`, status: 'ACTIVE', ...extra });

const list = [s(1, 'Zara', 'Class 10 - A', '2'), s(2, 'Ali', 'Class 2 - B', '10'), s(3, 'Bilal', 'Class 2 - B', '1'), s(4, 'Noor', 'Class 2 - B', null, { status: 'LEFT' })];

describe('student list export', () => {
  it('loads every page and stops at the end', async () => {
    const pages = [
      { results: [list[0], list[1]], next: 'p2', count: 3 },
      { results: [list[2]], next: null, count: 3 },
    ];
    const progress: number[] = [];
    const fetchPage = jest.fn(async (p: number) => pages[p - 1]);
    const all = await fetchAllStudents(fetchPage, (done) => progress.push(done));
    expect(all.map((x) => x.id)).toEqual([1, 2, 3]);
    expect(fetchPage).toHaveBeenCalledTimes(2);
    expect(progress).toEqual([2, 3]);
  });
  it('never loops on an empty page that still says next', async () => {
    const fetchPage = jest.fn(async () => ({ results: [], next: 'again', count: 5 }));
    expect(await fetchAllStudents(fetchPage)).toEqual([]);
    expect(fetchPage).toHaveBeenCalledTimes(1);
  });
  it('groups by class in natural order, roll order inside', () => {
    const g = groupByClass(list);
    expect(g.map((x) => x.className)).toEqual(['Class 2 - B', 'Class 10 - A']);
    expect(g[0].students.map((x) => x.name)).toEqual(['Noor', 'Bilal', 'Ali']);
  });
  it('builds the PDF page with escaping and the filter line', () => {
    const line = exportFilterLine({ classLabel: null, statusScopeLabel: 'Current', portalLabel: null, search: ' ali ' });
    expect(line).toBe('Class: All classes · Status: Current · Search: "ali"');
    const html = renderStudentListHtml({ students: [...list, s(5, '<i>X</i>', 'Class 2 - B', '3')], schoolName: 'Focus', filterLine: line, preparedAt: '1 Dec' });
    expect(html).toContain('Students List');
    expect(html).toContain('Focus');
    expect(html).toContain('5 students');
    expect(html).toContain('&lt;i&gt;X&lt;/i&gt;');
    expect(html).toContain('Left');
    expect(html.match(/<h3/g)).toHaveLength(2);
  });
  it('sheet rows match the web import columns', () => {
    const rows = buildStudentsSheetData({ schoolName: 'Focus', classNames: ['Class 2 - B', 'Class 10 - A'], students: list });
    expect(rows[0]).toEqual(['School: Focus']);
    expect(rows[1]).toEqual(['Classes: Class 2 - B | Class 10 - A']);
    expect(rows[4]).toEqual(STUDENT_SHEET_HEADER);
    expect(rows[5]).toEqual(['Class 2 - B', '', 'Noor', '+923000000004', 'P4']);
    expect(rows).toHaveLength(9);
  });
  it('writes a real .xlsx the web can read back, phone kept as text', () => {
    const rows = buildStudentsSheetData({ schoolName: 'Focus', classNames: [], students: list });
    const bytes = studentsSheetBytes(rows);
    expect(bytes[0]).toBe(0x50);
    expect(bytes[1]).toBe(0x4b);
    const wb = XLSX.read(bytes, { type: 'array' });
    const back = XLSX.utils.sheet_to_json<string[]>(wb.Sheets.Students, { header: 1 });
    expect(back[4]).toEqual(STUDENT_SHEET_HEADER);
    expect(back[6]).toEqual(['Class 2 - B', '1', 'Bilal', '+923000000003', 'P3']);
  });
  it('file names', () => {
    expect(studentsFileName('Focus School', 'xlsx')).toBe('students_Focus_School.xlsx');
    expect(studentsFileName(null, 'xlsx')).toBe('students_school.xlsx');
    expect(studentsFileName('x', 'pdf')).toBe('Students_List.pdf');
  });
});
