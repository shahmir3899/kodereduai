import guide from '../../data/kuickpayPayGuide.json'

/**
 * Picking partners and filling in the number, kept apart from the component so the landing site,
 * the web app and the tests all use the same rules. The mobile app has its own copy of these few
 * lines (mobile/services/kuickpayPayGuide.ts) because it cannot import from here.
 */

export const GUIDE = guide

// The order of the tabs. Each tab lists the partners that have at least one of its channels.
export const METHODS = [
  { id: 'bank', channels: ['app', 'web'], kinds: ['bank'] },
  { id: 'wallet', channels: ['app'], kinds: ['wallet'] },
  { id: 'atm', channels: ['atm'] },
  { id: 'counter', channels: ['counter'] },
]

// Shown on the landing site, where there is no real bill. Masked so it cannot be mistaken for one.
export const SAMPLE_NUMBER = '33690xxxxxxx'

export function methodById(id) {
  return METHODS.find((m) => m.id === id) || METHODS[0]
}

export function channelsFor(partner, methodId) {
  const method = methodById(methodId)
  if (method.kinds && !method.kinds.includes(partner.kind)) return []
  return method.channels.filter((c) => partner.channels[c])
}

// Popular partners first, then A to Z. A search matches the bank name or, for counters, the place name.
export function partnersFor(methodId, query = '', partners = guide.partners) {
  const q = query.trim().toLowerCase()
  return partners
    .filter((p) => channelsFor(p, methodId).length > 0)
    .filter((p) => !q || displayName(p, methodId, 'en').toLowerCase().includes(q) || p.name.toLowerCase().includes(q))
    .sort((a, b) => (b.popular ? 1 : 0) - (a.popular ? 1 : 0) || a.name.localeCompare(b.name))
}

// At a counter the place matters ("Meezan Bank branch"), not just the bank.
export function displayName(partner, methodId, lang = 'en') {
  if (methodId === 'counter' && partner.channels.counter?.label) return partner.channels.counter.label[lang] || partner.channels.counter.label.en
  return partner.name
}

export function findPartner(id, partners = guide.partners) {
  return partners.find((p) => p.id === id) || null
}

// Splits a step's text around {number}, so the number can be drawn left-to-right inside Urdu text.
export function splitOnNumber(text) {
  const i = text.indexOf('{number}')
  if (i < 0) return [text]
  return [text.slice(0, i), null, text.slice(i + '{number}'.length)]
}
