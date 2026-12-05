import { useEffect, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { Check, X, Loader2, MessageSquare, ExternalLink, Star, Flag, Instagram, ShieldCheck, BadgeInfo, Megaphone, Copy, RotateCcw } from 'lucide-react';
import { toast } from 'sonner';
import { Sheet, SheetContent, SheetHeader, SheetTitle, SheetDescription } from '../ui/sheet';
import { Button } from '../ui/button';
import { Input } from '../ui/input';
import { Textarea } from '../ui/textarea';
import StatusPill from './StatusPill';
import TrackingCard from './TrackingCard';
import BonusCard from './BonusCard';
import BrandInsightCard from './BrandInsightCard';
import ProtectionNote from './ProtectionNote';
import RevisionRounds from './RevisionRounds';
import { RevealPanel } from './dna/Reveal';
import { STATUS_META, LIFECYCLE, TYPE_LABEL, counterpartName, counterpartInstagram, nextStep } from '../../lib/collaborations';
import { formatINR } from '../../lib/format';
import { usageWindow } from '../../lib/dealTerms';

const AD_CODE_STATES = ['paid', 'in_progress', 'link_submitted', 'revision_requested', 'link_verified', 'completed'];
const copy = (text) => navigator.clipboard?.writeText(text).then(() => toast.success('Copied'), () => {});

const Row = ({ label, children }) => (
  <div className="flex items-start justify-between gap-4 py-2 text-sm">
    <span className="text-muted-foreground">{label}</span>
    <span className="num text-right font-medium text-ink">{children}</span>
  </div>
);

const Lifecycle = ({ status }) => {
  const step = STATUS_META[status]?.step ?? -1;
  if (step < 0) return null;
  return (
    <ol className="flex items-center gap-1" aria-label="Progress">
      {LIFECYCLE.map((label, i) => (
        <li key={label} className="flex flex-1 flex-col gap-1.5">
          <span className={`h-1 rounded-full ${i <= step ? 'bg-primary' : 'bg-stone'}`} />
          <span className={`text-[10px] ${i === step ? 'font-semibold text-ink' : 'text-muted-foreground'}`}>{label}</span>
        </li>
      ))}
    </ol>
  );
};

const TRACKABLE = ['accepted', 'payment_pending', 'paid', 'in_progress', 'link_submitted', 'revision_requested', 'link_verified', 'completed'];

const CollaborationSheet = ({ collab, role, open, onOpenChange, actions, busy }) => {
  const navigate = useNavigate();
  const [link, setLink] = useState('');
  const [shipping, setShipping] = useState('');
  const [rating, setRating] = useState(5);
  const [feedback, setFeedback] = useState('');
  const [reporting, setReporting] = useState(false);
  const [reason, setReason] = useState('');
  const [adCode, setAdCode] = useState('');
  const [revising, setRevising] = useState(false);
  const [changes, setChanges] = useState('');
  const [shareIdentity, setShareIdentity] = useState(true);

  useEffect(() => { setLink(''); setShipping(''); setFeedback(''); setRating(5); setReporting(false); setReason(''); setAdCode(''); setRevising(false); setChanges(''); }, [collab?.id]);

  if (!collab) return null;
  const step = nextStep(collab, role, { incoming: collab._incoming });
  const isBusy = (key) => busy === `${key}:${collab.id}`;
  const handle = counterpartInstagram(collab, role);
  const after = async (promise) => { const res = await promise; if (res) onOpenChange(false); };
  const isCreator = role === 'creator';
  const ugc = collab.deliverableFormat === 'ugc_only';
  const rightsWindow = usageWindow(collab);
  const policy = collab.revisionPolicy || {};
  const rounds = collab.revisions || [];
  const lastRound = rounds[rounds.length - 1];
  const paidRounds = rounds.filter((r) => r.paid);

  return (
    <Sheet open={open} onOpenChange={onOpenChange}>
      <SheetContent className="w-full overflow-y-auto bg-background sm:max-w-[480px]">
        <SheetHeader className="space-y-3 text-left">
          <div className="flex items-center gap-2">
            <StatusPill status={collab.status} />
            <span className="text-xs text-muted-foreground">{TYPE_LABEL[collab.campaignType]} · {collab._incoming ? 'Received' : 'Sent'}</span>
          </div>
          <SheetTitle className="display text-2xl">{counterpartName(collab, role)}</SheetTitle>
          <SheetDescription>{collab.deliverables}</SheetDescription>
        </SheetHeader>

        <div className="mt-6 space-y-6">
          <Lifecycle status={collab.status} />

          {collab.status !== 'requested' || isCreator ? <RevealPanel collab={collab} role={role} onChanged={() => actions.refresh?.()} /> : null}

          {isCreator && !collab.identityUnlocked && collab.status !== 'cancelled' && <BrandInsightCard campaignId={collab.id} />}

          {/* Next step */}
          <div className={`rounded-lg border p-4 ${step.who === 'you' ? 'border-orange-200 bg-orange-50' : 'border-border bg-white'}`} data-testid="next-step">
            <p className="eyebrow mb-1">{step.who === 'you' ? 'Your next step' : 'Next step'}</p>
            <p className="font-medium text-ink">{step.label}</p>

            {step.action === 'respond' && isCreator && collab.senderType === 'business' && (
              <label className="mt-3 flex items-start gap-2 rounded-md bg-white p-3 text-sm" data-testid="reveal-consent">
                <input type="checkbox" className="mt-0.5 h-4 w-4 accent-orange-600" checked={shareIdentity} onChange={(e) => setShareIdentity(e.target.checked)} />
                <span>Share my identity with this brand once their payment is verified<span className="block text-xs text-muted-foreground">Leave this off to decide after they pay. Until then they only see your Orange name.</span></span>
              </label>
            )}
            {step.action === 'respond' && (
              <div className="mt-3 flex gap-2">
                <Button className="flex-1" onClick={() => after(actions.accept(collab, isCreator && collab.senderType === 'business' ? shareIdentity : undefined))} disabled={!!busy} data-testid="accept-btn">
                  {isBusy('accept') ? <Loader2 className="animate-spin" /> : <Check />}Accept
                </Button>
                <Button variant="outline" className="flex-1" onClick={() => after(actions.decline(collab))} disabled={!!busy} data-testid="decline-btn"><X />Decline</Button>
              </div>
            )}
            {step.action === 'pay' && (
              <>
                <Button className="mt-3 w-full" onClick={() => after(actions.pay(collab))} disabled={!!busy} data-testid="pay-btn">
                  {isBusy('pay') ? <Loader2 className="animate-spin" /> : <ShieldCheck />}{step.label}
                </Button>
                {collab.campaignType === 'paid'
                  ? <div className="mt-3"><ProtectionNote compact /></div>
                  : <p className="mt-2 text-xs text-muted-foreground">This is the Orange barter fee. You provide the product or service directly.</p>}
              </>
            )}
            {step.action === 'ship' && (
              <div className="mt-3 space-y-2">
                <Input value={shipping} onChange={(e) => setShipping(e.target.value)} placeholder="Courier and tracking number, or pickup details" />
                <Button className="w-full" disabled={!shipping.trim() || !!busy} onClick={() => actions.ship(collab, shipping)}>
                  {isBusy('ship') && <Loader2 className="animate-spin" />}Save shipping details
                </Button>
              </div>
            )}
            {step.action === 'receive' && (
              <Button className="mt-3 w-full" disabled={!!busy} onClick={() => actions.receive(collab)}>
                {isBusy('receive') && <Loader2 className="animate-spin" />}I received it
              </Button>
            )}
            {step.action === 'submit' && (
              <div className="mt-3 space-y-2">
                {collab.status === 'revision_requested' && lastRound && (
                  <div className="rounded-md border border-amber-100 bg-white p-3 text-sm" data-testid="revision-feedback">
                    <p className="eyebrow mb-1">What the brand wants changed</p>
                    <p className="whitespace-pre-line text-ink">{lastRound.feedback}</p>
                    <p className="mt-2 text-xs text-muted-foreground">{lastRound.paid
                      ? `This is a paid round: you receive ${formatINR(lastRound.creatorAmount)} for it when the collaboration completes.`
                      : `Brands rate creators who get it right within ${policy.freeRounds || 2} rounds higher. Fewer rounds lift your TrustScore.`}</p>
                  </div>
                )}
                <Input value={link} onChange={(e) => setLink(e.target.value)} placeholder={ugc ? 'https://drive.google.com/… (anyone with the link can view)' : 'https://www.instagram.com/reel/…'} data-testid="content-link-input" />
                {ugc && <p className="text-xs text-muted-foreground">Upload the video to Google Drive or Dropbox and paste the share link. Don't post it on your Instagram.</p>}
                <Button className="w-full" disabled={!/^https?:\/\//.test(link) || !!busy} onClick={() => after(actions.submit(collab, link))} data-testid="submit-link-btn">
                  {isBusy('submit') && <Loader2 className="animate-spin" />}{collab.status === 'revision_requested' ? 'Resubmit for review' : 'Submit for review'}
                </Button>
              </div>
            )}
            {step.action === 'verify' && (
              <div className="mt-3 space-y-2">
                <a href={collab.contentLink} target="_blank" rel="noopener noreferrer" className="flex items-center gap-1.5 break-all text-sm font-medium text-orange-800 underline-offset-2 hover:underline">
                  <ExternalLink className="h-4 w-4 shrink-0" />{collab.contentLink}
                </a>
                <Button className="w-full" disabled={!!busy} onClick={() => after(actions.verify(collab))} data-testid="verify-btn">
                  {isBusy('verify') ? <Loader2 className="animate-spin" /> : <Check />}Approve content
                </Button>
                {policy.canRequest && (revising ? (
                  <div className="space-y-2 rounded-lg border border-border bg-white p-3" data-testid="revision-form">
                    <p className="text-sm font-medium text-ink">Round {policy.nextRound} of {policy.maxRounds}: {policy.nextIsPaid ? `${formatINR(policy.fee)}, paid to the creator` : `free (${policy.freeLeft} of ${policy.freeRounds} free left)`}</p>
                    <Textarea value={changes} onChange={(e) => setChanges(e.target.value)} placeholder="Be specific so the creator can fix it in one go. For example: show the cold brew in the first 3 seconds." data-testid="revision-feedback-input" />
                    {policy.nextIsPaid && <p className="text-xs text-muted-foreground">You've used your free rounds. The fee is held by Orange and released to the creator when you complete the collaboration.</p>}
                    <div className="flex gap-2">
                      <Button className="flex-1" variant={policy.nextIsPaid ? 'default' : 'secondary'} disabled={changes.trim().length < 10 || !!busy} onClick={() => after(actions.requestRevision(collab, changes.trim()))} data-testid="send-revision-btn">
                        {isBusy('revise') && <Loader2 className="animate-spin" />}{policy.nextIsPaid ? `Pay ${formatINR(policy.fee)} and send` : 'Send to the creator'}
                      </Button>
                      <Button variant="ghost" onClick={() => setRevising(false)}>Cancel</Button>
                    </div>
                  </div>
                ) : (
                  <Button variant="outline" className="w-full" disabled={!!busy} onClick={() => setRevising(true)} data-testid="ask-changes-btn">
                    <RotateCcw />Ask for changes{policy.nextIsPaid ? ` (${formatINR(policy.fee)})` : ` (${policy.freeLeft} free left)`}
                  </Button>
                ))}
              </div>
            )}
            {step.action === 'complete' && (
              <Button className="mt-3 w-full" disabled={!!busy} onClick={() => after(actions.complete(collab))} data-testid="complete-btn">
                {isBusy('complete') && <Loader2 className="animate-spin" />}{step.label}
              </Button>
            )}
            {step.action === 'rate' && (
              <div className="mt-3 space-y-2">
                <div className="flex gap-1" role="radiogroup" aria-label="Rating">
                  {[1, 2, 3, 4, 5].map((s) => (
                    <button key={s} onClick={() => setRating(s)} aria-label={`${s} stars`} className={rating >= s ? 'text-primary' : 'text-ink-300'}>
                      <Star className="h-6 w-6 fill-current" />
                    </button>
                  ))}
                </div>
                <Textarea value={feedback} onChange={(e) => setFeedback(e.target.value)} placeholder="How did it go? At least 10 characters." />
                <Button className="w-full" disabled={feedback.trim().length < 10 || !!busy} onClick={() => after(actions.rate(collab, rating, feedback))}>
                  {isBusy('rate') && <Loader2 className="animate-spin" />}Submit rating
                </Button>
              </div>
            )}
          </div>

          {(rounds.length > 0 || ['link_submitted', 'revision_requested'].includes(collab.status)) && <RevisionRounds rounds={rounds} policy={policy} isCreator={isCreator} />}

          {collab.asci?.required && isCreator && !['completed', 'cancelled'].includes(collab.status) && (
            <div className="flex gap-3 rounded-lg border border-plum-100 bg-plum-50 p-4 text-sm" data-testid="asci-reminder">
              <BadgeInfo className="h-5 w-5 shrink-0 text-plum-700" />
              <div><p className="font-medium text-ink">Label it {collab.asci.label}</p><p className="mt-0.5 text-xs text-ink-500">{collab.asci.text}</p></div>
            </div>
          )}
          {collab.asci && !collab.asci.required && !isCreator && collab.status !== 'cancelled' && (
            <p className="flex gap-2 text-xs text-muted-foreground"><BadgeInfo className="h-4 w-4 shrink-0" />{collab.asci.text}</p>
          )}

          {collab.partnershipAd && AD_CODE_STATES.includes(collab.status) && (
            <div className="surface space-y-2 p-4 text-sm" data-testid="partnership-ad">
              <p className="flex items-center gap-2 font-medium text-ink"><Megaphone className="h-4 w-4 text-primary" />Partnership ad</p>
              {collab.adCode ? (
                <>
                  <div className="flex items-center gap-2 rounded-md bg-stone px-3 py-2">
                    <code className="min-w-0 flex-1 break-all text-xs">{collab.adCode}</code>
                    <button onClick={() => copy(collab.adCode)} aria-label="Copy ad code" className="text-ink-500 hover:text-ink"><Copy className="h-4 w-4" /></button>
                  </div>
                  <p className="text-xs text-muted-foreground">{isCreator
                    ? 'Shared with the brand. You can replace it below if it changes.'
                    : 'In Meta Ads Manager, choose Partnership ad and paste this code. Instagram checks the permission.'} {rightsWindow ? `${rightsWindow}.` : ''}</p>
                </>
              ) : (
                <p className="text-xs text-muted-foreground">{isCreator
                  ? `In Instagram, open the post, then Partnership label and ads, and get the ad code. Set it to last until the ad rights end. ${rightsWindow ? `${rightsWindow}.` : ''}`
                  : 'Waiting for the creator to send the ad code from Instagram.'}</p>
              )}
              {isCreator && (
                <div className="flex gap-2">
                  <Input value={adCode} onChange={(e) => setAdCode(e.target.value)} placeholder="Paste the ad code" data-testid="ad-code-input" />
                  <Button disabled={adCode.trim().length < 4 || !!busy} onClick={async () => { if (await actions.adCode(collab, adCode.trim())) setAdCode(''); }} data-testid="ad-code-btn">
                    {isBusy('adcode') && <Loader2 className="animate-spin" />}Share
                  </Button>
                </div>
              )}
            </div>
          )}

          {collab.bonusPool > 0 && collab.status !== 'cancelled' && <BonusCard collab={collab} isBrand={role === 'business'} onSettle={actions.settleBonus} busy={busy} />}

          {TRACKABLE.includes(collab.status) && <TrackingCard campaignId={collab.id} isBrand={role === 'business'} />}

          {/* Money */}
          <div className="surface px-4 py-2">
            {collab.campaignType === 'paid' ? (
              <>
                <Row label="Creator fee">{formatINR(collab.budget)}</Row>
                {collab.usageRightsFee > 0 && <Row label="Usage rights">{formatINR(collab.usageRightsFee)}</Row>}
                {collab.bonusPool > 0 && <Row label="Redemption bonus (held)">{formatINR(collab.bonusPool)}</Row>}
                {(collab.usageRightsFee > 0 || collab.bonusPool > 0) && <Row label="Paid into Orange">{formatINR(collab.escrowAmount)}</Row>}
                <Row label="Orange commission (10%)">{formatINR(collab.platformCommission)}</Row>
                <Row label="Creator receives">{formatINR(collab.creatorPayout)}</Row>
                {paidRounds.length > 0 && <Row label={`Extra revision rounds (${paidRounds.length})`}>{formatINR(policy.paidTotal)}{isCreator ? ` · you get ${formatINR(paidRounds.reduce((t, r) => t + r.creatorAmount, 0))}` : ''}</Row>}
                <Row label="Payment">{collab.status === 'completed' ? 'Released' : collab.paymentStatus === 'paid' ? 'Held by Orange' : 'Not paid yet'}</Row>
                {collab.payoutStatus && <Row label="Payout">{collab.payoutStatus === 'released' ? 'Released' : 'Pending creator payout setup'}</Row>}
              </>
            ) : (
              <>
                <Row label="Product or service value">{formatINR(collab.productValue)}</Row>
                <Row label="Orange barter fee">{formatINR(collab.barterFee)}</Row>
                {paidRounds.length > 0 && <Row label={`Extra revision rounds (${paidRounds.length})`}>{formatINR(policy.paidTotal)}{isCreator ? ` · you get ${formatINR(paidRounds.reduce((t, r) => t + r.creatorAmount, 0))}` : ''}</Row>}
                {collab.bonusPool > 0 && <Row label="Redemption bonus (held)">{formatINR(collab.bonusPool)}</Row>}
                <Row label="Fee">{collab.paymentStatus === 'paid' ? 'Paid' : 'Not paid yet'}</Row>
              </>
            )}
          </div>

          {/* Details */}
          <div className="space-y-3 text-sm">
            <div data-testid="usage-rights"><p className="eyebrow mb-1">Content and usage</p>
              <p>{ugc ? 'Video only (UGC). The creator sends the file and does not post it.' : 'Posted by the creator on Instagram.'}</p>
              <p>{collab.usageRightsLabel}{collab.partnershipAd ? ', as a partnership ad' : ''}</p>
              {rightsWindow && <p className="font-medium text-ink">{rightsWindow}</p>}
            </div>
            {collab.timeline && <div><p className="eyebrow mb-1">Timeline</p><p>{collab.timeline}</p></div>}
            {collab.brief && <div><p className="eyebrow mb-1">Brief</p><p className="whitespace-pre-line">{collab.brief}</p></div>}
            {collab.barterDetails && <div><p className="eyebrow mb-1">Barter offer</p><p>{collab.barterDetails}</p></div>}
            {collab.shippingDetails && <div><p className="eyebrow mb-1">Shipping</p><p>{collab.shippingDetails}{collab.productReceived ? ' · Received' : ''}</p></div>}
            {collab.contentLink && step.action !== 'verify' && (
              <div><p className="eyebrow mb-1">Content</p>
                <a href={collab.contentLink} target="_blank" rel="noopener noreferrer" className="break-all font-medium text-orange-800 hover:underline">{collab.contentLink}</a>
              </div>
            )}
            {collab.identityUnlocked && handle && (
              <div className="flex items-center gap-2 rounded-md bg-sage-50 px-3 py-2 text-sage-700"><Instagram className="h-4 w-4" />{handle}</div>
            )}
          </div>

          <div className="flex flex-col gap-2">
            {collab.chatEnabled && (
              <Button variant="outline" onClick={() => navigate(`/chat/${collab.id}`)} data-testid="open-chat-btn"><MessageSquare />Open conversation</Button>
            )}
            {!['completed', 'cancelled', 'disputed', 'requested'].includes(collab.status) && (
              reporting ? (
                <div className="space-y-2 rounded-lg border border-border bg-white p-3">
                  <Textarea value={reason} onChange={(e) => setReason(e.target.value)} placeholder="What went wrong?" />
                  <div className="flex gap-2">
                    <Button variant="destructive" className="flex-1" disabled={reason.trim().length < 5 || !!busy} onClick={() => after(actions.report(collab, reason))}>Report issue</Button>
                    <Button variant="ghost" onClick={() => setReporting(false)}>Cancel</Button>
                  </div>
                </div>
              ) : (
                <button onClick={() => setReporting(true)} className="flex items-center justify-center gap-1.5 py-2 text-xs text-muted-foreground hover:text-brick-700"><Flag className="h-3.5 w-3.5" />Report a problem</button>
              )
            )}
          </div>
        </div>
      </SheetContent>
    </Sheet>
  );
};

export default CollaborationSheet;
