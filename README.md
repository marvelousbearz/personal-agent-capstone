# Personal Agent (SC6117 Track 1)

A local, single-user morning brief with a glanceable first screen and expandable detail. It combines Apple Calendar events, email deadline candidates, RSS news, an arXiv learning radar, suggested study/exercise blocks, and life-admin reminders. The Apple Calendar bridge only reads events; Outlook and optional Gmail connections use read-only scopes. The app never sends mail or changes a calendar.

## Quick start

Requires Python 3.11+ and [uv](https://docs.astral.sh/uv/). From this directory:

```bash
uv sync
uv run python personal_agent.py seed-demo
uv run python personal_agent.py serve
```

Open <http://127.0.0.1:8765>. `seed-demo` uses clearly marked synthetic data. To generate a brief as JSON: `uv run python personal_agent.py brief`. Keep `uv run python personal_agent.py schedule` running to generate a brief daily at the time in `data/config.json` (default 07:30, Asia/Singapore). The local scheduler is process based; arrange for it to start at login for unattended use.

For AI features, put the complete OpenAI API key in `API.txt` beside `personal_agent.py`, with no other text. The app reads that file whenever it starts, so reopening the webpage needs no key entry. `API.txt` is ignored by Git and takes precedence over an old `OPENAI_API_KEY` shell value. Restart a running server after editing the file. Keep the file private because it contains a plaintext credential.

On macOS, click **Update** on the home page, or run `uv run python personal_agent.py sync-apple-calendar`. The button reads Apple Calendar, rebuilds the brief, and asks the AI to choose a priority when an OpenAI API key is configured. The first run may ask for Calendar automation permission. The bridge reads events from calendars visible in the macOS Calendar app for the next eight days. It does not change events and needs no Google OAuth JSON. If access is denied, allow Calendar access for the app running the command in **System Settings → Privacy & Security → Automation**, then retry. On other operating systems, use the ICS import below.

To customise, copy `config.example.json` to `data/config.json` and edit it. `data/` is ignored by Git. No credential or personal content should be committed. The app stores a local SQLite database in `data/agent.sqlite3`.

## Interface

The interface is styled as a notebook. Seven bookmarks along the page edge switch between Overview, Calendar, Inbox & deadlines, Discover, Learning radar, Schedule, and Life admin; on narrow screens the bookmarks become a horizontally scrollable strip. Overview acts as the notebook index and contains the agent recommendation and key counts, while detailed lists remain on their own pages. Each page has a contextual action and an information panel so sparse data remains useful. Actions return to the page where they were started. **Update** shows a loading state while it reads Apple Calendar and rebuilds the brief. Keyboard focus indicators and reduced-motion preferences are supported. The motion and interaction details were inspired by [UI Moments](https://github.com/guanmo-ai/ui-moments); this interface is implemented with the app's own HTML and CSS and does not bundle the gallery's components or dependencies.

The interface is branded Daybook. Overview features a prominent live clock beside today's focus. It displays hours, minutes, seconds, the date, and the configured local timezone. The seconds ring and digit transitions run entirely in the browser, respect reduced-motion settings, and make no network or API requests. The page refreshes at midnight so the brief and clock stay on the same day.

The Calendar page also has a **Daily Tarot** card. Click the card to draw one of the 22 Major Arcana cards and request a short Chinese reading from the OpenAI API. Click the revealed card again to redraw; each redraw picks a different card from the immediately previous one and makes a new API call. The card shuffles while the request runs, then flips to reveal the result in place; reduced-motion preferences are respected. The latest successful reading for the date is stored in local SQLite, so reopening the page shows that reading without another API call. A failed redraw keeps the previous reading. Only the date, card name, and card symbolism are sent for this feature; calendar events and email are not included. The reading is for entertainment and reflection, not factual prediction or professional advice. A configured `OPENAI_API_KEY` is required; the UI shows a setup hint when it is missing.

## Outlook connection (Inbox and Life admin)

Select **Sync Outlook** in either page. Enter your Outlook or Microsoft 365 email address in the dialog, then sign in on Microsoft's page the first time. Users never enter an application ID or email password in the dialog. The OAuth token is saved in owner-only `data/microsoft_token.json`; later syncs only need the email address. The app imports up to 100 Inbox messages from the last 30 days using delegated `User.Read`, `Mail.Read`, and `offline_access` scopes.

The app owner must configure Microsoft sign-in once before anyone can connect. [Register an app with Microsoft](https://learn.microsoft.com/en-us/graph/auth-register-app-v2), choose an account audience that includes your personal Microsoft account or work/school account as appropriate, and add a **Mobile and desktop applications** redirect URI of `http://localhost/outlook/callback` plus delegated Microsoft Graph `User.Read` and `Mail.Read` permissions. Put the resulting **Application (client) ID** in local `data/config.json` as `{"microsoft_client_id": "YOUR-CLIENT-ID"}` or set `MICROSOFT_CLIENT_ID` in the server environment, then restart the app. The port is supplied by the running local server and [ignored for localhost redirect matching](https://learn.microsoft.com/en-us/entra/identity-platform/reply-url). A work/school administrator may need to allow consent. Outlook sign-in requires network access.

## Optional Gmail connection

If you want live Gmail triage, create a Google Cloud OAuth **Desktop app** client with the Gmail API enabled. Download its client JSON to a private location. The app requests only the `gmail.readonly` scope. In test mode, add your Gmail address as a test user in the OAuth consent screen. **Apple Calendar sync does not need this file.**

```bash
export GOOGLE_CLIENT_SECRET=/private/path/to/client_secret.json
uv run python personal_agent.py connect-gmail
uv run python personal_agent.py sync-gmail
```

The browser consent flow uses a temporary localhost callback and PKCE. The token is saved with owner-only permissions under `data/`. Gmail sync reads up to 100 emails from the last 30 days. Gmail API access and live feeds need network access. Never place the client secret or token in the public repo.

For offline data, use `uv run python personal_agent.py import-ics calendar.ics` and `uv run python personal_agent.py import-eml path/to/eml-dir`.

## Where the AI agent is used

The app loads `API.txt` at startup; `OPENAI_API_KEY` remains an optional fallback when the file is absent. You may also set `OPENAI_MODEL`. On **Update** or scheduled generation, the app gathers calendar events, deadline candidates, and available time blocks. It sends the **event titles, dates, deadline subjects, and suggested blocks** to the [Responses API](https://platform.openai.com/docs/api-reference/responses). The model chooses one priority from supplied source IDs and suggests a next step. The app validates the chosen ID and displays the original source title; it never lets the model create a calendar event or deadline. An unchanged brief reuses its cached recommendation. If the key is absent or the API fails, the page says so and still shows the rule-generated brief.

Run `uv run python personal_agent.py brief --ai` to request the same AI recommendation from the CLI. Without `--ai`, the command displays the cached recommendation without making a model call.

The model also proposes a reply for a selected email. Find an email ID in `data/agent.sqlite3` and run:

```bash
uv run python personal_agent.py draft-email 'message-id'
```

It prints a draft for review; no send endpoint exists. The model is instructed not to invent facts or commitments. Review every draft before using it.

## What is implemented

| Requirement | Current implementation | Important gap |
|---|---|---|
| Scheduled, short-first brief | Local scheduler, glance card, source-grounded AI priority, detail sections | Process must remain running; no push delivery |
| Calendar and approval | macOS Calendar read-only sync plus ICS import; suggestions only | No confirmed calendar write flow |
| A Inbox/deadlines | Outlook/Gmail/EML import, rule triage, ISO and English month dates, OpenAI reply draft | No PDF extraction; accuracy unmeasured; rule triage is limited |
| B News/social digest | Configurable RSS, duplicate title suppression, recency label, useful/skip feedback | Newsletter/YouTube transcript parsing and cross-source semantic deduplication incomplete |
| C AI learning radar | arXiv AI/CL feeds and interest-ranked reading path | Model/tool and leaderboard sources incomplete |
| D Time planner | Calendar-aware deep-work cap and exercise blocks | No persistent tasks, deadline buffers, sleep planning or slip replanning |
| E Life admin | Renewal/bill reminders detected in mail with source | No real-notice validation or reminder delivery |

The three primary demo modules are **A, B, D**, with partial C and E. The course values depth over breadth, so the evaluation must focus on the primary modules and report missing capabilities honestly.

## Evaluation to complete with your team's data

Create a held-out set before tuning: at least 50 real emails/notices for A, five days of top-five user ratings for B, and diverse calendar/deadline scenarios for D. Redact personal information in shared reports. Compare the same inputs and prompt with plain ChatGPT or Claude. Report A triage accuracy, deadline recall/precision, misses and invented deadlines separately; B top-five ratings and missed important stories; D overloaded days, work after deadline, and skipped exercise. If you claim C or E as evaluated modules, also do their specified relevance/realness or correct/missed/false-reminder checks.

Fill the CSVs under `evaluation/` with held-out labels and paired baseline results. Then run `uv run python evaluate.py` (or pass a brief JSON path to also check calendar overlaps). Empty templates produce no claimed scores. The structural D check does not replace human assessment of deadline timing and exercise compliance.

`Evaluation.pdf` must explain sampling, baseline setup, per-category results, and **at least 10 individually analysed failure cases**. Do not claim results until the real evaluation is run. Keep a separate development set; if you tune on a set, report a held-out result too.

## Submission reminder

The project guide requires a public repository with `uv.lock`, clean `uv sync`/`uv run`, a working interface, a live demo, documentation, and a final `GroupNN.zip` with the six exact filenames. Presentation materials have an earlier deadline than the final zip. See the two course PDFs for full rules.
