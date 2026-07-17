---
name: product-council
description: >-
  Tezkino product/business decision gate. Use this WHENEVER a decision touches product or business
  surface — monetization, pricing, promo codes, premium/subscription, advertising, referral, payment
  provider (Payme/Click), analytics/tracking, access policy, content policy, growth, or any UX change
  that alters what the product DOES (not how it's built). Convene an internal council of fixed lenses
  (Product, Growth, Finance, Security/Fraud, Architecture, Risk/Legal), produce a trade-off matrix and a
  single recommendation, then STOP and ask the Product Owner to decide via AskUserQuestion — never decide
  these alone. Trigger even when the user doesn't say "council": any time you're about to make a call that
  changes product behavior or how Tezkino makes money, run this first. Do NOT use it for purely technical,
  infra, or reversible engineering choices — those you decide yourself.
---

# Product Council

Tezkino's spine is a funnel, not a file server: Instagram/TikTok reel + promo code → Telegram bot →
access gate (channel-membership / payment / premium) → watch. The Product Owner (PO) owns **what** to
build and **how the product makes money**; you own **how to build it**. This skill enforces that line.

The failure mode it prevents: you quietly pick a monetization rule, a promo-code shape, or a pricing
default because it was the path of least resistance in code — and ship product behavior the PO never
approved. That is exactly what "Do not introduce new product behavior without Product Owner approval"
(Sprint 2.0 direction) forbids. Business decisions are the PO's; your job is to make them **well-posed**:
analyze from every angle, lay out the real trade-offs, recommend, and hand the PO a clean decision.

## When to convene the council

**Convene it** when the decision changes product behavior or economics — the `BUSINESS.md §18` class:

- Monetization model, pricing, unit economics (ad-supported vs. pay-per-film vs. subscription).
- Promo-code domain/shape, redemption rules, code↔film binding.
- Premium / subscription: what it unlocks, price, billing.
- Access policy: channel-membership gate, payment gate, who bypasses gates.
- Payment provider choice (Payme / Click / Telegram Stars) and its economics.
- Advertising model, ad placement, sponsor rules.
- Referral / virality mechanics and rewards.
- Analytics: what user events to track, third-party processors (PostHog/ClickHouse), privacy trade-offs.
- Content policy / lifecycle rules, exclusivity windows, takedown policy.
- Any UX change that alters the funnel or what a user is entitled to.

**Do NOT convene it** — decide yourself, per the standing mission — for choices that are purely technical
and reversible: library/framework picks, refactors, schema shapes that don't encode a business rule, CI,
infra, test strategy, DB abstraction, docs, performance, security *implementation* (the mechanism, once the
policy is set). If unsure which side a decision is on, ask one question: *does this change what the product
does, who gets access, or how money moves?* If yes → council. If no → just build it and note your choice.

Borderline case — a technical decision with a business tail (e.g. "store promo codes in the existing
`numeric_id` column vs. a new `PromoCode` table"). Convene the council, but keep it light: the business
lenses may be one line each. The point is to surface the tail, not to ceremony-gate every commit.

## The council — six lenses + a synthesizer

Analyze the decision through each lens. Each lens asks a different question and can veto or reshape an
option. The value is genuine independent perspectives — so for a **significant** decision, dispatch the
lenses that have a real project agent as **parallel subagents** and reason the rest through inline; for a
**light** decision, do all lenses inline. The mechanism is negotiable; running every lens is not.

| Lens | The question it asks | Project agent |
|------|----------------------|---------------|
| **Product** (CPO) | Does this serve the funnel + the 3 JTBD (find/watch/resume)? Effect on conversion & retention? Does it fit `BUSINESS.md`? | inline / `program-manager` |
| **Growth** | Effect on acquisition, virality, funnel conversion, CAC and retention loops? | inline |
| **Finance** | Revenue model, unit economics, pricing, provider fees (Payme/Click), margin, payback? | inline |
| **Security & Fraud** | Abuse surface — promo-code fraud, account/link sharing, gate bypass, code brute-force? | `security` |
| **Architecture** | Where does it live? Core is **payment-agnostic** (ADR-003 — entitlement at the API layer). Data model, reversibility, tech-debt cost? | `architect` |
| **Risk & Legal** | Licensing, content moderation, privacy/consent, regulatory & operational exposure? | inline |

Then a **Chief Architect** synthesizer reconciles the lenses into ONE trade-off matrix and a single
recommendation. When lenses disagree (e.g. Growth wants frictionless access, Finance wants a hard paywall),
name the tension explicitly — don't average it away. The PO decides the trade-off; you make it legible.

Keep each lens honest: state what would make you *change* the recommendation, and flag any option a lens
considers unacceptable (a real veto, e.g. Legal on unlicensed content) versus merely costly.

## Output format — deliberate, then gate

Present the deliberation in this shape. Lead with the matrix so the PO sees the whole board at a glance.

```
## Decision: <the question in one sentence>

### Trade-off matrix
| Option | Product | Growth | Finance | Security | Architecture | Risk/Legal |
|--------|---------|--------|---------|----------|--------------|------------|
| A. <name> | ... | ... | ... | ... | ... | ... |
| B. <name> | ... | ... | ... | ... | ... | ... |

### Option A — <name>
- **Pros:** ...
- **Cons:** ...
### Option B — <name>
- **Pros:** ...
- **Cons:** ...

### Recommendation: <A / B> — <the reasoning in 1–3 sentences>
### Reversibility: <one-way door | two-way door> · Confidence: <low/med/high>
```

Cite Tezkino specifics — link `BUSINESS.md` sections, ADRs, and `file:line` where relevant. Ground options
in what exists (e.g. "reuse `numeric_id`" vs. "new `PromoCode` table"), not abstractions.

## The PO gate — mandatory stop

After presenting, **STOP and call `AskUserQuestion`.** This is the whole point of the skill: the PO makes
the call, not you. Put your recommended option first and mark it `(Recommended)`; give 2–4 real options
plus the automatic "Other". One question per genuine decision; use multiple questions only when a choice
splits into independent sub-decisions (e.g. *model* and *price* are two questions).

Do **not** proceed to implementation before the PO answers. If the PO defers ("you decide"), you may then
pick the recommended option — record that the PO delegated it. A refusal or silence is not approval; hold.

For the big set of `BUSINESS.md §18` decisions, you may batch related ones, but each still needs an explicit
PO choice — don't fold ten decisions into one yes/no.

## Record the decision — ADR + BUSINESS.md

Once the PO decides, make the decision durable **before** you build:

1. **Write an ADR** using `docs/adr/TEMPLATE.md` (next number after the highest existing `ADR-NNN`).
   Follow the repo's Uzbek section convention: `**Sana:** YYYY-MM-DD · **Holat:** Accepted`, then
   `## Kontekst`, `## Qaror`, `## Oqibatlar`. In Kontekst, record the options considered and who decided;
   in Qaror, the chosen option; in Oqibatlar, the (+)/(−) consequences and what it supersedes. Status is
   `Accepted` once the PO approves (`Proposed` only if you're recording a recommendation still awaiting them).
2. **Update `BUSINESS.md`** — mark the corresponding §18 item resolved and point it at the new ADR, so the
   decision list and the architecture stay in sync.
3. **Confirm the date** — this environment's clock is authoritative; convert "today" to an absolute
   `YYYY-MM-DD` (don't hardcode a stale date). Check the current date from the environment before stamping.

## Then continue

With the ADR written, implement the decision — now it's "how to build," which is yours. Respect the
architecture the decision implies: business rules for entitlement/promo/payment/subscription live at the
**API layer**, never in `core` (ADR-003); `core` stays payment-agnostic. Route the implementation to the
owning agent (`backend`, `streaming`, `telegram`, `devops`) per `docs/ai/agent-matrix.md`.

## Why this exists (don't skip the gate to "be helpful")

The tempting rationalization is: "the PO is busy, the answer is obvious, I'll just pick the sensible default
and move on." Resist it. For business decisions the default is *often* wrong in ways only the PO can see —
they hold market context, licensing deals, and revenue strategy you don't. A well-posed decision the PO
approves in ten seconds is worth far more than a plausible guess you shipped. Your leverage is the quality
of the analysis and the trade-offs, not the speed of the commit.
