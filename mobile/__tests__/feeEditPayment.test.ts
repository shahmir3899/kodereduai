import {
  buildEditPatch, canEditPayment, editPaymentForm, kuickpayFloor, receivedLine, validateEditPayment, type FeePayment,
} from '../services/feeCollect';

const fee = (extra: Partial<FeePayment> = {}): FeePayment => ({
  id: 1, student: 1, student_name: 'Ali', fee_type: 'MONTHLY', month: 11, year: 2026,
  amount_due: 3000, amount_paid: 3000, status: 'PAID', account: 4, account_name: 'Meezan Bank',
  collected_by_name: 'focus3899', payment_date: '2026-11-05', payment_method: 'CASH', ...extra,
});
const TODAY = '2026-12-14';

describe('received line', () => {
  it('says which account the money went into and who took it', () => {
    expect(receivedLine(fee())).toBe('Account: Meezan Bank  ·  By: focus3899  ·  2026-11-05');
  });
  it('flags received money with no account, and is empty when nothing came in', () => {
    expect(receivedLine(fee({ account_name: null, collected_by_name: null, payment_date: null }))).toBe('Account: not set');
    expect(receivedLine(fee({ amount_paid: 0 }))).toBeNull();
  });
});

describe('edit payment', () => {
  it('is offered only once money is on the fee', () => {
    expect(canEditPayment(fee())).toBe(true);
    expect(canEditPayment(fee({ amount_paid: '0.00' }))).toBe(false);
    expect(canEditPayment(fee({ status: 'ADVANCE', amount_paid: 4000 }))).toBe(false);
  });

  it('starts from what is stored', () => {
    expect(editPaymentForm(fee({ previous_balance: '500.00', receipt_number: 'R1' }), TODAY)).toMatchObject({
      received: '3000', due: '3000', previousBalance: '500', account: 4, date: '2026-11-05', receipt: 'R1', method: 'CASH',
    });
  });

  it('allows lowering to 0 without an account, but needs one for money received', () => {
    const f = editPaymentForm(fee(), TODAY);
    expect(validateEditPayment({ ...f, received: '0', account: null }, fee(), TODAY, false)).toBeNull();
    expect(validateEditPayment({ ...f, account: null }, fee(), TODAY, false)).toBe('Please select an account');
    expect(validateEditPayment({ ...f, received: 'abc' }, fee(), TODAY, false)).toMatch(/amount received/);
    expect(validateEditPayment({ ...f, date: '2026-12-20' }, fee(), TODAY, false)).toMatch(/future/);
  });

  it('never goes below money confirmed through Kuickpay', () => {
    const kp = fee({ kuickpay: { gateway: 'KUICKPAY', received: '2000.00', coverage: 'PARTIAL', label: '', reference_text: '', payments: [] } });
    expect(kuickpayFloor(kp)).toBe(2000);
    expect(validateEditPayment({ ...editPaymentForm(kp, TODAY), received: '1500' }, kp, TODAY, false)).toMatch(/Kuickpay/);
  });

  it('checks due and previous balance only for admins', () => {
    const f = { ...editPaymentForm(fee(), TODAY), due: '' };
    expect(validateEditPayment(f, fee(), TODAY, false)).toBeNull();
    expect(validateEditPayment(f, fee(), TODAY, true)).toBe('Enter the amount due');
  });

  it('sends the total received, and due figures only for admins', () => {
    const f = { ...editPaymentForm(fee(), TODAY), received: '2500', receipt: ' R2 ' };
    expect(buildEditPatch(f, false)).toEqual({
      amount_paid: 2500, payment_method: 'CASH', account: 4, payment_date: '2026-11-05', receipt_number: 'R2', notes: '',
    });
    expect(buildEditPatch({ ...f, due: '2800', previousBalance: '0' }, true)).toMatchObject({ amount_due: 2800, previous_balance: 0 });
  });
});
