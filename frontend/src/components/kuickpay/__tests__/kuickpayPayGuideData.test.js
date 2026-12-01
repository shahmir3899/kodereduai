import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import { describe, it, expect } from 'vitest'
import guide from '../../../data/kuickpayPayGuide.json'
import { METHODS, channelsFor, partnersFor, splitOnNumber } from '../payGuide'

const CHANNELS = ['app', 'web', 'atm', 'counter']

describe('kuickpayPayGuide.json', () => {
  it('records where and when the steps were checked', () => {
    expect(guide.source).toMatch(/^https:\/\/app\.kuickpay\.com\//)
    expect(guide.checked).toMatch(/^\d{4}-\d{2}-\d{2}$/)
  })

  it('has unique ids and every partner offers at least one way to pay', () => {
    const ids = guide.partners.map((p) => p.id)
    expect(new Set(ids).size).toBe(ids.length)
    for (const p of guide.partners) {
      expect(['bank', 'wallet', 'counter']).toContain(p.kind)
      const ways = Object.keys(p.channels)
      expect(ways.length, p.id).toBeGreaterThan(0)
      ways.forEach((c) => expect(CHANNELS, `${p.id}.${c}`).toContain(c))
      expect(METHODS.some((m) => channelsFor(p, m.id).length > 0), p.id).toBe(true)
    }
  })

  it('every way has English and Urdu steps, with exactly one step that asks for the number', () => {
    for (const p of guide.partners) {
      for (const [c, flow] of Object.entries(p.channels)) {
        const where = `${p.id}.${c}`
        expect(typeof flow.setupFirst, where).toBe('boolean')
        expect(flow.steps.length, where).toBeGreaterThanOrEqual(3)
        flow.steps.forEach((s) => {
          expect(s.en, where).toBeTruthy()
          expect(s.ur, where).toBeTruthy()
          // The number is drawn from the placeholder, so both languages must carry it on the same step.
          expect(s.en.includes('{number}'), `${where}: ${s.en}`).toBe(!!s.number)
          expect(s.ur.includes('{number}'), `${where}: ${s.ur}`).toBe(!!s.number)
        })
        expect(flow.steps.filter((s) => s.number).length, where).toBe(1)
        if (c === 'counter') expect(flow.label?.en && flow.label?.ur, where).toBeTruthy()
      }
    }
  })

  it('the mobile app carries an identical copy', () => {
    const mobileCopy = JSON.parse(readFileSync(resolve(__dirname, '../../../../../mobile/constants/kuickpayPayGuide.json'), 'utf8'))
    expect(mobileCopy).toEqual(guide)
  })
})

describe('payGuide helpers', () => {
  it('lists popular partners first, and each tab only lists partners that work that way', () => {
    const banks = partnersFor('bank')
    expect(banks[0].popular).toBe(true)
    expect(banks.every((p) => p.kind === 'bank')).toBe(true)
    expect(banks.map((p) => p.id)).not.toContain('scb') // ATM only
    expect(partnersFor('wallet').map((p) => p.id)).toEqual(expect.arrayContaining(['easypaisa', 'jazzcash', 'keenu', 'digitt']))
    expect(partnersFor('atm').every((p) => p.channels.atm)).toBe(true)
    expect(partnersFor('counter').map((p) => p.id)).toContain('tcs')
  })

  it('searches by bank name and by counter place name', () => {
    expect(partnersFor('bank', 'meez').map((p) => p.id)).toEqual(['meezan'])
    expect(partnersFor('counter', 'branch').length).toBeGreaterThan(1)
    expect(partnersFor('bank', 'zzz')).toEqual([])
  })

  it('splits a step around the number', () => {
    expect(splitOnNumber('Enter {number} now')).toEqual(['Enter ', null, ' now'])
    expect(splitOnNumber('No number')).toEqual(['No number'])
  })
})
