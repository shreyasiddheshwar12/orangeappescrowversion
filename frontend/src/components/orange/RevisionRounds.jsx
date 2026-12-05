import { RotateCcw } from 'lucide-react';
import { formatINR } from '../../lib/format';

const when = (iso) => (iso ? new Date(iso).toLocaleDateString('en-IN', { day: 'numeric', month: 'short' }) : null);

/** Revision rounds on a collaboration: the rule, a dot per round, and what was asked each time. */
const RevisionRounds = ({ rounds, policy, isCreator }) => {
  const free = policy.freeRounds || 2;
  const max = policy.maxRounds || 5;
  return (
    <section className="surface space-y-3 p-4 text-sm" data-testid="revision-rounds">
      <div className="flex items-center justify-between gap-3">
        <p className="flex items-center gap-2 font-medium text-ink"><RotateCcw className="h-4 w-4 text-primary" />Revision rounds</p>
        <div className="flex items-center gap-1" aria-label={`${rounds.length} of ${max} rounds used`}>
          {Array.from({ length: max }, (_, i) => (
            <span key={i} title={i < free ? 'Free round' : 'Paid round'}
              className={`h-2 w-5 rounded-full ${i < rounds.length ? (i < free ? 'bg-primary' : 'bg-plum-700') : (i < free ? 'bg-orange-100' : 'bg-stone')}`} />
          ))}
        </div>
      </div>
      <p className="text-xs text-muted-foreground">
        {free} rounds of changes are included. After that each round costs {formatINR(policy.fee)}, paid to the creator. {isCreator
          ? 'Getting it right in fewer rounds raises your TrustScore.'
          : 'Creators who deliver in fewer rounds rank higher on Orange.'}
      </p>
      {rounds.length > 0 && (
        <ol className="space-y-2 border-t border-border pt-3">
          {rounds.map((r) => (
            <li key={r.round} className="space-y-0.5">
              <p className="flex items-center justify-between gap-2 text-xs">
                <span className="font-semibold text-ink">Round {r.round}{r.paid ? ` · paid ${formatINR(r.fee)}` : ' · free'}</span>
                <span className="text-muted-foreground">{when(r.requestedAt)}{r.resubmittedAt ? ` → resubmitted ${when(r.resubmittedAt)}` : ' · waiting for the creator'}</span>
              </p>
              <p className="whitespace-pre-line text-ink-500">{r.feedback}</p>
            </li>
          ))}
        </ol>
      )}
    </section>
  );
};

export default RevisionRounds;
