# V Rides → specialty-auto segment: productized two-app template

**Thesis (Travis):** V Rides needs the two apps; peers in the same segment (classic-car /
restomod / exotic dealer-builders) need them too. So productize the V Rides engagement into a
repeatable SKU and run it across the segment — grounded per dealer, not assumed.

## The two apps (the fixed SKU shell — same for every dealer)
Sourced from the V Rides proposal (`/mnt/projects/dev/vridesgarage/research/vridesgarage_proposal.md`):

- **App B — Acquisition & Comps Intelligence Agent** → *the RECURRING product (the floor).*
  - 5 a.m. cross-marketplace sourcing agent (FB Marketplace / Craigslist / OfferUp / eBay / IG)
    against the dealer's own buy-criteria; daily text digest with direct links.
  - Sold-comps price-driver: tracks sold prices + extracts price-driving features (incl. from
    photos) → build-spec roadmap ("LT4 vs LS delta"). Reuses **hotrod-aggregator** sourcing infra.
  - Sells as a monthly retainer — the thing that pays the bills at 1–10/mo.
- **App A — Marketing / Giveaway Amplification & Contact-Capture Engine** → *the EPISODIC anchor.*
  - Entry funnel + landing → captured contact list; image-first SMS/MMS; look-alike outreach.
  - Higher-ticket, campaign-based, not monthly. Upsell on top of App B.

## Data vs. logic (the anti-overfitting contract)
The SKU (two apps, phases, deliverables) is **fixed code**. Everything dealer-specific is **data**:
- buy-criteria keywords (per dealer), historical sale/cost data, brand assets, sources → App B config
- grounded pain quotes pulled from that dealer's own reviews → the personalized proposal filling

## Grounding discipline (why "assume" becomes "verify")
Per-dealer, the proposal must quote **real evidence from that dealer's `negatives.json` reviews**
(client-research corpus). The batch **refuses to ship an ungrounded proposal** — same gate as
`quote-engine/finalize_batch.py`. That gate IS the test of Travis's assumption: a dealer whose
reviews can't ground the pitch is flagged, not force-fit.

**Honest limitation:** reviews mostly evidence the *service/front-desk/responsiveness* pain (which
grounds App A's contact-capture + the front-desk angle). They rarely evidence *inventory-sourcing*
pain — that came from the V Rides discovery **call**, which peers haven't had. So for App B the batch
emits a **labeled hypothesis to confirm on a call**, never a grounded assertion. No green theater.

## Durability
Runs as a resumable, flock-guarded cron (`run.sh`) writing progress to Mongo `crm.auto_proposals`.
Idempotent (skips done slugs), chunked per tick, **fail-closed if the local LLM is down**. Survives
dropped connections: each tick resumes where the last left off.

## Segment list
`/mnt/projects/dev/quote-engine/outreach/INDEX.csv` — 50 dealers (48 with review grounding).
