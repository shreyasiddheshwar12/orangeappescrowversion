import { Instagram, Lock } from 'lucide-react';

const count = (n) => (n == null ? '—' : n >= 1000000 ? `${(n / 1000000).toFixed(1)}M` : n >= 1000 ? `${(n / 1000).toFixed(1)}K` : String(n));
const inr = (n) => new Intl.NumberFormat('en-IN', { style: 'currency', currency: 'INR', maximumFractionDigits: 0 }).format(n || 0);

// Rough benchmark brands use: engagement falls as accounts grow.
const benchmark = (followers) => (followers < 10000 ? 4 : followers < 100000 ? 2.5 : 1.5);
const verdict = (rate, followers) => {
  if (rate == null) return null;
  const b = benchmark(followers || 0);
  if (rate >= b * 1.5) return 'Excellent for this size';
  if (rate >= b) return 'Above average for this size';
  if (rate >= b * 0.5) return 'Average for this size';
  return 'Below average for this size';
};

const Tile = ({ label, value, hint }) => (
  <div className="rounded-xl border bg-card p-4">
    <p className="text-xs text-muted-foreground">{label}</p>
    <p className="mt-1 text-xl font-semibold num">{value}</p>
    {hint && <p className="mt-0.5 text-xs text-muted-foreground">{hint}</p>}
  </div>
);

const Bars = ({ title, rows }) => (
  <div className="rounded-xl border bg-card p-4">
    <p className="mb-3 text-sm font-semibold">{title}</p>
    {rows?.length ? rows.map((r) => (
      <div key={r.label} className="mb-2">
        <div className="flex justify-between text-xs"><span>{r.label}</span><span className="num">{r.share}%</span></div>
        <div className="mt-1 h-1.5 overflow-hidden rounded-full bg-muted"><div className="h-full rounded-full bg-primary" style={{ width: `${Math.min(100, r.share)}%` }} /></div>
      </div>
    )) : <p className="text-xs text-muted-foreground">Not available yet</p>}
  </div>
);

/** The media kit brands look for. `kit` is the /media-kit response (or the creator's own stats wrapped the same way). */
const MediaKit = ({ kit, showRates = true, explainOpen = false }) => {
  const s = kit?.stats;
  if (!s) {
    return (
      <div className="rounded-xl border bg-card p-6 text-sm text-muted-foreground">
        <Instagram className="mb-2 h-5 w-5" />
        Instagram numbers aren't in yet. They appear a minute after the creator connects Instagram, and refresh daily.
      </div>
    );
  }
  const rates = Object.entries({ Reel: kit.rates?.reelPrice, Story: kit.rates?.storyPrice, Post: kit.rates?.postPrice, Carousel: kit.rates?.carouselPrice, Bundle: kit.rates?.bundlePrice }).filter(([, v]) => v > 0);
  const updated = s.fetchedAt ? new Date(s.fetchedAt).toLocaleDateString('en-IN', { day: 'numeric', month: 'short', year: 'numeric' }) : null;

  return (
    <div className="space-y-4" data-testid="media-kit">
      <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
        <Tile label="Followers" value={count(s.followers)} />
        <Tile label="Engagement rate" value={s.engagementRate != null ? `${s.engagementRate}%` : '—'} hint={verdict(s.engagementRate, s.followers)} />
        <Tile label="Avg likes" value={count(s.avgLikes)} hint={s.avgComments != null ? `${count(s.avgComments)} comments` : null} />
        <Tile label="Avg reel views" value={count(s.avgReelViews)} />
        <Tile label="Reach, last 28 days" value={count(s.reach28d)} />
        <Tile label="Accounts engaged, 28 days" value={count(s.accountsEngaged28d)} />
        <Tile label="Posts per week" value={s.postsPerWeek ?? '—'} />
        <Tile label="Avg reach per post" value={count(s.avgReach)} />
      </div>

      <div className="grid gap-3 md:grid-cols-3">
        <Bars title="Top cities" rows={s.audience?.cities} />
        <Bars title="Age" rows={s.audience?.ages} />
        <Bars title="Gender" rows={s.audience?.genders} />
      </div>

      {s.contentMix?.length > 0 && (
        <p className="text-sm text-muted-foreground">Recent content: {s.contentMix.map((c) => `${c.count} ${c.label.toLowerCase()}${c.count > 1 ? 's' : ''}`).join(', ')}</p>
      )}

      <div>
        <p className="mb-2 text-sm font-semibold">Top recent posts</p>
        {kit.identityUnlocked ? (s.topPosts?.length ? (
          <div className="grid grid-cols-3 gap-3">
            {s.topPosts.map((p) => (
              <a key={p.permalink} href={p.permalink} target="_blank" rel="noreferrer" className="block overflow-hidden rounded-lg border bg-card">
                {p.thumbnailUrl && <img src={p.thumbnailUrl} alt="" className="aspect-square w-full object-cover" />}
                <p className="p-2 text-xs num">{p.type} · {count(p.likes)} likes · {count(p.comments)} comments{p.views ? ` · ${count(p.views)} views` : ''}</p>
              </a>
            ))}
          </div>
        ) : <p className="text-xs text-muted-foreground">No posts to show yet.</p>) : (
          <p className="flex items-center gap-2 text-xs text-muted-foreground"><Lock className="h-3 w-3" />Top posts and the Instagram handle show once you pay for a collaboration with this creator.</p>
        )}
      </div>

      {showRates && rates.length > 0 && (
        <div>
          <p className="mb-2 text-sm font-semibold">Rates</p>
          <div className="flex flex-wrap gap-2">{rates.map(([l, v]) => <span key={l} className="rounded-full border px-3 py-1 text-sm">{l} {inr(v)}</span>)}</div>
        </div>
      )}

      <details className="rounded-xl border bg-card p-4 text-sm" open={explainOpen} data-testid="media-kit-explained">
        <summary className="cursor-pointer font-semibold">How these numbers are calculated</summary>
        <div className="mt-3 space-y-3 text-foreground/80">
          <p>
            All numbers come straight from Instagram's official API, with the creator's permission{updated ? `, last updated ${updated}` : ''}.
            They're a snapshot and refresh daily, so they can differ slightly from what the Instagram app shows right now.
          </p>
          <div>
            <p className="font-medium text-foreground">Engagement rate</p>
            <p>(likes + comments) ÷ followers × 100, averaged over the last {s.postsAnalysed || 'few'} posts and reels that are at least a day old.</p>
            {s.engagementRate != null && s.avgLikes != null && s.followers > 0 && (
              <p className="mt-1 num">
                Here: ({count(s.avgLikes)} avg likes + {count(s.avgComments)} avg comments) ÷ {count(s.followers)} followers ≈ <strong>{s.engagementRate}%</strong>
              </p>
            )}
            <p className="mt-1">This is the standard brands use. Instagram's own "interactions" also count saves, shares and story replies, so its figure is usually a little higher.</p>
          </div>
          <ul className="list-disc space-y-1 pl-5">
            <li><strong>Avg likes, comments, reel views and reach</strong>: averages over the same recent posts. Posts less than a day old are left out because they're still collecting views and likes.</li>
            <li><strong>Reach and accounts engaged</strong>: unique accounts over the last 28 days. Instagram's dashboard often shows 30 days.</li>
            <li><strong>Posts per week</strong>: posts and reels in the last 30 days, divided by 30 and multiplied by 7. Stories aren't counted.</li>
            <li><strong>Audience</strong>: where the creator's followers live, and their ages and gender, as Instagram reports them. Shown for accounts with 100+ followers.</li>
            <li><strong>"For this size"</strong>: smaller accounts usually have higher engagement. Orange compares against about 4% under 10K followers, 2.5% for 10K to 100K, and 1.5% above that.</li>
          </ul>
          {s.missing?.length > 0 && <p className="text-xs text-muted-foreground">Not available yet: {s.missing.join(' ')}</p>}
        </div>
      </details>
    </div>
  );
};

export default MediaKit;
