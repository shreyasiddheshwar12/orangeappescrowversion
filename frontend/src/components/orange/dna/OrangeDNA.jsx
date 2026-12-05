import { useEffect, useMemo, useRef, useState } from 'react';
import { motion, AnimatePresence } from 'framer-motion';
import {
  Flag, Trophy, Wand2, Music, Shirt, Clapperboard, Palette, Gamepad2, Cpu, UtensilsCrossed, Plane, Flower2,
  Smile, Zap, Shapes, CloudMoon, Circle, Compass, Gem, Flame, RefreshCw, Check, Loader2, ArrowRight, ArrowLeft, Lock, Plus, X,
} from 'lucide-react';
import { Button } from '../../ui/button';
import { Input } from '../../ui/input';
import { dnaAPI, getErrorMessage } from '../../../lib/api';
import { toast } from 'sonner';
import { toggleCapped, looksLikeOrangeName } from '../../../lib/dna';

export const INTERESTS = [
  { id: 'motorsport', label: 'Formula 1 & motorsports', icon: Flag },
  { id: 'football', label: 'Football & sports', icon: Trophy },
  { id: 'fantasy', label: 'Disney & fantasy', icon: Wand2 },
  { id: 'music', label: 'Music', icon: Music },
  { id: 'fashion', label: 'Fashion & streetwear', icon: Shirt },
  { id: 'movies', label: 'Movies & entertainment', icon: Clapperboard },
  { id: 'art', label: 'Art & design', icon: Palette },
  { id: 'gaming', label: 'Gaming', icon: Gamepad2 },
  { id: 'tech', label: 'Technology', icon: Cpu },
  { id: 'food', label: 'Food & lifestyle', icon: UtensilsCrossed },
  { id: 'travel', label: 'Travel', icon: Plane },
  { id: 'beauty', label: 'Beauty', icon: Flower2 },
];

export const PERSONALITIES = [
  { id: 'playful', label: 'Playful', icon: Smile },
  { id: 'bold', label: 'Bold', icon: Zap },
  { id: 'quirky', label: 'Quirky', icon: Shapes },
  { id: 'dreamy', label: 'Dreamy', icon: CloudMoon },
  { id: 'minimalist', label: 'Minimalist', icon: Circle },
  { id: 'adventurous', label: 'Adventurous', icon: Compass },
  { id: 'elegant', label: 'Elegant', icon: Gem },
  { id: 'edgy', label: 'Edgy', icon: Flame },
];

const MAX_INTERESTS = 3;
const MAX_PERSONALITY = 2;

const slide = { initial: { opacity: 0, x: 24 }, animate: { opacity: 1, x: 0 }, exit: { opacity: 0, x: -24 }, transition: { duration: 0.22 } };

/**
 * Orange DNA: two quick questions, then five Orange names to pick from.
 * mode="onboarding" claims a first name; mode="edit" updates traits and can change the name.
 */
const OrangeDNA = ({ initial, mode = 'onboarding', onDone, onCancel }) => {
  const [step, setStep] = useState(0);
  const [interests, setInterests] = useState(initial?.interests || []);
  const [personality, setPersonality] = useState(initial?.personality || []);
  const [custom, setCustom] = useState(initial?.customInterest || '');
  const [showCustom, setShowCustom] = useState(!!initial?.customInterest);
  const [round, setRound] = useState(0);
  const [names, setNames] = useState([]);
  const [loadingNames, setLoadingNames] = useState(false);
  const [picked, setPicked] = useState(initial?.username || '');
  const [typed, setTyped] = useState('');
  const [check, setCheck] = useState(null); // { available, reason } for the typed name
  const [saving, setSaving] = useState(false);
  const checkTimer = useRef(null);

  const choices = useMemo(() => ({ interests, personality, customInterest: custom.trim() || null }), [interests, personality, custom]);
  const canNext = step === 0 ? interests.length > 0 || custom.trim().length > 2 : personality.length > 0;

  const loadNames = async (r) => {
    setLoadingNames(true);
    try {
      const { data } = await dnaAPI.suggestions(choices, r);
      setNames(data.suggestions);
      if (!initial?.username) setPicked((p) => (data.suggestions.includes(p) ? p : ''));
    } catch (e) {
      toast.error(getErrorMessage(e, 'Could not make names right now'));
    } finally {
      setLoadingNames(false);
    }
  };

  useEffect(() => {
    if (step === 2) loadNames(round);
  }, [step, round]);

  // Live availability for a name the creator types themselves.
  useEffect(() => {
    clearTimeout(checkTimer.current);
    const value = typed.trim();
    if (!value) { setCheck(null); return undefined; }
    if (!looksLikeOrangeName(value)) { setCheck({ available: false, reason: 'Use 4 to 16 letters, no numbers or symbols.' }); return undefined; }
    setCheck({ checking: true });
    checkTimer.current = setTimeout(() => {
      dnaAPI.availability(value).then(({ data }) => setCheck(data)).catch(() => setCheck(null));
    }, 350);
    return () => clearTimeout(checkTimer.current);
  }, [typed]);

  const finalName = typed.trim() && check?.available ? typed.trim() : picked;
  // When editing, keep the current name as the first option.
  const shown = initial?.username ? [initial.username, ...names.filter((n) => n.toLowerCase() !== initial.username.toLowerCase()).slice(0, 4)] : names;

  const save = async () => {
    setSaving(true);
    try {
      const { data } = await dnaAPI.claim(finalName, choices);
      toast.success(mode === 'onboarding' ? `Hello, ${data.identity.username}!` : 'Orange DNA updated');
      onDone?.(data.identity);
    } catch (e) {
      toast.error(getErrorMessage(e, 'That name is not available'));
      if (e.response?.status === 409) loadNames(round + 1);
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="mx-auto w-full max-w-2xl" data-testid="orange-dna">
      <div className="mb-6 flex items-center justify-between">
        <div>
          <p className="eyebrow text-orange-700">Orange DNA</p>
          <p className="mt-1 text-sm text-muted-foreground">Three taps. About 15 seconds.</p>
        </div>
        <div className="flex gap-1.5" aria-label={`Step ${step + 1} of 3`}>
          {[0, 1, 2].map((i) => <span key={i} className={`h-1.5 rounded-full transition-all ${i === step ? 'w-8 bg-primary' : i < step ? 'w-4 bg-orange-300' : 'w-4 bg-stone'}`} />)}
        </div>
      </div>

      <AnimatePresence mode="wait">
        {step === 0 && (
          <motion.section key="interests" {...slide}>
            <h1 className="font-display text-3xl leading-tight text-ink sm:text-4xl">What lights you up?</h1>
            <p className="mt-2 text-muted-foreground">Pick up to three. They shape your Orange name.</p>
            <div className="mt-6 grid grid-cols-2 gap-2.5 sm:grid-cols-3">
              {INTERESTS.map(({ id, label, icon: Icon }) => {
                const on = interests.includes(id);
                const full = !on && interests.length >= MAX_INTERESTS;
                return (
                  <button key={id} type="button" disabled={full} aria-pressed={on} onClick={() => setInterests((l) => toggleCapped(l, id, MAX_INTERESTS))}
                    className={`group relative flex items-center gap-3 rounded-xl border p-3 text-left text-sm transition-all duration-150 ${on ? 'border-orange-500 bg-orange-50 shadow-soft-orange' : 'border-border bg-white hover:-translate-y-0.5 hover:border-orange-200 hover:shadow-lift'} ${full ? 'opacity-40' : ''}`}
                    data-testid={`interest-${id}`}>
                    <span className={`flex h-9 w-9 shrink-0 items-center justify-center rounded-lg ${on ? 'bg-primary text-white' : 'bg-peach text-orange-700'}`}><Icon className="h-4 w-4" /></span>
                    <span className="font-medium leading-snug text-ink">{label}</span>
                    {on && <Check className="absolute right-2 top-2 h-3.5 w-3.5 text-orange-700" />}
                  </button>
                );
              })}
            </div>
            <div className="mt-3">
              {showCustom ? (
                <div className="flex items-center gap-2">
                  <Input autoFocus value={custom} maxLength={30} onChange={(e) => setCustom(e.target.value.replace(/[^A-Za-z &'-]/g, ''))} placeholder="Something else? e.g. Pottery" data-testid="custom-interest" />
                  <Button variant="ghost" size="icon" aria-label="Remove custom interest" onClick={() => { setCustom(''); setShowCustom(false); }}><X /></Button>
                </div>
              ) : (
                <Button variant="ghost" size="sm" onClick={() => setShowCustom(true)}><Plus />Add your own</Button>
              )}
            </div>
          </motion.section>
        )}

        {step === 1 && (
          <motion.section key="personality" {...slide}>
            <h1 className="font-display text-3xl leading-tight text-ink sm:text-4xl">Pick your vibe</h1>
            <p className="mt-2 text-muted-foreground">One or two. This sets how your name sounds.</p>
            <div className="mt-6 flex flex-wrap gap-2.5">
              {PERSONALITIES.map(({ id, label, icon: Icon }) => {
                const on = personality.includes(id);
                return (
                  <button key={id} type="button" aria-pressed={on} onClick={() => setPersonality((l) => toggleCapped(l, id, MAX_PERSONALITY))}
                    className={`flex items-center gap-2 rounded-full border px-4 py-2.5 text-sm font-medium transition-all duration-150 ${on ? 'border-ink bg-ink text-white' : 'border-border bg-white text-ink hover:border-ink-300'}`}
                    data-testid={`personality-${id}`}>
                    <Icon className={`h-4 w-4 ${on ? 'text-orange-300' : 'text-orange-600'}`} />{label}
                  </button>
                );
              })}
            </div>
            {personality.length === MAX_PERSONALITY && <p className="mt-3 text-xs text-muted-foreground">Two picked. Tap one to swap it.</p>}
          </motion.section>
        )}

        {step === 2 && (
          <motion.section key="names" {...slide}>
            <h1 className="font-display text-3xl leading-tight text-ink sm:text-4xl">Meet your Orange name</h1>
            <p className="mt-2 text-muted-foreground">This is how brands know you. Your real name and Instagram stay hidden until a brand pays and you agree.</p>
            <div className="mt-6 grid gap-2.5 sm:grid-cols-2" aria-live="polite">
              {loadingNames && !names.length ? Array.from({ length: 5 }).map((_, i) => <div key={i} className="h-16 animate-pulse rounded-xl bg-stone" />) : shown.map((n, i) => {
                const on = !typed.trim() && picked === n;
                return (
                  <motion.button key={`${round}-${n}`} type="button" initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} transition={{ delay: i * 0.05 }}
                    onClick={() => { setPicked(n); setTyped(''); }} aria-pressed={on}
                    className={`flex items-center justify-between rounded-xl border px-4 py-3.5 text-left transition-all ${on ? 'border-orange-500 bg-gradient-to-br from-orange-50 to-peach shadow-soft-orange' : 'border-border bg-white hover:border-orange-200 hover:shadow-lift'}`}
                    data-testid={`name-${n}`}>
                    <span className="font-display text-xl text-ink">{n}</span>
                    <span className={`flex items-center gap-1 text-xs ${on ? 'text-orange-700' : 'text-sage-700'}`}>{on ? <><Check className="h-3.5 w-3.5" />Yours</> : n === initial?.username ? 'Current' : 'Available'}</span>
                  </motion.button>
                );
              })}
              <button type="button" onClick={() => setRound((r) => r + 1)} disabled={loadingNames}
                className="flex items-center justify-center gap-2 rounded-xl border border-dashed border-orange-300 px-4 py-3.5 text-sm font-medium text-orange-700 transition-colors hover:bg-orange-50" data-testid="regenerate">
                {loadingNames ? <Loader2 className="h-4 w-4 animate-spin" /> : <RefreshCw className="h-4 w-4" />}New names
              </button>
            </div>
            <div className="mt-4">
              <label className="text-xs font-medium text-muted-foreground" htmlFor="own-name">Or type one</label>
              <div className="relative mt-1">
                <Input id="own-name" value={typed} maxLength={16} onChange={(e) => setTyped(e.target.value)} placeholder="Letters only" data-testid="own-name" />
                {check && (
                  <span className={`absolute right-3 top-1/2 -translate-y-1/2 text-xs ${check.checking ? 'text-muted-foreground' : check.available ? 'text-sage-700' : 'text-brick-700'}`} data-testid="availability">
                    {check.checking ? 'Checking…' : check.available ? 'Available' : 'Not available'}
                  </span>
                )}
              </div>
              {check && !check.checking && !check.available && check.reason && <p className="mt-1 text-xs text-brick-700">{check.reason}</p>}
            </div>
            <p className="mt-4 flex items-center gap-2 rounded-lg bg-plum-50 px-3 py-2 text-xs text-plum-700"><Lock className="h-3.5 w-3.5" />Identity protected. You can change your Orange name once every 30 days.</p>
          </motion.section>
        )}
      </AnimatePresence>

      <div className="mt-8 flex items-center justify-between">
        {step > 0 ? <Button variant="ghost" onClick={() => setStep((s) => s - 1)}><ArrowLeft />Back</Button>
          : onCancel ? <Button variant="ghost" onClick={onCancel}>Cancel</Button> : <span />}
        {step < 2 ? (
          <Button onClick={() => { if (step === 1) setRound(0); setStep((s) => s + 1); }} disabled={!canNext} data-testid="dna-next">Next<ArrowRight /></Button>
        ) : (
          <Button onClick={save} disabled={!finalName || saving || (typed.trim() && !check?.available)} data-testid="dna-claim">
            {saving ? <Loader2 className="animate-spin" /> : <Check />}{mode === 'onboarding' ? `I'm ${finalName || '…'}` : 'Save'}
          </Button>
        )}
      </div>
    </div>
  );
};

export default OrangeDNA;
