import { useEffect, useState } from 'react';
import { Loader2, Ticket } from 'lucide-react';
import { Button } from '../ui/button';
import { complianceAPI } from '../../lib/api';
import { formatINR } from '../../lib/format';
import { formatDate } from '../../lib/dealTerms';

const LIVE = ['paid', 'in_progress', 'link_submitted', 'revision_requested', 'link_verified', 'completed'];

/** Pay per redeemed offer: progress while redemptions count, then the settled split. */
const BonusCard = ({ collab, isBrand, onSettle, busy }) => {
  const [b, setB] = useState(null);
  const live = LIVE.includes(collab.status);
  useEffect(() => {
    if (!live) return;
    complianceAPI.bonus(collab.id).then((r) => setB(r.data)).catch(() => setB(null));
  }, [collab.id, collab.status, collab.bonusStatus, live]);

  const settled = collab.bonusStatus === 'settled';
  const counting = collab.bonusStatus === 'counting';
  const canSettle = counting && (isBrand || b?.windowOver);
  return (
    <div className="surface space-y-2 p-4 text-sm" data-testid="bonus-card">
      <p className="flex items-center gap-2 font-medium text-ink"><Ticket className="h-4 w-4 text-primary" />Pay per redeemed offer</p>
      <p className="text-xs text-muted-foreground">
        {formatINR(collab.perRedemption)} for each customer who uses the code at the counter, up to {collab.redemptionCap} ({formatINR(collab.bonusPool)} held by Orange).
        {collab.bonusWindowEndsAt ? ` Redemptions count until ${formatDate(collab.bonusWindowEndsAt)}.` : ' Redemptions count until 30 days after the content is approved.'}
      </p>
      {settled ? (
        <p className="rounded-md bg-sage-50 px-3 py-2 text-sage-700">
          Settled: {collab.bonusRedemptions} {collab.bonusRedemptions === 1 ? 'redemption' : 'redemptions'}. Creator received {formatINR(collab.bonusCreatorAmount)}{collab.bonusRefund > 0 ? `, ${formatINR(collab.bonusRefund)} went back to the business` : ''}.
        </p>
      ) : b && live ? (
        <div className="space-y-1.5">
          <div className="flex justify-between"><span>{b.counted} of {b.redemptionCap} redemptions</span><span className="num font-semibold">{formatINR(b.earned)} earned</span></div>
          <div className="h-1.5 overflow-hidden rounded-full bg-stone"><div className="h-full bg-primary" style={{ width: `${Math.min(100, (b.counted / b.redemptionCap) * 100)}%` }} /></div>
          {counting && !isBrand && !b.windowOver && <p className="text-xs text-muted-foreground">You can claim it when the window ends, or the business can settle it sooner.</p>}
        </div>
      ) : null}
      {canSettle && (
        <Button className="w-full" variant={isBrand ? 'outline' : 'default'} disabled={!!busy} onClick={() => onSettle(collab)} data-testid="settle-bonus-btn">
          {busy === `bonus:${collab.id}` && <Loader2 className="animate-spin" />}
          {isBrand ? `Settle now: pay ${formatINR(b?.creatorAmount ?? 0)} to the creator after commission` : `Claim ${formatINR(b?.creatorAmount ?? 0)}`}
        </Button>
      )}
    </div>
  );
};

export default BonusCard;
