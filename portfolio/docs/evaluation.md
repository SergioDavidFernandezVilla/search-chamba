# Evaluation

All observations below use the included synthetic dataset. They measure the software, not real hiring results.

## Local checks

| Check | Result |
| --- | --- |
| Python unittest | 17 passed |
| Node test runner | 18 passed |
| Next.js production build | Static export and strict TypeScript passed |
| Edge desktop | Dashboard, ranking toggle, role detail, skills, interview and offer update passed |
| Edge mobile viewport | Home page had no horizontal overflow at 375 × 812 |
| Docker and hosted CI | Configured, not executed locally |

The fixture contains exactly four eligible roles, one unknown critical requirement, one confirmed critical gap and one below-threshold role. The event history starts with 36 applications, 12 recorded interviews and two offers. These are regression expectations, not a measure of model accuracy.

## Microbenchmark

From the portfolio directory, run `python benchmark.py`. The benchmark uses an in-memory SQLite database,
36 synthetic applications and a fixed UTC clock (2026-05-01 at noon). Each window has one warm-up and
500 timed report calls. Each result is checked against the warm-up outside the timed region.
The p95 uses the nearest rank. The following run used Windows AMD64, Python 3.14.2 and SQLite 3.50.4.

| Days | Applications | Median (ms) | p95 (ms) |
| ---: | ---: | ---: | ---: |
| 30 | 10 | 0.123 | 0.130 |
| 90 | 36 | 0.154 | 0.166 |
| 180 | 36 | 0.157 | 0.232 |

Timings vary by hardware and load. They cover local aggregation only. Network requests, UI rendering,
model inference, disk I/O and setup are excluded. The small fixture cannot predict production throughput.

## Reproduce the walkthrough

After building the UI, install Microsoft Edge and the optional recording dependency in the demo environment:

~~~sh
python -m pip install playwright==1.66.0
python -m playwright install ffmpeg
python docs/capture.py
~~~

The script starts a temporary loopback server, uses a fresh headless browser context, verifies an offer update and replaces the demo media in this directory. For a Python line-coverage report run:

~~~sh
python -m pip install coverage
python -m coverage run --source=backend -m unittest discover -s tests
python -m coverage report -m
~~~
