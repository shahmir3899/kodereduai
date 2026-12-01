import guide from '../constants/kuickpayPayGuide.json';

// The same rules as the web guide (frontend/src/components/kuickpay/payGuide.js). The data file is a
// copy of frontend/src/data/kuickpayPayGuide.json; a frontend test fails if the two drift apart.

export type PayMethod = 'bank' | 'wallet' | 'atm' | 'counter';
export type PayChannel = 'app' | 'web' | 'atm' | 'counter';

export interface PayStep { en: string; ur: string; number?: boolean }
export interface PayFlow { setupFirst: boolean; label?: { en: string; ur: string }; steps: PayStep[] }
export interface PayPartner {
  id: string;
  name: string;
  kind: 'bank' | 'wallet' | 'counter';
  popular?: boolean;
  channels: Partial<Record<PayChannel, PayFlow>>;
}

export const GUIDE = guide as { checked: string; source: string; partners: PayPartner[] };

export const METHODS: { id: PayMethod; label: string; channels: PayChannel[]; kinds?: PayPartner['kind'][] }[] = [
  { id: 'bank', label: 'Bank app', channels: ['app', 'web'], kinds: ['bank'] },
  { id: 'wallet', label: 'Wallet app', channels: ['app'], kinds: ['wallet'] },
  { id: 'atm', label: 'ATM', channels: ['atm'] },
  { id: 'counter', label: 'Cash', channels: ['counter'] },
];

export const CHANNEL_LABELS: Record<PayChannel, string> = { app: 'Mobile app', web: 'Internet banking', atm: 'ATM', counter: 'Counter' };

export function channelsFor(partner: PayPartner, methodId: PayMethod): PayChannel[] {
  const method = METHODS.find((m) => m.id === methodId) ?? METHODS[0];
  if (method.kinds && !method.kinds.includes(partner.kind)) return [];
  return method.channels.filter((c) => partner.channels[c]);
}

export function displayName(partner: PayPartner, methodId: PayMethod): string {
  if (methodId === 'counter' && partner.channels.counter?.label) return partner.channels.counter.label.en;
  return partner.name;
}

// Popular partners first, then A to Z; a search matches the bank name or the counter's place name.
export function partnersFor(methodId: PayMethod, query = '', partners: PayPartner[] = GUIDE.partners): PayPartner[] {
  const q = query.trim().toLowerCase();
  return partners
    .filter((p) => channelsFor(p, methodId).length > 0)
    .filter((p) => !q || displayName(p, methodId).toLowerCase().includes(q) || p.name.toLowerCase().includes(q))
    .sort((a, b) => (b.popular ? 1 : 0) - (a.popular ? 1 : 0) || a.name.localeCompare(b.name));
}

// A step's English text with the real consumer number in place of {number}.
export function stepText(step: PayStep, consumerNumber: string): string {
  return step.en.replace('{number}', consumerNumber);
}

export function checkedLabel(): string {
  const [y, m, d] = GUIDE.checked.split('-').map(Number);
  return new Date(y, m - 1, d).toLocaleDateString('en-GB', { day: 'numeric', month: 'long', year: 'numeric' });
}
