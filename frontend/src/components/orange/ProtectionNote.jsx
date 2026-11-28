import { ShieldCheck } from 'lucide-react';

/** Tells a brand why paying a creator they can't fully see yet is safe. */
const ProtectionNote = ({ compact = false }) => (
  <div className="rounded-xl border border-sage-400/40 bg-sage-400/10 p-4 text-sm" data-testid="protection-note">
    <p className="flex items-center gap-2 font-semibold"><ShieldCheck className="h-4 w-4" />Your money is protected</p>
    <ul className={`mt-2 space-y-1 text-foreground/80 ${compact ? 'text-xs' : ''}`}>
      <li>• You pay Orange, not the creator. We hold the money.</li>
      <li>• It's released only after the content is live and you approve it.</li>
      <li>• If the creator doesn't deliver, raise a dispute and Orange reviews it for a refund.</li>
      <li>• The creator's name and Instagram are shown to you the moment you pay.</li>
    </ul>
  </div>
);

export default ProtectionNote;
