# Module E: Life Admin — Pipeline & Feature Design Specification

**Project:** Personal Agent (SC6117 Capstone Track 1)  
**Codebase Target:** `personal_agent.py` (`Daybook`)  
**Scope:** Bills, renewals (passport, insurance, subscriptions), and appointments from email and PDFs, with timely local reminders and human-in-the-loop verification. Payments, bookings, and external modifications remain strictly out of scope.

---

## 1. Current Baseline in `personal_agent.py`

Before extending the module, the existing codebase provides:
* **Mail Storage (`db()`):** SQLite table `mail(id, sender, subject, body, received, source)` populated via read-only Gmail API (`sync_gmail`), read-only QQ Mail IMAP over TLS (`sync_qq_mail`), or offline `.eml` import (`import_eml`).
* **Date & Keyword Extraction (`mail_analysis()`):** Regex matching over `subject + " " + body` for ISO/slash dates (`DATE_RE`) and English `Month DD, YYYY` dates, plus keyword checks (`KEYWORDS`) and an `uncertain` flag when keywords appear without dates.
* **Brief Derivation (`build_brief()`):** Filters extracted dates within `day <= date <= day + 7 days` into `brief["due"]`, checks calendar `events` for same-day `clashes`, and derives `brief["reminders"]` by filtering `due` for subject substrings (`bill`, `renew`, `expiry`, `insurance`, `passport`, `subscription`, `账单`, `续费`, `到期`).
* **UI Rendering (`render()`):** Displays `brief["reminders"]` and `brief["clashes"]` on the `/life-admin` page alongside the QQ Mail sync modal.

### Current Gaps to Address
1. **No PDF / Attachment Ingestion:** Neither `sync_gmail`, `sync_qq_mail`, `import_eml`, nor a standalone PDF importer extracts text from PDF notices, bills, or renewal letters.
2. **Narrow Horizon & Subject-Only Filtering:** `build_brief()` only surfaces items within 7 days and checks keywords in `subject` rather than `subject + body`, missing renewals/appointments stated in the body or 8–30 days out.
3. **No Reminder State Persistence:** There is no SQLite table or `POST` route to mark a reminder `done`, `reopen` it, or `snooze` it; refreshing rebuilds from raw `mail` rows.
4. **No Source Inspection in UI:** `/life-admin` shows only the title and date without `sender`, `received`, or a source snippet for verification.
5. **No Module E Evaluation Harness:** Held-out evaluation data and paired baseline comparisons (`correct`, `missed`, `false` reminders) are not yet populated.

---

## 2. End-to-End Life Admin Pipeline

```text
[Gmail / QQ Mail / EML / PDF]
              │
              ▼
  1. Ingestion & Text Normalization
     (mail table + PDF text extraction)
              │
              ▼
  2. Candidate Classification & Field Extraction
     (bill / renewal / appointment + date, amount, snippet, confidence)
              │
              ▼
  3. Date Normalization & Horizon Filtering
     (Asia/Singapore tz + lead-time window + calendar clash check)
              │
              ▼
  4. State Merge & Morning Brief Integration
     (SQLite reminder_states: open / done / snoozed -> build_brief & /life-admin)
              │
              ▼
  5. Evaluation & Failure Analysis
     (Held-out redacted dataset vs. plain LLM baseline)
```

### Stage 1: Ingestion & Text Normalization
* **Email Bodies & Attachments:** Extend `import_eml`, `sync_gmail`, and `sync_qq_mail` (or add a dedicated `import_pdf(path)` CLI/UI helper) to extract text from `.pdf` files and PDF email attachments.
* **Canonical Storage:** Store extracted PDF text either appended to `mail.body` (with clear attachment delimiters) or in a dedicated `documents` table linked by `source_id`, preserving original files untouched.
* **Empty/Scanned PDF Guardrail:** If a PDF yields no selectable text, record a `scan_required` / `unreadable_pdf` flag so it is surfaced honestly rather than silently dropped.

### Stage 2: Candidate Classification & Field Extraction
* **Rule-First Screening (`mail_analysis` extension):**
  * Expand pattern coverage across `subject` and `body` for:
    * **Bills / Payments:** `bill`, `invoice`, `statement`, `payment due`, `amount due`, `auto-debit`, `GIRO`, `账单`, `缴费`, `还款`.
    * **Renewals / Expiries:** `renew`, `renewal`, `expiry`, `expires`, `expiring`, `passport`, `insurance`, `policy`, `subscription`, `membership`, `visa`, `pass`, `续费`, `到期`, `有效期`.
    * **Appointments:** `appointment`, `booking confirmed`, `clinic`, `consultation`, `interview`, `reservation`, `预约`, `门诊`.
  * Expand date parsing to cover ISO (`YYYY-MM-DD`), slash (`YYYY/MM/DD`, `DD/MM/YYYY` with ambiguity flag), English month names (`DD Mon YYYY`, `Mon DD, YYYY`), and Chinese numeric dates (`YYYY年M月D日`).
* **Optional Grounded AI Extraction (when `OPENAI_API_KEY` is set):**
  * For candidate items that match keywords but fail regex date extraction (or have multiple dates such as statement date vs. due date), call the Responses API with strict JSON schema output (`category`, `due_date`, `amount`, `confidence`, `evidence_quote`).
  * Validate that `evidence_quote` appears in the source text and reject invented dates.

### Stage 3: Date Normalization, Lead-Time & Clash Detection
* **Timezone Safety:** Use `ZoneInfo(config()["timezone"])` (`Asia/Singapore`) with `tzdata` in `pyproject.toml` / `uv.lock` so Windows, macOS, and Linux behave identically.
* **Horizon & Lead Times:**
  * Expand the Life Admin lookahead window from 7 days to **30 days** (configurable via `life_admin_horizon_days` in `config.example.json`), while highlighting items due within **7 days** or **overdue**.
  * Apply category-appropriate lead-time badges (e.g., 14–30 days for passport/insurance renewals, 7 days for bills, 1–3 days for appointments).
* **Calendar Clash Check:** Cross-reference each reminder's `due_date` against `events` in SQLite and attach matching event titles so busy-day overlaps appear on `/life-admin`.

### Stage 4: State Persistence, Brief Integration & Human-in-the-Loop UI
* **SQLite State Table (`reminder_states`):**
  ```sql
  create table if not exists reminder_states (
      reminder_id text primary key,
      status text not null default 'open', -- 'open' | 'done' | 'snoozed'
      snoozed_until text,
      updated_at text not null
  );
  ```
* **Morning Brief (`build_brief`):**
  * Include open, non-snoozed reminders due within the active window in `brief["reminders"]` and expose due-soon items to `agent_recommendation()` using grounded IDs (`reminder:<id>`).
* **Notebook UI (`/life-admin` in `render()`):**
  * Display category badge (`Bill`, `Renewal`, `Appointment`), due date / countdown, source (`Gmail`, `QQ Mail`, `EML`, `PDF`), sender, and expandable source excerpt (`<details>`) so the user can verify the exact wording before acting.
  * Provide CSRF-protected `POST /reminder-action` actions: **Mark done**, **Snooze (3 days / 1 day before due)**, and **Reopen** (for completed items).

### Stage 5: Evaluation & Failure Logging
* **Held-Out Dataset (`evaluation/life_admin_eval.csv`):** At least 50 real, PII-redacted emails and PDFs covering bills, renewals, appointments, and non-admin distractors (e.g., marketing promos, past receipts).
* **Baseline Comparison:** Run the exact same inputs through a plain LLM prompt (ChatGPT/Claude without the extraction/date-grounding pipeline) and compare:
  * **Correct reminders** (true positives with accurate date and category)
  * **Missed reminders** (false negatives)
  * **False reminders** (false positives, wrong due dates, or hallucinated deadlines)
* **Failure Analysis:** Document at least 10 individual failure cases (e.g., statement date vs. payment due date, scanned image-only PDFs, relative dates like *"next Friday"*, recurring billing confirmations vs. upcoming bills) in `Evaluation.pdf`.

---

## 3. Feature Implementation Checklist

| Priority | Feature | Target Location in `personal_agent.py` | Verification Criteria |
| :--- | :--- | :--- | :--- |
| **P0** | Cross-platform timezone support (`tzdata`) | `pyproject.toml`, `uv.lock`, `now()` | `uv run python personal_agent.py brief` runs cleanly on Windows and macOS. |
| **P0** | Reminder state persistence (`open` / `done` / `snoozed`) | `db()`, `build_brief()`, `POST /reminder-action` | Marking a reminder done or snoozed persists across server restarts and brief rebuilds. |
| **P0** | Expanded Life Admin extraction (30-day horizon, body + subject, bills/renewals/appointments, Chinese & English dates) | `mail_analysis()`, `build_brief()` | Detects bills, renewals, and appointments up to 30 days ahead without relying only on subject keywords. |
| **P0** | Source verification UI on `/life-admin` | `render()` (`/life-admin` branch) | Each reminder displays its source, sender, due date, category badge, status controls, and expandable source snippet. |
| **P1** | PDF ingestion (`import-pdf` CLI & UI upload/import) | `import_pdf()`, `main()`, `serve()` | Extracts text from local PDF bills/notices into SQLite and flags scanned PDFs with no selectable text. |
| **P1** | Optional grounded AI disambiguation | `extract_admin_with_ai()`, `build_brief()` | Resolves multi-date or ambiguous notices only when `OPENAI_API_KEY` is present; never invents dates. |
| **P2** | Module E evaluation runner & held-out dataset | `evaluation/`, `evaluate.py` | Outputs precision/recall and counts of `correct`, `missed`, and `false` reminders vs. plain LLM baseline. |

---

## 4. Non-Goals & Safety Boundaries

* **No Automated Payments or Bookings:** Daybook never initiates bank transfers, card charges, calendar edits, or outbound emails/confirmations.
* **No Unverified Hallucinations:** Every reminder must trace back to a stored `mail` or `PDF` record with a verifiable source excerpt.
* **Clean Repository Hygiene:** All new dependencies (such as `tzdata` and a PDF parser like `pypdf`) must be added via `uv add` with `uv.lock` updated; `data/`, `API.txt`, and raw personal emails/PDFs remain excluded from Git.
```

I have generated the design specification in `life_admin_design_spec.md`, mapping the Module E requirements directly onto the functions, SQLite schema, routes, and UI structure in `personal_agent.py`. Let me know if you want to adjust any part of the spec or begin implementing the P0 features in `personal_agent.py`.