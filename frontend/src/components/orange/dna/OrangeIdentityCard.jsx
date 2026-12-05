import { useEffect, useState } from 'react';
import { Lock, Pencil, Sparkles } from 'lucide-react';
import { Button } from '../../ui/button';
import { Switch } from '../../ui/switch';
import { Dialog, DialogContent, DialogTitle } from '../../ui/dialog';
import OrangeDNA, { INTERESTS, PERSONALITIES } from './OrangeDNA';
import { dnaAPI, getErrorMessage } from '../../../lib/api';
import { toast } from 'sonner';

const label = (list, id) => list.find((x) => x.id === id)?.label || id;

const VISIBILITY = [
  ['showRealName', 'Real name'],
  ['showInstagram', 'Instagram username and link'],
  ['showProfilePhoto', 'Profile photo'],
];

/** The creator's Orange identity: name, DNA, and what a brand sees after an approved reveal. */
const OrangeIdentityCard = ({ onChange }) => {
  const [identity, setIdentity] = useState(undefined);
  const [editing, setEditing] = useState(false);
  const [saving, setSaving] = useState(null);

  useEffect(() => { dnaAPI.me().then(({ data }) => setIdentity(data.identity)).catch(() => setIdentity(null)); }, []);

  const toggle = async (key, value) => {
    setSaving(key);
    try {
      const { data } = await dnaAPI.setVisibility({ [key]: value });
      setIdentity(data.identity);
    } catch (e) {
      toast.error(getErrorMessage(e, 'Could not update'));
    } finally {
      setSaving(null);
    }
  };

  if (identity === undefined) return <div className="surface h-40 animate-pulse" />;

  return (
    <section className="surface overflow-hidden" data-testid="orange-identity-card">
      <div className="grid gap-0 lg:grid-cols-5">
        <div className="relative bg-gradient-to-br from-orange-100 via-peach to-ivory p-6 lg:col-span-2">
          <p className="eyebrow flex items-center gap-1.5 text-orange-800"><Sparkles className="h-3.5 w-3.5" />Orange DNA</p>
          {identity ? (
            <>
              <p className="mt-3 font-display text-4xl leading-none text-ink" data-testid="orange-username">{identity.username}</p>
              <p className="mt-2 flex items-center gap-1.5 text-xs text-ink-500"><Lock className="h-3.5 w-3.5" />Brands see this name until you approve a reveal</p>
              <div className="mt-4 flex flex-wrap gap-1.5">
                {identity.interests.map((i) => <span key={i} className="rounded-full bg-white/80 px-2.5 py-1 text-xs font-medium text-ink">{label(INTERESTS, i)}</span>)}
                {identity.customInterest && <span className="rounded-full bg-white/80 px-2.5 py-1 text-xs font-medium text-ink">{identity.customInterest}</span>}
                {identity.personality.map((p) => <span key={p} className="rounded-full bg-ink px-2.5 py-1 text-xs font-medium text-white">{label(PERSONALITIES, p)}</span>)}
              </div>
              <Button variant="outline" size="sm" className="mt-5 bg-white/70" onClick={() => setEditing(true)} data-testid="edit-dna"><Pencil />Edit DNA</Button>
              {identity.canChangeUsernameOn && <p className="mt-2 text-[11px] text-ink-500">Next name change from {new Date(identity.canChangeUsernameOn).toLocaleDateString('en-IN', { day: 'numeric', month: 'short' })}</p>}
            </>
          ) : (
            <>
              <p className="mt-3 font-display text-2xl text-ink">Get your Orange name</p>
              <p className="mt-1 text-sm text-ink-500">Brands discover you by it, not by your Instagram. It takes 15 seconds.</p>
              <Button className="mt-4" onClick={() => setEditing(true)} data-testid="claim-dna">Create my Orange DNA</Button>
            </>
          )}
        </div>
        <div className="p-6 lg:col-span-3">
          <p className="eyebrow">After a paid, approved reveal, the brand sees</p>
          <ul className="mt-3 divide-y divide-border">
            {VISIBILITY.map(([key, text]) => (
              <li key={key} className="flex items-center justify-between py-2.5 text-sm">
                <span>{text}</span>
                <Switch checked={identity?.visibility?.[key] !== false} disabled={!identity || saving === key} onCheckedChange={(v) => toggle(key, v)} aria-label={`Share ${text}`} data-testid={`vis-${key}`} />
              </li>
            ))}
          </ul>
          <p className="mt-3 text-xs text-muted-foreground">Your email and phone number are never shared. Followers, engagement, rates and ratings stay visible so brands can choose you.</p>
        </div>
      </div>

      <Dialog open={editing} onOpenChange={setEditing}>
        <DialogContent className="max-h-[92vh] max-w-2xl overflow-y-auto">
          <DialogTitle className="sr-only">Orange DNA</DialogTitle>
          {editing && (
            <OrangeDNA initial={identity} mode={identity ? 'edit' : 'onboarding'} onCancel={() => setEditing(false)}
              onDone={(next) => { setIdentity(next); setEditing(false); onChange?.(next); }} />
          )}
        </DialogContent>
      </Dialog>
    </section>
  );
};

export default OrangeIdentityCard;
