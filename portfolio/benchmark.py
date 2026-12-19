"""Repeatable SQLite benchmarks on the portfolio fixture, without external services."""

import platform
import sqlite3
import statistics
import time
from contextlib import closing
from datetime import UTC, datetime

from backend.fixtures import seed

from backend import learning


def main():
    now = datetime(2026, 5, 1, 12, tzinfo=UTC)
    print(f"{platform.system()} {platform.machine()}, Python {platform.python_version()}, SQLite {sqlite3.sqlite_version}")
    with closing(seed(now)) as db:
        assert learning.report(db, now=now)["overall"]["total"] == 36
        for days in (30, 90, 180):

            def report():
                return learning.report(db, days=days, now=now)

            expected = report()
            elapsed = []
            for _ in range(500):
                start = time.perf_counter_ns()
                actual = report()
                elapsed.append((time.perf_counter_ns() - start) / 1_000_000)
                assert actual == expected
            print(f"| {days} | {expected['overall']['total']} | {statistics.median(elapsed):.3f} | {sorted(elapsed)[474]:.3f} |")


if __name__ == "__main__":
    main()
