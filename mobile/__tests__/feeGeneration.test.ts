import {
  buildBulkPayload, buildSinglePayload, confirmText, emptyBulkForm, emptySingleForm, previewParams, previewText, resultText,
  validateBulk, validateSingle, yearOptions,
} from '../services/feeGeneration';

const section = { id: 30, label: '5-A', classObj: 5, isSession: true };
const master = { id: 5, label: '5', classObj: null, isSession: false };
const now = new Date(2026, 9, 29);
const preview = { will_create: 40, already_exist: 3, no_fee_structure: 2, total_amount: '120000.00' };

describe('bulk generation', () => {
  const f = { ...emptyBulkForm(now), categories: [11, 12] };
  it('starts on the current month and year', () => {
    expect(emptyBulkForm(now)).toMatchObject({ kind: 'MONTHLY', month: 10, year: 2026, classOption: null, conflict: 'skip' });
    expect(yearOptions(now)).toEqual([2025, 2026, 2027, 2028]);
  });
  it('previews annual fees with month 0 and the right category list', () => {
    expect(previewParams(f, section, 7)).toEqual({ fee_type: 'MONTHLY', year: 2026, month: 10, session_class_id: 30, academic_year: 7, monthly_categories: '11,12' });
    expect(previewParams({ ...f, kind: 'ANNUAL' }, master)).toEqual({ fee_type: 'ANNUAL', year: 2026, month: 0, class_id: 5, annual_categories: '11,12' });
    expect(previewParams(f, undefined)).not.toHaveProperty('class_id');
  });
  it('asks for a category, a preview, and something to generate', () => {
    expect(validateBulk({ ...f, categories: [] }, preview)).toMatch(/monthly category/);
    expect(validateBulk({ ...f, kind: 'ANNUAL', categories: [] }, preview)).toMatch(/annual category/);
    expect(validateBulk(f, undefined)).toMatch(/preview/);
    expect(validateBulk(f, { ...preview, will_create: 0, already_exist: 0 })).toMatch(/no records/);
    expect(validateBulk(f, { ...preview, will_create: 0 })).toBeNull();
    expect(validateBulk(f, preview)).toBeNull();
  });
  it('sends the monthly or annual payload, a section instead of a class, and the strategy', () => {
    expect(buildBulkPayload({ ...f, conflict: 'update' }, section, 7)).toEqual({
      year: 2026, month: 10, monthly_category_ids: [11, 12], session_class_id: 30, academic_year: 7, conflict_strategy: 'update',
    });
    expect(buildBulkPayload({ ...f, kind: 'ANNUAL' }, master)).toEqual({ year: 2026, annual_category_ids: [11, 12], class_id: 5, conflict_strategy: 'skip' });
    expect(buildBulkPayload(f, undefined)).not.toHaveProperty('session_class_id');
  });
  it('words the preview and the confirmation with the numbers', () => {
    expect(previewText(preview)).toBe('40 new records, 3 already exist, 2 students have no fee set. Total PKR 120,000.');
    expect(previewText({ will_create: 1, already_exist: 0, no_fee_structure: 1, total_amount: '0' })).toBe('1 new record, 1 student has no fee set.');
    expect(confirmText(f, '5-A', preview)).toBe('Monthly fees for 5-A, October 2026.\n40 new records, 3 already exist, 2 students have no fee set. Total PKR 120,000.\nKeep existing records.');
    expect(confirmText({ ...f, kind: 'ANNUAL', conflict: 'delete_recreate' }, '', preview)).toMatch(/^Annual fees for every class, 2026\./);
  });
  it('words the result for an immediate run and a background one', () => {
    expect(resultText(200, { result: { created: 40, updated: 2, skipped: 3, protected_conflict: 1, no_fee_structure: 2 } }))
      .toBe('Created 40 records. Updated 2. Skipped 3. 1 protected record left unchanged. 2 students have no fee set.');
    expect(resultText(202, { message: 'Started.' })).toBe('Started.');
    expect(resultText(200, undefined)).toMatch(/started/);
  });
});

describe('single record', () => {
  const f = { ...emptySingleForm(now), student: 9, category: 11 };
  it('needs a student and a category', () => {
    expect(validateSingle({ ...f, student: null })).toMatch(/student/);
    expect(validateSingle({ ...f, category: null })).toMatch(/monthly category/);
    expect(validateSingle({ ...f, kind: 'ANNUAL', category: null })).toMatch(/annual category/);
    expect(validateSingle({ ...f, year: 1999 })).toMatch(/year/);
    expect(validateSingle(f)).toBeNull();
  });
  it('sends only the category field for its kind, and month 0 for annual', () => {
    expect(buildSinglePayload(f, 7)).toEqual({ student: 9, fee_type: 'MONTHLY', year: 2026, month: 10, monthly_category: 11, academic_year: 7, conflict_strategy: 'skip' });
    expect(buildSinglePayload({ ...f, kind: 'ANNUAL' })).toEqual({ student: 9, fee_type: 'ANNUAL', year: 2026, month: 0, annual_category: 11, conflict_strategy: 'skip' });
  });
});

describe('fuller preview (A4)', () => {
  const { skippedText, previewStudentLine, previewText: text } = jest.requireActual('../services/feeGeneration');
  it('warns about students with no fee structure on their own line', () => {
    expect(skippedText(preview)).toBe('2 students have no fee structure and will be skipped.');
    expect(skippedText({ ...preview, no_fee_structure: 1 })).toBe('1 student has no fee structure and will be skipped.');
    expect(skippedText({ ...preview, no_fee_structure: 0 })).toBeNull();
    expect(text(preview, false)).toBe('40 new records, 3 already exist. Total PKR 120,000.');
  });
  it('lists an annual student with category and amount', () => {
    expect(previewStudentLine({ student_id: 1, student_name: 'Ali Khan', category: 'Admission', amount: '5000.00' })).toBe('Ali Khan · Admission · PKR 5,000');
    expect(previewStudentLine({ student_id: 2, student_name: 'Sara', category: null, amount: 0 })).toBe('Sara · — · PKR 0');
  });
});

describe('Fee Collection start from route params', () => {
  const { collectStartFromParams } = jest.requireActual('../services/feeCollect');
  const current = { year: 2026, month: 12 };
  const latest = { year: 2027, month: 1 };
  it('opens on the month, year and class it was sent', () => {
    expect(collectStartFromParams({ month: '11', year: '2026', class: '30' }, current, latest)).toEqual({ ym: { year: 2026, month: 11 }, classId: 30 });
    expect(collectStartFromParams({ month: '1', year: '2027' }, current, latest)).toEqual({ ym: { year: 2027, month: 1 }, classId: null });
  });
  it('ignores missing, malformed or too-late values', () => {
    expect(collectStartFromParams({}, current, latest)).toEqual({ ym: current, classId: null });
    expect(collectStartFromParams({ month: '13', year: '2026' }, current, latest).ym).toEqual(current);
    expect(collectStartFromParams({ month: '2', year: '2027' }, current, latest).ym).toEqual(current);
    expect(collectStartFromParams({ month: 'x', year: '2026', class: 'abc' }, current, latest)).toEqual({ ym: current, classId: null });
    // An annual run sends only the year: Fee Collection stays on this month.
    expect(collectStartFromParams({ year: '2026' }, current, latest).ym).toEqual(current);
  });
});

describe('one student (B1-B4)', () => {
  const g = jest.requireActual('../services/feeGeneration');
  const form = { ...emptySingleForm(now), student: 9, category: 11 };

  it('lists a class in roll order, numbers before letters, students without a roll last', () => {
    const rows = [{ name: 'Zed', roll_number: '10' }, { name: 'Amna', roll_number: null }, { name: 'Bilal', roll_number: '2' }, { name: 'Ali', roll_number: '2' }, { name: 'Cyra', roll_number: '' }];
    expect(g.sortByRoll(rows).map((r: { name: string }) => r.name)).toEqual(['Ali', 'Bilal', 'Zed', 'Amna', 'Cyra']);
    expect(rows[0].name).toBe('Zed'); // not sorted in place
  });

  it('checks for an existing record exactly like the web', () => {
    expect(g.duplicateCheckParams(form)).toEqual({ student_id: 9, fee_type: 'MONTHLY', month: 10, year: 2026, page_size: 1, monthly_category: 11 });
    expect(g.duplicateCheckParams({ ...form, kind: 'ANNUAL' })).toEqual({ student_id: 9, fee_type: 'ANNUAL', month: 0, year: 2026, page_size: 1, annual_category: 11 });
    expect(g.duplicateCheckParams({ ...form, student: null })).toBeNull();
    expect(g.duplicateCheckParams({ ...form, category: null })).toBeNull();
  });

  it('says which record already exists', () => {
    expect(g.duplicateText({ kind: 'MONTHLY', month: 12, year: 2026 }, 'Tuition')).toBe('A monthly fee record already exists for this student for Tuition, December 2026.');
    expect(g.duplicateText({ kind: 'ANNUAL', month: 0, year: 2026 }, null)).toBe('An annual fee record already exists for this student, 2026.');
  });

  it('shows the structure amount as a field with where it comes from', () => {
    expect(g.structureField(3000, 'student_override', false)).toEqual({ value: 'PKR 3,000', source: 'Student-specific fee', missing: false });
    expect(g.structureField(2500, 'class', false)).toEqual({ value: 'PKR 2,500', source: 'From class fee structure', missing: false });
    expect(g.structureField(null, null, false)).toEqual({ value: 'No fee set', source: null, missing: true });
    expect(g.structureField(undefined, null, true).value).toBe('Checking…');
    expect(g.structureField(undefined, null, false).value).toBe('');
  });

  it('"Generate another" keeps class-level choices and clears the student and money', () => {
    const filled = { ...form, kind: 'MONTHLY', month: 3, year: 2027, conflict: 'update', received: '500', account: 4, method: 'BANK', notes: 'x' };
    const next = g.nextStudentForm(filled, now);
    expect(next).toMatchObject({ student: null, kind: 'MONTHLY', month: 3, year: 2027, category: 11, conflict: 'update', received: '', notes: '', account: 4, method: 'BANK' });
  });

  it('prints the voucher for just that student', () => {
    expect(g.studentVoucherParams(9, 12, 2026, 7)).toEqual({ month: 12, year: 2026, only_unpaid: 1, student_ids: '9', academic_year: 7 });
    expect(g.studentVoucherParams(9, 12, 2026)).not.toHaveProperty('academic_year');
  });
});

describe('opening Generate Fee Records from Fee Collection (C1, C2)', () => {
  const g = jest.requireActual('../services/feeGeneration');
  it('builds the route params, leaving out what is not set', () => {
    expect(g.generateRouteParams({ month: 12, year: 2026, classOption: 30 })).toEqual({ month: '12', year: '2026', class: '30' });
    expect(g.generateRouteParams({ month: null, year: 2026, classOption: null })).toEqual({ year: '2026' });
    expect(g.generateRouteParams({ mode: 'single', student: 9, studentName: 'Ali Khan', month: 12, year: 2026, classOption: 30 }))
      .toEqual({ mode: 'single', student: '9', name: 'Ali Khan', month: '12', year: '2026', class: '30' });
  });
  it('reads them back once, round trip', () => {
    const sent = { mode: 'single', student: 9, studentName: 'Ali Khan', month: 12, year: 2026, classOption: 30 };
    expect(g.parseGenerateParams(g.generateRouteParams(sent))).toEqual(sent);
    expect(g.parseGenerateParams({})).toEqual({ mode: 'bulk', month: null, year: null, classOption: null, student: null, studentName: null });
  });
  it('drops malformed values and treats a student as the One student tab', () => {
    expect(g.parseGenerateParams({ month: '13', year: '99', class: 'x' })).toMatchObject({ month: null, year: null, classOption: null, mode: 'bulk' });
    expect(g.parseGenerateParams({ student: '5' })).toMatchObject({ mode: 'single', student: 5, studentName: null });
    expect(g.parseGenerateParams({ name: 'Orphan' }).studentName).toBeNull();
    expect(g.parseGenerateParams({ month: ['3', '4'], year: '2027' })).toMatchObject({ month: 3, year: 2027 });
  });
  it('finds the class list option a fee record belongs to', () => {
    const sections = [{ id: 30, isSession: true }, { id: 31, isSession: true }];
    const masters = [{ id: 5, isSession: false }];
    expect(g.classOptionForRecord({ session_class_id: 31, class_obj_id: 5 }, sections)).toBe(31);
    expect(g.classOptionForRecord({ session_class_id: 31, class_obj_id: 5 }, masters)).toBe(5);
    expect(g.classOptionForRecord({ session_class_id: null, class_obj_id: 7 }, masters)).toBeNull();
    expect(g.classOptionForRecord({}, sections)).toBeNull();
  });
});
