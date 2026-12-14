jest.mock('expo/fetch', () => ({ fetch: jest.fn() }));
jest.mock('../services/api', () => ({ __esModule: true, default: { defaults: { baseURL: 'https://api.test/' }, get: jest.fn() } }));
jest.mock('../services/auth', () => ({ getAccessToken: async () => 'tok', getActiveSchoolId: async () => '37' }));
jest.mock('../services/formFile', () => ({ appendFile: jest.fn() }));

import { applyEvent, beginTurn, initialState, tokenMeterText, waitSecondsLeft } from '../services/assistantState';
import { eventsFromReply } from '../services/assistantApi';

describe('Aura per-minute wait', () => {
  it('a wait event remembers the question and when Try again unlocks', () => {
    const s = applyEvent(beginTurn(initialState, 'fees for class 5'), { type: 'wait', seconds: 42 }, 1000);
    expect(s.wait).toEqual({ until: 43000, text: 'fees for class 5' });
    expect(waitSecondsLeft(s.wait, 1000)).toBe(42);
    expect(waitSecondsLeft(s.wait, 50000)).toBe(0);
  });

  it('the final keeps the wait and the user token figures; a new turn clears the wait', () => {
    let s = applyEvent(beginTurn(initialState, 'q'), { type: 'wait', seconds: 10 }, 0);
    s = applyEvent(s, { type: 'final', content: 'busy', retry_after: 10, tokens: { turn: 900, today: 5000, daily_cap: 50000 } }, 0);
    expect(s.wait?.until).toBe(10000);
    expect(s.tokens?.turn).toBe(900);
    expect(beginTurn(s, 'again').wait).toBeNull();
  });

  it('the plain (non-stream) reply carries the countdown too', () => {
    const [final] = eventsFromReply({ response: 'busy', retry_after: 30, tokens: { today: 10 } });
    const s = applyEvent(beginTurn(initialState, 'q'), final, 0);
    expect(s.wait).toEqual({ until: 30000, text: 'q' });
  });

  it('the meter shows only the user own figures', () => {
    expect(tokenMeterText('x'.repeat(40), { turn: 1500, today: 12000, daily_cap: 50000 }))
      .toBe('This message ~10 tokens · last answer 1.5k · today 12k / 50k');
    expect(tokenMeterText('', null)).toBe('This message ~0 tokens');
  });
});
