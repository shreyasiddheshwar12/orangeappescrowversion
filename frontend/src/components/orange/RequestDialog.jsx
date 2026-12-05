import { useEffect, useState } from 'react';
import { AlertTriangle, BadgeInfo, Loader2, RotateCcw, Send } from 'lucide-react';
import { Dialog, DialogContent, DialogHeader, DialogTitle, DialogDescription } from '../ui/dialog';
import { Button } from '../ui/button';
import { Input } from '../ui/input';
import { Label } from '../ui/label';
import { Textarea } from '../ui/textarea';
import { Switch } from '../ui/switch';
import { formatINR } from '../../lib/format';
import { complianceAPI } from '../../lib/api';
import { FORMATS, USAGE_OPTIONS, isAdsOption, premiumFor, revisionFee, TDS_194R_THRESHOLD, tdsNote } from '../../lib/dealTerms';

const TYPES = [
  { value: 'paid', label: 'Paid', hint: 'Money held by Orange until content is approved' },
  { value: 'barter_product', label: 'Product barter', hint: 'Creator receives a product' },
  { value: 'barter_service', label: 'Service barter', hint: 'Creator receives a service or experience' },
];

/**
 * Collaboration request form. `target` = { id, type: 'creator' | 'brand', title, subtitle, suggestedBudget }.
 */
const EMPTY = { campaignType: 'paid', deliverableFormat: 'post', usageRights: 'organic', partnershipAd: false, perRedemptionOn: false, perRedemption: '', redemptionCap: '', deliverables: '', budget: '', productValue: '', timeline: '7 days', brief: '', barterDetails: '' };

const RequestDialog = ({ open, onOpenChange, target, onSubmit, busy }) => {
  const [form, setForm] = useState(EMPTY);
  const [tds, setTds] = useState(null);

  useEffect(() => {
    if (open) setForm({ ...EMPTY, budget: target?.suggestedBudget ? String(target.suggestedBudget) : '' });
  }, [open, target]);

  const set = (k, v) => setForm((f) => ({ ...f, [k]: v }));
  const paid = form.campaignType === 'paid';
  const ugc = form.deliverableFormat === 'ugc_only';
  const budget = Number(form.budget) || 0;
  const value = Number(form.productValue) || 0;
  const valid = form.deliverables.trim() && (paid ? budget > 0 : value > 0) && (!form.perRedemptionOn || ugc || (Number(form.perRedemption) > 0 && Number(form.redemptionCap) >= 1 && Number(form.redemptionCap) <= 500));

  // Usage options that fit this deal. Barter can't carry an extra fee, and UGC already includes posting on your page.
  const usageOptions = USAGE_OPTIONS.filter((o) => (ugc ? o.value !== 'organic' : true) && (paid || o.value === (ugc ? 'repost' : 'organic')));
  useEffect(() => {
    if (!usageOptions.some((o) => o.value === form.usageRights)) set('usageRights', usageOptions[0].value);
    if (form.partnershipAd && (!isAdsOption(form.usageRights) || ugc)) set('partnershipAd', false);
  }, [form.campaignType, form.deliverableFormat, form.usageRights]);

  const pickFormat = (fmt) => {
    setForm((f) => {
      const next = { ...f, deliverableFormat: fmt };
      // Suggest the creator's UGC rate when switching to UGC, and their usual rate when switching back.
      if (target?.ugcPrice && fmt === 'ugc_only' && f.budget === String(target.suggestedBudget || '')) next.budget = String(target.ugcPrice);
      if (target?.ugcPrice && fmt === 'post' && f.budget === String(target.ugcPrice)) next.budget = String(target.suggestedBudget || '');
      return next;
    });
  };

  const premium = premiumFor(form.deliverableFormat, form.usageRights);
  const usageFee = paid ? Math.round(budget * premium) / 100 : 0;
  const perRedemption = Number(form.perRedemption) || 0;
  const cap = Math.floor(Number(form.redemptionCap) || 0);
  const bonusOn = form.perRedemptionOn && !ugc;
  const pool = bonusOn ? perRedemption * cap : 0;
  const total = budget + usageFee + pool;

  // Section 194R heads-up for businesses sending barter to a creator.
  useEffect(() => {
    setTds(null);
    if (!open || paid || target?.type !== 'creator' || value <= 0) return undefined;
    const t = setTimeout(() => complianceAPI.barterCheck(target.id, value).then((r) => setTds(r.data)).catch(() => {}), 400);
    return () => clearTimeout(t);
  }, [open, paid, value, target]);

  const submit = async () => {
    const res = await onSubmit({
      receiverId: target.id,
      receiverType: target.type,
      campaignType: form.campaignType,
      deliverableFormat: form.deliverableFormat,
      usageRights: form.usageRights,
      partnershipAd: form.partnershipAd,
      perRedemption: bonusOn ? perRedemption : 0,
      redemptionCap: bonusOn ? cap : 0,
      deliverables: form.deliverables,
      budget: paid ? budget : 0,
      productValue: paid ? 0 : value,
      timeline: form.timeline,
      brief: form.brief,
      barterDetails: paid ? '' : form.barterDetails,
    });
    if (res) onOpenChange(false);
  };

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="max-h-[90vh] overflow-y-auto sm:max-w-[520px]">
        <DialogHeader>
          <DialogTitle className="display text-2xl">Propose a collaboration</DialogTitle>
          <DialogDescription>{target?.title}{target?.subtitle ? ` · ${target.subtitle}` : ''}. They have 72 hours to respond.</DialogDescription>
        </DialogHeader>
        <div className="space-y-5 pt-2">
          <div className="grid grid-cols-3 gap-2" role="radiogroup">
            {TYPES.map((t) => (
              <button
                key={t.value}
                role="radio"
                aria-checked={form.campaignType === t.value}
                onClick={() => set('campaignType', t.value)}
                className={`rounded-lg border p-3 text-left transition-colors ${form.campaignType === t.value ? 'border-primary bg-orange-50 ring-1 ring-primary' : 'border-border bg-white hover:bg-stone'}`}
              >
                <p className="text-sm font-semibold">{t.label}</p>
                <p className="mt-0.5 text-[11px] leading-tight text-muted-foreground">{t.hint}</p>
              </button>
            ))}
          </div>
          <div className="space-y-1.5">
            <Label>Content</Label>
            <div className="grid grid-cols-2 gap-2" role="radiogroup" aria-label="Content type">
              {FORMATS.map((f) => (
                <button key={f.value} role="radio" aria-checked={form.deliverableFormat === f.value} onClick={() => pickFormat(f.value)} data-testid={`format-${f.value}`}
                  className={`rounded-lg border p-3 text-left transition-colors ${form.deliverableFormat === f.value ? 'border-primary bg-orange-50 ring-1 ring-primary' : 'border-border bg-white hover:bg-stone'}`}>
                  <p className="text-sm font-semibold">{f.label}</p>
                  <p className="mt-0.5 text-[11px] leading-tight text-muted-foreground">{f.hint}</p>
                </button>
              ))}
            </div>
            {ugc && <p className="text-xs text-muted-foreground">UGC usually costs less than a posted reel, and suits newer creators. {target?.ugcPrice ? `This creator's UGC rate is ${formatINR(target.ugcPrice)}.` : ''}</p>}
          </div>
          <div className="space-y-1.5">
            <Label>Deliverables</Label>
            <Input value={form.deliverables} onChange={(e) => set('deliverables', e.target.value)} placeholder="1 reel and 2 stories" data-testid="deliverables-input" />
          </div>
          {paid ? (
            <div className="space-y-1.5">
              <Label>Budget (₹)</Label>
              <Input type="number" inputMode="numeric" value={form.budget} onChange={(e) => set('budget', e.target.value)} data-testid="budget-input" />
            </div>
          ) : (
            <div className="grid gap-4 sm:grid-cols-2">
              <div className="space-y-1.5">
                <Label>Value of the offer (₹)</Label>
                <Input type="number" inputMode="numeric" value={form.productValue} onChange={(e) => set('productValue', e.target.value)} />
                {value > 0 && <p className="num text-xs text-muted-foreground">Orange fee {formatINR(value * 0.1)}, paid by the brand.</p>}
              </div>
              <div className="space-y-1.5">
                <Label>What's offered</Label>
                <Input value={form.barterDetails} onChange={(e) => set('barterDetails', e.target.value)} placeholder="Dinner for two" />
              </div>
            </div>
          )}
          <div className="space-y-1.5">
            <Label>How the brand may use the content</Label>
            <div className="space-y-1.5" role="radiogroup" aria-label="Usage rights">
              {usageOptions.map((o) => {
                const pct = premiumFor(form.deliverableFormat, o.value);
                return (
                  <button key={o.value} role="radio" aria-checked={form.usageRights === o.value} onClick={() => set('usageRights', o.value)} data-testid={`usage-${o.value}`}
                    className={`flex w-full items-center justify-between gap-3 rounded-lg border px-3 py-2 text-left transition-colors ${form.usageRights === o.value ? 'border-primary bg-orange-50 ring-1 ring-primary' : 'border-border bg-white hover:bg-stone'}`}>
                    <span><span className="block text-sm font-medium">{ugc && o.value === 'repost' ? 'You may post it on your page' : o.label}</span><span className="block text-[11px] text-muted-foreground">{ugc && o.value === 'repost' ? 'Included with UGC.' : o.hint}</span></span>
                    <span className="num shrink-0 text-xs font-semibold text-ink-500">{pct ? `+${pct}%` : 'Included'}</span>
                  </button>
                );
              })}
            </div>
            {!paid && <p className="text-xs text-muted-foreground">Repost and ad rights need a paid collaboration, because Orange holds the extra fee.</p>}
            {isAdsOption(form.usageRights) && !ugc && (
              <label className="mt-2 flex items-start gap-3 rounded-lg border border-border bg-white p-3">
                <Switch checked={form.partnershipAd} onCheckedChange={(v) => set('partnershipAd', v)} data-testid="partnership-ad-toggle" />
                <span className="text-sm"><span className="font-medium">Run it as a partnership ad</span>
                  <span className="block text-xs text-muted-foreground">The ad shows from the creator's account. The creator will send you an ad code from Instagram, and Instagram handles the permission.</span></span>
              </label>
            )}
          </div>
          {!ugc && (
            <div className="space-y-2 rounded-lg border border-border bg-white p-3">
              <label className="flex items-start gap-3">
                <Switch checked={form.perRedemptionOn} onCheckedChange={(v) => set('perRedemptionOn', v)} data-testid="per-redemption-toggle" />
                <span className="text-sm"><span className="font-medium">Also pay per redeemed offer</span>
                  <span className="block text-xs text-muted-foreground">The creator earns a fixed amount each time a customer uses their code at your counter, for 30 days after you approve the content. Pair it with a smaller flat fee or barter.</span></span>
              </label>
              {form.perRedemptionOn && (
                <>
                  <div className="grid grid-cols-2 gap-3">
                    <div className="space-y-1"><Label className="text-xs">Per redemption (₹)</Label><Input type="number" inputMode="numeric" value={form.perRedemption} onChange={(e) => set('perRedemption', e.target.value)} placeholder="50" data-testid="per-redemption-input" /></div>
                    <div className="space-y-1"><Label className="text-xs">Pay for at most</Label><Input type="number" inputMode="numeric" value={form.redemptionCap} onChange={(e) => set('redemptionCap', e.target.value)} placeholder="40" data-testid="redemption-cap-input" /></div>
                  </div>
                  {pool > 0 && <p className="text-xs text-muted-foreground">You pay {formatINR(pool)} into Orange now. The creator gets {formatINR(perRedemption)} for each redemption, and whatever isn't earned comes back to you.</p>}
                </>
              )}
            </div>
          )}
          {!paid && pool > 0 && (
            <div className="surface space-y-1 px-3 py-2 text-xs" data-testid="barter-breakdown">
              <div className="flex justify-between"><span className="text-muted-foreground">Orange barter fee</span><span className="num">{formatINR(value * 0.1)}</span></div>
              <div className="flex justify-between"><span className="text-muted-foreground">Redemption bonus, held by Orange</span><span className="num">{formatINR(pool)}</span></div>
              <div className="flex justify-between font-semibold"><span>Brand pays into Orange</span><span className="num">{formatINR(value * 0.1 + pool)}</span></div>
            </div>
          )}
          {paid && budget > 0 && (
            <div className="surface space-y-1 px-3 py-2 text-xs" data-testid="price-breakdown">
              <div className="flex justify-between"><span className="text-muted-foreground">Creator fee</span><span className="num">{formatINR(budget)}</span></div>
              {usageFee > 0 && <div className="flex justify-between"><span className="text-muted-foreground">Usage rights (+{premium}%)</span><span className="num">{formatINR(usageFee)}</span></div>}
              {pool > 0 && <div className="flex justify-between"><span className="text-muted-foreground">Redemption bonus, held by Orange</span><span className="num">{formatINR(pool)}</span></div>}
              <div className="flex justify-between font-semibold"><span>Brand pays into Orange</span><span className="num">{formatINR(total)}</span></div>
              <div className="flex justify-between text-muted-foreground"><span>Creator receives after 10% Orange commission</span><span className="num">{formatINR((budget + usageFee) * 0.9)}{pool > 0 ? ' + bonus' : ''}</span></div>
            </div>
          )}
          {(paid ? budget > 0 : value > 0) && (
            <p className="flex gap-2 text-xs text-muted-foreground" data-testid="revision-terms">
              <RotateCcw className="h-4 w-4 shrink-0" />
              <span>Includes 2 rounds of changes. Extra rounds cost {formatINR(revisionFee(paid ? budget : value))} each, paid to the creator. Up to 5 rounds.</span>
            </p>
          )}
          {tds && tds.afterThis > TDS_194R_THRESHOLD && (
            <div className="flex gap-2 rounded-lg border border-amber-200 bg-amber-50 p-3 text-xs text-amber-900" data-testid="tds-warning">
              <AlertTriangle className="h-4 w-4 shrink-0" /><span>{tdsNote(tds.afterThis)} Check with your CA.</span>
            </div>
          )}
          <div className="space-y-1.5">
            <Label>Timeline</Label>
            <Input value={form.timeline} onChange={(e) => set('timeline', e.target.value)} placeholder="Post by Saturday" />
          </div>
          <div className="space-y-1.5">
            <Label>Brief <span className="font-normal text-muted-foreground">(optional)</span></Label>
            <Textarea value={form.brief} onChange={(e) => set('brief', e.target.value)} placeholder="What should the content show? Any must-haves?" />
          </div>
          {!ugc && (
            <p className="flex gap-2 text-xs text-muted-foreground"><BadgeInfo className="h-4 w-4 shrink-0" />
              The creator will be reminded to label the post {paid ? '#Ad' : form.campaignType === 'barter_product' ? '#FreeGift' : '#Collaboration'} and use Instagram's Paid partnership tag, as ASCI requires{paid ? '' : ' for barter too'}.</p>
          )}
          <Button className="w-full" size="lg" onClick={submit} disabled={!valid || busy} data-testid="submit-request-btn">
            {busy ? <Loader2 className="animate-spin" /> : <Send />}Send request
          </Button>
        </div>
      </DialogContent>
    </Dialog>
  );
};

export default RequestDialog;
