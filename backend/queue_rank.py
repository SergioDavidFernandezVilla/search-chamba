"""Bounded, process-local memoization. Never retain job text or frozen freshness."""

import json
from collections import OrderedDict
from hashlib import sha256
from threading import Lock
from typing import Any

from backend.history import VERSION
from backend.pipeline.assessment import age_bonus, base_score, priority
from backend.settings import settings

_cache: OrderedDict[Any, Any] = OrderedDict()
_lock = Lock()
_LIMIT = 65536


def queue_rank(score, remote, published, seen, raw, status, now, threshold, revision=None):
    raw = raw or "{}"
    key = (revision, VERSION, sha256(raw.encode()).digest(), status, score, remote, threshold, getattr(settings, "priority_score", 75))
    with _lock:
        cached = _cache.get(key)
        if cached is not None:
            _cache.move_to_end(key)
    if cached is None:
        job = dict(status=status, match_score=score, remote_eligible=remote)
        result = priority(job, json.loads(raw), threshold, now, revision)
        base = None if result["priority"] is None else base_score(score, result["coverage"])
        cached = (base, result["decision"])
        with _lock:
            _cache[key] = cached
            if len(_cache) > _LIMIT:
                _cache.popitem(last=False)
    base, decision = cached
    return (None if base is None else round(base + age_bonus(published, seen, now))), decision
