# Discover source access and course-scope decision

Reviewed December 9, 2026 (Asia/Singapore). This is an engineering recommendation and a draft for the team leader/instructor. It does not grant publisher permission, change course requirements, or record an instructor decision. No question below has been sent.

## What the course actually says

The supplied **Capstone_Project_Tracks_v2.pdf, page 2**, Module B description says:

> Reads your RSS, Reddit, newsletters and YouTube transcripts, removes duplicates, gives a short "what changed since yesterday", and learns from what you open and skip. Official APIs or RSS only, no scraping against a site's terms

The same page requires the user to rate each daily top five against a generic digest over at least five days and identify important missed stories. Its separate **Example data** row lists services including RSS and the Reddit API. The example label does **not** label the four formats in the Module B description optional. Neither the supplied Tracks nor Spec states that a retired source or manual file import automatically waives any requirement. Treat Reddit coverage and acceptance of manually supplied newsletter/transcript text as unresolved until the instructor clarifies them.

**Capstone_Project_Spec_v2.pdf, pages 4-5**, refers to the track-specific minimum and additionally requires a plain ChatGPT/Claude baseline with the same prompt, an explained evaluation set, category results, and at least ten individually analysed failure cases across the project. Parser tests, synthetic feedback, controlled dates, and autonomous agents cannot replace the required participant ratings. **Tracks page 1** also requires a scheduled combined morning brief, calendar reading, and confirmation before external actions; Discover-only evidence does not establish the team's other requirements.

Evidence checked: the stored full-text extracts of both supplied PDFs, the rendered Tracks page 2, and the existing course study notes. Original PDF wording controls where a summary is ambiguous.

## Source decisions

Technical availability, permission to use content, and acceptance for course credit are separate questions. The historical BBC/Guardian runs and newsletter/transcript imports remain valid records of what the program did; they do not establish publisher permission or complete Module B.

| Source or method | Evidence and present limitation | Recommended decision |
| --- | --- | --- |
| Reddit RSS | Reddit's official November 10 changelog confirms RSS support ended **November 13, 2026**, with no replacement for feeds outside a moderated community. [Reddit announcement](https://support.reddithelp.com/hc/en-us/articles/55472297340308-Changelog-November-10-2026). | Keep the retired-source diagnostic. Do not restore `.rss`, use mirrors/proxies, or represent generic RSS as Reddit support. |
| Reddit API / Devvit | The current policy requires explicit API approval; moderation access is restricted to moderation. No team approval is evidenced. Devvit is not automatically a permitted general news-export route. [Responsible Builder Policy, updated October 5, 2026](https://support.reddithelp.com/hc/en-us/articles/42728983564564-Responsible-Builder-Policy). | Access is pending. The leader may pursue the supported request route or an instructor scope decision. No registration, request, OAuth, or account action was performed for this review. |
| Guardian RSS | [RSS help](https://www.theguardian.com/help/feeds) describes personal, non-commercial use. [Current terms, section 3](https://www.theguardian.com/help/terms-of-service) restrict AI and aggregation without approval. | Hold new Discover collection pending clarification. Keep historical technical results labelled as such. |
| BBC RSS | Current [BBC terms](https://www.bbc.co.uk/usingthebbc/terms/) and [global terms](https://www.bbc.com/pages/terms-of-use) could not be retrieved with the research tool. The official [2022 PDF, section 15](https://downloads.bbc.co.uk/usingthebbc/bbc_terms_of_use_19September2022english.pdf) contains conditional RSS permissions but is historical. A successful feed request does not resolve current terms for this application. | Use a clearer alternative for new study packets until current applicable terms are checked. Do not claim current BBC approval from the old PDF or feed availability. |
| EFF RSS and EFFector newsletter | The official [RSS directory](https://www.eff.org/rss) lists EFF Updates; [EFFector](https://www.eff.org/effector) supplies newsletter archives. EFF's [copyright policy](https://www.eff.org/copyright) licenses its original material under CC BY 4.0 unless noted otherwise; third-party content needs separate treatment. | Preferred initial source for personal study: EFF-original text with author/publisher, source link, license, and an indication of excerpting. Do not treat every quotation or external asset as EFF-licensed. Newsletter import remains a course-scope question. |
| NASA RSS / publisher-supplied transcript | NASA provides an official [feed directory](https://www.nasa.gov/rss-feeds/), [educational/informational use guidance](https://www.nasa.gov/nasa-brand-center/images-and-media/), and a [December 2026 transcript linked to its video](https://science.nasa.gov/solar-system/skywatching/skywatching-tips/whats-up-december-2026-skywatching-tips-from-nasa/). Acknowledge NASA; third-party assets and endorsement restrictions remain. | Secondary source after item-level credit checks. Prefer original text; exclude unverified third-party media. The broad feed must not be assumed to contain only news releases. Publisher transcript import is not a YouTube caption API integration. |
| MIT OpenCourseWare transcript | The publisher's [terms](https://ocw.mit.edu/pages/privacy-and-terms-of-use/) state CC BY-NC-SA 4.0 with attribution, non-commercial and ShareAlike conditions. The historical lecture fixture validates parsing but lacks a verified full video publication timestamp. | Suitable for clearly attributed historical input validation under its license. Do not relabel an old or undated lecture as current news or claim automatic YouTube retrieval. |
| Arbitrary public YouTube captions | Official [`captions.download`](https://developers.google.com/youtube/data/reference/rest/v3/captions/download) requires permission to edit the video's captions; the [implementation guide](https://developers.google.com/youtube/data/guides/implementation/captions) describes authorized OAuth. Public viewing alone is not this permission. | Use creator-supplied text/VTT or separately licensed publisher transcripts. Do not use undocumented caption extraction, third-party downloaders, or assume an API key unlocks other creators' captions. |
| TLDR / a participant's other newsletters | The reviewed [TLDR terms](https://tldr.tech/terms) do not establish a general content-reuse license for this workflow. Previous successful TLDR import is technical evidence only. A subscriber's consent also does not settle publisher rights. | Prefer explicitly licensed material for new shared evaluation packets. Keep other supplied texts local pending the relevant rights and course-scope decisions; do not publish full issue bodies. |

## Small availability check

Two anonymous, bounded HTTPS requests were made on December 9 at **20:53 Singapore / 12:53 UTC**, without credentials, redirects, article-page scraping, paid calls, or stored response bodies. The initial restricted-shell attempt failed at DNS; the permitted network attempt produced:

| Official endpoint | Observed response | Interpretation |
| --- | --- | --- |
| [EFF Updates](https://www.eff.org/rss/updates.xml) | HTTP 200, RSS, 509,900 bytes, 50 items; first item timestamp `2026-12-08T20:22:30Z` | A usable feed candidate. This probe does not establish Discover parsing, ranking, all items' rights, or relevance. |
| [NASA feed](https://www.nasa.gov/news-release/feed/) | HTTP 200, RSS, 324,435 bytes, 10 items; first item timestamp `2026-12-09T05:05:00Z` | A usable feed candidate requiring content/credit checks. No guarantee of ten eligible or independently useful stories. |

## Recommended next path

1. The implementation owner has selected **EFF Updates and NASA RSS** to replace the default, example and live-check feed choices, with interests in practical AI, science/space, privacy and security. Preserve original source/dates, provide attribution and license information, and check the actual selected items for third-party exceptions before participant study or sharing. Validate both sources through the production pipeline before making a new success claim; configuration changes alone are not validation.
2. Keep the candidate pool, interests, ranking code and baseline procedure fixed before participant evaluation. Do not force newsletter/transcript entries into the top five, rewrite dates, fill sparse lists, or count a different profile as evidence of comparative quality. Report source coverage and any sparse day honestly.
3. Keep scheduled-operation evidence, technical import tests and the actual five-date participant comparison separate. An RSS-only study can proceed as limited evidence while the scope questions remain open; it cannot be called full Module B compliance on this document's authority.
4. Keep existing historical results intact and add the current source decision beside new evidence. Permission to read a feed does not authorize publishing full content or sending it to a model provider; use licensed, attributed excerpts and record the approved evaluation context.

## Questions for the leader/instructor (draft; not sent)

1. Since Reddit officially retired RSS and our team has no confirmed approved API access, may Module B use explicitly licensed official RSS instead, with Reddit reported as an external limitation? If not, what approved route or reduced scope would you accept?
2. Does manual import of publisher-authorized newsletter text and creator/publisher-supplied YouTube-associated transcripts satisfy those Module B input types under the "official APIs or RSS only" wording, or must they be automatically retrieved through an approved interface?
3. May we run the five-date top-five comparison on a fixed EFF/NASA source pool and report any days with fewer than five eligible items, or is a larger predeclared licensed source pool required? We will retain actual participant ratings, the plain-model baseline and important-miss records either way.

This document changes no runtime source configuration by itself. The implementation owner must apply and verify any approved source-profile changes. Existing private profiles and explicit `--sources` files can override new defaults: inspect their source lists before starting collection; changing examples does not migrate them. Instructor acceptance, Reddit access, publisher clarifications and participant observations remain unconfirmed here.
