# Checkpoint 4 – Integrated data-producing system (LO1, LO2, LO5)

| | |
|---|---|
| Repository | `<REPO URL>` |
| Branch | `main` |
| Tag | `checkpoint-4` |
| Full commit hash | the commit tagged `checkpoint-4` (`git rev-parse checkpoint-4`); a commit cannot contain its own hash, so it is recorded in the LMS form and the evidence register |
| Deadline | `<DATE FROM LMS>` |
| Live system | https://box-workshop-tracker.onrender.com |

## Value statement

This component enables **the workshop manager** to **record each order and stage once and
immediately see where every order is, which orders are due and how long a new order will
take** by **one web application that stores every record in PostgreSQL, recomputes the report
and the lead-time estimate from the database on every request and exposes the same data
through a JSON API**, resulting in **promises to clients based on measured lead times instead
of memory, without a separate spreadsheet**.

## Operational release candidate

```text
browser / phone ──► Flask app (forms, validation, CSRF, roles) ──► PostgreSQL (Neon)
       ▲                    │                                         │
       │                    ├── JSON API /api/v1 (orders, stages) ◄───┤
       └── report page ◄────┴── analysis/ pipeline + estimate ◄───────┘
```

A new order or stage record is visible at once on the main page, in the order list, in the
report page and in the lead-time estimate; `python -m analysis.run` reads the same database.

## Test evidence

| Test | What it proves |
|---|---|
| `tests/test_end_to_end.py::test_new_order_flows_through_to_report_estimate_and_analysis` | a new order collected through the form reaches the report page, the estimate and the analysis pipeline |
| `tests/test_end_to_end.py::test_rejected_record_changes_nothing` | an invalid record is rejected (422) and the database and analysis are unchanged |
| `tests/test_flow.py` | collection: orders, stages, merged glue roller + press, drying, paper arrival, sorting |
| `tests/test_api.py` | the JSON API with valid, invalid and duplicate input |
| `tests/test_auth.py`, `tests/test_security.py` | login, roles, CSRF, rate limit, error pages |
| `tests/test_validation.py` | invalid, duplicate and edge-case values |
| `tests/test_analysis.py`, `tests/test_dashboard.py` | statistics, models, report page |

Command: `python -m pytest -q` → `109 passed`

## Test specification

| | |
|---|---|
| Purpose | a new record flows from collection to decision-support output |
| Start | `docker compose up -d db` |
| Test command | `python -m pytest -q tests/test_end_to_end.py` |
| Input | one order with all its stages entered through the web form; one invalid API request |
| Expected output | report page shows the stage; estimate returns days; analysis counts 1 order, 1 completed, 5 stage records; invalid request → 422, nothing saved |
| Acceptance criteria | both tests pass from the tagged commit on a clean database |
| Actual result | 2 passed |

## Substantive change since Checkpoint 3

- End-to-end tests covering collection → database → report → estimate → analysis, and a
  failure case.
- Order list sorting by receipt or completion, both directions.

## Realised value and remaining limitations

- Value: `<FILL with the manager's own words: what he uses, e.g. main page, due orders, estimate>`
- The free hosting plan sleeps after inactivity; the first request can take up to a minute.
- One workshop, one manager entering data; no offline mode.
- The estimate is as good as the number of completed orders behind it.

## AI assistance

Claude (Anthropic) helped write code, tests and documentation. All changes were run and
tested locally and on the deployed system before submission.
