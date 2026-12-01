import { classSections, classSummaries, feeListFileName, feeListFilters, naturalClassSort, overallSummary, renderFeeListHtml } from '../services/feeListHtml';
import type { FeePayment } from '../services/feeCollect';

const row = (o: Partial<FeePayment> & { id: number; student: number }): FeePayment => ({
  student_name: `S${o.student}`, fee_type: 'MONTHLY', month: 12, year: 2026, amount_due: 1000, amount_paid: 0, status: 'UNPAID',
  monthly_category_name: 'Tuition', ...o,
}) as FeePayment;

const rows = [
  row({ id: 1, student: 1, student_roll: '2', session_class_label: 'Class 10 - A', amount_paid: 1000, status: 'PAID' }),
  row({ id: 2, student: 1, student_roll: '2', session_class_label: 'Class 10 - A', monthly_category_name: 'Koder Kids', amount_due: 500 }),
  row({ id: 3, student: 2, student_roll: '10', session_class_label: 'Class 2 - B', amount_paid: 400, status: 'PARTIAL' }),
  row({ id: 4, student: 3, student_roll: '1', session_class_label: 'Class 2 - B', fee_type: 'ANNUAL', monthly_category_name: null, annual_category_name: 'Books', amount_due: 2000 }),
];

describe('fee list PDF', () => {
  it('sorts classes naturally', () => {
    expect(['Class 10 - A', 'Class 2 - B', 'Class 2 - A'].sort(naturalClassSort)).toEqual(['Class 2 - A', 'Class 2 - B', 'Class 10 - A']);
  });
  it('adds up the overall and per-class totals like the web', () => {
    expect(overallSummary(rows)).toEqual({ students: 3, classes: 2, due: 4500, paid: 1400, pending: 3100, rate: '31.1%' });
    expect(classSummaries(rows)).toEqual([
      { className: 'Class 2 - B', students: 2, due: 3000, paid: 400, pending: 2600, rate: '13.3%' },
      { className: 'Class 10 - A', students: 1, due: 1500, paid: 1000, pending: 500, rate: '66.7%' },
    ]);
  });
  it('one line per student with the fee breakdown, roll order, sub totals', () => {
    const [c2, c10] = classSections(rows);
    expect(c2.items.map((i) => i.roll)).toEqual(['1', '10']);
    expect(c2.items[0].breakdown).toEqual(['Yearly: Books: 2,000']);
    expect(c10.items[0]).toMatchObject({ name: 'S1', due: 1500, paid: 1000, balance: 500, breakdown: ['Monthly: Koder Kids: 500, Tuition: 1,000'] });
    expect(c2).toMatchObject({ due: 3000, paid: 400, balance: 2600 });
  });
  it('uses the chosen class label when a row has no section label', () => {
    const plain = [row({ id: 9, student: 9, class_name: 'Class 4' })];
    expect(classSummaries(plain, 'Class 4 - Rose')[0].className).toBe('Class 4 - Rose');
    expect(classSummaries(plain, 'All Classes')[0].className).toBe('Class 4');
  });
  it('names the file like the web', () => {
    expect(feeListFileName({ month: 12, year: 2026, classLabel: 'Class 5 - A' })).toBe('Fees_2026-12_C5A.pdf');
    expect(feeListFileName({ month: 3, year: 2027, classLabel: null, feeType: 'ALL', status: 'UNPAID' })).toBe('Fees_2027-03_All_ALL_UNPAID.pdf');
    expect(feeListFileName({ month: 3, year: 2027, classLabel: 'Nursery Rose', feeType: 'MONTHLY', status: 'ALL' })).toBe('Fees_2027-03_Nursery-Rose.pdf');
  });
  it('says which filters were used', () => {
    expect(feeListFilters({ status: 'UNPAID', statusLabel: 'Unpaid', category: 'Tuition', search: ' ali ' })).toEqual(['Status: Unpaid', 'Category: Tuition', 'Search: "ali"']);
    expect(feeListFilters({ status: 'ALL', category: null, search: '' })).toEqual([]);
  });
  it('renders the page with escaping, one section per class and the signatures', () => {
    const html = renderFeeListHtml({
      rows: [...rows, row({ id: 5, student: 5, student_name: '<b>Ali</b>', session_class_label: 'Class 2 - B' })],
      month: 12, year: 2026, feeType: 'MONTHLY', classLabel: null, filters: ['Status: Unpaid'],
      school: { name: 'Focus School', logo: 'https://x/logo.png', address: 'Lahore', contact_phone: '0300' }, preparedAt: '1 Dec, 9:00 am',
    });
    expect(html).toContain('Focus School');
    expect(html).toContain('December 2026');
    expect(html).toContain('All Classes');
    expect(html).toContain('Status: Unpaid');
    expect(html).toContain('&lt;b&gt;Ali&lt;/b&gt;');
    expect(html).not.toContain('<b>Ali</b>');
    expect(html.match(/class="page"/g)).toHaveLength(2);
    expect(html).toContain('Sub total (Class 2 - B)');
    expect(html).toContain('Principal signature');
    expect(html).toContain('Prepared for school records on 1 Dec, 9:00 am');
    expect(renderFeeListHtml({ rows, month: 1, year: 2026, feeType: 'ANNUAL', preparedAt: 'x' })).toContain('Annual 2026');
  });
});
