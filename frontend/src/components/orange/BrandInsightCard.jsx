import { useEffect, useState } from 'react';
import { AlertTriangle, CheckCircle2, MapPin, ShieldCheck, Star, Store, Target } from 'lucide-react';
import { complianceAPI } from '../../lib/api';
import { formatINR } from '../../lib/format';

/** For creators: who is behind a request, without the name. Fit, track record, reviews and how the offer compares. */
const BrandInsightCard = ({ campaignId }) => {
  const [a, setA] = useState(null);
  useEffect(() => { complianceAPI.aboutBrand(campaignId).then((r) => setA(r.data)).catch(() => setA(null)); }, [campaignId]);
  if (!a) return null;
  const score = a.trust?.isNew ? 'New' : a.trust?.score;
  return (
    <div className="surface space-y-4 p-4 text-sm" data-testid="brand-insight">
      <div className="flex items-start justify-between gap-3">
        <div>
          <p className="eyebrow mb-1">About this business</p>
          <p className="flex items-center gap-1.5 font-medium text-ink"><Store className="h-4 w-4 text-primary" />{a.industry || 'Local business'}{a.location ? ` · ${a.location}` : ''}</p>
          {a.memberSince && <p className="text-xs text-muted-foreground">On Orange since {a.memberSince}. Name shown {a.unlocksWhen}.</p>}
        </div>
        {score != null && (
          <div className="flex shrink-0 flex-col items-center rounded-lg bg-sage-50 px-3 py-1.5 text-sage-700" title="TrustScore">
            <span className="num font-display text-lg leading-tight">{score}</span><span className="text-[10px]">TrustScore</span>
          </div>
        )}
      </div>

      {(a.targetAudience || a.objectives.length > 0 || a.preferredNiches.length > 0) && (
        <div className="space-y-1.5">
          {a.targetAudience && <p className="flex gap-2"><Target className="mt-0.5 h-4 w-4 shrink-0 text-ink-300" /><span><span className="text-muted-foreground">Wants to reach</span> {a.targetAudience}</span></p>}
          {a.objectives.length > 0 && <p className="text-xs text-muted-foreground">Goals: {a.objectives.join(', ')}</p>}
          {a.preferredNiches.length > 0 && (
            <div className="flex flex-wrap gap-1.5">
              {a.preferredNiches.map((n) => (
                <span key={n} className={`rounded-full px-2 py-0.5 text-xs ${a.nicheMatch.includes(n) ? 'bg-orange-50 font-medium text-orange-800 ring-1 ring-orange-200' : 'bg-stone text-ink-500'}`}>{n}</span>
              ))}
            </div>
          )}
        </div>
      )}

      <ul className="space-y-1.5">
        {a.reasons.map((r) => <li key={r} className="flex gap-2"><CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0 text-sage-600" />{r}</li>)}
        {a.cautions.map((r) => <li key={r} className="flex gap-2 text-amber-800"><AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" />{r}</li>)}
      </ul>

      {a.offer && (
        <p className="text-xs text-muted-foreground">Offer {formatINR(a.offer.offer)} against your listed rate of {formatINR(a.offer.yourRate)}.</p>
      )}

      {a.reviews.length > 0 && (
        <div className="space-y-2 border-t border-border pt-3">
          <p className="flex items-center gap-1.5 text-xs font-medium text-ink-500"><Star className="h-3.5 w-3.5 fill-current text-primary" />{a.rating ? `${a.rating}/5` : ''} from creators</p>
          {a.reviews.map((r, i) => <p key={i} className="text-xs text-ink-500">“{r.feedback}” · {r.rating}/5</p>)}
        </div>
      )}
      {a.trust?.isNew && <p className="flex items-center gap-1.5 text-xs text-muted-foreground"><ShieldCheck className="h-3.5 w-3.5" />TrustScore appears after 3 completed collaborations.</p>}
      {!a.location && !a.industry && <p className="flex items-center gap-1.5 text-xs text-muted-foreground"><MapPin className="h-3.5 w-3.5" />This business hasn't filled in its profile yet.</p>}
    </div>
  );
};

export default BrandInsightCard;
