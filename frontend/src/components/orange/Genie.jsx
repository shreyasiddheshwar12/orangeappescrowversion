import { useEffect, useRef, useState } from 'react';
import { useLocation } from 'react-router-dom';
import { X, ArrowUp, RotateCcw } from 'lucide-react';
import { genieAPI, getErrorMessage } from '../../lib/api';
import { useAuth } from '../../lib/auth';

/**
 * Ask Orange: a small genie in the corner of every page that answers anything
 * about Orange. It knows the app's rules and, when signed in, the person's own
 * collaborations. It never sees anyone else's identity.
 */

// Pages where a floating button would get in the way.
const HIDDEN_ON = [/^\/o\//, /^\/chat\//, /^\/onboarding\//, /^\/instagram\//];
const STORE = 'orange-genie-chat';

const SUGGESTIONS = {
  business: ['Where do my collaborations stand?', 'How does the money stay safe?', 'How many revision rounds are free?', 'How do I redeem a customer code?'],
  creator: ['When do I get paid?', 'How is my TrustScore worked out?', 'What is pay per redemption?', 'Do I need to add #ad?'],
  guest: ['How does Orange work?', 'What does Orange charge?', 'Are creators anonymous?', 'What is a barter deal?'],
};

export const GenieMark = ({ size = 28, className = '' }) => (
  <svg width={size} height={size} viewBox="0 0 32 32" fill="none" aria-hidden="true" className={className}>
    {/* lamp */}
    <path d="M5 21.5c0-.8.7-1.5 1.5-1.5h15.2c1.4 0 2.7-.6 3.6-1.6l1.6-1.8c.3-.3.8-.1.8.3 0 3.9-3.1 7.1-7 7.1H11.3l1.2 1.8h4.2c.4 0 .8.4.8.8v.6c0 .4-.4.8-.8.8H9.2c-.4 0-.8-.4-.8-.8v-.6c0-.4.4-.8.8-.8h1l-1.1-1.8H6.5c-.8 0-1.5-.7-1.5-1.5v-1z" fill="currentColor" />
    <path d="M3.2 19.6c-.4-.9.4-1.8 1.3-1.6l2.5.6" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" />
    {/* wisp and sparkles */}
    <path d="M17 17.5c-2.2-1.8-1.4-4.4.6-5.3 2.3-1 2.6-3.6.9-5" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" opacity=".75" />
    <path d="M24 4.5l.7 1.8 1.8.7-1.8.7-.7 1.8-.7-1.8-1.8-.7 1.8-.7.7-1.8z" fill="currentColor" />
    <path d="M27 11l.4 1 1 .4-1 .4-.4 1-.4-1-1-.4 1-.4.4-1z" fill="currentColor" opacity=".8" />
  </svg>
);

// Tiny, safe markdown: **bold**, bullet lines and /page links. No HTML is injected.
const inline = (text, key) => text.split(/(\*\*[^*]+\*\*|\/(?:terms|privacy|refunds|contact)\b)/g).map((part, i) => {
  if (/^\*\*[^*]+\*\*$/.test(part)) return <strong key={`${key}-${i}`} className="font-semibold text-ink">{part.slice(2, -2)}</strong>;
  if (/^\/(terms|privacy|refunds|contact)$/.test(part)) return <a key={`${key}-${i}`} href={part} className="text-orange-700 underline">{part}</a>;
  return part;
});

const Rich = ({ text }) => {
  const blocks = [];
  let list = null;
  text.split('\n').forEach((line, i) => {
    const bullet = line.match(/^\s*(?:[-*•]|\d+\.)\s+(.*)$/);
    if (bullet) {
      if (!list) { list = []; blocks.push(<ul key={`ul-${i}`} className="my-1 list-disc space-y-0.5 pl-5">{list}</ul>); }
      list.push(<li key={i}>{inline(bullet[1], i)}</li>);
    } else {
      list = null;
      if (line.trim()) blocks.push(<p key={i} className="my-1 first:mt-0 last:mb-0">{inline(line.replace(/^#+\s*/, ''), i)}</p>);
    }
  });
  return <>{blocks}</>;
};

const Genie = () => {
  const { user } = useAuth();
  const { pathname } = useLocation();
  const [open, setOpen] = useState(false);
  const [messages, setMessages] = useState(() => {
    try { return JSON.parse(sessionStorage.getItem(STORE)) || []; } catch { return []; }
  });
  const [draft, setDraft] = useState('');
  const [thinking, setThinking] = useState(false);
  const endRef = useRef(null);
  const inputRef = useRef(null);

  useEffect(() => { sessionStorage.setItem(STORE, JSON.stringify(messages.slice(-30))); }, [messages]);
  useEffect(() => { if (open) endRef.current?.scrollIntoView({ block: 'end' }); }, [messages, thinking, open]);
  useEffect(() => { if (open) inputRef.current?.focus(); }, [open]);
  // A different person signing in must not see the last person's chat.
  useEffect(() => { setMessages([]); }, [user?.id]);
  useEffect(() => {
    const onKey = (e) => { if (e.key === 'Escape') setOpen(false); };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, []);

  if (HIDDEN_ON.some((re) => re.test(pathname))) return null;

  const send = async (text) => {
    const q = (text ?? draft).trim();
    if (!q || thinking) return;
    const next = [...messages, { role: 'user', content: q }];
    setMessages(next);
    setDraft('');
    setThinking(true);
    try {
      const { data } = await genieAPI.ask(next.map(({ role, content }) => ({ role, content })).slice(-12), pathname);
      setMessages((m) => [...m, { role: 'assistant', content: data.answer }]);
    } catch (err) {
      const msg = err.response?.status === 429 ? "I need a short break. Ask me again in a few minutes." : getErrorMessage(err, "I couldn't answer just now. Please try again.");
      setMessages((m) => [...m, { role: 'assistant', content: msg, error: true }]);
    } finally {
      setThinking(false);
    }
  };

  const suggestions = SUGGESTIONS[user?.role] || SUGGESTIONS.guest;

  return (
    <>
      {open && (
        <section
          role="dialog"
          aria-label="Ask the Orange genie"
          data-testid="genie-panel"
          className="fixed inset-x-2 bottom-2 z-50 flex max-h-[min(640px,calc(100dvh-1rem))] flex-col overflow-hidden rounded-2xl border border-border bg-[#FFFCF8] shadow-2xl sm:inset-x-auto sm:bottom-24 sm:right-6 sm:w-[380px] sm:max-h-[min(600px,calc(100dvh-8rem))]"
        >
          <header className="flex items-center gap-3 bg-gradient-to-br from-orange-500 to-orange-600 px-4 py-3 text-white">
            <span className="flex h-9 w-9 items-center justify-center rounded-full bg-white/20"><GenieMark size={24} /></span>
            <div className="min-w-0 flex-1">
              <p className="text-sm font-semibold leading-tight">Orange genie</p>
              <p className="text-xs text-white/85">Ask me anything about Orange</p>
            </div>
            {messages.length > 0 && (
              <button onClick={() => setMessages([])} className="rounded-md p-1.5 text-white/85 hover:bg-white/15 hover:text-white" aria-label="Start over" title="Start over" data-testid="genie-reset">
                <RotateCcw className="h-4 w-4" />
              </button>
            )}
            <button onClick={() => setOpen(false)} className="rounded-md p-1.5 text-white/85 hover:bg-white/15 hover:text-white" aria-label="Close" data-testid="genie-close">
              <X className="h-5 w-5" />
            </button>
          </header>

          <div className="min-h-[220px] flex-1 space-y-3 overflow-y-auto px-4 py-4 text-sm leading-relaxed text-ink-700" aria-live="polite">
            {messages.length === 0 && (
              <div>
                <div className="rounded-2xl rounded-tl-sm bg-white p-3 ring-1 ring-border">
                  <p className="font-semibold text-ink">Hi! Your wish is my command. ✨</p>
                  <p className="mt-1">Ask me anything about payments, deals, creators, TrustScore{user ? ' or where your collaborations stand' : ' or how Orange works'}.</p>
                </div>
                <div className="mt-3 flex flex-wrap gap-2">
                  {suggestions.map((s) => (
                    <button key={s} onClick={() => send(s)} className="rounded-full border border-orange-200 bg-orange-50 px-3 py-1.5 text-xs font-medium text-orange-800 hover:bg-orange-100" data-testid="genie-suggestion">
                      {s}
                    </button>
                  ))}
                </div>
              </div>
            )}
            {messages.map((m, i) => (m.role === 'user' ? (
              <div key={i} className="flex justify-end">
                <p className="max-w-[85%] whitespace-pre-wrap rounded-2xl rounded-tr-sm bg-ink px-3 py-2 text-white">{m.content}</p>
              </div>
            ) : (
              <div key={i} className="flex gap-2">
                <span className="mt-0.5 flex h-7 w-7 shrink-0 items-center justify-center rounded-full bg-peach text-orange-700"><GenieMark size={18} /></span>
                <div className={`max-w-[85%] rounded-2xl rounded-tl-sm px-3 py-2 ring-1 ${m.error ? 'bg-brick-50 text-brick-700 ring-brick-100' : 'bg-white ring-border'}`}>
                  <Rich text={m.content} />
                </div>
              </div>
            )))}
            {thinking && (
              <div className="flex gap-2" data-testid="genie-thinking">
                <span className="mt-0.5 flex h-7 w-7 shrink-0 items-center justify-center rounded-full bg-peach text-orange-700"><GenieMark size={18} className="animate-pulse" /></span>
                <div className="flex items-center gap-1 rounded-2xl rounded-tl-sm bg-white px-3 py-3 ring-1 ring-border">
                  {[0, 150, 300].map((d) => <span key={d} className="h-1.5 w-1.5 animate-bounce rounded-full bg-orange-400" style={{ animationDelay: `${d}ms` }} />)}
                </div>
              </div>
            )}
            <div ref={endRef} />
          </div>

          <form onSubmit={(e) => { e.preventDefault(); send(); }} className="flex items-end gap-2 border-t border-border bg-white p-3">
            <textarea
              ref={inputRef}
              rows={1}
              value={draft}
              maxLength={1000}
              onChange={(e) => setDraft(e.target.value)}
              onKeyDown={(e) => { if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); send(); } }}
              placeholder="Ask me anything…"
              aria-label="Your question"
              className="max-h-28 min-h-[40px] flex-1 resize-none rounded-xl border border-border bg-[#FFFCF8] px-3 py-2 text-sm text-ink outline-none placeholder:text-ink-300 focus:border-orange-400 focus:ring-2 focus:ring-orange-100"
              data-testid="genie-input"
            />
            <button type="submit" disabled={!draft.trim() || thinking} aria-label="Send" className="flex h-10 w-10 items-center justify-center rounded-full bg-primary text-ink transition-colors hover:bg-primary-hover disabled:opacity-40" data-testid="genie-send">
              <ArrowUp className="h-5 w-5" />
            </button>
          </form>
          <p className="bg-white px-3 pb-2 text-center text-[11px] text-ink-300">The genie can make mistakes. It never sees other people's private details.</p>
        </section>
      )}

      <button
        onClick={() => setOpen((o) => !o)}
        aria-label={open ? 'Close the genie' : 'Ask me anything'}
        aria-expanded={open}
        data-testid="genie-launcher"
        className={`group fixed bottom-4 right-4 z-50 items-center gap-2 rounded-full bg-gradient-to-br from-orange-500 to-orange-600 py-2.5 pl-2.5 text-white shadow-lg ring-4 ring-white/70 transition-transform hover:scale-[1.03] sm:bottom-6 sm:right-6 ${open ? 'hidden sm:flex sm:pr-2.5' : 'flex pr-2.5 sm:pr-4'}`}
      >
        <span className="flex h-9 w-9 items-center justify-center rounded-full bg-white/20">
          {open ? <X className="h-5 w-5" /> : <GenieMark size={26} />}
        </span>
        {!open && <span className="hidden text-sm font-semibold sm:inline">Ask me anything</span>}
      </button>
    </>
  );
};

export default Genie;
