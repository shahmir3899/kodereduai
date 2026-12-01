// Password reset from the email link, inside the app (item 8 of docs/MOBILE_WEB_GAPS_2_PLAN.md).
// The email holds https://www.educationai.pk/reset-password?uid=…&token=… (users/views.py,
// FRONTEND_URL). The app opens it directly (Android App Links) or the user pastes it; either way the
// uid and token go to the same two endpoints the web's ResetPasswordPage uses.

export interface ResetLink { uid: string; token: string }

// Reads uid and token from a pasted link or text. Email apps often wrap a long link over two lines or
// add spaces, so whitespace is removed first. Null when either part is missing.
export function parseResetLink(text: string): ResetLink | null {
  const clean = String(text ?? '').replace(/\s+/g, '');
  const pick = (name: string) => {
    const m = clean.match(new RegExp(`[?&]?${name}=([^&#]+)`));
    return m ? decodeURIComponent(m[1]) : '';
  };
  const uid = pick('uid');
  const token = pick('token');
  return uid && token ? { uid, token } : null;
}

// Route params from the deep link (each may arrive as an array).
export function resetLinkFromParams(p: { uid?: string | string[]; token?: string | string[] }): ResetLink | null {
  const one = (v?: string | string[]) => (Array.isArray(v) ? v[0] : v) ?? '';
  const uid = one(p.uid).trim();
  const token = one(p.token).trim();
  return uid && token ? { uid, token } : null;
}

// Same rules as the server (PasswordResetConfirmSerializer: at least 8 characters, both the same).
export function resetPasswordProblem(next: string, confirm: string): string | null {
  if (next.length < 8) return 'The new password must be at least 8 characters.';
  if (next !== confirm) return 'The passwords do not match.';
  return null;
}

export const EXPIRED_LINK = 'This link has expired or was already used. Ask for a new one.';

// A bad uid or token means the link is no good; anything else is the server's own words.
export function resetErrorMessage(e: unknown): { expired: boolean; message: string } {
  const r = (e as { response?: { status?: number; data?: Record<string, unknown> } })?.response;
  const d = r?.data ?? {};
  if (d.uid || d.token) return { expired: true, message: EXPIRED_LINK };
  const first = (v: unknown) => (Array.isArray(v) ? String(v[0]) : v ? String(v) : '');
  const text = first(d.new_password) || first(d.confirm_password) || first(d.detail) || first(d.non_field_errors);
  if (text) return { expired: false, message: text };
  return { expired: false, message: r ? 'Could not reset the password. Please try again.' : 'No connection. Check the internet and try again.' };
}
