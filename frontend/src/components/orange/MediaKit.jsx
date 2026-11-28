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
const MediaKit = ({ kit, showRates = true }) => {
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

      <p className="text-xs text-muted-foreground">
        From Instagram's official API{updated ? `, updated ${updated}` : ''}. Engagement rate = average (likes + comments) ÷ followers over the last {s.postsAnalysed || 0} posts older than a day.
        {s.missing?.length > 0 && ` Not available yet: ${s.missing.join(' ')}`}
      </p>
    </div>
  );
};

export default MediaKit;
