# Tezkino — Blocker Report (Product Owner decisions)

**Date:** 2026-07-17 (rev. 2) · **Author:** CTO/Architect (autonomous) · **Status:** awaiting PO

The autonomous engineering backlog is drained. Since rev. 1 the **free-tier funnel mechanism is now built,
adversarially reviewed, and committed** via the `/product-council` gate: ADR-010 (Hybrid model) + ADR-011
(per-title access) → `PromoCode` domain (attribution) → `EntitlementService` + `FreePublic`/`ChannelMembership`
gates → admin access-policy write path → verified mini-app `initData` viewer identity. Security along the way:
SEC9 (login-code race), SEC10 (public catalog `telegram_file_id` leak). 111 tests green, zero behavior change
(every title defaults `FREE_PUBLIC`; the machine is **built but inert**).

What remains is **not engineering** — it is decisions only the Product Owner can make, plus deploy/ops config.
Building past them would be **new product behavior** (reserved to the PO; and the PO built the `/product-council`
gate precisely to prevent unilateral business calls). Each below unblocks a concrete thread.

Format per blocker: **what · why blocked · recommended · alternatives · consequences · exact decision needed.**

---

## B1 — Remaining monetization decisions + funnel activation (THE primary blocker)

- **What:** The mechanism exists; four things remain. **(a) Activation:** which Telegram channel
  (`ENTITLEMENT_CHANNEL_ID`) and which titles get classified `CHANNEL_GATED` vs `FREE_PUBLIC`. **(b) Payment
  provider** (§18.7, Payme/Click/Stars) — unblocks the `PAY_PER_FILM` + Premium stubs. **(c) Premium** price +
  exact bundle (§18.4). **(d) Analytics/referral/UX/legal** (§18.5/6/8/9).
- **Why blocked:** These are monetization, pricing, and access-policy calls — business, not technical. `core`
  stays payment-agnostic (ADR-003); the paid gates are deliberate deny-stubs awaiting the provider + pricing.
- **Recommended:** Run the `/product-council` on each in order of leverage: **activation first** (makes the
  built funnel real), then **payment provider** (unblocks both paid branches at once), then Premium pricing,
  then analytics/referral/UX/legal. Per-item options + recommended defaults are in **`BUSINESS.md §18`**.
- **Alternatives:** (a) activate the channel gate now on a chosen channel + a few pilot titles, defer payment;
  (b) settle payment + Premium first for revenue; (c) approve `§18` as a batch and I build straight through.
- **Consequences:** Until decided, the platform is a **public catalog + a ready-but-inert gate** — no live
  gating, no revenue, no promo-driven funnel. The "spine" is wired but switched off.
- **Exact decision needed:** Pick the next `/product-council` topic (or approve `§18` as a batch). Each decision
  → ADR → I build the corresponding layer against it, same reviewed pipeline as PromoCode/EntitlementService.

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
