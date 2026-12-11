# Personal Agent (SC6117 Track 1)

A local, single-user morning brief with a glanceable first screen and expandable detail. It combines Apple Calendar events, email deadline candidates, RSS news, an arXiv learning radar, and life-admin reminders. The Apple Calendar bridge only reads events; QQ Mail sync reads the Inbox through IMAP, and optional Gmail access uses a read-only scope. The app never sends mail or changes a calendar.

## Quick start

Requires Python 3.11+ and [uv](https://docs.astral.sh/uv/). From this directory:

```bash
uv sync
uv run python personal_agent.py serve
```

Open <http://127.0.0.1:8765>. To generate a brief as JSON: `uv run python personal_agent.py brief`. Keep `uv run python personal_agent.py daily-brief` running to generate a brief daily at the time in `data/config.json` (default 07:30, Asia/Singapore). This background command is separate from the removed Schedule page. The local daily brief runner is process based; arrange for it to start at login for unattended use. For a separate demo using synthetic data, run `uv run python personal_agent.py seed-demo` only in a fresh data directory; the command refuses to mix demo data with real events, mail, or feeds.

For AI features, put the complete OpenAI API key in `API.txt` beside `personal_agent.py`, with no other text. The app reads that file whenever it starts, so reopening the webpage needs no key entry. `API.txt` is ignored by Git and takes precedence over an old `OPENAI_API_KEY` shell value. Restart a running server after editing the file. Keep the file private because it contains a plaintext credential.

On macOS, click **Update** on the home page, or run `uv run python personal_agent.py sync-apple-calendar`. The button reads Apple Calendar, rebuilds the brief, and asks the AI to choose a priority when an OpenAI API key is configured. The first run may ask for Calendar automation permission. The bridge reads the current month and at least the next eight days from calendars visible in the macOS Calendar app. It does not change events and needs no Google OAuth JSON. If access is denied, allow Calendar access for the app running the command in **System Settings → Privacy & Security → Automation**, then retry. On other operating systems, use the ICS import below.

To customise, copy `config.example.json` to `data/config.json` and edit it. `data/` is ignored by Git. No credential or personal content should be committed. The app stores a local SQLite database in `data/agent.sqlite3`.

## Interface

The interface is styled as a notebook. Six bookmarks along the page edge switch between Overview, Calendar, Inbox & deadlines, Discover, Learning radar, and Life admin; on narrow screens the bookmarks become a horizontally scrollable strip. Overview acts as the notebook index and contains the agent recommendation and key counts, while detailed lists remain on their own pages. Each page has a contextual action and an information panel so sparse data remains useful. Actions return to the page where they were started. **Update** shows a loading state while it reads Apple Calendar and rebuilds the brief. Keyboard focus indicators and reduced-motion preferences are supported. The motion and interaction details were inspired by [UI Moments](https://github.com/guanmo-ai/ui-moments); this interface is implemented with the app's own HTML and CSS and does not bundle the gallery's components or dependencies.

The interface is branded Daybook. Overview features a prominent live clock beside today's focus. It displays hours, minutes, seconds, the date, and the configured local timezone. The seconds ring and digit transitions run entirely in the browser, respect reduced-motion settings, and make no network or API requests. The page refreshes at midnight so the brief and clock stay on the same day.

At the bottom of Overview, you can adopt one of three illustrated companions (cat, fox, or bunny) and give it a name. Each character has an animated body, blinking eyes, a moving tail, and floating accents. Tap the pet to make it wave; it shows a thinking animation while an AI reply is in progress and a happy reaction when the reply arrives. Motion is reduced when the system requests it. The pet interface, quick messages, and AI replies are in English. Adoption and conversation history live only in memory for the current app run; restarting the app returns to the adoption screen. After adoption, type a message or use a quick prompt to chat; each reply uses the configured OpenAI API key. Only the pet's name, species, personality, your message, and the six most recent chat messages are sent to the API. Calendar events and email are not part of pet chat. The app keeps the last 40 messages in memory and preserves them if an API call fails. This feature is optional and does not run an AI call on page load.

Calendar shows a month grid built from imported Apple Calendar or ICS events. Today is highlighted in gold; selecting a date reveals that day's event details. Previous and next month controls let you browse months. **Update calendar** reads the currently displayed month from Apple Calendar and records when it was last synced. A month that has not been fully synced says so rather than presenting its partial cache as complete. Synchronizing one month preserves cached events from other months.

The Calendar page also has a **Daily Tarot** card. Click the card to draw one of the 22 Major Arcana cards and request a short English reading from the OpenAI API. Click the revealed card again to redraw; each redraw picks a different card from the immediately previous one and makes a new API call. A single draw automatically retries temporary network errors, busy API responses, or malformed readings up to three times; invalid credentials and model-access errors fail immediately. The card shuffles while the request runs, then flips to reveal the result in place; reduced-motion preferences are respected. The latest successful reading for the date stays in memory during the current app run, so reopening the page shows that reading without another API call. Restarting the app clears the reading. A failed redraw keeps the previous reading. Only the date, card name, and card symbolism are sent for this feature; calendar events and email are not included. The reading is for entertainment and reflection, not factual prediction or professional advice. A configured `OPENAI_API_KEY` is required; the UI shows a setup hint when it is missing.

Below Daily Tarot, **Ask the Card** lets you ask the currently drawn card a short question. Suggested prompts help you begin, and the OpenAI response offers a brief English reflection with one practical next step. Only the card name, card themes, and the question are sent to OpenAI; calendar and email data are excluded. The latest question and answer live in memory only, clear when you redraw, and disappear on restart.

## QQ Mail connection (Inbox and Life admin)

Select **Sync QQ Mail** in either page. Enter your QQ email address and its 16-character **authorization code**. First, [enable IMAP and generate the code in QQ Mail settings](https://help.mail.qq.com/detail/106/985). This is a third-party client credential, not your QQ account password. Daybook connects to `imap.qq.com:993` over TLS, opens the Inbox in read-only mode, and reads at most 100 messages from the past 30 days. It uses `BODY.PEEK[]` so syncing does not mark messages as read. Messages over 2 MB are skipped.

After a successful sync, the address and authorization code are saved locally in owner-only `data/qq_mail.json` so later syncs do not require re-entry. This file is excluded from Git and the ZIP. The code can grant broader mailbox access to other clients, so keep it private and revoke it in QQ Mail settings if the device is lost. Daybook itself only reads; it never uses SMTP. The local scheduler also refreshes the saved QQ mailbox.

## Optional Gmail connection

If you want live Gmail triage, create a Google Cloud OAuth **Desktop app** client with the Gmail API enabled. Download its client JSON to a private location. The app requests only the `gmail.readonly` scope. In test mode, add your Gmail address as a test user in the OAuth consent screen. **Apple Calendar sync does not need this file.**

```bash
export GOOGLE_CLIENT_SECRET=/private/path/to/client_secret.json
uv run python personal_agent.py connect-gmail
uv run python personal_agent.py sync-gmail
```

The browser consent flow uses a temporary localhost callback and PKCE. The token is saved with owner-only permissions under `data/`. Gmail sync reads up to 100 emails from the last 30 days. Gmail API access and live feeds need network access. Never place the client secret or token in the public repo.

For offline data, use `uv run python personal_agent.py import-ics calendar.ics` and `uv run python personal_agent.py import-eml path/to/eml-dir`.

## Life admin and weekly planning

The **Life admin** page combines local reminders with a seven-day study/work/exercise plan. Email from Gmail, QQ Mail, or EML files is checked across the subject and text body for bill, renewal, appointment, and deadline dates. Email attachments are not read or processed. The reminder horizon is 30 days; dates and senders are suggestions, so open the source snippet before acting. Reminder states (Done, Reopen, and Snooze) are stored in the local SQLite database. The project declares `tzdata` so configured IANA timezones work through `uv sync`, including on Windows.

The **Admin reminders** list combines actionable reminders, uncertain notices, and other imported email entries. Entries with resolved deadlines sort first by date; ambiguous, relative-only, and otherwise undated entries follow with stable tie-breaking. Each entry shows its persisted verification state: `not verified`, `clear checked by code`, `ambiguous checked by code`, `ignored by code`, `clear checked by ai`, `ambiguous checked by ai`, `ignored by ai`, or `human edited`. Use the pencil control on any entry to edit its reminder title, type, deadline, amount, notes, or status. These edits are stored locally, take precedence over future code and AI checks, and do not change the original email or calendar. The displayed time tag is recalculated from the edited deadline in the configured timezone. Ambiguous entries show a warning and can be rechecked with AI; code-checked entries can be rechecked together, and **Recheck all by AI** is always available. Rechecks use the OpenAI Responses API and do not modify mail or calendar data. If one email fails, successful checks are saved, the failed email keeps its prior state, and the notice reports the failure. Email types are bill, renewal, appointment, others (actionable items outside those types), and ignored (non-actionable noise). The list scrolls independently and can be filtered by type, time (`today`, overdue, due soon, or prepare), and reminder status (open, done, or snoozed). Overdue covers the previous 30 days; due soon is one to seven days away, excluding today; prepare is eight or more days away or an item without a fixed date.

Add or edit study, work, or exercise tasks and configure their scheduling mode, time window, lead time, preparation, buffers, chunk sizes, preferred time of day, allowed/blocked weekdays, and prerequisites. **ASAP** uses the earliest feasible slot; **Beforehand** prefers the configured lead time before its deadline, then falls back to the nearest feasible slot that still honors the hard deadline buffer; **On the dot** requires the exact fixed start; **Prep and fixed** requires both an advance preparation block and its fixed main block; and **Buffered** reserves the configured time before/after a block. Priorities 4–5 are high, 3 is medium, and 1–2 are low; high-priority tasks are scheduled ahead of medium and low tasks, and any high-priority task that cannot be fully scheduled gets a visible warning. Low-priority tasks that do not fit remain in **Skipped / Unscheduled**; medium tasks are attempted after high-priority work. The planner accounts for calendar events and sleep, caps daily study/work time, respects date-only deadlines through the end of their due date (minus the configured deadline buffer), and distributes exercise across the week. Accept a block before treating it as committed, mark completed work Done, or mark an accepted block Slipped to trigger replanning. Chunked tasks remain open until all main-block minutes are done. Cancel an open manual task to remove it and its active plan blocks from future plans; completed block history is retained. Constraint health explains incomplete schedules, while each block identifies preparation, its scheduling mode, planner mode, and reserved buffers. Generating a new plan supersedes the prior proposals while keeping their run/mode records and accepted/completed blocks. A calendar sync also replans when an existing block or its buffer conflicts with a newly synced event.

**Plan with AI** is the default planning action; **Plan with Code** runs the deterministic scheduler without an LLM. The AI receives task scheduling constraints, priorities, deadlines/reminders, existing calendar events, and remaining free slots, and returns only a priority order, preferred supplied slot IDs, and a rationale—not proposed times. Python enforces the high/medium/low priority tiers and places and validates every block against fixed times, buffers, sleep, calendar events, dependencies, deadlines, and deep-work limits. If the key is missing or the API is unavailable, the AI request falls back to deterministic scheduling with a clear notice; each run records its requested and effective mode. **Automatic AI extraction of ambiguous notices is separately opt-in** in the settings panel. The on-demand Admin reminders recheck buttons are available regardless of that setting; an AI check can return multiple distinct reminder items (or an empty list) for one email, stored and edited independently with stable item identities. Extracted dates must be grounded in quoted source passages; rule-based extraction remains a separate fallback. Neither feature pays bills, books appointments, sends email, or writes to Apple/Google calendars. Overview surfaces urgent reminders and today's plan locally; those new details are not added to the morning-priority API payload.

An unresolved AI result remains in **Admin reminders** with its reason and an ambiguous warning. When email content changes, its prior check is invalidated and the code check is run again. Constraint health displays deep-work caps with minutes; hover or keyboard-focus an unscheduled-task warning for its task details and likely constraints.

To run the optional extractor from the command line after enabling it in `data/config.json`, use `uv run python personal_agent.py brief --ai-extract`. Add `--ai` separately if you also want the existing morning-priority API call.

## Where the AI agent is used

The app loads `API.txt` at startup; `OPENAI_API_KEY` remains an optional fallback when the file is absent. You may also set `OPENAI_MODEL`. On **Update** or daily brief generation, the app gathers calendar events and deadline candidates. It sends the **event titles, dates, and deadline subjects** to the [Responses API](https://platform.openai.com/docs/api-reference/responses). The model chooses one priority from supplied source IDs and suggests a next step. The app validates the chosen ID and displays the original source title; it never lets the model create a calendar event or deadline. An unchanged brief reuses its cached recommendation. If the key is absent or the API fails, the page says so and still shows the rule-generated brief.

Run `uv run python personal_agent.py brief --ai` to request the same AI recommendation from the CLI. Without `--ai`, the command displays the cached recommendation without making a model call.

The model also proposes a reply for a selected email. Find an email ID in `data/agent.sqlite3` and run:

```bash
uv run python personal_agent.py draft-email 'message-id'
```

It prints a draft for review; no send endpoint exists. The model is instructed not to invent facts or commitments. Review every draft before using it.

## What is implemented

| Requirement | Current implementation | Important gap |
| --- | --- | --- |
| Scheduled, short-first brief | Local scheduler, glance card, source-grounded AI priority, detail sections | Process must remain running; no push delivery |
| Calendar and approval | macOS Calendar read-only sync plus ICS import; suggestions only | No confirmed calendar write flow |
| A Inbox/deadlines | QQ Mail/Gmail/EML import, rule triage, ISO/slash/English/Chinese dates, OpenAI reply draft | Accuracy unmeasured; rule triage is limited |
| B News/social digest | Configurable RSS, duplicate title suppression, recency label, useful/skip feedback | Newsletter/YouTube transcript parsing and cross-source semantic deduplication incomplete |
| C AI learning radar | arXiv AI/CL feeds and interest-ranked reading path | Model/tool and leaderboard sources incomplete |
| D/E Planner & life admin | Local email-only reminders with persistent actions; weekly time-block proposals, deterministic constraints, optional AI planner/extractor, slippage replanning | No push reminders; no real-notice validation; held-out evaluation still needed |

The planner does not make calendar changes or perform external transactions. AI extraction is opt-in; planner AI can be disabled from settings.

## Evaluation to complete with your team's data

Create a held-out set before tuning: at least 50 real emails/notices for A and five days of top-five user ratings for B. Redact personal information in shared reports. Compare the same inputs and prompt with plain ChatGPT or Claude. Report A triage accuracy, deadline recall/precision, misses and invented deadlines separately, and B top-five ratings and missed important stories. For the chosen third primary module, report C relevance and reading-path quality or E correct, missed, and false reminders.

Fill the CSVs under `evaluation/` with held-out labels, planner cases, and paired baseline results. In `life_admin_labels.csv`, encode each expected/predicted reminder as `category|YYYY-MM-DD`, with multiple reminders separated by semicolons. In `planner_cases.csv`, provide JSON arrays for tasks, calendar events, and recorded agent/baseline blocks; each block should identify its `task_id`. Then run `uv run python evaluate.py`. The runner reports life-admin reminder precision/recall and planner constraint violations for recorded agent/baseline plans. Empty templates produce no claimed scores. Do not enter real personal data into a shared repository; redact PII before adding any examples.

For development comparisons against the labelled EML test set, import and run extraction on `dataset_test` first, then run `uv run python export_life_admin_comparison.py`. The exporter reads the local database read-only, matches labels to imported mail by Message-ID, and compares current-hash clear AI extraction items when available; otherwise it falls back to the deterministic mail extractor. Only bill, renewal, and appointment entries are compared, by due date within each email. Category differences among those three types still count as correct; appointment time is not compared. Correct rows show both labels' categories. It writes `correct.csv`, `missed.csv`, `wrong.csv`, and `summary.json` under `data/life_admin_comparison/`. It does not call an AI service or include message bodies in the exports. Use `--dataset`, `--labels`, `--database`, and `--output` to select other local inputs and destinations.

To run a fresh AI extraction comparison without reading or writing the app database, run `uv run python run_life_admin_ai_comparison.py`. This makes one Responses API call per labelled email (60 by default), using the `API.txt` beside the script, and writes the same comparison files under `data/life_admin_ai_comparison/`. The subject, received date, and message body are sent to OpenAI for each EML; only use data you are permitted to send to that service. The API key is not printed or written to the output.

`Evaluation.pdf` must explain sampling, baseline setup, per-category results, and **at least 10 individually analysed failure cases**. Do not claim results until the real evaluation is run. Keep a separate development set; if you tune on a set, report a held-out result too.

## Submission reminder

The project guide requires a public repository with `uv.lock`, clean `uv sync`/`uv run`, a working interface, a live demo, documentation, and a final `GroupNN.zip` with the six exact filenames. Presentation materials have an earlier deadline than the final zip. See the two course PDFs for full rules.
