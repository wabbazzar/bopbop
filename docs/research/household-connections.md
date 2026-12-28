# Household app connection audit

2026-12-23 · Baseline for the [assistant design](../personal-assistant.md)
and [implementation tickets](../tickets/README.md#household-assistant).

This audit describes the legacy route. See [pilot results](#pilot-results)
for the opt-in replacement.

## Why a connected app can give a weak answer

“Compare my last two Shredly workouts” returns a count and the date of
the last workout. Two independent changes are needed. Shredly must supply
the underlying sessions, and Chat must let the selected model compare them.
Fixing the prompt alone would still leave the model without the sessions.

1. [The web worker](../../server/household/web.py) loads the member profile
   and handles explicit search and past briefs. On ordinary text it tries
   [app rules](../../server/household/apps.py) and
   [daily rules](../../server/household/daily.py) before inference. Matching
   a service name can finish a request with its summary regardless of intent.
2. On a miss, the model can emit `BOPBOP_LOOKUP` with app IDs and optional
   recipe, event, day, title, start and minutes. There is no operation for
   fetching workout rows. A malformed lookup becomes an empty request.
3. The worker resolves a suggestion once, renders a plain reply and saves
   it. The model cannot use the result to choose a second operation.
   [Prompt assembly](../../server/household/transcript.py) skips plain turns.
   A separate local resolver can inspect up to eight recent turns for references.
4. [Route metrics](../../server/household/review.py) record even a mismatch
   or unavailable result as a successful rules response in `app_result`.
   A prior model call may appear as a separate successful chat. Neither
   indicates whether the person got the requested comparison.

Keep the fast path for questions the available fields fully answer. Test
intent coverage before returning a summary. Distinguish unsupported requests,
missing data, a disabled connection and a verified empty result.

## Inventory

These are all 13 IDs in `apps.LABELS`. The first nine come through the
[summary export](../../server/household/snapshot.py). The web worker
expires a feed after five minutes. A mapping can select a personal record,
a shared library or a single owner's source. A fresh export alone cannot
establish another member's right to query that source.

| App ID | Reachable from household today | First gap to close |
| --- | --- | --- |
| `shredly` | Completed training day count and last completion date | Fetch two actual sessions and compare them. Reuse existing user-scoped MCP tools. |
| `quizly` | Deck count and due cards across active study decks | Return due counts by deck with stable links. Distinguish inactive decks from zero due. |
| `bopthere` | Trip count and next departure. A separate outing and idea feed supplies the brief. | Resolve one trip, status, return instant and time zone. An earliest start date cannot establish a return. |
| `jellyfin` | Movie count and latest addition with year and date | Search by title and year. Separate library lookup, playback, acquisition and paid actions. |
| `folio` | Catalog count and last opened title with progress when matched | Resolve a specific work and its progress independently of the latest one. |
| `memos` | Active and pinned counts and last edit date for a creator | Search and retrieve authorized memo text, then create a private memo with a receipt. |
| `immich` | Configured owner's timeline photo and video counts and latest date via [indicators](../../server/household/indicators.py) | Search within authorized assets. Keep viewing a thumbnail distinct from attaching an image to Chat. |
| `signal` | Bridge health and latest BopBop Signal activity date across the mapped database | Label the source scope. No conversation bodies or sending through this connection. Keep private messaging separate. |
| `stirberry` | Up to 300 recent recipes with ID, date, time, ingredients and steps. Optional live last ten notes and reviewed append via the [bridge](../../server/household/bridge.py). | Search beyond the export, read one current recipe and verify each append by its own ID. |
| `calendar` | [Google worker](../../server/household/google_link.py) reads the primary calendar from Monday through seven days beyond today, plus selected earlier date nights. Reviewed draft link or confirmed insertion with the extra grant. | Distinguish incomplete windows from free time. Preserve account binding, retry ID and separate write grant. No guest, edit or removal support today. |
| `gmail` | Same linked Google account, unread inbox count only | Report the count precisely. Listing messages or reading bodies requires separate tool coverage and appropriate access. |
| `tv` | Chat points to the panel. The panel supports status, power, Home, launch, store search, personal pins and shared requests. | Share the panel's validated actions, distinguish a store search from an installation and verify device state. |
| `naughtybot` | [Public keyword search](../../server/household/search.py) through a dedicated socket. Explicit command or confirmed suggestion. | Keep query approval, public terms and result links distinct from private lookups. No browser session, arbitrary fetch or silent fallback. |

The separate outing record belongs to BopThere. Google linking covers
two capabilities. Native web search is
a model capability. None of these adds another app ID.

Other household surfaces need explicit boundaries during migration.

- The personal brief archive and the shared weekly plan are local records.
  The owner can share or remove the plan through Sunday. Loading a profile
  saves a daily brief. There is no equivalent evening delivery path yet.
- [Artifacts](../../server/household/artifacts.py) attach by explicit member
  selection. Image and file messages bypass the ordinary app resolver.
  The private Terminal, CLI packs, Signal channel and coding agents have
  different authority. Keep their sessions and credentials outside Chat.

## Provider behavior

[Model choices](../../server/household/models.py) depend on installation
and member. [Bridge](../../server/household/bridge.py) and
[cloud worker](../../server/household/cloud.py) requests differ.

| Default selection | Ordinary typed request on a rules miss | Web route when enabled | Image destination |
| --- | --- | --- | --- |
| Qwen 3 4B, Gemma 3 12B, GPT-OSS 20B | Local name, all available summaries, enabled IDs, date and eligible history | NaughtyBot | Configured local vision model, default Gemma |
| Claude or Codex | Selected plan, enabled IDs, date and eligible history. No summary map. | Native search, or explicit NaughtyBot | Selected plan |
| OpenRouter GPT-OSS 120B or Llama 3.3 70B | Same bounded cloud fields. Worker checks the zero-retention catalog and rejects fallback. | NaughtyBot | Configured local vision model |

All paths share the one-lookup limit. Cloud validation currently rejects a
new structured result field. The local worker currently receives unrelated
summaries on ordinary turns. Both need an explicit, task-specific result
path. Separate private reasoning from public search when enabling that path.
A change of provider can also invalidate model context while preserving
visible Chat. Test these behaviors independently.

## Reuse found in the owning projects

These are source observations from sibling checkouts, independent of whether
an app is installed or a given member has access.

- Shredly registers `get_user_history` and `schedule_workout_on_date` in
  `mcp-server/src/index.ts`. Its chat launcher permits both. History returns
  rows, so group by training session before selecting two workouts. Check
  truncation before making comparisons. The scheduler accepts a local date.
- BopThere's `src/lib/services/chat-actions.ts` parses `TRIP_UPDATE` cards.
  Expose trip reads and verified changes separately from proposals.
- Stirberry's `server.py` already exposes `noteEntries`, `notesRevision`
  and a recipe revision. It retains append tokens after removal. The
  BopBop bridge downloads the entire collection to check one title and
  treats matching text as proof. Two identical notes defeat that check.
  Ask the app to return the token's exact outcome and entry ID. Avoid
  duplicating its ID derivation in BopBop.
- The separate Memos MCP server has search, create, update, read and
  attachment operations. Its process receives a configured token and
  optional database path. Bind the worker to the member's account before
  reuse. A caller-supplied creator filter cannot enforce that boundary.

## Reproduction and limits

Ran the [household Python checks](../pwa.md#household-app) with disposable
storage. All 46 passed. An additional in-memory probe used the two-member
[Home fixture](../../server/household/test_home.py) and stubbed Google,
local inference and cloud calls. For each of the seven default selections,
set the member's model through Settings and repeat the following.

| Input | Observed across all seven selections |
| --- | --- |
| “Compare my last two Shredly workouts.” | Zero model calls. Only the fixture's summary returned. |
| “How am I doing with my training?” with a stubbed `BOPBOP_LOOKUP {"apps":["shredly"]}` | One call to the selected model. The same summary returned without a second model call. |
| Disable Shredly and repeat the first request | Zero model calls. Unavailability reported and no summary returned. |

These 21 observations characterize routing. The first two describe a
limitation to fix. They are not expected answers for future quality tests.
No live provider inference, private content evaluation, external messages
or real app changes were required. The [first ticket](../tickets/011-household-tools.md)
defines the replacement tests.

## Pilot results

The [pilot](../pwa.md#household-tool-pilot) leaves the old route active
until configured. In the [household fixtures](../../server/household/test_tools.py)
the comparison now reads two sessions and reports the difference. A simple
training count uses the summary. Neither requires inference. Both use
member-specific authorization. The fixture matrix covers all seven
selections. A separate 84-case denial check disabled each of twelve
connections on all seven selections. No app or inference requests escaped.
An embedded command in a workout name could not trigger a memo write. The
fallback display now omits exercise names that resemble internal commands.

On 2026-12-24 the [worker check](../../scripts/check-household-workers.py)
asked how the newest session differed from the prior session. Each model
had to request a private history read against synthetic data. The sessions
had 20 and 26 reps. All seven routes made two inference calls with one
history read and reported six additional reps. A direct comparison uses
the same history with zero inference calls. Results are single samples.
Costs are provider-reported dollars for the two requests combined. A dash
indicates an unavailable measurement.

| Route | Seconds | Input / output tokens | USD |
| --- | ---: | ---: | ---: |
| Qwen 3 4B | 2.49 | 465 / 104 | — |
| Gemma 3 12B | 6.17 | 476 / 78 | — |
| GPT-OSS 20B | 6.84 | 638 / 101 | — |
| Claude plan | 3.45 | — | — |
| Codex plan | 8.06 | — | — |
| OpenRouter GPT-OSS 120B | 3.66 | 652 / 509 | 0.00057655 |
| OpenRouter Llama 3.3 70B | 1.29 | 578 / 81 | 0.00040501 |

The worker check uses temporary state without app grants. The
[memory evaluation](household-memory.md) measures retrieval separately.

### Removing an unnecessary model call

On a repeat, local GPT-OSS returned an empty response while choosing
the only offered read. A single retry still failed in one of four trials.
The local bridge now retries malformed output once within the same
deadline. A retry never repeats an app action. For clear recent-session
questions with only one applicable read, the dispatcher now gets history
first and uses the selected model for the explanation. A direct
comparison still takes no inference.

One response incorrectly treated the 26 total reps as 26 per set.
The evidence now labels totals explicitly. If the explanation gives an
unsupported set breakdown, Chat can show the calculated summary instead.
The check requires both dates and the difference, including when a model
uses nonbreaking date separators. It checks the final Chat result, not
every claim in the generated prose.

The final seven-route run used the revised dispatcher with installed
workers and synthetic records. Each answer passed with one history read
and one inference request. The Claude result used the calculated summary.
Four further GPT-OSS 20B checks on the installed dispatcher passed with no
retries. A single run per provider cannot establish typical latency.

| Route | Seconds | Input / output tokens | USD |
| --- | ---: | ---: | ---: |
| Qwen 3 4B | 2.72 | 340 / 83 | — |
| Gemma 3 12B | 5.23 | 346 / 54 | — |
| GPT-OSS 20B | 5.82 | 427 / 68 | — |
| Claude plan | 2.23 | — | — |
| Codex plan | 4.61 | — | — |
| OpenRouter GPT-OSS 120B | 1.01 | 369 / 258 | 0.00026399 |
| OpenRouter Llama 3.3 70B | 0.73 | 333 / 62 | 0.00024545 |

### App checks with disposable records

The [sibling check](../../scripts/check-household-adapters.py) ran a 312-recipe
cookbook and the Shredly MCP server with disposable databases. Fetching one
recipe's notes transferred 226 bytes against 314,908 bytes for the collection.
This measures the response body alone. The full workflow also discovers
tools, resolves the title and verifies writes. Each model selection completed
the direct cookbook and trip-to-workout workflows without inference.
The cookbook check also covers a casual dish mention and two unrelated
questions followed by an explicit save. A draft did not replace the
receipt for the last saved note. Repeated schedules preserved the existing
date, added one date and left the trip fixture unchanged. Shredly's own
context reader and standalone prompt saw both dates independently.
The expanded fixture also scheduled a workout for today and verified it
through the app's current calendar on all seven selections. Each placement
was read back using the app's own schedule tool.
The disposable Shredly check also rejected a missing mapping, a changed
router or model ID, disabled chat, a message quota, a missing key and an
exhausted spending cap. These cases used no live credentials or CLI.
The test didn't invoke a second autonomous writer. The optional Memos check used its actual MCP
server and a loopback API. A private memo was created once and the returned
search excluded another creator's record. No live app grants or account data
changed.

## Installed checks on 2026-12-24

The deployed worker was exercised in isolated Chat state under the web
identity using the installed source mappings. Both mapped members could
read Shredly history, its own help catalog and saved workout library,
BopThere trips, Gmail unread counts and Calendar events. Additional mapped
sources returned cookbook sections, private memo searches and a verified individual read, study counts,
book progress, movie matches, photo date results and Signal health.
A public NaughtyBot probe returned four validated sources. No personal
app records were changed by these probes. A TV status read could not reach
the configured device. Its controls have simulated coverage only.

Shredly advice reached the app's configured DeepSeek Flash route. A
focused first call took 1.55 seconds and its spend ledger reported
$0.00051684. A routed Chat request attributed the answer to the app and
kept the selected Chat model fixed. An unmapped member was rejected.
Both members' current workouts matched the app's calendar date. A
combined comparison and advice request returned a calculated difference
and one metered DeepSeek consultation with zero app changes.
There was no live upcoming trip for the travel workflow. Two fixture
trips with the same title kept separate choices across feed reordering.
A changed trip ID with otherwise identical data stopped placement. The
server kept selection IDs out of the model request and public history.
The app's inference policy and training logic were reused. No standalone
conversation was imported. Direct operations continue through its MCP.

Quizly now uses the app's own study digest. The earlier query only found
custom decks and missed shared library decks. Immich now groups visible
assets by capture day. The original flat export was truncated before older
dates. The same live date check completed after grouping, with no image
transfer. Each connection retains an independent rollback switch.

## Follow-up inventory, 2026-12-28

This pass compared the [household dispatcher](../../server/household/connected.py),
[member worker](../../server/household/connector.py) and
[summary worker](../../server/household/snapshot.py) with available app
source, MCP declarations and panel actions. The table distinguishes
implemented reads from candidates that still need integration work.
The Immich and Jellyfin checkouts contain deployment or overlay code,
so they establish only part of the upstream API.

| Connection | Evidence and decision |
| --- | --- |
| BopThere | The trip projection supports title, list and date reads. Use the app's membership-checked `/todos/entries` and `/bookings/entries` for future itinerary details. The old endpoints return 410. |
| Memos | The MCP's `search_memos` supports creator and tag filters. Use those for tag searches and project recent and pinned results locally. Attachment downloads need a separate ownership check. |
| Quizly | The existing `buildStudyDigest` supplies the learner's streak, reviews yesterday and seven study days. Reuse the app's rollover and exclusions. |
| Shredly | The MCP's `get_user_schedule` verifies writes today. Reuse it for future exercise details. Coaching continues to use the production agent and its model policy. |
| Stirberry | Reopen a verified note against the current cookbook. Per-serving nutrition still needs serving and coverage checks against the app's nutrition panel. |
| Folio | The library's full-text reader can restrict searches to selected works. Keep fetching and rebuilding indexes outside a read. |
| Immich | The indicator groups visible assets by date. Range totals must respect the available dates. Album access has yet to be verified. |
| Jellyfin | The overlay shows ratings. Verify the member's ratings API before adding favorites to Chat. |
| TV | The panel owns personal pins and shared requests. A retry can reverse a pin toggle. Require a desired final state before exposing a retryable change. |
| Calendar | Compare complete, linked primary-calendar editions for brief changes. A partial window cannot establish free time or a cancellation. |
| Gmail | The worker returns unread count. A metadata listing would require its own bounded operation. |
| Signal | Household status and the separate messaging channel have different authority. A future send requires an explicit recipient, approval and a verifiable acknowledgment. |
| NaughtyBot | Search returns public links. A future page reader should retain the approved result token and apply the reader's own access checks. |

The [trip and discovery ticket](../tickets/pending/019_bug_trip_tools.md)
covers the first set of reads. Other entries are candidates for a later
pass based on observed demand. Review failure categories and repeated
calls before adding model work to an existing app calculation.
