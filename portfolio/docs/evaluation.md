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

Run **python benchmark.py** from the repository root. One warm-up checks the application count. The benchmark times 500 calls to the Python outcome report with SQLite in memory. A local Windows run measured **0.176 ms median and 0.297 ms p95**. The measurement excludes network transport, browser rendering and startup. This small fixture does not establish production throughput. No inference service runs in the demo, so there are no model requests to benchmark.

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
