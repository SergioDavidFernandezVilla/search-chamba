"""Per-attempt metadata only. Never store message text, headers or exception details."""

import json
import logging
import sqlite3
from contextlib import contextmanager
from contextvars import ContextVar
from hashlib import sha256
from math import ceil

from backend.history import VERSION

_scope = ContextVar("ai_usage", default=None)


@contextmanager
def measure(db, job_id, purpose="production"):
    token = _scope.set((db, job_id, purpose, {}))
    try:
        yield
    finally:
        _scope.reset(token)


def fingerprint(text):
    return sha256(text.encode()).hexdigest()[:16]


def tokens(value):
    return value if type(value) is int and 0 <= value < 2**63 else None


def usage(data, cfg):
    info = data.get("usage")
    info = info if isinstance(info, dict) else {}
    incoming = tokens(info.get("prompt_tokens"))
    outgoing = tokens(info.get("completion_tokens"))
    details = info.get("prompt_tokens_details")
    cached = tokens(info.get("prompt_cache_hit_tokens", details.get("cached_tokens") if isinstance(details, dict) else None))
    price = cfg.llm_input_usd_per_million
    output = cfg.llm_output_usd_per_million
    hit = cfg.llm_cached_usd_per_million
    cost = None
    if None not in (incoming, outgoing, price, output) and (cached or 0) <= incoming:
        discount = (cached or 0) * (price - hit) if hit is not None else 0
        cost = (incoming * price + outgoing * output - discount) / 1_000_000
    return incoming, outgoing, cached, cost


class BudgetError(ValueError):
    pass


def reserve(cfg):
    rates = (cfg.llm_input_usd_per_million, cfg.llm_output_usd_per_million)
    if not cfg.llm_max_input_tokens or not all(rates):
        return None
    maximum = max(rates[0], cfg.llm_cached_usd_per_million or 0)
    return ceil(cfg.llm_max_input_tokens * maximum + cfg.llm_max_tokens * rates[1]) / 1_000_000


def spending(db, cfg):
    totals = {}
    for key, since, limit in (("daily", "start of day", cfg.llm_daily_usd), ("monthly", "start of month", cfg.llm_monthly_usd)):
        cost, held, unknown = db.execute(
            """SELECT coalesce(sum(estimated_usd),0),
            coalesce(sum(CASE WHEN estimated_usd IS NULL THEN reserved_usd END),0),
            count(CASE WHEN estimated_usd IS NULL AND reserved_usd IS NULL THEN 1 END)
            FROM ai_calls WHERE created_at>=datetime('now',?)""",
            (since,),
        ).fetchone()
        totals[key] = dict(limit=limit, spent=cost, held=held, unknown=unknown)
    return totals


def authorize(cfg, operation, version, attempt, body):
    if cfg.llm_daily_usd is None and cfg.llm_monthly_usd is None:
        return None
    scope = _scope.get()
    amount = reserve(cfg)
    if not scope or not amount:
        raise BudgetError("Configura tarifas y límite de entrada para usar presupuestos.")
    db, job_id, purpose, _ = scope
    if db.in_transaction or len(json.dumps(body, ensure_ascii=False).encode()) + 256 > cfg.llm_max_input_tokens:
        raise BudgetError("No se puede reservar esta solicitud. Revisa el límite de entrada.")
    with db:
        db.execute("BEGIN IMMEDIATE")
        for period in spending(db, cfg).values():
            if period["limit"] is not None and (period["unknown"] or period["spent"] + period["held"] + amount > period["limit"] + 1e-12):
                raise BudgetError("Presupuesto insuficiente o consumo sin precio en el periodo.")
        return db.execute(
            """INSERT INTO ai_calls(job_id,operation,purpose,provider,model,prompt_version,
            algorithm,attempt,latency_ms,outcome,reserved_usd) VALUES(?,?,?,?,?,?,?,?,0,'pending',?)""",
            (job_id, operation, purpose, cfg.llm_base_url.host, cfg.llm_model, version, VERSION, attempt, amount),
        ).lastrowid


def cache_key(cfg, url, body):
    scope = _scope.get()
    if not scope or scope[2] != "production" or not cfg.score_cache_days:
        return None
    return sha256(json.dumps([VERSION, url, body], sort_keys=True).encode()).hexdigest()


def cached(key, cfg, schema):
    if not key:
        return None
    db, _, _, state = _scope.get()
    row = db.execute(
        """SELECT response,model FROM score_cache WHERE cache_key=?
        AND created_at>datetime('now',?)""",
        (key, f"-{cfg.score_cache_days} days"),
    ).fetchone()
    if not row:
        return None
    try:
        result = schema.model_validate_json(row[0])
    except ValueError:
        return None
    state.clear()
    owned = not db.in_transaction
    db.execute("UPDATE score_cache SET hits=hits+1 WHERE cache_key=?", (key,))
    if owned:
        db.commit()
    return result, row[1]


def mark_score(result, job, cfg, raw_response):
    scope = _scope.get()
    if not scope or scope[2] == "evaluation":
        return
    db, _, _, state = scope
    if not state.get("call"):
        return
    from backend.pipeline.assessment import priority

    candidate = dict(job, match_score=result.match_score, remote_eligible=result.remote_eligible)
    valid = priority(candidate, result.record(), cfg.min_match_score)["decision"] == "clear"
    owned = not db.in_transaction
    db.execute("UPDATE ai_calls SET opportunity=? WHERE id=?", (int(valid), state["call"]))
    if state.get("cache") and result.requirements:
        db.execute("DELETE FROM score_cache WHERE created_at<=datetime('now',?)", (f"-{cfg.score_cache_days} days",))
        db.execute(
            "INSERT OR REPLACE INTO score_cache(cache_key,response,model) VALUES(?,?,?)", (state["cache"], raw_response, state["model"])
        )
    if owned:
        db.commit()


def summary(db, cfg):
    total, unknown, n = db.execute("""SELECT sum(estimated_usd), count(*)-count(estimated_usd),
        count(DISTINCT CASE WHEN opportunity=1 THEN job_id END)
        FROM ai_calls WHERE operation='Score' AND purpose!='evaluation'""").fetchone()
    attempts, successful = db.execute("""SELECT count(*),count(opportunity) FROM ai_calls
        WHERE operation='Score' AND purpose!='evaluation'""").fetchone()
    return dict(
        attempts=attempts,
        successful=successful,
        priced_usd=total,
        budgets=spending(db, cfg),
        opportunities=n,
        unknown=unknown,
        cost_per_opportunity=total / n if n and not unknown else None,
        hits=db.execute("SELECT coalesce(sum(hits),0) FROM score_cache").fetchone()[0],
    )


def record(cfg, operation, version, attempt, elapsed, outcome, status, data, reservation=None, cache=None):
    scope = _scope.get()
    if scope is None:
        return
    db, job_id, purpose, state = scope
    state.clear()
    model = data.get("model")
    values = (
        job_id,
        operation,
        purpose,
        cfg.llm_base_url.host,
        cfg.llm_model,
        model[:128] if isinstance(model, str) else None,
        version,
        VERSION,
        attempt,
        round(elapsed * 1000),
        outcome,
        status,
        *usage(data, cfg),
    )
    owned = False
    try:
        owned = not db.in_transaction
        if reservation is not None:
            db.execute(
                """UPDATE ai_calls SET resolved_model=?,latency_ms=?,outcome=?,http_status=?,
                input_tokens=?,output_tokens=?,cached_tokens=?,estimated_usd=? WHERE id=?""",
                (values[5], *values[9:], reservation),
            )
            call = reservation
        else:
            call = db.execute(
                """INSERT INTO ai_calls(job_id,operation,purpose,provider,model,resolved_model,
                prompt_version,algorithm,attempt,latency_ms,outcome,http_status,input_tokens,output_tokens,
                cached_tokens,estimated_usd) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                values,
            ).lastrowid
        state.update(call=call, cache=cache, model=values[5])
        if owned:
            db.commit()
    except sqlite3.Error:
        if owned:
            db.rollback()
        logging.warning("No se pudo registrar el consumo de IA")


def report(db):
    return [
        dict(row)
        for row in db.execute("""SELECT purpose,provider,model,resolved_model,operation,
        prompt_version,algorithm,count(*) calls,sum(attempt>1) retries,sum(outcome!='ok') failures,
        round(avg(latency_ms)) latency_ms,sum(input_tokens) input_tokens,sum(output_tokens) output_tokens,
        count(estimated_usd) priced,sum(estimated_usd) usd FROM ai_calls
        GROUP BY purpose,provider,model,resolved_model,operation,prompt_version,algorithm
        ORDER BY max(id) DESC""")
    ]
