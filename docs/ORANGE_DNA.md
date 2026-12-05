# Orange DNA: anonymous creator identity and paid reveal

**Discover anonymously. Collaborate securely. Reveal transparently.**

Creators are known on Orange by an Orange name (for example *Saffyloo* or *Glowrex*), not by their Instagram handle.
Brands discover and judge creators on their performance. A creator's real name and Instagram are shared with a
brand only after that brand's payment is verified on the server **and** the creator agrees.

## Creator flow

1. **Orange DNA** (new, before the existing onboarding, which is unchanged)
   - Pick up to 3 interests (plus an optional custom one) and 1 or 2 personality traits.
   - Pick one of 5 generated names, ask for new ones, or type a name. Availability is checked as you type.
2. Existing onboarding: name, bio, rates, portfolio and Instagram, exactly as before.
3. Dashboard: an Orange DNA card (name, traits, edit, and what a brand sees after a reveal), identity requests,
   and the brands that can see your identity, with how many times they viewed it.

## Naming engine (`backend/orange/dna/naming.py`)

No AI model is needed; the project has no model reserved for this, so the engine is deterministic.
It combines:

- citrus roots: Zest, Peel, Pulp, Tang, Citri, Pom, Juzi, Ora, Clemi, Yuzo
- suffixes by personality: dreamy gives *ella, ora, ina, lune*, bold gives *ra, ka, rex*, and so on
- interest syllables that hint at an interest without naming a franchise: motorsport gives *Vroo, Turbo, Apex*,
  fantasy gives *Lumi, Fae, Pixie*, beauty gives *Glow, Blush, Dewy*

Every candidate is filtered: letters only (no digits), 5 to 11 letters, easy to say (no hard consonant clusters),
no blocked terms (franchises, teams, players, brands, platforms, impersonation, profanity) and nothing that reads like a
business name (ending in *cafe, store, studio, foods*…). The same choices and round always produce the same
names, so it is testable. Typed names follow the same rules with 4 to 16 letters.

## Identity rules

| Rule | How |
|---|---|
| Immutable internal id | `users.id` (UUID from signup) never changes. The Orange name is a separate field. |
| Unique across creators and brands | `orange_identities.usernameLower` has a unique index. A name that matches a brand name (ignoring spaces and punctuation) is also refused. |
| Case-insensitive | Everything is compared lowercased: *Zestella*, *ZESTELLA* and *zestella* are the same name. |
| Not your Instagram | Refused if it equals or contains your connected Instagram username (letters only), or matches anyone else's Instagram username. Handles are never imported. |
| Changes | The first change is free. After that, one change every 30 days. Old names stay reserved so nobody can impersonate you. |
| Taken while picking | The next free candidate is shown instead. A race at claim time returns 409, and the UI loads new names. |

## What brands see before a reveal

Visible: Orange name, niche, interests, location, language, followers, measured engagement, rates and packages,
portfolio, ratings and reviews, completed collaborations, TrustScore.

Hidden: real name, Instagram username and URL, profile photo, email and phone number.
They are never sent before a reveal. They are left out on the server, not hidden in the browser.

Brand-facing places changed to use the Orange name:

- marketplace listing and creator profile (`/api/marketplace/creators`, `/{id}`)
- media kit (`/marketplace/creators/{id}/media-kit`)
- collaboration objects (`receiverName` / `senderName`; Instagram fields are always null now)
- **Growth Assistant shortlist** (it used to send the real name and Instagram handle)
- **coupon codes** (they used to start with the creator's first name, for example SNEHA-AB12. Codes already issued are kept, because they may be printed.)
- My creators, 194R barter tracker, growth report

## Reveal state machine (`backend/orange/dna/reveal.py`)

```
ANONYMOUS ──accept──▶ PAYMENT_PENDING ──payment verified + consent──▶ UNLOCKED
    │                     │      └──payment verified, no consent yet──▶ CREATOR_CONSENT_PENDING
    │ decline             │ creator declines before paying                 │ approve ──▶ UNLOCKED
    ▼                     ▼                                                │ decline, no work yet ──▶ REFUND_PENDING ──▶ REFUNDED
 DECLINED              DECLINED                                            │ decline, work started ──▶ DECLINED
```

- Each change is a conditional update on the current state, so a repeated request or a duplicate webhook can't apply it twice or skip a state. Invalid moves return 409.
- `campaigns.identityUnlocked` is now only ever set by this module and mirrors `UNLOCKED`, so all existing code keeps working.
- The reveal covers that brand and that collaboration only. It is shown inside the collaboration (`GET /api/reveal/campaigns/{id}/identity`). The creator's profile page and media kit stay anonymous to every brand, even after a reveal, and to admins too. Only the creator sees their own profile with their name.
- The creator chooses what a reveal shares: real name, Instagram, photo (`PUT /api/dna/visibility`).

### Payment conditions

- The existing payment layer is reused (Razorpay, or the simulated provider in development). No new integration.
- Unlock happens only in `finalize_verified_payment`, which runs after a server-side check: a signature check plus fetching the payment from Razorpay (`/verify`), or a signed `payment.captured` webhook. A success message from the browser alone unlocks nothing.
- Duplicate webhooks are ignored (existing `razorpay_events` check), and the reveal transition only applies once.
- **Barter change:** barter used to reveal identity when content was approved. Now it follows the same rule as paid work: the barter fee is verified and the creator agrees.

### Cancellation and refunds

| When the creator says no | Result |
|---|---|
| Declines the request | `DECLINED`. Nothing was paid. |
| Declines the reveal before the brand pays | `DECLINED`, and the collaboration is cancelled. Nothing was paid. |
| Declines after payment, before submitting content (status `paid`) | `REFUND_PENDING`, then `REFUNDED`. The collaboration is cancelled and the full payment is refunded through the provider. A `refund` ledger entry is written. |
| Declines after content was submitted | `DECLINED`. The work continues anonymously and there is no refund, because the brand still gets the content it paid for. |

Razorpay may answer a refund with `pending`. The collaboration then stays `REFUND_PENDING` until the `refund.processed`
webhook arrives. If the provider call fails, it stays `REFUND_PENDING`, the error is stored, and an admin can retry with
`POST /api/reveal/campaigns/{id}/retry-refund`. A refund is never requested twice.

## API

| Method | Path | Who |
|---|---|---|
| GET | `/api/dna/options` | anyone |
| GET / PATCH | `/api/dna/me` | signed in |
| POST | `/api/dna/suggestions` `{interests, personality, customInterest, round}` | signed in, rate limited |
| GET | `/api/dna/availability?username=` | signed in, rate limited |
| POST | `/api/dna/claim` `{username, interests, personality, customInterest}` | signed in, rate limited |
| PUT | `/api/dna/visibility` | signed in |
| PATCH | `/api/campaigns/{id}/respond?action=accept&revealConsent=true` | creator (consent is optional) |
| GET | `/api/reveal/campaigns/{id}` | either party (404 for anyone else) |
| POST | `/api/reveal/campaigns/{id}/decision` `{decision: approve or decline}` | creator only |
| GET | `/api/reveal/campaigns/{id}/identity` | the brand on that collaboration only, after `UNLOCKED`. Every view is logged. |
| GET | `/api/reveal/requests`, `/api/reveal/access-log` | creator |
| POST | `/api/reveal/campaigns/{id}/retry-refund` | admin |

Reveal endpoints answer 404 for a collaboration you aren't part of, so ids can't be probed. They are limited to 30 requests a minute per IP. The DNA endpoints are limited to 60 a minute.

## Data and migrations

New collections:

- `orange_identities`: `userId` (unique), `username`, `usernameLower` (unique), `interests`, `customInterest`, `personality`,
  `visibility`, `previousUsernames[Lower]`, `usernameChangedAt`
- `identity_reveal_audit`: `campaignId`, `brandUserId`, `creatorUserId`, `event`, `fromState`, `toState`, `actorUserId`, `actorRole`, `meta`, `at`

New fields:

- `campaigns`: `revealState`, `revealConsent`, `revealConsentAt`, `revealedAt`, `revealRefundId`, `revealRefundAmount`, `creatorOrangeName`
- `users`, `creator_profiles`, `brand_profiles`: `orangeUsername` (a display copy)

Indexes are created on startup. Nothing is deleted or rewritten. On startup, `migrate_legacy` gives every older collaboration a `revealState`. Before Orange DNA, payment alone
unlocked identity and the creator was never asked. Those collaborations are locked again: the old value is kept in
`legacyIdentityUnlocked`, and paid ones move to `CREATOR_CONSENT_PENDING`, so the creator decides. There's no refund
for finished work. The migration is safe to run more than once. Collaborations created before this change have no
`revealState`. Their state is worked out when read: already unlocked stays `UNLOCKED`, paid but not unlocked becomes
`CREATOR_CONSENT_PENDING`, and so on. Existing creators without an Orange name still appear as "Food creator" and get a
"Create my Orange DNA" card on their dashboard.

## Tests

- `backend/test_orange_dna.py`: 21 tests. They cover generation, uniqueness, case-insensitive matching, Instagram
  matching, the change policy, leak checks on every brand-facing response, the reveal needing payment and consent,
  forged payments, consent after payment, decline with refund (and repeating it), decline before payment, decline
  after work started, cross-brand access, visibility, invalid transitions, duplicate webhooks, the refund webhook,
  a refund failing and being retried, and rate limits.
- `frontend/src/lib/__tests__/dna.test.js`: selection caps, name format, and the creator's reveal step.
- CI runs both.

## Outside dependencies

- **Razorpay live keys and `RAZORPAY_WEBHOOK_SECRET`:** live refunds and the `refund.processed` webhook need these. Add `refund.processed` to the webhook events in the Razorpay dashboard.
- **Meta / Instagram:** no new permissions. The Instagram match check uses the username already stored by the existing OAuth connection.
- **Notifications:** Orange has no email or push yet. Creators see reveal requests on their dashboard ("Needs you" and Identity requests). Email or WhatsApp alerts can use `identity_reveal_audit` events later.
- **Timeouts:** a request waiting on creator consent doesn't expire on its own yet. An admin can refund by hand. An automatic expiry, for example 72 hours then a refund, is a sensible next step.
