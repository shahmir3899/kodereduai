import { channelsFor, displayName, GUIDE, partnersFor, stepText } from '../services/kuickpayPayGuide';

const partner = (id: string) => GUIDE.partners.find((p) => p.id === id)!;

describe('kuickpayPayGuide', () => {
  it('lists popular banks first, and only partners that work the chosen way', () => {
    const banks = partnersFor('bank');
    expect(banks[0].popular).toBe(true);
    expect(banks.every((p) => p.kind === 'bank')).toBe(true);
    expect(banks.map((p) => p.id)).not.toContain('scb');
    expect(partnersFor('atm').map((p) => p.id)).toContain('scb');
    expect(partnersFor('wallet').map((p) => p.id)).toEqual(expect.arrayContaining(['easypaisa', 'jazzcash']));
  });

  it('offers app and internet banking where a bank has both', () => {
    expect(channelsFor(partner('hbl'), 'bank')).toEqual(['app', 'web']);
    expect(channelsFor(partner('nbp'), 'bank')).toEqual(['app']);
    expect(channelsFor(partner('easypaisa'), 'bank')).toEqual([]);
  });

  it('names the place at a counter and finds it by search', () => {
    expect(displayName(partner('ubl'), 'counter')).toBe('UBL Omni agent');
    expect(partnersFor('counter', 'omni').map((p) => p.id)).toEqual(['ubl']);
  });

  it('puts the real number into the step that asks for it', () => {
    const step = partner('hbl').channels.app!.steps.find((s) => s.number)!;
    expect(stepText(step, '015203268489')).toContain('015203268489');
    expect(stepText(step, '015203268489')).not.toContain('{number}');
  });
});
