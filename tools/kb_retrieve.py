#!/usr/bin/env python3
"""BM25 retrieval over the extracted ENI Tutor knowledge base.

Faithful Python port of the retrieval code that shipped inside the tutor's
index.html (window.ENI.retrieve / formatContext), reading kb_data.json which
already carries the prebuilt index, chunk lengths and avgdl.

CLI:
  python3 tools/kb_retrieve.py "query" [-k 6] [--per-doc 3] [--json] [--full]
  python3 tools/kb_retrieve.py --docs
"""
import argparse
import json
import math
import re
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
KB_DATA_PATH = ROOT / "distilled" / "tutor" / "kb_data.json"

STOP = set("""a an the and or but if then than that this these those is are was were be been being of in on at to
for from by with without as it its you your yours i me my we our us they them their he she his her do does did
doing done not no nor so such can could will would shall should may might must have has had having there here when
where why how what which who whom whose all any both each few more most other some only own same too very just don
now also into over under again further once""".split())

TYPE_BOOST = {"curriculum": 1.15, "interview": 1.1, "labs": 1.1, "quickref": 1.05,
              "technical": 1.0, "article": 1.0, "opinion": 0.9, "site": 0.8}

TYPE_HINTS = [
    ("labs", ["lab", "labs", "exercise", "exercises", "practice", "drill", "hands-on", "checkpoint"]),
    ("interview", ["interview", "assess", "assessment", "evaluate", "score", "intake", "place me", "tier"]),
    ("curriculum", ["curriculum", "syllabus", "tier 1", "tier 2", "tier 3", "tier 4", "tier 5", "outline", "module"]),
    ("quickref", ["quick reference", "cheat sheet", "cheatsheet", "asr", "one-liner", "tl;dr", "summary table"]),
]

_data = None


def data():
    global _data
    if _data is None:
        _data = json.loads(KB_DATA_PATH.read_text(encoding="utf-8"))
    return _data


def tokenize(s):
    if not s:
        return []
    out = []
    parts = re.split(r"\s+", re.sub(r"[^a-z0-9+#.\-]+", " ", str(s).lower()))
    for t in parts:
        t = re.sub(r"^[.\-+#]+|[.\-+#]+$", "", t)
        if len(t) < 2 or t in STOP:
            continue
        if (len(t) > 3 and t.endswith("s") and t[-2] != "s"
                and t not in ("as", "is", "was", "has", "its", "this")):
            t = t[:-1]
        out.append(t)
    return out


def type_boost_for(query):
    q = " " + str(query).lower() + " "
    boosts = {}
    for typ, terms in TYPE_HINTS:
        if any(t in q for t in terms):
            boosts[typ] = boosts.get(typ, 0) + 0.18
    return boosts


def recency_boost(date_str):
    if not date_str:
        return 0.0
    try:
        # JS Date.parse: accepts ISO-like
        t = time.mktime(time.strptime(date_str[:19], "%Y-%m-%dT%H:%M:%S"))
    except Exception:
        try:
            t = time.mktime(time.strptime(date_str[:10], "%Y-%m-%d"))
        except Exception:
            return 0.0
    days = (time.time() - t) / 86400.0
    if days < 0:
        return 0.08
    return max(0.0, 0.06 - days / 20000.0)


def retrieve(query, k=6, per_doc=3, diversify=True, min_score=None, include_text=True):
    D = data()
    index, clen, chunks = D["index"], D["clen"], D["chunks"]
    N = len(chunks)
    avgdl = D.get("avgdl") or 1
    toks = tokenize(query)
    if not toks:
        return []

    k1, b = 1.5, 0.75
    scores = [0.0] * N
    for term in toks:
        post = index.get(term)
        if not post:
            continue
        df = len(post)
        idf = math.log(1 + (N - df + 0.5) / (df + 0.5))
        for ci, tf in post:
            dl = clen[ci] or 1
            norm = tf * (k1 + 1) / (tf + k1 * (1 - b + b * (dl / avgdl)))
            scores[ci] += idf * norm * (1 + 0.35 * (1 if len(toks) > 1 else 0))

    # phrase bonus: contiguous 3-grams from the query
    q_clean = " ".join(re.sub(r"[^a-z0-9 ]+", " ", str(query).lower()).split())
    q_words = q_clean.split(" ")
    ngrams = [" ".join(q_words[i:i + 3]) for i in range(0, len(q_words) - 2)]
    tboosts = type_boost_for(query)
    doc_meta = {d["id"]: d for d in D["docs"]}

    scored = []
    for i in range(N):
        if scores[i] <= 0:
            continue
        c = chunks[i]
        s = scores[i]
        if ngrams:
            low = c["text"].lower()
            if any(g in low for g in ngrams):
                s += 2.2
        dmeta = doc_meta.get(c["doc"], {})
        s *= (TYPE_BOOST.get(dmeta.get("type"), 1) * (1 + tboosts.get(dmeta.get("type"), 0)))
        s += recency_boost(c.get("date"))
        scored.append((s, c))

    scored.sort(key=lambda x: x[0], reverse=True)

    if diversify:
        counts, picked = {}, []
        for s, c in scored:
            if len(picked) >= k * 3:
                break
            did = c["doc"]
            counts[did] = counts.get(did, 0) + 1
            if counts[did] > per_doc:
                continue
            picked.append((s, c))
        scored = picked

    out = []
    for s, ch in scored:
        if len(out) >= k:
            break
        if min_score is not None and s < min_score:
            break
        out.append({
            "chunkId": ch["id"], "docId": ch["doc"], "score": round(s, 3),
            "title": ch["title"], "heading": ch.get("heading"), "url": ch.get("url"),
            "date": ch.get("date"), "category": ch.get("category"),
            "path": doc_meta.get(ch["doc"], {}).get("path", ""),
            "preview": re.sub(r"\s+", " ", ch["text"][:260]),
            "text": ch["text"] if include_text else "",
        })
    return out


def format_context(chunks, max_chars=12000):
    """Same shape the tutor app used to inject retrieved chunks into the system prompt."""
    if not chunks:
        return ""
    lines = [
        "=== REFERENCE MATERIAL (ENI Tutor KB — retrieved for this turn) ===",
        "Cite chunk ids in square brackets right after the claim they support, e.g. [KB-0042].",
        "If the answer is not here, say so and answer from your own knowledge. Never invent a chunk id.",
    ]
    used = 0
    for c in chunks:
        body = c.get("text") or c.get("preview") or ""
        block = (f"[{c['chunkId']}] SOURCE: \"{c['title']}\""
                 + (f" — SECTION: {c['heading']}" if c.get("heading") and c.get("heading") != c["title"] else "")
                 + "\n" + (f"URL: {c['url']}" if c.get("url") else f"KB FILE: {c['path']}")
                 + (f" — {c['date']}" if c.get("date") else "")
                 + "\n" + body + "\n")
        if used + len(block) > max_chars:
            room = max_chars - used
            if room > 400:
                lines.append(block[:room] + "\n[...chunk truncated for length...]")
            break
        used += len(block)
        lines.append(block)
    lines.append("=== END REFERENCE MATERIAL ===")
    return "\n".join(lines)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("query", nargs="?")
    ap.add_argument("-k", type=int, default=6)
    ap.add_argument("--per-doc", type=int, default=3)
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--full", action="store_true", help="print chunk full text instead of preview")
    ap.add_argument("--docs", action="store_true", help="list the library index")
    a = ap.parse_args()
    if a.docs:
        D = data()
        print(f"generated={D.get('generated')} docs={len(D['docs'])} chunks={len(D['chunks'])}")
        for d in D["docs"]:
            print(f"{d['id']}\t{d.get('type') or d.get('category')}\t{d['words']}w\t{d['title']}")
        return
    if not a.query:
        ap.error("query required (or --docs)")
    hits = retrieve(a.query, k=a.k, per_doc=a.per_doc)
    if a.json:
        print(json.dumps(hits, ensure_ascii=False, indent=1))
        return
    for h in hits:
        print(f"[{h['chunkId']}] {h['score']:.3f}  {h['title']} — {h['heading']}")
        print("   ", (h["text"] if a.full else h["preview"]).replace("\n", " ")[:800 if a.full else 260])
        print()


if __name__ == "__main__":
    main()
