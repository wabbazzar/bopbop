# BopBop PWA

Build both apps from the same checkout. `npm run build` writes the private
assistant to `build/`. `HOUSEHOLD=1 npm run build` writes the household app to
`server/household/build/`. Run them in sequence because Vite shares temporary
state. Only the private build uses the gateway, harness, tools and shared
context described below. Household development disables the private API proxy.

## Household app

See [household terminal and image handling](household-terminal.md) for the
private terminal, passkey, vision requests and deployment dependencies.

The public sign-in screen opens a personal chat and a short list of connected
apps. Pearl floats above the composer and shrinks when messages need space.
On desktop, account summaries sit beside chat. On mobile they move below it,
then give way to the keyboard and thread. The header retains Settings and TV.
After replies, Pearl settles into a smile with crescent eyes. Settings puts
connected apps beside Google and chat controls at widths of 820px and up.
On smaller screens the sections stack in a single scrollable sheet.
Settings → Text size adjusts the main page and sheets from 90% to 150%.
The preference belongs to this account on this device. Input text stays at
least 16px. Terminal keeps its own controls.
Sky #e0f2ff frames the character. Sheets use #f9faff with #202644 text,
#4d5978 secondary labels, #5142b5 actions and #09644f status text.
A fixed surface covers the iOS status bar sampling area in both themes.
The tab icon uses Pearl’s outline with a transparent background. Chat switches
from the pastel smile to an amber thinking face while a turn is in progress,
including tool use. Finishing or failing a turn restores the smile. The
installed app icons remain independent of tab activity.
Check narrow screens, large text and an installed iPhone app after OS changes.

```sh
npm ci
HOUSEHOLD=1 npm run check
HOUSEHOLD=1 npm run build
python3 -m venv /tmp/bop-test-env
/tmp/bop-test-env/bin/python -m pip install -r server/household/requirements.txt
/tmp/bop-test-env/bin/python -m unittest server.household.test_home server.household.test_daily server.household.test_tools
npx playwright install chromium webkit
/tmp/bop-test-env/bin/python server/household/browser_fixture.py
```

The browser check starts a disposable loopback TLS server with fake accounts,
app summaries and remote responses. Check real devices separately.

- Install the contents of `server/household/build/` at `/opt/bop-home/build`, the pinned Python
  environment at `/opt/bop-home/venv`, and web, bridge, snapshot and enroll
  modules plus agent, apps, artifacts, transcript, daily, review, usage, indicators, models, search, connected, toolbox, connector, mail_filters and google_link
  from `server/household/` under `/opt/bop-home/server`. Install
  `src/lib/controls.json` beside `usage.py` and
  `bin/bopbop_inference.py` beside `bridge.py`. Include `server/household/templates/info.html`
  at `/opt/bop-home/server/templates/info.html` for the public `/about` and
  `/privacy` pages. The code and build are root-owned.
  Restart the web worker after every build to refresh its script hashes.
- Use the system units and Caddy fragment in `templates/household/`. Supply
  the public hostname, source root, source owner and TV address locally.
  The root-only site file supplies `ORIGIN=https://house.example.com`.
  Use dedicated web, bridge and Google accounts with restricted sockets.
  Never proxy the private gateway on this origin.
- Start the web service to initialize the database. Run `enroll.py DB USER FILE`
  as the web identity with a new private file. Deliver each code separately.
  A code expires in seven days and is consumed when a password is set.
  New web sign-ins last 30 days from login. Opening the app does not extend
  that deadline. Existing sessions keep their original expiry. Sign out to
  revoke a session early. Terminal retains its separate lock and 12-hour
  deadline. Signing in restores the current chat.
  New chat starts a new thread. Settings changes leave the thread visible.
  Local models share recent context. Connection changes and switching to,
  from or between cloud models clear the model context.
  Show earlier chats reveals previous messages. Delete chat history in
  Settings removes all of the signed-in member’s saved exchanges.
- The summary timer reads an operator-owned mapping with `sources` for
  shredly, quizly, bopthere and members, and `profiles` keyed by login.
  Map Shredly and Quizly by user ID and BopThere by membership username.
  A null entry leaves the service unlinked. Only the mapped aggregates reach
  the web worker. They expire after five minutes. Settings controls which
  summaries reach the browser. General Chat prompts omit these summaries.
  Linked sites keep their own logins.
- The paired Sony remote uses Android TV Remote credentials. Quick launch
  accepts configured packages only. Pins are personal. Requests are shared.
  Find on TV opens the Play Store for on-screen approval. Chat has no remote
  control tools. Local models are selected per account.

### Artifacts

Open the folder in the header or use **+ → Recent & saved artifacts**.
The composer stages one file from paste, drop or the file picker. Remove it
before Send to discard the draft. Sending uploads the original to your account
before inference, so a failed answer can leave a file in Recent. Choose
**View attachment** on a saved exchange to open it again. Pasted text stays
a normal draft. At 800 characters the composer offers to save a separate
text file. A paste that would overflow the message limit offers file options.

Use **Upload** for a group or to keep a file without sending it to a model.
Search by name, source, type or project. Use the star to keep a file, then
open **Details & actions** to rename or delete it. Recent expires after
30 days from upload or resubmission. Opening a preview doesn't extend that
period. Unstarring restarts it. Deleting chat history leaves Artifacts intact.
Deleting a file leaves the text of the exchange intact.

Recent and Saved show previews as you scroll. The library returns reduced
images and short text excerpts. HTML excerpts are plain text and can't run
scripts. A group uses the first image available as its cover and shows the
file count. The browser reads nearby PDFs and videos up to 12 MiB each
and audio up to 4 MiB to show first pages, stills and waveforms. Larger
media, images over 24 megapixels and unsupported files keep a type label.
Previews stay in memory while the library is open and never enter chat.
On a phone, hold a word and drag the selection handles to copy part of a
chat message or an open text document. A PDF needs embedded text for this.

Chat accepts images, short UTF-8 text including code, CSV and Markdown, and
text-based PDFs. Browser PDF extraction sends the extracted text for one
turn. The combined message and text limit is 3,000 characters for cloud
and 10,000 for local, subject to the serialized prompt limit. The composer shows where each image will go.
Claude and Codex receive a resized JPEG with metadata removed when selected.
Other choices use the configured local vision model. The original stays in
Artifacts. A follow-up uses the earlier text, and the image is sent only on
the attachment turn. Local turns stay out of cloud context.
Video, audio and other downloads can be kept without attaching them.
Only run trusted, self-contained HTML. Reports use an opaque sandbox with
inline scripts and blocked network fetches. External assets won't load.

The library uses one SQLite database under the web state directory per
member, identified by a server-side hash of the authenticated login. Identical
bytes deduplicate within a library and record their sources. Each household
library holds up to 3,000 files or 1 GiB, with a 32 MiB file limit. Cleanup
runs on access and through the review timer. Exclude the artifacts directory
from account backups. Deploy the updated Caddy body limits and header filter
with the worker. The build copies the pinned PDF.js modules into the output.
Only the owner can [include private files](household-terminal.md#private-artifacts).

### Button usage and weekly reviews

Set `BOPBOP_BUTTON_USAGE=1` on the household web worker to enable
**Settings → Heat maps → Chat** for the configured Terminal owner. This is off
by default. Other members have no tracker or report access. Choose **Terminal** in the same section for the separate
[Terminal report](household-terminal.md#button-usage). It requires the Terminal
shortcut, private access and its own opt-in. Closing it returns to Settings.
Keep `buttons.db` in each service's state directory out of backups.

Each service combines the owner's devices in its own server database.
The reports group by viewport width, so rotating or resizing a browser
can change the layout bucket. Opening a report from another device shows
the same saved totals. No device identifier enters the usage database.
Compare Phone (through 740 CSS pixels) and Wide over seven days or up to four
completed Monday–Sunday weeks in Central time. Pick the screen you want to
inspect. The map recreates the layout using generic content and the shared
control catalog. Hover, focus or tap a button to inspect its press count,
share of presses, days seen and top-third presses without activating it.
Blue through coral indicates increasing usage on a square-root scale.
The peak is shared across screens for the selected layout and period,
excluding report controls, commands and pairs. Zero means a control was
visible without a press. A dash means there is no recorded data.
Use **All controls** to locate a recorded button on the map. Slash commands
and two-step actions have their own rankings. A dot marks a new review.
The daily review timer generates the previous week's recommendations on
Monday, with catch-up when opening the report. The server generates
suggestions and leaves the layout and key bindings unchanged. A control
can be suggested for moving into More after at least three visible days
with zero presses and 15 eligible presses across that layout. Frequent
high reaches, repeated commands and common action pairs can suggest new
shortcuts. Only presses and explicit submissions provide evidence for
these suggestions. Direct terminal typing is excluded.

The browser batches counts by fixed action ID, including selected pairs
used within six seconds and presses on controls in the upper third.
The service keeps daily totals for 35 days. Only a recognized leading slash
command name in a text submission gets its own count. Other command names
are grouped. Arguments, drafts, filenames, exact positions and conversation
content stay out of these statistics. See [ticket 010](tickets/010-button-usage.md)
for coverage and limits.

### Household model settings

The web and bridge units read the same optional root-owned file at
`/etc/bop-home/models`. Install both updated unit templates and reload systemd
when adopting this configuration. Restart both workers together after changes.
The default Ollama choices are Qwen 3 4B, Gemma 3 12B and GPT-OSS 20B.
Qwen is the initial selection. GPT-OSS uses low reasoning effort for chat.
Gemma handles images regardless of the selected local text model.
For a local OpenAI-compatible Chat Completions server, a sample file is

```ini
BOPBOP_LOCAL_PROVIDER=openai
BOPBOP_OPENAI_PORT=1234
BOPBOP_HOME_MODELS='{"local-text":"Local text","local-vision":"Local vision"}'
BOPBOP_HOME_VISION_MODEL=local-vision
```

Replace the keys with IDs served on the host. Models must support structured
JSON replies. The first model is the fallback for new members and retired
selections. With a custom list, omit the vision setting to disable local image analysis.
The bridge validates the model independently of the browser and connects
only to the loopback inference endpoint. Keep this file free of secrets.
Neither the browser nor chat messages can specify a host or enable tools.

### Optional household cloud chat

The household web worker stays restricted to UNIX sockets. Install `cloud.py` and `search.py`
beside `models.py` and the `bop-chat@.socket` and `bop-chat@.service` templates
in the system unit directory. Apply the template's start limit of 32 in ten
seconds. A short tool exchange can otherwise exhaust systemd's default
five starts and leave the socket offline. The per-member Chat limit stays
at ten turns per minute. Each socket activates a fresh process for one
bounded request. The service expects Python 3.12 at the path in `ExecPaths`.
Adjust that path for the installed interpreter. Keep the web worker and
provider workers on separate identities.

For each enabled provider, install a root-owned instance drop-in under
`bop-chat@PROVIDER.service.d/login.conf`. The Claude example uses the CLI
login from a dedicated operator home. Substitute the actual paths.

```ini
[Service]
LoadCredential=login:/home/user/.claude/.credentials.json
BindReadOnlyPaths=/home/user/.local/bin/claude:/run/bop-cli
```

For `codex` use the ChatGPT login at `.codex/auth.json` and the Codex executable.
Use current CLIs with the isolation flags in `cloud.py`. Both run without
persistent sessions, user configuration, shell tools or project access.
They use their own subscription limits and data policies. Refresh an expired
login through the original CLI. For `openrouter`, use only
`LoadCredential=login:/etc/bop-home/openrouter.key` with a root-only API key.
Leave input/output logging off. Select ZDR only in the account or guardrail
for defense in depth. Each request checks the
[OpenRouter ZDR catalog](https://openrouter.ai/docs/guides/features/zdr),
excludes Safety Retention, pins Groq and disables collection and fallbacks.
Catalog failures block the request. Provider usage metadata and legal
exceptions are separate from routine prompt retention.

Reload systemd and enable the matching socket instances, such as
`bop-chat@claude.socket`. Set these values in the web service environment
and restart the web service. Omit unavailable providers. The default is local only.

```ini
BOPBOP_HOME_CLOUD_MEMBERS="operator member"
BOPBOP_HOME_CLOUD="claude codex openrouter"
```

Use exact, space-separated household logins. Each listed member can select
cloud models in Settings using the owner’s plans and OpenRouter credits.
Members keep separate settings and chat histories. Terminal access still
requires the separate `TERM_OWNER` login and Tailscale. The default also requires a passkey. If the
member list is absent, the legacy `BOPBOP_HOME_CLOUD_OWNER` setting enables
one login. An explicitly empty list disables cloud access for everyone.

The browser sends its
selection with each turn. A stale selection or revision cannot redirect a
local message to the cloud. The text envelope lists the Central date and enabled app IDs. It excludes
member identity, summary values, app records and private lookup results. Only prior text exchanges since the last
context change with that same cloud model are eligible. For image uploads,
the server requires the same destination displayed by the composer.
A client that only knows the older local image protocol cannot send an
image to a cloud provider. No cloud failure retries through another service.

### Optional web search

Set `BOPBOP_HOME_SEARCH=1` on the web service to enable native search for
the signed-in plans. Claude Code gets only WebSearch and Codex gets live
web search. They can search and refine a query during an ordinary chat or
photo turn. Use `/search` or `/web` for an explicit request. The household
workers still disable shell tools, project access and session persistence.
Search terms may include details from the conversation. These searches use
the selected plan's policies and quota and bypass NaughtyBot.

If Codex ships a separate code mode host, add a drop-in to
`bop-chat@codex.service.d/` to place the helper beside the CLI.

```ini
[Service]
BindReadOnlyPaths=/home/user/.codex/packages/standalone/current/bin/codex-code-mode-host:/run/codex-code-mode-host
ExecPaths=/run/codex-code-mode-host
```

Local and OpenRouter chat use the optional NaughtyBot connection for
`/search` and `/web`. Inferred and model-proposed searches show the query
for confirmation in the same context. With any model, `/naughtybot` followed
by public keywords explicitly chooses NaughtyBot. Its results go back to
the selected model with native web tools disabled for that turn. The server
appends links from actual search results. If the connection is off, blocked
or unavailable the request fails without trying another provider.

Install the root-owned `bop-naughtybot.socket` and `bop-naughtybot@.service`
templates on the Docker host running NaughtyBot. The socket accepts one
bounded JSON string per connection from the web worker. The unit runs a
fixed command inside the existing search container as its configured
unprivileged user. Set the unit's `NAUGHTYBOT_CONTAINER` to the deployed
container name if it differs. Use a trusted image with the NaughtyBot
`server.search` function in `/app`, configured private rules, Brave key and
Canadian Proton VPN tunnel. The web worker gets no Docker access, key,
rules, VPN credentials or private browser session. The reader and site
renderer are unavailable through this socket. Opening a result uses the
device's connection.

Enable `bop-naughtybot.socket` and set `BOPBOP_HOME_NAUGHTYBOT=1` on the
web service to offer this paid search connection to household members.
Each member can turn it off in Settings → Connected apps. Optionally set
`NAUGHTYBOT_URL` to the private HTTPS address for the terminal owner's
My apps shortcut. The standalone page still enforces Tailscale identity.
Keep this URL out of model prompts. When upgrading from the shared Codex
search worker, retire `bop-chat@search.socket` and its login drop-in after
installing the new workers. Reload systemd and restart the web and bridge
services after updating their files.

### Personal summaries and the morning brief

Use the summary timer for per-member BopThere outings, the movie library,
the reader catalog and progress, Memos counts and Signal activity.
Assign single-owner sources only in that user's mapping. The indicators
timer reads aggregate Immich data and local Signal health on a fixed
schedule. Restrict this job to a trusted host with Docker access. The
public worker receives a one-way summary of the approved fields.

Set a Google Web client redirect to the origin with a trailing slash.
Enable Calendar and Gmail APIs. Request the exact scopes listed in
`server/household/google_link.py`. Keep the web client file and a Fernet
key in root-only files under `/etc/bop-home` as defined by the service
unit. The Google worker stores encrypted grants. Account linking uses a
ten-minute session-bound state, PKCE, verified email and unique Google
subject. Do not log callback parameters. Test with two independent accounts.

### Gmail filters

In Settings, connect Google and choose **Enable Gmail filters**. The
same-account consent adds [basic mail settings](https://developers.google.com/workspace/gmail/api/reference/rest/v1/users.settings.filters/create)
and [label management](https://developers.google.com/workspace/gmail/api/reference/rest/v1/users.labels/create)
to the existing grant. Calendar creation remains an independent choice.
Add both optional scopes to the Google consent configuration before rollout.

Ask “Create a Gmail filter from reports@example.org” or “Create a Gmail
filter” for an empty form. Enter a sender,
a subject phrase or both. Gmail must match both when both are present.
Review the label and choose whether to skip the inbox. Confirmation
applies to future mail only. BopBop cannot inspect messages or attachments,
forward mail, delete messages or change existing filters.

Chat treats senders and domains as data. A filter follow-up can use the
immediately preceding mail topic in the same context. Only the current
request can prefill fields. The draft expires after 24 hours and belongs
to the current member, thread and linked Google account. The worker checks
for an existing label and identical rule under the member lock. If a write
is unconfirmed, inspect Gmail filters and labels before starting another
draft. Label creation may have succeeded even if the rule failed. Disconnect
clears saved filter drafts and leaves Gmail rules intact.

### Connected chat and Calendar

This section describes the default installation. See the
[household tool pilot](#household-tool-pilot) for optional direct saves and
private model reasoning over app results.

Chat resolves straightforward requests locally. For other turns the shared
instructions in `apps.py` explain the available lookups to the selected model.
A model can request a bounded lookup in its answer. The current request
must also identify the app or a supported personal topic. App names inside
email addresses, hostnames and web links do not select an app or specialist.
Short replies such as “Tell me more” refer to the immediately preceding
app result. An unrelated question starts fresh. A specific recipe note can
still refer back to a selected recipe in the active context.

If a suggested lookup has no supporting request, Chat asks the same model
once for an ordinary answer without app access. A repeated lookup ends in
a request to rephrase. Direct lookups use the signed-in member's enabled
sources. Results are displayed directly
and excluded from subsequent model turns. App content never selects credentials,
URLs, a shell command or a calendar recipient. Counts and latest-item summaries
are limited to the fields the summary worker exports.

For a single-owner Stirberry preview, mount its state directory read-only
in the summary worker using the example in the unit. Set the `stirberry`
source to the mounted cookbook.sqlite3 file. Enable the key only in the
intended member mapping. This exports the most recent 300 recipe titles,
dates, ingredients, steps and timing locally. The browser profile receives
only the count and the configured app link. Install `apps.py` beside the web, bridge and cloud modules.

Chat uses the last eight turns of the active context to find a referenced
recipe or app. References stay local and stop at a new thread or a cleared
context. Ask “What apps can you use?” for the enabled capabilities.
Names and selected recipes link back to the configured services.

For optional Stirberry notes, set `STIRBERRY_URL` to the private origin on
the web and bridge workers. Allow the cookbook host IP in the bridge unit
and set `BOPBOP_STIRBERRY_NOTES=1` on the web worker. The snapshot retains
stable recipe IDs. A note lookup returns up to ten current notes on demand.
The bridge only accepts the configured host and a validated recipe ID, checks
the live title and verifies the saved result. **Save note to Stirberry** submits
the reviewed text against the signed-in member's draft, with an idempotent
token and a 24-hour deadline. Turning off Stirberry invalidates pending drafts.
This integration cannot edit ingredients, remove notes or overwrite recipes.

For example, ask “Use my saved gratin recipe tomorrow and add a start
event well before the concert on my calendar.” The planner requires matching
titles, a single timed event and a usable recipe duration. It uses the high
end of a duration range and states the default buffer (90 minutes for
“well before”, otherwise 60 minutes). Overnight prep is separate.
Unclear matches, partial calendars and missing cook times need clarification.

Google Calendar reads the current week plus the next seven days on the
primary calendar. With the default read-only grant, **Review in Google Calendar**
opens a prefilled draft for the member to save. **Settings → Enable event
creation** separately requests `calendar.events.owned` for the same verified
Google subject. Configure the optional scope on the Google OAuth consent
screen. Existing grants remain read-only. A draft expires after 24 hours or
at its start time. **Review & add event** requires confirmation, then uses
only the stored server draft, with one event ID across retries. The connector
checks the result. No guest, edit or delete operations are exposed.
Disconnect removes the local grant and Google-derived history. Revoke the
permission in Google Account settings to remove the external grant.

The brief shows today and the week in Central time. Date-night plans are
explicitly shared through Sunday. The lookup routes use local facts and
return plain text. A missed match goes to the selected chat model.
The household worker saves 30 completed exchanges per member for up to 35
Central calendar days in a separate chat.db. Each append or reset checks
the member’s current revision. Stale submissions receive 409 and refresh
the view. Each Chat or image submission carries a random request ID. If
the response stalls or disconnects, the browser checks the signed-in
member's history with that ID. It waits for an active turn, displays a
saved reply or offers **Restore draft** and **Discard draft** when delivery
cannot be confirmed. This also covers an HTTP gateway error or a conflict
after the server has saved the turn. The prompt stays available for the
next message. Restore never replaces newer text or attachments. The
unconfirmed draft stays only in this tab until another send, thread
change, dismissal or sign-out. Recovery never resends the message or
attachment. The single threaded-worker
process tracks active IDs in memory. Completed IDs expire with the exchange
and stay out of model prompts.

Loading the profile saves one personal daily brief per Central
date in chat.db for up to 35 days. Updates replace that day's copy and
exclude shared plans. Ask for yesterday, last week or a date. For the
period before archiving began, matching direct answers may be available
as dated chat excerpts. Brief retrieval runs locally and stays out of model
context. Deleting history or changing Google accounts clears saved briefs.
Google link changes also remove direct brief and Gmail lookups.
The model receives up to four prior complete non-lookup turns in the active
chat, newest first for selection, in chronological order in the prompt.
Allow 6,000 serialized characters for history and 14,000 for the whole
payload. The bridge sends earlier questions and answers as alternating user
and assistant messages, followed by the current question. It skips earlier
echoes when building context. A copy of a substantive question triggers one
retry within the existing inference timeout. A second echo returns an error
without saving a turn or advancing the chat revision. Keep chat.db out of backups, usage reports and review examples.
The daily review timer purges expired turns and briefs and clears
expired sessions, weekly plans, and route metrics and submitted examples
older than the 35-day window. It saves a single previous-month aggregate.
Keep review data, grants, sessions and weekly plans out of backups.

### Household tool pilot

This source tree includes an opt-in replacement for individual lookup
routes. See the [ticket sequence](tickets/README.md#household-assistant)
and [original inventory](research/household-connections.md). An unset
`BOPBOP_HOME_TOOLS` leaves the original Chat routing in place. The evening
section and archive are independent of this switch.

Update the web, bridge, cloud, summary and review files together. Include
`connected.py`, `toolbox.py`, `recall.py` and `connector.py` beside the household modules.
The web worker remains restricted to Unix sockets. A private model turn
uses only the selected provider, the question, a scoped list of reads and
bounded tool results. It omits unrelated summaries, prior Chat and web
tools. Model suggestions have read authority only. A server rule must
recognize an explicit request before it can bind a change. Requests for
deletion, payment or external messaging have no automatic executor.

For a read-only trial, start with individual operations in the web worker's
environment. For example, with source mappings already in place, use

```ini
BOPBOP_HOME_TOOLS="quizly.summary quizly.find gmail.unread calendar.events"
```

A bare app ID opts into every supported operation for that app, including
writes when granted. A negative operation such as
`-shredly.schedule_workout_on_date` overrides the app ID. Disable the entire
app pilot to restore legacy behavior. A disabled individual operation can
return unavailable. Existing legacy review cards keep their review flow.
Never replay an uncertain write through a second path.

- **Summary worker.** Add a top-level `details` map beside `profiles` in
  the existing private mapping file. For example, `{"details":{"sample":["quizly","bopthere"]}}`
  enables a member's detailed exports only when those sources are already
  mapped and available. Supported keys are `quizly`, `bopthere`, `folio`,
  `jellyfin` and `immich`. The last three use the assigned library. Enable
  `BOPBOP_PHOTO_DATES=1` on the indicators worker to export photo and
  video counts by capture date plus one ID for that day's latest item.
  The worker includes up to 36,525 dates plus an overflow indicator.
  Map this source only to its owner. The web worker uses bounded results,
  reports truncation and omits these lists from browser profiles. No image
  bytes are attached. The current trip projection normally contains only
  dates. Ask for the home date when a zoned arrival is unavailable.
- **BopThere.** Enable `bopthere.find` and `bopthere.list_trips` with the
  detailed trip feed. Ask “When is my next trip?”, “List my upcoming
  trips” or “Which of my upcoming trips is longest?” A comparison uses
  inclusive calendar days. A trip end date alone cannot confirm arrival
  home. Title searches need a nonempty query. Listing needs no arguments.
- **Quizly.** Install `quizly-study.mjs` beside `snapshot.py`. For a full
  study queue, mount Quizly's server tree and its matching Node dependencies
  read-only for the summary worker. Set `sources.quizly_server` to the mounted
  directory and `sources.quizly` to the database. Quizly's own study digest
  handles shared decks, exclusions, quotas and the learner's day boundary.
  Enable `quizly.activity` for the current streak, yesterday's review count
  and days studied over the last seven study days. A repeat review counts
  as another review. The service uses Quizly's own study-day boundary.
  A failure of this configured reader leaves the queue unavailable. Without
  the module only custom decks are covered by the legacy query.
- **Stirberry.** Install the cookbook server with `/api/cookbook/tools`,
  section reads and append receipts before enabling the pilot. It requires
  the existing single-cookbook mapping, URL and notes connection. Try
  `stirberry.summary stirberry.stirberry_find_recipes stirberry.stirberry_get_recipe stirberry.stirberry_list_notes`
  first. The cookbook publishes its version, help and field definitions.
  Only known handlers and effects can execute. Enable
  `stirberry.stirberry_append_note` for direct saves. Try “Show my Stirberry
  recipe for garden squash”, “Draft a note: Bake five minutes longer” and
  “Save it”. The title, revision and member are checked again. The receipt
  identifies the exact note. With a recipe selected, “What did we change
  last time?” checks the last verified save against current notes. A draft
  cannot displace that save. Older notes outside the latest page can require
  opening the cookbook. Removal stays in Stirberry.
- **Google.** The existing Google worker owns authorization. With
  `calendar.create_event` and a write grant, a complete personal request
  such as ‘Add a personal calendar event “Garden” on 2027-05-12 at 14:30
  for 25 minutes’ can execute directly. Use a future date within a year.
  Times use Central time. Skipped and repeated local times need clarification.
  Other calendar requests keep the existing draft flow. No guests are added.
- **TV and search.** Enable `tv.status` and optionally `tv.control` for
  direct commands such as “Turn the TV on”. “Find Cinema on the TV”
  searches the store. Pins and requests stay in the panel. Public search
  continues through the separate search routes above. The pilot does not
  confer messaging authority on the Signal indicator.

#### Model-led actions

Set `BOPBOP_HOME_ACTIONS=1` in the web worker's environment to give each
member's selected model their own app tools. Typed messages need no fixed
wording, exact title or release year. “Get the newest one” or “look it up”
uses the earlier messages in the current chat. Remove the variable and
restart the web worker to return to the exact-wording rules below.

| Part | Behavior |
| --- | --- |
| Tools | Built from the member's grants in `BOPBOP_HOME_TOOLS`, connections and switches. The prompt also names apps that are not linked, off or unavailable so the model can explain why |
| Films and shows | The library worker looks up real titles. The web worker submits only an exact title and year from that list, skips owned titles and returns the candidates otherwise |
| Changes | Create, append, schedule and control only. Each keeps its receipt, retry and ownership checks. A server-written line starting with ✓ follows the answer. Deleting and sending still have no executor |
| Honesty | A claimed change without a matching result is challenged once. Local and OpenRouter models are also reminded when they answer an app question without reading it |
| Context | Up to four recent exchanges with the same model. Answers from personal apps become a placeholder. Personal results turn web search off for the rest of the turn |
| Exact paths | Literal memos, quoted events, Gmail filters, recall, past briefs, job IDs, `/search` and `/naughtybot` keep their rules |

`agent.py` runs the loop. A turn has at most six model steps and starts none
after 58 seconds. Models with native function calling use it. Others return
constrained JSON and can only look things up, since they pick changes
unreliably. They direct the member to another model in Settings. Install the updated `bop-chat@.socket` for its longer
backlog. The [ticket](tickets/pending/032_feature_household_actions.md) records the checks.

#### Private library requests

When enabled for your account, Settings → Connected apps shows library
actions under Jellyfin for movies and shows, and Folio for books.
Type a request in Chat with any model selected. Members can share a
destination library. Each member sees only their own jobs and search
results. “Library requests only” allows these actions without linking
personal reading progress or viewing activity.

| Goal | Example |
| --- | --- |
| Preview availability without adding | “Search for the movie Arrival” |
| Add a movie | “Add the movie Arrival (2016)” or `/add-movie Arrival 2016` |
| Add a season | “Add the show Severance season 2” or `/add-show Severance season 2` |
| Add a book | “Add the book Dune by Frank Herbert” or `/add-book Dune by Frank Herbert --category fiction` |
| Check the latest job of one type | “Check my movie download”, “Check my show download” or “Check my book download” |

An explicit add starts a job. A movie needs a year for an add. Include
a season for a specific season. A book can include an author, year,
`--format epub` or a subject from the library. Use one title per message.
Use quotes around a title containing a word that could be a condition.
The same status question works for a search. Append the 12-character
job ID in the receipt to check a specific request. A queued job may
outlive the browser tab. Only a verified result confirms delivery.
Check status after an interruption before trying another add.
The worker may also answer `lookup`, `library` and `jobs`, which read
public titles, the household catalogue and the member's own requests.

The web worker validates direct requests and sends a bounded packet
to a separately installed worker over a local socket. It never loads
personal skill directories. The private service owns execution, source
policy, delivery verification and the job database. Model suggestions,
attachments and public web searches cannot start jobs. These keys are
off until the operator explicitly grants a member access.

1. Install the private worker outside the public repository. Use the
   [socket](../templates/household/bop-library.socket) and
   [service](../templates/household/bop-library.service) as templates.
   Replace the example user, application paths and numeric runtime
   directory. Limit writable directories to the queue state and the
   private worker's monitor data. Keep the web service isolated.
2. Set `BOP_LIBRARY_MEMBERS="alpha beta"` with the exact account names,
   separated by spaces, in the root-only file `/etc/bop-home/library`.
   Both services must read this file. Use a systemd drop-in for the web
   service. If the list is absent, the legacy `BOP_LIBRARY_MEMBER` grants
   one account. To grant requests without personal feeds, also list
   those members in `BOP_LIBRARY_REQUEST_ONLY`, e.g. `BOP_LIBRARY_REQUEST_ONLY=beta`.
   This restricts Jellyfin and Folio to library requests even if a feed
   is linked later. Keep provider credentials with the private application.
3. Install `library.py` with the matching web and connected modules.
   Enable the desired operations through `BOPBOP_HOME_TOOLS`. Jellyfin
   owns `add_movie`, `search_movie`, `movie_status`, `add_show`,
   `search_show` and `show_status`. Folio owns `add_book`,
   `search_book` and `book_status`. A bare app grant includes all
   its library operations for each authorized member. A disconnected app,
   stale feed or unavailable worker cannot authorize a new addition.
4. Reload systemd, start the socket and restart the worker and web
   service. Check for active jobs before restarting the worker. Check
   status with granted and ungranted accounts. To revoke access, remove
   the member from both lists and restart both services. Disabling
   an app prevents new requests and does not retract an accepted job.

#### Recall a verified save

Ask “What did I last save in Memos?” or “What did I last save in Memos and
Stirberry?” after starting a new chat or switching models. If the app is
unclear, Chat asks which one you mean. These requests use the member's
last verified BopBop save for each app and re-read the current record.
They do not send the records to a model or share them between apps.
For an app-wide view of edits made outside BopBop, use that app's own
search or recent results.

Only new receipts with a matching account and source qualify. Install
the updated summary worker and refresh the feed before testing. The
existing 35-day limit applies. Deleting history or disconnecting the
app invalidates recall. A missing record, unverified write or changed
mapping stops the lookup. Stirberry checks the latest ten notes and
reports when an older note would need to be opened in the cookbook.

#### Member MCP worker

Install [the socket](../templates/household/bop-connector.socket) and
[its service](../templates/household/bop-connector@.service) for Shredly,
Memos or specialist connections. Create a dedicated `bop-connector` system
identity or use a service override with the app owner and a restricted
mount namespace. Bind only the required app files. Keep executables and
manifests read-only inside the worker. Use a root-only file at
`/etc/bop-home/connectors.json` with mode 0600. The unit passes it using
`LoadCredential`. A sample read configuration follows.

```json
{
  "sample": {
    "shredly": {
      "command": ["/usr/bin/node", "/opt/shredly/mcp-server/dist/index.js"],
      "env": {"SHREDLY_USER_ID": "example", "SHREDLY_DB_PATH": "/var/lib/shredly/example.db"},
      "allow": ["get_user_history", "get_user_context"]
    }
  }
}
```

Use the signed-in household member as the outer key. Check the mapped
application user against the summary mapping before activation. For a
disposable Shredly trial, use a service drop-in granting `ReadWritePaths`
only to the test database directory. The existing server opens SQLite in
WAL mode even for reads. Never give the web worker access to app databases.
Run daemon reload and activate the socket after installing the worker.
Add the same operations to the web allowlist, for example
`shredly.summary shredly.get_user_history shredly.get_user_context`.
The scheduling operation needs `schedule_workout_on_date` on both sides.
Include `get_user_schedule` in the connector allowlist for that member.
The connector uses it internally to verify the saved date appears once.
It never returns the full schedule to Chat. For “What workout do I have
today?” enable `shredly.today_workouts` alongside `shredly.get_user_context`
on the web side. This uses the app's own calendar and checks the date.
Enable `get_app_help` on both sides to use the app's own help catalog.
Try “Compare my last two workouts”, “List my saved workouts” or
“Schedule my saved Hotel workout tomorrow”. Only an exact, unique saved
single-day workout is eligible. A trip with a date and no zoned arrival
requires a home date before scheduling. Select an ambiguous trip by exact
name or reply “Trip 2” using the number beside its dates. Chat rechecks
the trip ID and dates against the latest summary on reply. The ID stays
out of model context. The feed can lag behind changes by up to five
minutes. An incomplete list blocks scheduling.
Shredly schedules the date and makes no guarantee about the hour.

A Memos entry uses its own MCP command and environment with
`MEMOS_BASE_URL` and the member-specific `MEMOS_API_TOKEN`. Set `creator`
to the matching numeric creator ID. Allow `search_memos`, `get_memo`
and `create_memo` separately. “Search Memos for basil” can be followed by
“Read the second memo”. The direct read checks the result ID and creator
again, returns up to 8,000 characters and excludes attachments. The model
cannot supply the ID. A new thread or cloud switch clears the choice.
“Show my latest memos” and “Show my pinned memos” inspect up to 25
creator-scoped results and show up to five by creation time. The reply
flags incomplete results. “Show my memos tagged garden” uses the MCP tag
filter. These views reuse the worker's `search_memos` grant. Explicit
Chat operation lists must also enable `memos.list_memos` and
`memos.tagged_memos` for the corresponding views.
Provision only the intended account. The worker limits
connections to loopback by default. It checks the returned creator and
requests private visibility for creation. A lost creation acknowledgement
is unresolved. Check the app before making another request.

For a connected app with a local read-only specialist, add its stable app
ID to `BOPBOP_HOME_SPECIALISTS`, enable the app's `consult` operation and
provide an `agent` entry beside `allow`. It has its own `command`, `env`,
`provider` set to `local`, `read_only` set to true and a `tool` name.
That MCP operation accepts a single `question` string and returns an
`advice` string in its JSON result. Enforce read-only access in the owning
app as well. The parent handles actions. No automatic transfer of full
conversations or provider credentials occurs.

#### App advice

In Settings → Connected apps, choose **Automatic for advice**, **Only
when I ask** or **Off** separately for each member. A configured app
assistant can use its own model even with local Chat. A response names
that assistant and its model. An explicit consultation performs no writes.
A direct count, workout comparison or placement bypasses consultation.
For “Compare my last two workouts and suggest what to change”, BopBop
calculates the comparison and passes the question, dates, sets and rep
totals to the app when automatic advice is enabled. The app supplies its
own training context. If advice is unavailable the verified comparison
remains visible while the member still has access.
The travel workflow sends the home date without the trip title.

The [Shredly worker](../server/household/shredly-advice.mjs) reuses
the app's router, context reader, analytics, prompt, CLI harness,
OpenRouter proxy, spend cap and ledger. It omits prior conversations,
questionnaire, alternate schedules and full schedule JSON. It checks the
mapped account's chat permission and requires an uncapped message quota.
Quota-bound accounts need the standalone app's reservation flow. No MCP
tools are supplied for advice. Use this integration only with the app's
verified DeepSeek route. It stops on a route mismatch or failure and skips
the standalone agent's optional plan retry.

1. Install the [socket](../templates/household/bop-advice-shredly.socket)
   and [unit](../templates/household/bop-advice-shredly@.service). Replace
   `@OWNER@`, `@ROOT@`, `@CLI@` and `@APP_KEY@` with the app service
   user, parent of its checkout, matching CLI executable and app credential
   path. Bind the app code and data read-only. Only its spend directory
   needs persistent writes. Use root ownership and mode 0600 for the private configuration.
2. In `/etc/bop-home/shredly-members.json`, map each permitted household
   login to its verified Shredly user ID. In `/etc/bop-home/advice` copy
   the app's `SHREDLY_CHAT_MODEL=deepseek` and configured
   `SHREDLY_CHAT_OPENROUTER_CAP_USD`, if set. Pin `ADVICE_MODEL_ID` to the
   app's current DeepSeek route and `ADVICE_LABEL` to its display label.
   Review these pins after an app upgrade. The app credential stays out
   of the web worker.
3. Enable `bop-advice-shredly.socket`. In the web environment include
   `shredly.consult`, require the member's OpenRouter grant and set
   `BOPBOP_HOME_AGENTS` to a JSON object like the following. The model
   label must match the advice worker. Use the app's own display name.

```json
{"shredly":{"name":"Training coach","model":"DeepSeek V4.1 Flash","route":"app-zdr","members":["sample"]}}
```

Remove the individual operation or mapping to withdraw access. Leave
unrelated tools enabled. Automatic advice does not change the selected
Chat model, start a new thread or copy a plan credential.

#### Verification and recovery

Run the household checks above. With trusted sibling checkouts, built
Shredly MCP server and the app’s matching Node dependencies, also run

```sh
/tmp/bop-test-env/bin/python scripts/check-household-adapters.py --stirberry ../stirberry --shredly ../shredly
```

This check runs the real cookbook against a disposable database and calls
the real Shredly MCP process with synthetic records. A separate process
loads Shredly’s context and prompt for the scheduled dates. It requires
the app’s `tsx`, `better-sqlite3` and generated TypeScript configuration.
To also exercise
the Memos MCP process against a loopback API, add `--memos ../memos_mcp`.
That checkout must have its own `.venv/bin/fastmcp`. No live credentials
are required. Test each configured identity separately before rollout.

The [installed worker check](../scripts/check-household-workers.py)
uses synthetic sessions and a temporary account store. Run it under an
identity authorized for the bridge and selected Chat sockets, with the
matching model catalog and household dependencies. It makes real inference
requests, including paid routes. Omit the model filter to exercise all.

```sh
python scripts/check-household-workers.py --live --model cloud:oss
```

Ask “Show my app activity” for recent changes. The member's private
`chat.operations` journal holds intent fingerprints, retry tokens and
receipts outside account backups. It follows the Chat deletion and 35-day
expiry rules. A request ID is distinct from a retry token. Retrying the
same protected write uses the stored token. An uncertain non-idempotent
request is never automatically replayed. The review database separately
stores operation metadata, timing, outcomes, correction and verification
counts. Recovered writes share an opaque task ID. The same task can have
both an uncertain attempt and a verified completion. The report counts
distinct tasks, calls, retries, clarifications and measured cost samples
separately. The local monthly report includes a `tools` section with suggested
investigations. The `tool_inference` section separates actual private Chat
requests from the app’s advice model. Direct calls count as rules. The
`workflows` section ranks up to twenty completed sequences with retries,
corrections, repeated inference, large reads or high latency. Check for
an equivalent operation in the app before building anything new. These
recommendations never change a provider automatically. The argument_errors
counts separate unexpected or missing fields, blank values and other
invalid values. No raw arguments,
credential values or record IDs belong in those metrics.

Install `brief_changes.py` with the updated Google and web workers. A
complete primary Calendar read can highlight added, moved and updated
events since the previous complete edition. If an event disappears from
the shared date window, the brief reports how many are no longer listed.
This can indicate a decline, move or cancellation. A first read provides
the baseline. Repeated refreshes compare to the preceding edition.

The comparison keeps event and title digests, timing and all-day flags
for up to two editions within two days per account. Partial calendars
cannot advance the baseline. Disconnecting Google or deleting history
clears it. The regular brief archive still follows the 35-day limit.

Morning and evening editions are computed on profile load and stored
separately by Central date. Ask “Show yesterday's evening brief”. Tomorrow's
early events and an exact recipe title on a timed event can surface an
overnight preparation deadline. The morning edition can show the next
cooking deadline after that preparation. The calculation uses explicit recipe
durations and requires no model calls. For in-app preparation without a
browser session, install the [brief service](../templates/household/bop-briefs.service)
and [timer](../templates/household/bop-briefs.timer). Run
`systemctl daemon-reload` and `systemctl enable --now bop-briefs.timer`.
The defaults are 06:00 and 17:00 America/Chicago. Check the next run with
`systemctl list-timers bop-briefs.timer`. Repeated loads update the same
member, date and edition. A shared plan stays out of the personal archive.
The timer sends no external messages, changes no app records and makes
no model requests. Disable it with `systemctl disable --now bop-briefs.timer`
to keep only on-demand preparation.

## Private assistant build

Node.js 22+ and npm are optional build/development dependencies. A running Python
server needs only the generated `build/` files. Generated files are ignored;
source, original expression PNGs, and `package-lock.json` are tracked.

```bash
npm ci                    # rerun after pulling dependency changes
bopbop web build          # works from any directory through the installed alias
# Edit ~/.bopbop/env: BOPBOP_PWA_ENABLED=1
systemctl --user restart bopbop.service
# Local browser: http://127.0.0.1:8090/
```

`bopbop doctor` checks the build when PWA serving is enabled. Leave the flag at
`0` for a Python/Signal/CLI-only install. Enabling it without a build shows the
setup placeholder; API routes remain available. Rebuild after frontend changes.
The build script supplies one version to every SvelteKit build process; do not
replace it with a timestamp recalculated inside `vite.config.js`.

`bopbop web dev` binds Vite to loopback and proxies `/api` to the server on 8090.
`npm run preview` previews static output only; use the Python server for the API.
Server env values initialize the harness, model, pack profile and local context
size. Use the app's **Settings** to change these values live; see below for
persistence and session behavior. Terminal interactive commands still use
their own arguments/env, independently of browser preferences.

Phone installation/offline support requires a secure browser context (HTTPS,
except for localhost). Use your existing trusted private-network HTTPS proxy;
the app doesn't provision or publish a domain. The agent retains the authority
of its configured harness. Keep the established network boundary and enable
`BOPBOP_REQUIRE_BEARER=1` when bearer authentication is needed. Settings accepts
the token; it is stored in `sessionStorage` for that tab, not in the transcript,
URLs, build output, or offline cache. Re-enter it in another tab/device.

## Interface and data

- Both builds use Pearl's vector body and 17 expressions. Edit
  `assets/pearl/scene.rml` for the six motion tracks. From that directory run
  `rive . --verify` and `python3 export.py` to regenerate `motion.json`.
  The browser plays these tracks with Web Animations. The vector overlays
  in `Character.svelte` handle eye direction, taps and expressions.
  Reduced motion disables continuous animation and pointer tracking.
  The private stream parses `<emote>NAME</emote>` across chunk boundaries.
- Pearl shrinks during conversations to give answers more space. Starter buttons
  fill a draft, the composer expands for multiline text, and a Latest reply
  button appears while reading older messages. Primary phone controls have
  44px touch targets. Settings is a native modal dialog with a fixed close
  button and one internally scrolling form; desktop uses a centered dialog.
- Text and Markdown answers, with parsed-DOM sanitization (DOMPurify). Scripts,
  images, SVG, forms, styles, event handlers, and unsafe link protocols are removed.
- Ctrl/Cmd+Enter sends; plain Enter creates a new line. Drafting remains available
  during an active turn. New chat starts a new conversation and clears this
  device's displayed transcript, without deleting server history.
- The [visual viewport](https://developer.mozilla.org/en-US/docs/Web/API/VisualViewport)
  follows mobile keyboard height and panning even when the layout viewport stays
  full height. Typing mode hides the character/footer, compacts the header,
  removes the bottom home-indicator inset, and limits multiline composer growth
  to preserve conversation space. Hide keyboard dismisses focus; Send preserves
  typing focus. Viewport changes retain the latest reply or your scrollback
  position. Settings shrinks with the viewport and reveals focused text fields.
  The root canvas carries the app background, avoiding an unpainted white band
  during Safari focus panning. Input text is at least 16px; pinch zoom keeps its
  native behavior, and reduced motion stops the character bob. Hardware iPhone
  keyboard/safe-area behavior still needs a device check; emulated viewports and
  WebKit aren't a physical iPhone.
- A rolling maximum of 40 turns, partial replies, traces, conversation ID, and
  draft are saved in `localStorage` on this origin. Storage is bounded by dropping
  older turns; saved answers cap at 100,000 characters and tool argument/result
  previews at 8,000. Long live answers can therefore exceed their saved copy.
  History is local to this device; it is not fetched from SQLite or synchronized
  across tabs/devices. Reload-interrupted replies are visibly marked incomplete.
  Clearing browser storage loses this local transcript. Server sessions retain
  their existing warmth/expiry policy.
- `GET /api/client` returns harness/model/auth requirements without the private
  account/path fields from `/api/health`. API responses use `Cache-Control: no-store`.
- NDJSON parsing handles split UTF-8, multiple lines, CRLF, and a final line without
  a newline. Unknown future kinds are ignored. Malformed known events, oversized
  lines, HTTP errors, and streams missing a terminal event fail visibly. A failed
  turn can retain partial text; it isn't silently treated as a completed answer.
- The server sends `progress` heartbeats every five seconds while an agent is
  quiet, including model loading, prompt evaluation and long tool calls.
  Trace shows the last server heartbeat separately from first visible text.
  A heartbeat confirms the connection is active; it does not report tokens or
  completed work. Local model failures arrive as structured error events.
  Browser network failures explain that execution may have started and advise
  checking status before retrying.

## Server settings

The Agent section selects an installed harness, model, native pack profile
(or General agent), and Ollama context size. Local models come from the
server's [Ollama model catalog](https://docs.ollama.com/api/tags); selection never
pulls a model. Reload models refreshes the list. Wrapper model IDs are checked
for safe argument syntax; availability is determined by that wrapper when a
turn runs. Only valid installed native pack profiles appear in the selector.

Preferences are written atomically with mode `0600` to
`$BOPBOP_DATA_DIR/agent-settings.json` (normally `~/.bopbop/data/`). An optional
`BOPBOP_SETTINGS_PATH` overrides the path. The file remembers a model per harness
and overrides env defaults once saved. It contains no credentials. Remove it
to restore env defaults. `bopbop doctor` uses this effective configuration.
Changing credentials, executable paths, network endpoints or workspace
authority remains an installation task; the app edits only agent preferences.

Saved settings apply to **new browser and Signal turns**, without restarting.
Each turn captures a frozen configuration before routing/invocation. Changing
the harness, model, pack or context size invalidates the resumed agent session
for that conversation; displayed browser history remains. Older sessions from
before this upgrade start fresh once because they have no configuration key.

API contract:

- `GET /api/settings` returns effective preferences, remembered models,
  installed harnesses/profiles, local models and catalog availability. It uses
  the existing bearer gate when enabled and never returns secrets.
- `PUT /api/settings` accepts `harness`, `model`, `profile`, `ollama_context`,
  and the `revision` from GET. Send `X-BopBop-Settings: 1`, JSON content type,
  and the bearer token when required. Browser writes must originate from this
  app; another origin is rejected. There is no cross-origin CORS permission.
- A stale revision returns `409` and the sheet offers Reload settings. Invalid
  selections return `422`; unavailable Ollama or an unreadable/unsavable
  configuration returns `503`. Failed writes preserve the last valid file.
  Authentication failures ask for the tab's access token. Settings API requests
  are never cached offline.

## Agent trace

The expandable trace keeps raw arguments and bounded tool result previews out
of the normal answer. It shows failed tools, partial reports, truncation, cache
hits/ages, source age, response bytes, and tool/API duration when reported.
Claude/Codex tool IDs correlate call and result labels. Ollama pack tools already
supply their names and richer measurements.
Wrapper tool durations measure the interval between the runner receiving a call
and its result, and result previews are bounded to 8,000 characters before being
sent to the browser. They are not independent API-request timings.
Each turn's trace records its captured harness, model and pack, so later settings
changes cannot relabel an older reply.

| Measurement | Meaning |
|---|---|
| Browser round trip | From clicking Send to closing the response stream |
| First visible text | Time until non-emote answer text reaches this browser |
| Agent duration | Harness-reported turn duration |
| Input/output/cached tokens | Counts reported by the harness; accounting varies by provider |
| Model call timings | Ollama load, prompt evaluation, generation, first chunk/text |
| Thinking characters | Ollama's reported count; internal reasoning text isn't displayed |
| Reported cost | Shown only when supplied; missing cost is never displayed as $0 |

Wrapper output can be buffered. A local model's first text timestamp can precede
text delivery to the browser. These are different measurements, not contradictory
latencies. Missing measurements show a dash or are omitted; none are estimated.

## Offline and updates

The service worker precaches the app shell, hashed assets, icons, and expression
art. Navigation is network first with offline shell fallback. `/api/*` and all
non-GET requests always use the network; chat/health responses are never cached.
Offline shows saved history and permits drafting, disables sending, and never
queues messages for automatic execution later.

Both apps check `/_app/version.json` on mount, reconnect, return and every two
minutes while visible and online. A newer build offers **Refresh** in the
current tab. After more than 30 seconds away, a safe tab can reload once
per new version. Drafts, pending replies, dialogs and active Terminal views
defer the update. Other tabs choose when to reload independently. A tab
running code from before this change needs to load the new page once.

The new service worker activates as soon as it has cached the shell. It
keeps the current and previous `bopbop-shell-` caches so a tab that deferred
the last update can still import its hashed assets. Unrelated caches are
untouched. The version check bypasses both the worker and browser cache.

## Tests and release gates

```bash
server/.venv/bin/python -m pip install -r server/requirements-dev.txt
npx playwright install chromium webkit   # CI also installs OS dependencies
bopbop web test                          # check, unit tests, build, browser tests
server/.venv/bin/python -m pytest -q server/tests
```

The browser suite serves the production build with the real FastAPI endpoints,
a temporary SQLite DB, bearer authentication, and a deterministic fake agent.
It never connects Signal, a real workspace, a paid model, or the production DB.
Tests cover hydration, Markdown/emotes, API round trip, reload and true session
resume, draft persistence, new chat, token rejection/recovery, partial results,
tool failure, interrupted streams, script/URL sanitization, small/keyboard-sized
viewports, reduced motion, manifest/icons, offline reload and API cache exclusion.
Settings gates cover persistence, model/profile selection reaching the next
turn, session invalidation, canceled edits, stale saves, and changes while a
reply runs. All 17 face overlays are exercised through streamed emote tags.
Projects cover desktop Chromium, mobile Chromium, and mobile WebKit.
Dimension checks include iPhone SE (375×667), 13 (390×844), 15 (393×852),
Pro Max (430×932), and a keyboard-sized 393×340 viewport, including form
scrolling and touch target sizes. These are emulations, not hardware testing.
Additional tests vary visual viewport height/offset independently of the full
852px layout viewport, covering the composer-to-keyboard gap, focus/dismissal,
multiline drafts, pinned replies, scrollback, landscape rotation, settings text
fields, and pinch zoom. The keyboard screenshot shows the app's visible area;
it does not render or exercise a native iOS keyboard.

Screenshot baselines cover empty/chat states, expanded trace, the settings sheet,
an expression contact sheet, and light/dark
palettes. They mask live timing values. Establish/update them with
`npm run test:visual:update`, inspect the PNGs, then run `npm run test:e2e` without
updates. Do not regenerate baselines to bypass a rendering failure. CI runs all
these frontend gates and retains failure traces/screenshots. A passing fixture
suite validates the client contract; live model/tool checks remain separate.
