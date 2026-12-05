import { toggleCapped, looksLikeOrangeName } from '../dna';
import { nextStep } from '../collaborations';

describe('Orange DNA helpers', () => {
  it('caps interests at three and personality at two', () => {
    expect(toggleCapped(['food', 'travel', 'music'], 'art', 3)).toEqual(['food', 'travel', 'music']);
    expect(toggleCapped(['food'], 'art', 3)).toEqual(['food', 'art']);
    expect(toggleCapped(['food', 'art'], 'food', 3)).toEqual(['art']);
    expect(toggleCapped(['bold', 'edgy'], 'dreamy', 2)).toEqual(['bold', 'edgy']);
  });

  it('only accepts letter-only names of 4 to 16 letters', () => {
    expect(looksLikeOrangeName('Zestella')).toBe(true);
    expect(looksLikeOrangeName('creator123')).toBe(false);
    expect(looksLikeOrangeName('zest.ella')).toBe(false);
    expect(looksLikeOrangeName('Zes')).toBe(false);
  });
});

describe('identity reveal next step', () => {
  const paid = { status: 'paid', campaignType: 'paid', revealState: 'CREATOR_CONSENT_PENDING' };
  it('asks the creator to decide once the brand has paid', () => {
    expect(nextStep(paid, 'creator')).toMatchObject({ who: 'you', action: 'reveal' });
  });
  it('does not ask the brand anything about the reveal', () => {
    expect(nextStep(paid, 'business').action).not.toBe('reveal');
  });
  it('leaves unlocked collaborations on their normal step', () => {
    expect(nextStep({ ...paid, revealState: 'UNLOCKED' }, 'creator').action).toBe('submit');
  });
});
