import { EXPIRED_LINK, parseResetLink, resetErrorMessage, resetLinkFromParams, resetPasswordProblem } from '../services/passwordReset';
import appJson from '../app.json';

describe('password reset link', () => {
  it('reads uid and token from the email link', () => {
    expect(parseResetLink('https://www.educationai.pk/reset-password?uid=MTI&token=cx1-abc123'))
      .toEqual({ uid: 'MTI', token: 'cx1-abc123' });
  });
  it('copes with a link wrapped over lines, spaces and extra text', () => {
    expect(parseResetLink('Click the link to reset your password: https://www.educationai.pk/reset-password?uid=MTI&\n token=cx1-\nabc123 '))
      .toEqual({ uid: 'MTI', token: 'cx1-abc123' });
    expect(parseResetLink('uid=MTI&token=t%2Dx')).toEqual({ uid: 'MTI', token: 't-x' });
  });
  it('refuses a link missing a part', () => {
    expect(parseResetLink('https://www.educationai.pk/reset-password?uid=MTI')).toBeNull();
    expect(parseResetLink('')).toBeNull();
    expect(parseResetLink('hello')).toBeNull();
  });
  it('reads route params, arrays included', () => {
    expect(resetLinkFromParams({ uid: 'MTI', token: 'abc' })).toEqual({ uid: 'MTI', token: 'abc' });
    expect(resetLinkFromParams({ uid: ['MTI'], token: ['abc', 'x'] })).toEqual({ uid: 'MTI', token: 'abc' });
    expect(resetLinkFromParams({ uid: 'MTI' })).toBeNull();
  });
});

describe('new password', () => {
  it('follows the server rules', () => {
    expect(resetPasswordProblem('short', 'short')).toMatch(/8 characters/);
    expect(resetPasswordProblem('longenough1', 'longenough2')).toMatch(/do not match/);
    expect(resetPasswordProblem('longenough1', 'longenough1')).toBeNull();
  });
  it('turns server answers into messages', () => {
    expect(resetErrorMessage({ response: { status: 400, data: { token: 'Invalid or expired token' } } })).toEqual({ expired: true, message: EXPIRED_LINK });
    expect(resetErrorMessage({ response: { status: 400, data: { uid: 'Invalid user ID' } } }).expired).toBe(true);
    expect(resetErrorMessage({ response: { status: 400, data: { new_password: ['Ensure this field has at least 8 characters.'] } } }))
      .toEqual({ expired: false, message: 'Ensure this field has at least 8 characters.' });
    expect(resetErrorMessage({ message: 'Network Error' }).message).toMatch(/No connection/);
  });
});

describe('Android App Links', () => {
  it('opens only the reset link from the www host, verified', () => {
    const filters = (appJson as { expo: { android: { intentFilters: Array<{ autoVerify: boolean; data: Array<{ host: string; pathPrefix: string }> }> } } }).expo.android.intentFilters;
    expect(filters).toHaveLength(1);
    expect(filters[0].autoVerify).toBe(true);
    expect(filters[0].data).toEqual([{ scheme: 'https', host: 'www.educationai.pk', pathPrefix: '/reset-password' }]);
  });
});
