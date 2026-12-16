"""Reproducible local microbenchmark of the synthetic outcome aggregation."""
import statistics
import time
from backend import learning
from backend.fixtures import seed

db = seed()
try:
    stats = learning.report(db)
    assert stats["overall"]["total"] == 36
    elapsed = []
    for _ in range(500):
        start = time.perf_counter_ns()
        learning.report(db)
        elapsed.append((time.perf_counter_ns()-start)/1_000_000)
    print(f"SQLite, 36 applications, 500 runs: median {statistics.median(elapsed):.3f} ms, "
          f"p95 {sorted(elapsed)[474]:.3f} ms")
finally:
    db.close()
