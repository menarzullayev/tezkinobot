# Tezkino — Blocker Report (Product Owner decisions)

**Date:** 2026-07-17 · **Author:** CTO/Architect (autonomous) · **Status:** awaiting PO

The autonomous engineering backlog is drained: 11 modules build/boot/serve (verified E2E), CI/CD is green,
security findings SEC1–3/SEC7 + audit A–H are fixed, observability (`/livez`, `/readyz`, Prometheus `/metrics`)
and release readiness (CHANGELOG + auto GitHub Release notes, gated deploy) are done. What remains is **not**
engineering — it is a set of decisions only the Product Owner can make. Each one below unblocks a concrete build
thread. Nothing further should be built until the relevant decision lands, because it would be **new product
behavior** (reserved to the PO per Sprint 2.0 direction).

Format per blocker: **what · why blocked · recommended · alternatives · consequences · exact decision needed.**

---

## B1 — Monetization & access model (THE primary blocker)

- **What:** The Marketing → Promo Code → Access Gate → Watch → Monetization funnel. Concretely: the
  `EntitlementService`, `PromoCode` domain, access-gate policy (channel-membership vs. payment vs. premium),
  subscription, referral, and the analytics funnel.
- **Why blocked:** Core is deliberately **payment-agnostic** (ADR-003 — entitlement lives at the API layer).
  None of the above exists yet, by design: they encode business rules the PO must set. Building them now would
  hard-code guesses about how Tezkino makes money and who gets access.
- **Recommended:** Approve the recommendations already written per-item in **`BUSINESS.md §18`** (10 decisions,
  each with options + trade-offs + a recommended default). §18 is the decision surface — this report does not
  duplicate it.
- **Alternatives:** (a) approve §18 as-is; (b) approve with edits; (c) approve a subset now (e.g. channel-membership
  gate first, payment later) so build can start incrementally.
- **Consequences:** Until decided, the platform is a **public catalog with admin management** — no gating, no
  revenue, no promo funnel. The funnel the PO called the product's "spine" cannot exist.
- **Exact decision needed:** Sign off on `BUSINESS.md §18` (all / edited / subset). On sign-off I write the ADRs
  and build the entitlement + promo + gate + analytics layer against them.

## B2 — Deploy target

- **What:** A server (host, user, path) + `DEPLOY_SSH_KEY` secret, set as GitHub repo variables/secrets.
- **Why blocked:** CD is built and **safely gated** (`if: vars.DEPLOY_HOST != ''`) — it is a no-op until a target
  is configured. I cannot provision infrastructure or hold secrets (`Sir yozma`).
- **Recommended:** A single small VPS running `platform/docker-compose.yml` (pulls GHCR images), fronted by the
  existing Cloudflare tunnel. Runbook: `docs/DEPLOYMENT.md`.
- **Alternatives:** Managed container host (Railway/Fly) — simpler ops, higher cost, needs compose translation.
- **Consequences:** Until set, releases publish images to GHCR but nothing auto-deploys; staging/prod is manual.
- **Exact decision needed:** Provide the target + set `DEPLOY_HOST`/`DEPLOY_USER`/`DEPLOY_PATH` vars and the
  `DEPLOY_SSH_KEY` secret (or say "manual deploy only" and I stop here).

## B3 — Catalog content / ingest

- **What:** Real catalog data. An AsilMedia crawler + data snapshots exist in-tree (`scripts/crawl_asilmedia.py`,
  `scripts/build_catalog_index.py`, `data/asilmedia/*.json`) as **pre-existing WIP of unknown provenance**.
- **Why blocked:** I have deliberately **not touched or committed** that WIP (unclear authorship/licensing).
  Without a sanctioned ingest path the catalog is only the demo seed (`scripts/seed_catalog.py`, 6 titles).
- **Recommended:** PO confirms whether the AsilMedia work is ours to finish + is licensing-clean. If yes, I wire it
  into the Admin ingest path with review. If no, define the real content source.
- **Alternatives:** Manual admin entry (works today, doesn't scale); a different licensed catalog source.
- **Consequences:** The cinema is fully functional but effectively empty of real titles until this is resolved.
- **Exact decision needed:** "AsilMedia WIP is ours + licensed — integrate it" **or** name the content source.

## B4 — Visual / UX verification

- **What:** Human eyes on the cinema + admin UIs (design-token fidelity, responsive layout, real-content polish).
- **Why blocked:** I have no browser/screenshot loop — I verified builds, boot, and HTTP responses, not pixels.
- **Recommended:** PO (or a designer) reviews the deployed cinema once B2 lands and files UI deltas; I implement.
- **Alternatives:** Add visual-regression tooling (Playwright screenshots) to CI — infra work I can do without a
  decision if the PO wants it.
- **Consequences:** UI may have visual/interaction gaps that automated gates cannot catch.
- **Exact decision needed:** None strictly — flag if you want the Playwright visual-regression harness built now.

## B5 — Remaining security decisions (SEC4–6)

- **What:** Policy-level security items: prod CORS allowlist finalization, secret-rotation policy, admin-auth
  hardening beyond the single `ADMIN_TOKEN` (e.g. real admin accounts / roles).
- **Why blocked:** These encode operational/product policy (who administers, how secrets rotate) — PO/ops calls,
  not code-only. Code hooks exist; the policy does not.
- **Recommended:** Keep `ADMIN_TOKEN` for launch; schedule real admin accounts + rotation for the sprint after
  monetization. Finalize the prod CORS origin list at deploy time (B2).
- **Alternatives:** Build full admin-RBAC now (delays monetization) vs. defer (accept single-token admin at launch).
- **Consequences:** Launchable as-is for a small trusted admin set; not yet a multi-admin product.
- **Exact decision needed:** Confirm "single ADMIN_TOKEN is acceptable for launch" or prioritize admin-RBAC.

---

## Bottom line

- **Engineering is not the bottleneck.** The one decision that unblocks the most is **B1 → sign off `BUSINESS.md §18`.**
- **B2/B3** unblock *shipping* (a real, deployed, populated cinema).
- **B4/B5** are quality/policy items that can trail the first release.

On any of these decisions I proceed immediately without further questions, per the standing mission.
