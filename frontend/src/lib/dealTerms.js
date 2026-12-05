// Deal options a collaboration can carry on top of the fee. Mirrors backend/orange/deal_terms.py.
import { formatINR } from './format';

export const FORMATS = [
  { value: 'post', label: 'Creator posts it', hint: 'Goes on the creator’s Instagram' },
  { value: 'ugc_only', label: 'Video only (UGC)', hint: 'Creator sends the video file. You post it on your page' },
];

export const USAGE_OPTIONS = [
  { value: 'organic', label: 'Creator’s post only', premium: 0, days: null, hint: 'Standard. You can share it to your story.' },
  { value: 'repost', label: 'You may repost it', premium: 25, days: null, hint: 'Post it on your own page or website.' },
  { value: 'paid_ads_30', label: 'Run it as an ad, 30 days', premium: 30, days: 30, hint: 'Boost it with Instagram ads for 30 days.' },
  { value: 'paid_ads_90', label: 'Run it as an ad, 90 days', premium: 50, days: 90, hint: 'Boost it with Instagram ads for 90 days.' },
];

export const isAdsOption = (usage) => usage === 'paid_ads_30' || usage === 'paid_ads_90';

/** Percent added for these options. UGC already includes posting on the brand's page. */
export const premiumFor = (format, usage) => {
  if (format === 'ugc_only' && usage === 'repost') return 0;
  return USAGE_OPTIONS.find((o) => o.value === usage)?.premium || 0;
};

export const formatDate = (iso) => (iso ? new Date(iso).toLocaleDateString('en-IN', { day: 'numeric', month: 'short', year: 'numeric' }) : '');

/** One line for the end of the usage window, for both sides. */
export const usageWindow = (c) => {
  if (!c.usageRightsDays) return null;
  if (c.usageRightsEndsAt) return `Ad rights end on ${formatDate(c.usageRightsEndsAt)}`;
  return `Ad rights last ${c.usageRightsDays} days from the day the brand approves the content`;
};

export const TDS_194R_THRESHOLD = 20000;
export const tdsNote = (amount) => `Barter to this creator this financial year would reach ${formatINR(amount)}. Above ${formatINR(TDS_194R_THRESHOLD)}, Section 194R asks you to deduct 10% TDS on it.`;

// Revision rounds. Mirrors backend/orange/revisions.py.
export const FREE_REVISION_ROUNDS = 2;
/** One extra round: 10% of the creator's fee (barter: of the value), at least Rs 250, in steps of Rs 50. */
export const revisionFee = (base) => Math.max(250, Math.floor((Number(base) || 0) * 0.1 / 50 + 0.5) * 50);
