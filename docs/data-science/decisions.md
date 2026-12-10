# Decision records

Short records of design decisions that changed the data model or the analysis after approval.
Each one names the reason, what changed and how it was checked.

## D1 – Material stock replaced by offset paper arrival (8–9 Dec 2026)

- **Context.** The manager explained that corrugated board is almost always in stock, and that
  offset paper is ordered for every colour and micro order after the client's deposit.
  The "material in stock?" question therefore carried almost no information.
- **Decision.** Remove `material_in_stock` / `material_received_at`. Add `paper_arrived_at` for
  colour and micro orders, recorded with one tap ("Qogʻoz keldi") or asked when printing starts.
  Never guessed: an unknown time stays empty.
- **Effect on the analysis.** The wait before the first stage is split into *waiting for paper*
  and *waiting in the queue*. H1 becomes: for colour/micro orders, is the wait for paper longer
  than the wait in the queue (paired Wilcoxon test).
- **Acceptance criteria.** Paper time cannot be before receipt or after printing started;
  empty is allowed; tests `test_paper_*` in `tests/test_flow.py` and
  `test_wait_is_split_into_paper_and_queue` in `tests/test_analysis.py` pass.

## D2 – Paper cutting stage and machine M02 removed (8 Dec 2026)

- **Context.** The manager confirmed that offset paper arrives already cut; the workshop does
  not cut it. Micro boxes are not glued.
- **Decision.** Remove stage `PAPERCUT` and machine M02 from all routes; micro route is
  offset → drying → lamination or lacquer (optional) → die-cutting. If old records used M02,
  it is hidden instead of deleted, so no record is lost (`db/reference_data.sql`).
- **Acceptance criteria.** `test_routes_have_no_paper_cutting_and_micro_is_not_glued` passes;
  the update script runs twice without error on a copy of the old database.

## D3 – Glue roller and press recorded as one step (8 Dec 2026)

- **Context.** The glue roller and the press run together, without a break, with the same crew.
  Recording them separately doubled the manager's work.
- **Decision.** One "Kleyval + press" step writes both stage records with the same times;
  defects are stored once, on the glue roller. Stage-level analysis counts the step once;
  machine hours count both machines.
- **Acceptance criteria.** `test_glue_roller_and_press_are_one_step`,
  `test_deleting_the_merged_step_removes_the_press_too`,
  `test_press_recorded_with_glue_roller_counts_as_one_step` pass.

## D4 – Drying starts automatically (8 Dec 2026)

- **Decision.** Drying starts at the moment offset printing finishes (a recorded fact); the
  manager only marks when the print is dry, at the real time. No fixed duration is assumed.
- **Acceptance criteria.** `test_drying_starts_when_offset_printing_finishes` passes.

## D5 – Data provenance and sensitivity check (10 Dec 2026)

- **Context.** Part of the November orders was entered in early December from the workshop's
  own information, so not every record was made at the time of the event.
- **Decision.** The pipeline measures, for every stage record, how long after the stage started
  it was entered (`created_at − started_at`), reports this distribution, and repeats the
  hypothesis tests and the model evaluation on promptly recorded orders only (order and all
  stages entered within a day). Conclusions that change are reported with that caveat.
- **Acceptance criteria.** The report contains the "Data provenance" and "Sensitivity" sections;
  the robustness table contains "promptly recorded orders only".

## D6 – Drying left out of duration analysis (10 Dec 2026)

- **Context.** The manager recorded every drying as exactly 24 hours, the workshop's rule,
  instead of marking the moment the print was dry.
- **Decision.** Drying records stay in the database (they show that the step happened), but
  the analysis does not treat their duration as measured: drying is excluded from stage
  durations and operator tests, and the report states how many records this affects.
- **Acceptance criteria.** The stage-duration figure has no drying bar; the report's data
  section lists "Drying records left out of duration analysis".
