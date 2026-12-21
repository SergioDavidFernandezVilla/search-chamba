"""Bounded weighted coverage search. Retrieval scores never certify a requirement."""

import re

VERSION = "8.0"
WEIGHTS = {"mandatory": 4, "preferred": 2, "learnable": 1}


def combinations(texts, requirements, targets, literal, limit, budget, *, width=32):
    """Keep diverse partial selections, with at most 64 shortlisted achievements."""
    rows = [r for r in requirements if r["kind"] in WEIGHTS and r.get("quote_verified")]
    weights = [WEIGHTS[r["kind"]] for r in rows]
    links = {}
    for i, row in enumerate(rows):
        for key in row["evidence_ids"]:
            links.setdefault(key, set()).add(i)
    terms = tuple(dict.fromkeys(targets))
    features = {}
    for key, text in texts.items():
        if not text.strip() or len(text) > budget:
            continue
        hits = frozenset(t for t in terms if literal(text, t))
        linked = frozenset(links.get(key, ()))
        tokens = frozenset(re.findall(r"[\w+#]+", text.casefold()))
        features[key] = linked, hits, tokens

    def weight(ids):
        return sum(weights[i] for i in ids)

    def priority(key):
        linked, hits, _ = features[key]
        return -weight(linked), -len(hits), len(texts[key]), key

    ranked = sorted(features, key=priority)
    reserved = []
    represented = set()
    # One representative for each uncovered requirement before global truncation.
    for i in sorted(range(len(rows)), key=lambda i: (-weights[i], i)):
        if i in represented or len(reserved) == 64:
            continue
        candidate = next((key for key in ranked if i in features[key][0]), None)
        if candidate is not None:
            reserved.append(candidate)
            represented.update(features[candidate][0])
    reserved_set = set(reserved)
    keys = (reserved + [key for key in ranked if key not in reserved_set])[:64]
    finalists = {}
    beam = {(): (frozenset(), frozenset(), 0, 0)}
    for _ in range(min(limit, len(keys))):
        expanded = {}
        for chosen, (covered, keywords, cost, overlap) in beam.items():
            for key in keys:
                if key in chosen:
                    continue
                new_cost = cost + len(texts[key])
                if new_cost > budget:
                    continue
                candidate = tuple(sorted((*chosen, key)))
                if candidate in expanded:
                    continue
                linked, hits, tokens = features[key]
                penalty = overlap
                for other in chosen:
                    previous = features[other][2]
                    if tokens == previous:
                        break
                    penalty += int(2 * len(tokens & previous) > len(tokens | previous))
                else:
                    expanded[candidate] = (covered | linked, keywords | hits, new_cost, penalty)
        if not expanded:
            break

        def rank(selection):
            covered, keywords, cost, overlap = expanded[selection]
            return -weight(covered), -len(keywords), overlap, cost, selection

        beam = {selection: expanded[selection] for selection in sorted(expanded, key=rank)[:width]}
        # A stronger plan can run out of space before weaker plans do.
        for selection in beam:
            covered, keywords, cost, overlap = beam[selection]
            finalists[selection] = (-weight(covered), -len(keywords), -len(selection), overlap, cost, selection)
    return [sorted(selection, key=priority) for selection in sorted(finalists, key=finalists.__getitem__)[:width]]


def potential(report):
    total = report["total"]
    possible = report["possible"]
    return dict(
        version=VERSION,
        profile_ceiling=round(100 * possible / total) if total else None,
        recoverable_points=round(100 * (possible - report["earned"]) / total) if total else None,
        omitted=[row["name"] for row in report["requirements"] if row["state"] == "omitted"],
        unverified=[row["name"] for row in report["requirements"] if row["state"] == "unverified"],
    )
