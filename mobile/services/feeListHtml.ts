// PDF of the fee list on screen (Fee Collection), drawn on the phone; port of the web's
// frontend/src/pages/fee-collection/feeExport.js. Same parts: header, overall summary, per-class
// summary, then one page per class with each student's fee breakdown, sub totals and signature lines.
// Pure (HTML only) so it is tested without native modules; services/htmlPdf.ts makes the PDF.

import { esc } from './reportCardHtml';
import type { FeePayment } from './feeCollect';

const MONTHS = ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October', 'November', 'December'];

export interface FeeListSchool { name?: string | null; logo?: string | null; address?: string | null; contact_phone?: string | null; contact_email?: string | null }

const money = (v: number) => Math.round(Number(v) || 0).toLocaleString();
const rate = (paid: number, due: number) => `${due > 0 ? ((paid / due) * 100).toFixed(1) : '0.0'}%`;

// "Class 2" before "Class 10", then alphabetical.
export function naturalClassSort(a: string, b: string): number {
  const n = (s: string) => parseInt((String(s).match(/\d+/) || ['0'])[0], 10);
  return n(a) - n(b) || String(a).localeCompare(String(b));
}

const isAll = (label?: string | null) => !label || ['all classes', 'all'].includes(label.trim().toLowerCase());

export function rowClassName(p: FeePayment, selectedClassLabel?: string | null): string {
  if (p.session_class_label) return p.session_class_label;
  if (!isAll(selectedClassLabel)) return selectedClassLabel!;
  return p.class_name || 'Unknown';
}

const dueOf = (p: FeePayment) => Math.max(0, Number(p.amount_due) || 0);
const paidOf = (p: FeePayment) => Number(p.amount_paid) || 0;
const studentKey = (p: FeePayment, cls: string) => String(p.student || `${cls}::${p.student_name || '-'}::${p.student_roll || '-'}`);

export interface ClassSummary { className: string; students: number; due: number; paid: number; pending: number; rate: string }

export function overallSummary(rows: FeePayment[], selectedClassLabel?: string | null) {
  const due = rows.reduce((s, p) => s + dueOf(p), 0);
  const paid = rows.reduce((s, p) => s + paidOf(p), 0);
  return {
    students: new Set(rows.map((p) => studentKey(p, rowClassName(p, selectedClassLabel)))).size,
    classes: new Set(rows.map((p) => rowClassName(p, selectedClassLabel))).size,
    due, paid, pending: Math.max(0, due - paid), rate: rate(paid, due),
  };
}

export function classSummaries(rows: FeePayment[], selectedClassLabel?: string | null): ClassSummary[] {
  const by = new Map<string, { students: Set<string>; due: number; paid: number; pending: number }>();
  rows.forEach((p) => {
    const cls = rowClassName(p, selectedClassLabel);
    const b = by.get(cls) ?? { students: new Set<string>(), due: 0, paid: 0, pending: 0 };
    b.students.add(studentKey(p, cls));
    b.due += dueOf(p);
    b.paid += paidOf(p);
    b.pending += Math.max(0, dueOf(p) - paidOf(p));
    by.set(cls, b);
  });
  return [...by.entries()].sort(([a], [b]) => naturalClassSort(a, b))
    .map(([className, b]) => ({ className, students: b.students.size, due: b.due, paid: b.paid, pending: b.pending, rate: rate(b.paid, b.due) }));
}

export interface StudentLine { roll: string; name: string; breakdown: string[]; due: number; paid: number; balance: number }
export interface ClassSection { className: string; items: StudentLine[]; due: number; paid: number; balance: number }

// One line per student (their fees of the period added up), grouped by class, roll order.
export function classSections(rows: FeePayment[], selectedClassLabel?: string | null): ClassSection[] {
  const students = new Map<string, { cls: string; roll: string; name: string; due: number; paid: number; monthly: Map<string, number>; yearly: Map<string, number> }>();
  rows.forEach((p) => {
    const cls = rowClassName(p, selectedClassLabel);
    const key = studentKey(p, cls);
    const s = students.get(key) ?? { cls, roll: String(p.student_roll ?? '-'), name: p.student_name || '-', due: 0, paid: 0, monthly: new Map(), yearly: new Map() };
    s.due += dueOf(p);
    s.paid += paidOf(p);
    const category = p.monthly_category_name || p.annual_category_name || 'General';
    const bucket = p.fee_type === 'MONTHLY' ? s.monthly : s.yearly;
    bucket.set(category, (bucket.get(category) ?? 0) + dueOf(p));
    students.set(key, s);
  });
  const part = (m: Map<string, number>) => [...m.entries()].sort(([a], [b]) => a.localeCompare(b)).map(([c, v]) => `${c}: ${money(v)}`).join(', ');
  const sections = new Map<string, ClassSection>();
  [...students.values()]
    .sort((a, b) => naturalClassSort(a.cls, b.cls) || (parseInt(a.roll, 10) || 9999) - (parseInt(b.roll, 10) || 9999) || a.name.localeCompare(b.name))
    .forEach((s) => {
      const breakdown = [s.monthly.size ? `Monthly: ${part(s.monthly)}` : '', s.yearly.size ? `Yearly: ${part(s.yearly)}` : ''].filter(Boolean);
      const balance = Math.max(0, s.due - s.paid);
      const sec = sections.get(s.cls) ?? { className: s.cls, items: [], due: 0, paid: 0, balance: 0 };
      sec.items.push({ roll: s.roll, name: s.name, breakdown: breakdown.length ? breakdown : ['Monthly: -'], due: s.due, paid: s.paid, balance });
      sec.due += s.due;
      sec.paid += s.paid;
      sec.balance += balance;
      sections.set(s.cls, sec);
    });
  return [...sections.values()];
}

const token = (v: string) => v.trim().replace(/\s+/g, '-').replace(/[^a-zA-Z0-9-_]/g, '');

// Fees_2026-12_C5A.pdf, plus the fee type or status when narrowed (same rule as the web).
export function feeListFileName(input: { month: number; year: number; classLabel?: string | null; feeType?: string; status?: string }): string {
  const label = input.classLabel ?? '';
  let scope = 'All';
  if (!isAll(label)) {
    const m = label.match(/Class\s*(\d+)/i);
    const sec = label.match(/-\s*([A-Za-z]+)$/);
    scope = m ? `C${m[1]}${sec ? sec[1].toUpperCase() : ''}` : token(label);
  }
  const tags = [
    input.feeType && input.feeType !== 'MONTHLY' ? token(input.feeType) : '',
    input.status && input.status !== 'ALL' ? token(input.status) : '',
  ];
  return `${['Fees', `${input.year}-${String(input.month).padStart(2, '0')}`, scope, ...tags].filter(Boolean).join('_')}.pdf`;
}

export function renderFeeListHtml(input: {
  rows: FeePayment[];
  month: number;
  year: number;
  feeType: 'MONTHLY' | 'ANNUAL' | 'ALL';
  classLabel?: string | null;
  filters?: string[]; // e.g. ['Status: Unpaid', 'Search: ali'], shown under the header
  school?: FeeListSchool | null;
  preparedAt: string;
}): string {
  const { rows, school } = input;
  const period = input.feeType === 'ANNUAL' ? `Annual ${input.year}` : `${MONTHS[input.month - 1]} ${input.year}`;
  const all = overallSummary(rows, input.classLabel);
  const classes = classSummaries(rows, input.classLabel);
  const sections = classSections(rows, input.classLabel);
  const contact = [school?.contact_phone, school?.contact_email].filter(Boolean).join(' · ');

  const head = (cells: string[]) => `<tr>${cells.map((c) => `<th>${esc(c)}</th>`).join('')}</tr>`;
  const sectionHtml = sections.map((s) => `
    <section class="page">
      <div class="band">${esc(s.className)}</div>
      <table class="detail">
        <thead>${head(['Roll', 'Student', 'Fee breakdown', 'Total payable', 'Received', 'Balance', 'Remarks'])}</thead>
        <tbody>${s.items.map((i) => `<tr>
          <td class="c">${esc(i.roll)}</td><td dir="auto">${esc(i.name)}</td>
          <td>${i.breakdown.map((b) => `<div>${esc(b)}</div>`).join('')}</td>
          <td class="c">${money(i.due)}</td><td class="c">${money(i.paid)}</td><td class="c">${money(i.balance)}</td><td></td></tr>`).join('')}
        </tbody>
        <tfoot><tr><td colspan="3" class="c">Sub total (${esc(s.className)})</td><td class="c">${money(s.due)}</td><td class="c">${money(s.paid)}</td><td class="c">${money(s.balance)}</td><td></td></tr></tfoot>
      </table>
      <p class="sign">Class teacher signature: <span class="line"></span></p>
    </section>`).join('');

  return `<!DOCTYPE html><html><head><meta charset="utf-8" /><style>
  @page { size: A4; margin: 10mm; }
  body { font-family: Helvetica, Arial, sans-serif; color: #111827; font-size: 9pt; }
  .top { display: flex; align-items: center; gap: 4mm; }
  .logo { height: 15mm; }
  .titles { flex: 1; text-align: center; color: #1d4ed8; }
  .titles h1 { font-size: 15pt; margin: 0; }
  .titles h2 { font-size: 11pt; margin: 1mm 0 0; }
  hr { border: 0; border-top: 1.5px solid #1d4ed8; margin: 3mm 0; }
  .meta { color: #374151; margin: 0 0 1mm; }
  table { width: 100%; border-collapse: collapse; margin: 3mm 0; }
  th, td { border: 1px solid #d1d5db; padding: 1.5mm; vertical-align: top; }
  th { color: #fff; font-weight: 700; }
  .overall th { background: #1f2937; } .overall td { text-align: center; }
  .classes th, .detail th { background: #1d4ed8; } .classes td { text-align: center; }
  .detail { font-size: 7.5pt; }
  tfoot td { background: #e8f0fe; color: #1e40af; font-weight: 700; }
  .c { text-align: center; }
  .page { page-break-before: always; }
  .band { background: #eff6ff; color: #3b82f6; font-weight: 700; text-align: center; padding: 1.5mm; border-radius: 1mm; }
  .sign { margin-top: 8mm; color: #374151; }
  .line { display: inline-block; width: 60mm; border-bottom: 1px solid #374151; }
  .principal { margin-top: 12mm; text-align: right; font-weight: 700; }
  .foot { margin-top: 6mm; color: #8c8c8c; font-size: 7.5pt; }
  </style></head><body>
  <div class="top">
    ${school?.logo ? `<img class="logo" src="${esc(school.logo)}" />` : ''}
    <div class="titles"><h1 dir="auto">${esc(school?.name || 'School Fee Report')}</h1><h2>Fee Collection Report</h2></div>
  </div>
  <hr />
  <p class="meta"><b>Period:</b> ${esc(period)} &nbsp;&nbsp; <b>Class:</b> ${esc(isAll(input.classLabel) ? 'All Classes' : input.classLabel)}</p>
  ${(input.filters ?? []).length ? `<p class="meta">${esc((input.filters ?? []).join(' · '))}</p>` : ''}
  ${school?.address ? `<p class="meta"><b>Address:</b> ${esc(school.address)}</p>` : ''}
  ${contact ? `<p class="meta">Contact: ${esc(contact)}</p>` : ''}
  <table class="overall"><thead>${head(['Students', 'Classes', 'Total due', 'Collected', 'Pending', 'Collection rate'])}</thead>
    <tbody><tr><td>${all.students}</td><td>${all.classes}</td><td>${money(all.due)}</td><td>${money(all.paid)}</td><td>${money(all.pending)}</td><td>${all.rate}</td></tr></tbody></table>
  <table class="classes"><thead>${head(['Class', 'Students', 'Total due', 'Collected', 'Pending', 'Collection %'])}</thead>
    <tbody>${classes.map((c) => `<tr><td dir="auto">${esc(c.className)}</td><td>${c.students}</td><td>${money(c.due)}</td><td>${money(c.paid)}</td><td>${money(c.pending)}</td><td>${c.rate}</td></tr>`).join('')}</tbody></table>
  ${sectionHtml}
  <p class="principal">Principal signature: <span class="line"></span></p>
  <p class="foot">Prepared for school records on ${esc(input.preparedAt)}</p>
  </body></html>`;
}

// The filter line under the header, so a printed list says what it leaves out.
export function feeListFilters(f: { status?: string; statusLabel?: string; category?: string | null; search?: string }): string[] {
  return [
    f.status && f.status !== 'ALL' ? `Status: ${f.statusLabel ?? f.status}` : '',
    f.category ? `Category: ${f.category}` : '',
    f.search?.trim() ? `Search: "${f.search.trim()}"` : '',
  ].filter(Boolean);
}
