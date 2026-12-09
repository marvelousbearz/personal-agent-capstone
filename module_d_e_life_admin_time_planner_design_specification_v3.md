# Module D & E: Integrated Life Admin & Time Planner — Design Specification

**Project:** Personal Agent (SC6117 Capstone Track 1)
**Codebase Target:** `personal_agent.py` (`Daybook`)
**Target Page:** `/life-admin` (with morning brief integration on `/`)
**Scope:**

* **Module E (Life Admin):** Bills, renewals (passport, insurance, subscriptions), and appointments extracted from email content (subject and body only; no PDF reading or attachment parsing), with timely local reminders, optional API-agent extraction, and human-in-the-loop verification.

* **Module D (Time Planner):** Weekly/daily time blocking for study, work, exercise, and sleep around calendar events, with daily deep-work caps, pre-deadline buffers, slippage re-planning, and API-agent planning enabled by default.

* **Strict Out-of-Scope Guardrails:** Payments, external bookings, sending emails, and modifying Apple Calendar or Google Calendar without explicit user confirmation remain strictly out of scope.

## 1. Current Baseline & Gaps in `personal_agent.py`

### Existing Implementation

* **Storage (`db()`):** SQLite tables `events`, `calendar_syncs`, `mail`, `stories`, `feedback`, `briefs`, `proposals`, `tarot_readings`, `pet`, and `pet_messages`.

* **Mail & Calendar Ingestion:** Read-only sync for Gmail (`sync_gmail`), QQ Mail IMAP (`sync_qq_mail`), Apple Calendar (`sync_apple_calendar`), and offline `.eml` files (`import_eml`), reading message headers/text without attachment extraction.

* **Heuristic Extraction (`mail_analysis()`):** Regex matching over `subject + " " + body` for ISO/slash dates (`DATE_RE`) and English `Month DD, YYYY` dates, keyword checks (`KEYWORDS`), and an `uncertain` flag when keywords appear without dates.

* **Brief & UI (`build_brief()`, `render()`):** Filters extracted dates within 7 days into `brief["due"]`, checks `events` for same-day `clashes`, and derives `brief["reminders"]` by filtering `due` for subject substrings (`bill`, `renew`, `expiry`, `insurance`, `passport`, `subscription`, `账单`, `续费`, `到期`).

### Gaps to Address

1. **Narrow Horizon & Subject-Only Filtering (Module E):** Only 7-day lookahead and subject-only substring filtering are used; body-only renewals/appointments and 8–30 day notices are missed.

2. **No Optional AI Extraction (Module E):** Ambiguous or multi-date emails cannot optionally invoke the OpenAI Responses API for structured field extraction.

3. **No Reminder State Persistence (Module E):** No SQLite table or `POST` route persists `done`, `reopen`, or `snoozed` states.

4. **No Time Planner Engine or UI (Module D):** The standalone Schedule page was removed; there is no task intake, time-blocking engine, API-agent planner, slippage re-planner, or constraint validator on `/life-admin`.

## 2. Integrated Pipeline Architecture

```
[Gmail / QQ Mail / EML Content]        [Apple Calendar / ICS]       [Manual Tasks & Constraints]
              │                                 │                               │
              ▼                                 ▼                               │
  1. Life Admin Email Extraction         2. Busy-Slot & Horizon Sync            │
     - Rule/Regex parser (default)          - Fixed calendar events             │
     - Optional API Agent extractor         - Sleep window & deadline buffers   │
       (email subject & body only)                                              │
              │                                 │                               │
              └────────────────┬────────────────┴───────────────────────────────┘
                               ▼
              3. Time Planner (Module D — API Agent Default + Deterministic Guardrails)
                 - Compute valid free slots & constraints in Python
                 - Call OpenAI Responses API (default when key configured) to rank/allocate blocks
                 - Validate & repair plan with deterministic constraint checker
                 - Fallback to pure deterministic scheduler if API key missing/offline
                               │
                               ▼
              4. SQLite Persistence & Human-in-the-Loop UI (/life-admin & /)
                 - reminder_states (open / done / snoozed)
                 - plan_blocks (proposed / accepted / done / slipped)
                 - Morning Brief summary & Overview priority hook
                               │
                               ▼
              5. Offline Evaluation & Constraint Audit (evaluation/ + evaluate.py)
                 - Module E: correct, missed, false reminders vs. plain LLM baseline
                 - Module D: overloaded days, post-deadline work, skipped exercise checks
```

## 3. Module E: Life Admin Pipeline & Features

### 3.1 Email Content Ingestion & Normalization

* **Email-Only Scope:** Use existing `sync_gmail`, `sync_qq_mail`, and `import_eml` pipelines to read email `subject` and text `body` only; do not parse PDFs or read email attachments.

* **Normalization:** Keep messages in SQLite `mail(id, sender, subject, body, received, source)` with `source_id` (`mail_id`) for tracing back to the original email.

### 3.2 Hybrid Extraction (Rule-Based + Optional API Agent)

* **Default Deterministic Extractor (`mail_analysis`):**

  * Match across both `subject` and `body` for **Bills/Payments** (`bill`, `invoice`, `statement`, `payment due`, `GIRO`, `账单`, `缴费`), **Renewals/Expiries** (`renew`, `expiry`, `passport`, `insurance`, `policy`, `subscription`, `visa`, `续费`, `到期`), and **Appointments** (`appointment`, `clinic`, `consultation`, `reservation`, `预约`).

  * Parse ISO (`YYYY-MM-DD`), slash (`YYYY/MM/DD`), English month names (`DD Mon YYYY`, `Mon DD, YYYY`), and Chinese numeric dates (`YYYY年M月D日`).

* **Optional API Agent Extractor (`use_ai_extract=True`):**

  * Configurable via `config.json` (`"life_admin_use_ai": false` by default, toggleable on `/life-admin` or via CLI `--ai-extract`) when `OPENAI_API_KEY` is configured.

  * Triggered on candidate emails (especially items flagged `uncertain` or containing multiple dates such as *statement date* vs. *due date*) using only the email's `subject` and `body`.

  * Calls `openai_text()` (`/v1/responses`) with strict JSON output: `{category, title, due_date, amount, confidence, evidence_quote}`.

  * **Grounding Validation:** Verify `evidence_quote` exists in the email's `subject` or `body` and `due_date` is a valid calendar date; discard any hallucinated date or ungrounded claim.

### 3.3 Horizon, Clash Detection & Persistence

* **30-Day Horizon:** Expand Life Admin lookahead to **30 days** (`life_admin_horizon_days: 30`), highlighting items due within 7 days or overdue.

* **SQLite State (`reminder_states`):**

  ```sql
  create table if not exists reminder_states (
      reminder_id text primary key,
      status text not null default 'open', -- 'open' | 'done' | 'snoozed'
      snoozed_until text,
      updated_at text not null
  );
  ```

* **UI Controls (`/life-admin`):** Category badge (`Bill`, `Renewal`, `Appointment`), due date countdown, sender/source metadata, expandable email snippet (`<details>`), and `POST /reminder-action` (`done`, `snooze`, `reopen`).

## 4. Module D: Time Planner Pipeline & Features (Integrated into `/life-admin`)

### 4.1 Constraints & Task Inputs

* **Planner Config (`data/config.json` & `/life-admin` settings panel):**

  * `sleep_start`: `"23:30"`, `sleep_end`: `"07:30"`

  * `max_deep_work_hours_per_day`: `4.0`

  * `exercise_sessions_per_week`: `3`, `exercise_duration_mins`: `45`

  * `deadline_buffer_hours`: `12` (minimum buffer before any due date/deadline)

  * `planner_use_ai`: `true` (**default ON** when `OPENAI_API_KEY` is present)

* **Unified Task Pool:**

  * Auto-imported actionable items from `brief["due"]` and open `brief["reminders"]` (e.g., study deliverables, bill/renewal admin tasks).

  * User-created study, work, and exercise tasks stored in SQLite `tasks(id, title, category, duration_mins, deadline, priority, status)`.

### 4.2 API-Agent Planning Pipeline (Default Mode) + Deterministic Guardrails

Following the project rule *"Don't let the LLM do arithmetic that a tool should do"*, Module D splits scheduling between deterministic slot geometry and API-agent prioritization/allocation:

1. **Deterministic Free-Slot Computation (Python):**

   * Subtract sleep windows, existing calendar `events`, and pre-deadline buffers across the next 7 days to produce exact available time intervals (`free_slots`).

2. **API Agent Schedule Generation (`plan_with_ai` — Default when API key is available):**

   * Send `free_slots`, candidate `tasks` (with deadlines, durations, and categories), and hard constraints (`max_deep_work_hours_per_day`, `exercise_sessions_per_week`, `deadline_buffer_hours`) to the OpenAI Responses API (`openai_text()`).

   * Ask the model to assign tasks and exercise sessions into valid `free_slots` with a short rationale per block, returning structured JSON `{blocks: [{task_id, day, start, end, category, title, rationale}]}`.

3. **Deterministic Constraint Verifier & Repair (`validate_and_repair_plan`):**

   * Check every proposed block in Python for:

     * Overlap with calendar `events` or sleep windows

     * Violation of `max_deep_work_hours_per_day`

     * Work/study scheduled after `deadline - deadline_buffer_hours`

     * Missing weekly exercise blocks

   * Automatically reject/shift invalid blocks into valid free slots, or fall back to a pure Earliest-Deadline-First (EDF) deterministic planner if `OPENAI_API_KEY` is missing, offline, or disabled (`planner_use_ai: false`).

4. **Slippage Re-Planning (`POST /replan`):**

   * When the user clicks **Mark Slipped** on an incomplete block (or syncs new calendar events that collide with existing blocks), mark the block `slipped` and re-run the planner over remaining free slots before each task's deadline, surfacing an alert if any deadline can no longer be met.

### 4.3 Human-in-the-Loop Storage & `/life-admin` UI

* **SQLite Table (`plan_blocks`):**

  ```sql
  create table if not exists plan_blocks (
      id text primary key,
      day text not null,
      start text not null,
      end text not null,
      category text not null, -- 'study' | 'work' | 'exercise' | 'buffer'
      title text not null,
      source_ref text,
      rationale text,
      status text not null default 'proposed' -- 'proposed' | 'accepted' | 'done' | 'slipped'
  );
  ```

* **`/life-admin` Integrated Layout:**

  * **Header Actions:** `Sync QQ Mail`, `Generate Plan (AI)` (with toggles for `AI Extraction` on Module E and `AI Planner` on Module D).

  * **Primary Column:**

    1. **Life Admin Reminders (Module E):** Bills, renewals, and appointments from email content with source snippets and `Done` / `Snooze` / `Reopen` buttons.

    2. **Weekly & Daily Time Plan (Module D):** Time-blocked schedule for study, work, and exercise around calendar events, showing AI rationale, `Accept Plan`, `Mark Done`, and `Slipped → Re-plan` controls.

  * **Sidebar Column:**

    1. **Overlapping Dates (`clashes`):** Deadlines falling on busy calendar days.

    2. **Constraint Health Check:** Live meter of daily deep-work hours vs. cap, scheduled vs. target exercise blocks, and deadline buffer warnings.

    3. **Quick Add Task / Planner Limits:** Form to add study/work/exercise tasks or adjust daily caps and AI toggles.

* **Morning Brief Integration (`build_brief` on `/`):**

  * Surface today's accepted/proposed time blocks and urgent life-admin reminders in `brief["plan_today"]` and `brief["reminders"]`, allowing `agent_recommendation()` to highlight top priorities on Overview without mutating external calendars.

## 5. Implementation Roadmap & Feature Checklist

| Priority | Module | Feature | Target in `personal_agent.py` | Verification |
| ----- | ----- | ----- | ----- | ----- |
| **P0** | Shared | Cross-platform timezone (`tzdata`) | `pyproject.toml`, `uv.lock`, `now()` | `uv run python personal_agent.py brief` runs on Windows & macOS. |
| **P0** | E | Expanded email Life Admin rules (30-day horizon, body+subject, Chinese/English dates) + SQLite `reminder_states` | `mail_analysis()`, `build_brief()`, `db()`, `POST /reminder-action` | Bills, renewals, and appointments from email persist `done`/`snooze`/`reopen` states. |
| **P0** | D | Deterministic free-slot finder, constraint validator, and SQLite `plan_blocks` / `tasks` | `compute_free_slots()`, `validate_and_repair_plan()`, `db()` | Zero overlaps with sleep/events; enforces deep-work cap and deadline buffers. |
| **P0** | D | API-agent schedule planner (default ON) + deterministic fallback + slippage re-plan | `plan_with_ai()`, `build_time_plan()`, `POST /replan` | Generates grounded time blocks via Responses API and re-plans when blocks slip. |
| **P0** | D & E | Integrated `/life-admin` UI + Overview morning brief summary | `render()`, `build_brief()` | Both email reminders and time blocks render cleanly with human-in-the-loop confirmation. |
| **P1** | E | Optional API-agent extraction for ambiguous/multi-date emails | `extract_admin_with_ai()`, `/life-admin` toggle | Extracts structured fields from email subject/body only when enabled and verifies quotes against source. |
| **P2** | D & E | Evaluation suite (`evaluation/` + `evaluate.py`) | `evaluate.py`, `evaluation/*.csv` | Reports Module E (`correct`, `missed`, `false`) and Module D constraint violations vs. baseline. |

## 6. Evaluation & Failure Analysis Plan (`Evaluation.pdf`)

1. **Module E (Life Admin):**

   * Evaluate on at least **50 real, PII-redacted emails** (bills, renewals, appointments, and non-admin distractors).

   * Compare (a) rule-only email extractor, (b) rule + API-agent email extractor, and (c) plain ChatGPT/Claude baseline on **correct**, **missed**, and **false** reminders.

2. **Module D (Time Planner):**

   * Run automated constraint checks across multi-day test schedules (including tight deadlines, heavy meeting days, and injected slippage events), measuring:

     * Overloaded days (`deep_work_hours > cap`)

     * Work scheduled after its deadline or inside the buffer

     * Skipped exercise blocks

   * Compare the API-agent + constraint-verifier pipeline against a plain LLM prompt given the raw calendar and task list.

3. **Failure Documentation:** Record at least **10 individually analyzed failure cases** (e.g., statement date vs. due date in an email, relative dates like *"Friday after reading week"*, over-constrained weeks where all deadlines cannot fit before due dates).