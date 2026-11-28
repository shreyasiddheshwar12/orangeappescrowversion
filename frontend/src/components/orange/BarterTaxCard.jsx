import { useEffect, useState } from 'react';
import { Gift } from 'lucide-react';
import { Pill } from './StatusPill';
import { complianceAPI } from '../../lib/api';
import { useAuth } from '../../lib/auth';
import { formatINR } from '../../lib/format';

/** Barter given (business) or received (creator) this financial year, against the Rs 20,000 Section 194R line. */
const BarterTaxCard = () => {
  const { user } = useAuth();
  const [data, setData] = useState(null);
  useEffect(() => { complianceAPI.barterTracker().then((r) => setData(r.data)).catch(() => setData(null)); }, []);
  if (!data) return null;
  const business = user?.role === 'business';
  return (
    <div className="surface space-y-3 p-4" data-testid="barter-tax-card">
      <div className="flex items-start gap-3">
        <Gift className="mt-0.5 h-5 w-5 shrink-0 text-primary" />
        <div className="min-w-0">
          <p className="font-semibold text-ink">Barter this financial year ({data.financialYear})</p>
          <p className="text-xs text-muted-foreground">{data.note}</p>
        </div>
      </div>
      {data.rows.length ? (
        <div className="divide-y divide-border">
          {data.rows.map((r) => {
            const pct = Math.min(100, Math.round((r.given / data.threshold) * 100));
            return (
              <div key={r.profileId} className="space-y-1.5 py-2.5 text-sm">
                <div className="flex items-center justify-between gap-3">
                  <p className="min-w-0 truncate font-medium">{r.name}</p>
                  <div className="flex shrink-0 items-center gap-2">
                    {r.overThreshold ? <Pill tone="brick" dot={false}>Over {formatINR(data.threshold)}</Pill>
                      : r.wouldCross ? <Pill tone="amber" dot={false}>Pending deals cross it</Pill> : null}
                    <span className="num font-semibold">{formatINR(r.given)}</span>
                  </div>
                </div>
                <div className="h-1.5 overflow-hidden rounded-full bg-stone"><div className={`h-full ${r.overThreshold ? 'bg-brick-700' : 'bg-primary'}`} style={{ width: `${pct}%` }} /></div>
                <p className="text-xs text-muted-foreground">
                  {r.collaborations} {r.collaborations === 1 ? 'collaboration' : 'collaborations'}
                  {r.pending > 0 ? ` · ${formatINR(r.pending)} not paid yet` : ''}
                  {!r.overThreshold ? ` · ${formatINR(r.remaining)} left before ${formatINR(data.threshold)}` : business ? ' · Deduct TDS on this barter' : ''}
                </p>
              </div>
            );
          })}
        </div>
      ) : <p className="text-sm text-muted-foreground">No barter {business ? 'given' : 'received'} yet this year.</p>}
    </div>
  );
};

export default BarterTaxCard;
