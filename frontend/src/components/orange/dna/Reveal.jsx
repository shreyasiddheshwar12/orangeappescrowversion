import { useCallback, useEffect, useState } from 'react';
import { Lock, Unlock, Loader2, ShieldCheck, Instagram, Check, X, Clock, RotateCcw, Eye } from 'lucide-react';
import { Button } from '../../ui/button';
import { revealAPI, getErrorMessage } from '../../../lib/api';
import { formatINR } from '../../../lib/format';
import { toast } from 'sonner';

// Labels for the reveal state machine (see backend/orange/dna/reveal.py).
export const REVEAL_META = {
  ANONYMOUS: { label: 'Identity protected', tone: 'bg-plum-50 text-plum-700', icon: Lock },
  PAYMENT_PENDING: { label: 'Unlocks after payment', tone: 'bg-amber-50 text-amber-700', icon: Clock },
  CREATOR_CONSENT_PENDING: { label: 'Waiting for creator consent', tone: 'bg-amber-50 text-amber-700', icon: Clock },
  UNLOCKED: { label: 'Identity revealed', tone: 'bg-sage-50 text-sage-700', icon: Unlock },
  DECLINED: { label: 'Creator kept identity private', tone: 'bg-stone text-ink-500', icon: Lock },
  REFUND_PENDING: { label: 'Refund in progress', tone: 'bg-amber-50 text-amber-700', icon: RotateCcw },
  REFUNDED: { label: 'Refunded', tone: 'bg-stone text-ink-500', icon: RotateCcw },
};

export const RevealPill = ({ state }) => {
  const m = REVEAL_META[state] || REVEAL_META.ANONYMOUS;
  const Icon = m.icon;
  return <span className={`inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-[11px] font-medium ${m.tone}`} data-testid="reveal-pill"><Icon className="h-3 w-3" />{m.label}</span>;
};

/** Brand: fetch the revealed identity from the server. Nothing is shown unless the server authorises it. */
const RevealedIdentity = ({ campaignId }) => {
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(false);
  const load = async () => {
    setLoading(true);
    try {
      setData((await revealAPI.identity(campaignId)).data);
    } catch (e) {
      toast.error(getErrorMessage(e, 'Identity is still locked'));
    } finally {
      setLoading(false);
    }
  };
  if (!data) {
    return <Button variant="outline" className="mt-3 w-full" onClick={load} disabled={loading} data-testid="view-identity">{loading ? <Loader2 className="animate-spin" /> : <Eye />}View creator identity</Button>;
  }
  const id = data.identity;
  return (
    <div className="mt-3 space-y-1.5 rounded-md bg-white p-3 text-sm" data-testid="revealed-identity">
      {id.realName && <p className="font-medium text-ink">{id.realName}</p>}
      {id.instagramUsername && <a href={id.instagramUrl} target="_blank" rel="noopener noreferrer" className="flex items-center gap-1.5 text-orange-800 hover:underline"><Instagram className="h-4 w-4" />@{id.instagramUsername}</a>}
      {data.hidden.length > 0 && <p className="text-xs text-muted-foreground">The creator chose not to share: {data.hidden.map((h) => ({ realName: 'real name', instagramUsername: 'Instagram', profilePhotoUrl: 'photo' }[h])).join(', ')}.</p>}
      <p className="text-[11px] text-muted-foreground">Shared with you for this collaboration only. Each view is logged.</p>
    </div>
  );
};

/** Reveal status and actions inside a collaboration. */
export const RevealPanel = ({ collab, role, onChanged }) => {
  const [status, setStatus] = useState(null);
  const [busy, setBusy] = useState(null);
  const isCreator = role === 'creator';

  const load = useCallback(() => revealAPI.status(collab.id).then(({ data }) => setStatus(data)).catch(() => setStatus(null)), [collab.id]);
  useEffect(() => { load(); }, [load, collab.revealState, collab.status]);

  if (!status) return null;
  const decide = async (decision) => {
    setBusy(decision);
    try {
      const { data } = await revealAPI.decide(collab.id, decision);
      setStatus(data);
      toast.success(decision === 'approve'
        ? (data.state === 'UNLOCKED' ? 'Identity shared with this brand' : 'Saved. Your identity unlocks once payment is verified.')
        : (data.state === 'REFUNDED' || data.state === 'REFUND_PENDING' ? 'Declined. The brand is being refunded.' : 'Declined. Your identity stays private.'));
      onChanged?.();
    } catch (e) {
      toast.error(getErrorMessage(e, 'Could not save your answer'));
    } finally {
      setBusy(null);
    }
  };

  const s = status.state;
  return (
    <div className="rounded-lg border border-plum-100 bg-plum-50/60 p-4" data-testid="reveal-panel">
      <div className="flex items-center justify-between gap-2">
        <p className="eyebrow">Identity</p>
        <RevealPill state={s} />
      </div>
      {isCreator ? (
        <>
          <p className="mt-2 text-sm text-ink">
            {s === 'CREATOR_CONSENT_PENDING' && 'The brand has paid. Share your real identity with them?'}
            {s === 'PAYMENT_PENDING' && (status.consent === 'granted' ? 'You agreed. The brand sees your identity once their payment is verified.' : 'Do you want to share your identity with this brand after they pay?')}
            {s === 'ANONYMOUS' && 'The brand only sees your Orange name.'}
            {s === 'UNLOCKED' && 'This brand can see the identity details you chose to share.'}
            {s === 'DECLINED' && 'You kept your identity private from this brand.'}
            {(s === 'REFUND_PENDING' || s === 'REFUNDED') && `You declined, so the brand ${s === 'REFUNDED' ? 'was refunded' : 'is being refunded'}${status.refundAmount ? ` ${formatINR(status.refundAmount)}` : ''}.`}
          </p>
          {status.needsYourAnswer && (
            <>
              <div className="mt-3 flex gap-2">
                <Button className="flex-1" onClick={() => decide('approve')} disabled={!!busy} data-testid="reveal-approve">{busy === 'approve' ? <Loader2 className="animate-spin" /> : <Check />}Share identity</Button>
                <Button variant="outline" className="flex-1" onClick={() => decide('decline')} disabled={!!busy} data-testid="reveal-decline">{busy === 'decline' ? <Loader2 className="animate-spin" /> : <X />}Keep private</Button>
              </div>
              <p className="mt-2 text-[11px] text-muted-foreground">
                {status.declineRefunds ? 'Keeping it private cancels this collaboration and refunds the brand in full.' : s === 'PAYMENT_PENDING' ? 'Keeping it private cancels this request. No money has moved yet.' : 'Keeping it private lets the work continue anonymously.'}
              </p>
            </>
          )}
        </>
      ) : (
        <>
          <p className="mt-2 text-sm text-ink">
            {s === 'ANONYMOUS' && 'You see the creator by their Orange name. Their identity unlocks after a verified payment and their consent.'}
            {s === 'PAYMENT_PENDING' && 'Pay through Orange to request the creator\'s identity.'}
            {s === 'CREATOR_CONSENT_PENDING' && 'Payment verified. Waiting for the creator to approve the reveal. If they decline before starting, you are refunded in full.'}
            {s === 'UNLOCKED' && 'The creator agreed to share their identity with you.'}
            {s === 'DECLINED' && 'The creator chose to stay anonymous. You can still work together through Orange.'}
            {s === 'REFUND_PENDING' && 'The creator declined. Your refund is on its way.'}
            {s === 'REFUNDED' && `The creator declined and you were refunded${status.refundAmount ? ` ${formatINR(status.refundAmount)}` : ''}.`}
          </p>
          {s === 'UNLOCKED' && <RevealedIdentity campaignId={collab.id} />}
        </>
      )}
    </div>
  );
};

/** Creator dashboard: reveal requests waiting for an answer, plus who has seen your identity. */
export const RevealCenter = ({ onOpen }) => {
  const [items, setItems] = useState(null);
  const [log, setLog] = useState([]);
  useEffect(() => {
    revealAPI.requests().then(({ data }) => setItems(data.items)).catch(() => setItems([]));
    revealAPI.accessLog().then(({ data }) => setLog(data.items)).catch(() => setLog([]));
  }, []);
  if (items === null) return null;
  const pending = items.filter((i) => i.needsYourAnswer);
  const seen = Object.values(log.reduce((acc, e) => {
    const k = e.campaignId;
    acc[k] = acc[k] || { brand: e.brand, campaignId: k, views: 0, since: e.at };
    if (e.event === 'identity_viewed') acc[k].views += 1;
    if (e.at < acc[k].since) acc[k].since = e.at;
    return acc;
  }, {}));

  return (
    <div className="grid gap-3 lg:grid-cols-2" data-testid="reveal-center">
      <div className="surface p-5">
        <p className="eyebrow flex items-center gap-1.5"><ShieldCheck className="h-3.5 w-3.5" />Identity requests</p>
        {pending.length ? (
          <ul className="mt-3 divide-y divide-border">
            {pending.map((i) => (
              <li key={i.campaignId} className="flex items-center justify-between gap-3 py-2.5 text-sm">
                <div className="min-w-0"><p className="truncate font-medium">{i.deliverables || 'Collaboration'}</p><p className="text-xs text-muted-foreground">{i.state === 'CREATOR_CONSENT_PENDING' ? `Paid ${formatINR(i.amount)} · waiting for you` : 'Before payment'}</p></div>
                <Button size="sm" variant="outline" onClick={() => onOpen?.(i.campaignId)}>Answer</Button>
              </li>
            ))}
          </ul>
        ) : <p className="mt-3 text-sm text-muted-foreground">No brand is waiting on you. Your identity stays private until you say yes.</p>}
      </div>
      <div className="surface p-5">
        <p className="eyebrow flex items-center gap-1.5"><Eye className="h-3.5 w-3.5" />Brands who can see your identity</p>
        {seen.length ? (
          <ul className="mt-3 divide-y divide-border">
            {seen.map((s) => (
              <li key={s.campaignId} className="flex items-center justify-between py-2.5 text-sm">
                <span className="font-medium">{s.brand}</span>
                <span className="text-xs text-muted-foreground">since {new Date(s.since).toLocaleDateString('en-IN', { day: 'numeric', month: 'short' })} · {s.views} {s.views === 1 ? 'view' : 'views'}</span>
              </li>
            ))}
          </ul>
        ) : <p className="mt-3 text-sm text-muted-foreground">Nobody yet.</p>}
      </div>
    </div>
  );
};
