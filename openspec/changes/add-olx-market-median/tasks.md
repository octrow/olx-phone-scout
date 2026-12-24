# Tasks

## 1. Price history

- [x] 1.1 Add `MEDIAN_WINDOW_DAYS = 60` and `MEDIAN_MIN_SAMPLES = 5` to `src/core/constants.py`; verify `uv run pytest tests/test_config.py` passes
- [x] 1.2 Extract storage parsing from `get_storage_score` into a helper returning GB or None (also "128/8", "12-512", "г"/"g"/"гиг"); verify `uv run pytest tests/test_scoring.py tests/test_scoring_specs.py` still passes plus a test for "12/512" and "256gb"
- [x] 1.3 Add a price-history store (SQLite at `data/cache/olx_prices.db`, upsert by link: model, storage, price, seen_at; used private-seller listings of a matching brand only); verify with a test that a re-seen link updates one row and an unrecognized model is skipped
- [x] 1.4 Add the median query (window, storage-then-model fallback, minimum samples) returning median and sample size; verify tests for each spec scenario under "Median used price per model"

## 2. Scoring

- [x] 2.1 Record every analyzed listing in the history before scoring; verify a test that a fresh history yields medians for a model with 5+ listings in the same run
- [x] 2.2 Add `MEDIAN_GAP_THRESHOLDS` (10/20/30% below median) and `get_median_gap_score` to `src/analysis/scoring.py`; verify unit tests for 25% below, at and above the median
- [x] 2.3 Apply the factor in `calculate_value_score`, independent of the launch-price discount, and store `market_median` / `market_median_samples` on the phone; verify a test where a model without a launch-price entry still gets the factor
- [x] 2.4 Flag listings 50%+ below the median as suspicious with no median points; verify a test for 140k against a 300k median

## 3. Report and docs

- [x] 3.1 Show median and sample size in the TXT report and the console top 5; verify by running `./run.sh --analyze` on an existing session and reading the report
- [x] 3.2 Update README.md and README.ru.md ("What it does", scoring) and CLAUDE.md (value scoring); add a CHANGELOG entry noting the score shift
- [x] 3.3 Run `uv run pytest`, `uv run ruff check .`, `uv run mypy src` and `openspec validate add-olx-market-median --strict`; all pass

Notes (2026-12-25): 3.1 was run on a scratch copy of `alma-ata_90k-380k_android` with network off and
`scraped_at` moved to now (the real one is older than 60 days, so it shows no medians). 3.3: pytest, ruff and
`openspec validate` pass; `mypy src` has 10 `import-untyped` errors that HEAD has too, none new.
