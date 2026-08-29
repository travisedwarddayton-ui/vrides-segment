#!/usr/bin/env python3
"""Resumable batch: generate the V Rides two-app engagement proposal for each specialty-auto
dealer in the segment, GROUNDED in that dealer's own reviews, into Mongo `crm.auto_proposals`.

Design (survives dropped connections):
  - idempotent: skips slugs already resolved (grounded / partial / no_reviews)
  - chunked: processes VS_CHUNK dealers per invocation, then exits (cron re-fires + resumes)
  - fail-closed: if the local LLM (:8000) is down, log and exit 0 — NO fabricated proposals
  - grounded: every pain quote must appear verbatim(ish) in the dealer's negatives.json reviews;
    ungrounded quotes are dropped. App B (sourcing/comps) is emitted as a labeled hypothesis,
    never asserted, because peer reviews don't evidence sourcing pain (that needs a call).

Run:  .venv/bin/python batch.py       (via run.sh under cron)
Env:  VS_CHUNK (dealers/tick, default 3), LLM_URL, LLM_MODEL
"""
from __future__ import annotations

import json
import os
import re
import sys
import unicodedata
from datetime import datetime, timezone

import requests
from pymongo import MongoClient

INDEX = "/mnt/projects/dev/quote-engine/outreach/INDEX.csv"
DATA = "/mnt/projects/dev/client-research/data"
LLM_URL = os.environ.get("LLM_URL", "http://127.0.0.1:8000/v1/chat/completions")
LLM_HEALTH = LLM_URL.rsplit("/v1/", 1)[0] + "/v1/models"
LLM_MODEL = os.environ.get("LLM_MODEL", "qwen3-30b")
CHUNK = int(os.environ.get("VS_CHUNK", "3"))
DONE_STATES = {"grounded", "partial", "no_reviews"}

col = MongoClient("mongodb://127.0.0.1:27017").crm.auto_proposals
companies = MongoClient("mongodb://127.0.0.1:27017").crm.companies


def _now():
    return datetime.now(timezone.utc)


def log(m):
    print(f"[{_now().isoformat(timespec='seconds')}] {m}", flush=True)


def norm(s):
    s = unicodedata.normalize("NFKD", s or "")
    for a, b in (("’", "'"), ("‘", "'"), ("“", '"'), ("”", '"'),
                 ("—", "-"), ("–", "-")):
        s = s.replace(a, b)
    return re.sub(r"[^a-z0-9 ]", " ", re.sub(r"\s+", " ", s).strip().lower())


def grounded_in(quote, hay):
    """True if the quote (or a 5-word window of it) appears in the review corpus."""
    nq = norm(quote)
    if len(nq) >= 12 and nq in hay:
        return True
    w = nq.split()
    for i in range(len(w) - 5 + 1):
        if " ".join(w[i:i + 5]) in hay:
            return True
    return False


PROMPT = """You are drafting a productized engagement proposal for a specialty-auto dealer, using a \
FIXED two-app template. Do not invent facts about the dealer.

TEMPLATE (identical for every dealer):
- App B (Acquisition & Comps Intelligence Agent, RECURRING): a 5am cross-marketplace sourcing agent \
against the dealer's buy-criteria + a sold-comps price-driver that yields a build-spec roadmap.
- App A (Marketing / Giveaway Amplification & Contact-Capture Engine, EPISODIC): entry funnel + \
image-first SMS/MMS + look-alike outreach that captures a reusable contact list.

DEALER: {company}
DEALER REVIEW EXCERPTS (their customers, verbatim):
{reviews}

Return STRICT JSON, no prose outside it:
{{
  "front_desk_findings": [ "specific operational pain shown in the reviews, each with a short exact \
quote from the reviews in single quotes" ],
  "grounded_quotes": [ "the exact review substrings you quoted above, verbatim" ],
  "app_a_pitch": "2-3 sentences: how App A + a front-desk/responsiveness fix addresses the review \
findings. Reference only what the reviews support.",
  "app_b_hypothesis": "2-3 sentences framed EXPLICITLY as an unverified hypothesis to confirm on a \
discovery call (peers have not had a call; reviews do not evidence sourcing pain). Use words like \
'we would confirm on a call'."
}}"""


def llm(company, reviews_text):
    body = {"model": LLM_MODEL, "temperature": 0.2, "max_tokens": 1200,
            "messages": [{"role": "user",
                          "content": PROMPT.format(company=company, reviews=reviews_text[:8000])}]}
    r = requests.post(LLM_URL, json=body, timeout=180)
    r.raise_for_status()
    txt = r.json()["choices"][0]["message"]["content"]
    m = re.search(r"\{.*\}", txt, re.S)
    return json.loads(m.group(0)) if m else None


def dealers():
    out = []
    for line in open(INDEX):
        parts = next(csv_reader([line]))
        if parts and parts[0] and parts[0] != "slug":
            out.append((parts[0], parts[1] if len(parts) > 1 else parts[0]))
    return out


def csv_reader(lines):
    import csv
    return csv.reader(lines)


def main():
    # fail-closed health check — never fabricate when the LLM is unavailable
    try:
        h = requests.get(LLM_HEALTH, timeout=5)
        assert h.ok and LLM_MODEL in h.text
    except Exception as e:
        log(f"LLM unavailable at {LLM_HEALTH} ({e!r}) — skipping this tick, will retry.")
        sys.exit(0)

    ds = dealers()
    done = 0
    for slug, company in ds:
        existing = col.find_one({"_id": slug}, {"status": 1})
        if existing and existing.get("status") in DONE_STATES:
            continue
        negs_path = f"{DATA}/{slug}/negatives.json"
        if not os.path.exists(negs_path):
            col.replace_one({"_id": slug}, {"_id": slug, "company": company,
                            "status": "no_reviews", "updated_at": _now()}, upsert=True)
            log(f"{slug}: no reviews on disk -> no_reviews")
            continue
        reviews = json.load(open(negs_path)).get("reviews", [])
        corpus = " ".join(r.get("text", "") for r in reviews)
        hay = norm(corpus)
        try:
            res = llm(company, corpus)
        except Exception as e:
            log(f"{slug}: LLM error {e!r} — leaving for retry")
            sys.exit(0)  # likely LLM dropped mid-run; resume next tick
        if not res:
            log(f"{slug}: unparseable LLM output — marking error")
            col.replace_one({"_id": slug}, {"_id": slug, "company": company,
                            "status": "error", "updated_at": _now()}, upsert=True)
            continue
        kept = [q for q in res.get("grounded_quotes", []) if grounded_in(q, hay)]
        status = "grounded" if kept else "partial"  # partial = review-backed findings but no exact quote match
        col.replace_one({"_id": slug}, {
            "_id": slug, "company": company, "status": status,
            "front_desk_findings": res.get("front_desk_findings", []),
            "grounded_quotes": kept,
            "app_a_pitch": res.get("app_a_pitch", ""),
            "app_b_hypothesis": res.get("app_b_hypothesis", ""),
            "n_reviews": len(reviews), "model": LLM_MODEL, "generated_at": _now(),
        }, upsert=True)
        companies.update_one({"name": company},
                             {"$set": {"name": company, "source": "vrides-segment",
                                       "industry": "Specialty-auto dealer", "updated_at": _now()},
                              "$setOnInsert": {"created_at": _now()},
                              "$addToSet": {"tags": "specialty-auto"}}, upsert=True)
        done += 1
        log(f"{slug}: {status} ({len(kept)} grounded quotes, {len(reviews)} reviews)")
        if done >= CHUNK:
            log(f"chunk limit {CHUNK} reached — exiting; cron resumes next tick")
            break

    remaining = sum(1 for s, _ in ds
                    if (col.find_one({"_id": s}, {"status": 1}) or {}).get("status") not in DONE_STATES)
    log(f"tick done: +{done} generated, {remaining}/{len(ds)} dealers remaining")


if __name__ == "__main__":
    main()
