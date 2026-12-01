// Student list export from the phone, as PDF or Excel; port of the web's studentExport.js
// (PDF: one table per class, roll order) and studentExcel.js (sheet: school and class lines, then
// class_name/roll_number/student_name/parent_phone/parent_name, which the web's Upload Excel reads back).
// Pure: the PDF is HTML for services/htmlPdf.ts, the sheet is rows for services/studentListExcel.ts.

import { esc } from './reportCardHtml';
import { statusLabel, type StudentRow } from './students';

export const EXPORT_PAGE_SIZE = 200;

// Every student of the current filter, not just the pages on screen. Stops when the server says
// there is no next page, or when a page comes back empty (never loops).
export async function fetchAllStudents(
  fetchPage: (page: number) => Promise<{ results: StudentRow[]; next: string | null; count: number }>,
  onProgress?: (loaded: number, total: number) => void,
): Promise<StudentRow[]> {
  const all: StudentRow[] = [];
  for (let page = 1; ; page += 1) {
    const res = await fetchPage(page);
    all.push(...res.results);
    onProgress?.(all.length, res.count);
    if (!res.next || res.results.length === 0) return all;
  }
}

const rollNo = (r?: string | null) => parseInt(String(r ?? ''), 10) || 0;
const classOf = (s: StudentRow) => s.class_name || 'Unassigned';

// { "Class 1 - A": [students by roll] }, classes in the order they first appear after a class sort.
export function groupByClass(students: StudentRow[]): Array<{ className: string; students: StudentRow[] }> {
  const by = new Map<string, StudentRow[]>();
  [...students]
    .sort((a, b) => classOf(a).localeCompare(classOf(b), undefined, { numeric: true }) || rollNo(a.roll_number) - rollNo(b.roll_number) || a.name.localeCompare(b.name))
    .forEach((s) => by.set(classOf(s), [...(by.get(classOf(s)) ?? []), s]));
  return [...by.entries()].map(([className, list]) => ({ className, students: list }));
}

// "Class: 5 - A · Status: Current · Search: "ali"" under the title.
export function exportFilterLine(f: { classLabel?: string | null; statusScopeLabel?: string | null; search?: string; portalLabel?: string | null }): string {
  return [
    `Class: ${f.classLabel || 'All classes'}`,
    f.statusScopeLabel ? `Status: ${f.statusScopeLabel}` : '',
    f.portalLabel ? `Parent portal: ${f.portalLabel}` : '',
    f.search?.trim() ? `Search: "${f.search.trim()}"` : '',
  ].filter(Boolean).join(' · ');
}

export function renderStudentListHtml(input: { students: StudentRow[]; schoolName?: string | null; filterLine: string; preparedAt: string }): string {
  const groups = groupByClass(input.students);
  const table = (g: { className: string; students: StudentRow[] }) => `
    <h3 dir="auto">${esc(g.className)} <span class="n">(${g.students.length})</span></h3>
    <table><thead><tr><th class="roll">Roll#</th><th>Student name</th><th>Parent name</th><th>Parent phone</th><th>Status</th></tr></thead>
    <tbody>${g.students.map((s) => `<tr><td class="roll">${esc(s.roll_number ?? '')}</td><td dir="auto">${esc(s.name)}</td><td dir="auto">${esc(s.parent_name ?? '')}</td><td>${esc(s.parent_phone ?? '')}</td><td>${esc(statusLabel(s.status) || 'Active')}</td></tr>`).join('')}</tbody></table>`;
  return `<!DOCTYPE html><html><head><meta charset="utf-8" /><style>
  @page { size: A4; margin: 12mm; }
  body { font-family: Helvetica, Arial, sans-serif; color: #111827; font-size: 8.5pt; }
  h1 { font-size: 15pt; margin: 0; }
  .school { font-size: 11pt; margin: 1mm 0; }
  .meta { color: #4b5563; margin: 0 0 3mm; }
  h3 { font-size: 10.5pt; margin: 5mm 0 1mm; page-break-after: avoid; }
  h3 .n { font-weight: 400; color: #6b7280; }
  table { width: 100%; border-collapse: collapse; }
  th { background: #4f46e5; color: #fff; text-align: left; }
  th, td { border: 1px solid #d1d5db; padding: 1.4mm; }
  tr { page-break-inside: avoid; }
  .roll { width: 12mm; text-align: center; }
  .foot { margin-top: 6mm; color: #8c8c8c; font-size: 7.5pt; }
  </style></head><body>
  <h1>Students List</h1>
  ${input.schoolName ? `<p class="school" dir="auto">${esc(input.schoolName)}</p>` : ''}
  <p class="meta">${esc(input.filterLine)} · ${input.students.length} student${input.students.length === 1 ? '' : 's'}</p>
  ${groups.map(table).join('')}
  <p class="foot">Prepared on ${esc(input.preparedAt)}</p>
  </body></html>`;
}

export const STUDENT_SHEET_HEADER = ['class_name', 'roll_number', 'student_name', 'parent_phone', 'parent_name'];

// Same rows as the web's buildStudentsSheetData (with students), so the file can be uploaded back on the web.
export function buildStudentsSheetData(input: { schoolName?: string | null; classNames: string[]; students: StudentRow[] }): string[][] {
  const rows = groupByClass(input.students).flatMap((g) => g.students);
  return [
    [`School: ${input.schoolName || 'Unknown'}`],
    [`Classes: ${input.classNames.join(' | ')}`],
    ['Phone (optional): Use +92 format like +923001234567 for WhatsApp - can be added later'],
    [],
    STUDENT_SHEET_HEADER,
    ...rows.map((s) => [s.class_name || '', String(s.roll_number ?? ''), s.name || '', s.parent_phone || '', s.parent_name || '']),
  ];
}

export const studentsFileName = (schoolName: string | null | undefined, ext: 'pdf' | 'xlsx') =>
  ext === 'pdf' ? 'Students_List.pdf' : `students_${(schoolName || 'school').replace(/\s+/g, '_')}.xlsx`;
