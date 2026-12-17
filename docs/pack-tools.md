# Native pack tools (protocol v1)

## Reusing installed skills in native Ollama

Skills are workflow instructions in `SKILL.md`; packs can also declare executable
tools. Reading a Codex/Claude skill does not import that harness's tools, hooks,
permissions, plugins, or authentication. Its required programs must be available
on the host, and BopBop must use its own enabled tools to follow the instructions.

Workspace mode now provides `list_skills` and `read_skill`:

```text
/call list_skills {"query":"movie"}
/call read_skill {"id":"context:add-movie"}
```

Discovery checks direct `<name>/SKILL.md` children of workspace `.agents/skills`
and `.claude/skills`, the selected context directory's `skills`, and user
`~/.agents/skills`, `${CODEX_HOME:-~/.codex}/skills`, and `~/.claude/skills`.
It does not scan plugin caches or recursively search arbitrary directories.
The catalog returns names, source paths and simple frontmatter descriptions;
full bodies load only through `read_skill`. Results are bounded; use a narrower
query when `remaining` is nonzero. Duplicate names require the source-qualified
ID returned by discovery. Registered skill symlinks are followed; only install
or link sources you trust. Ordinary `read_file` remains workspace-confined.

The native workspace prompt includes a bounded catalog of installed skill IDs
and descriptions (up to 6,000 characters; descriptions capped at 240 characters).
This lets ordinary requests select workflows without the user naming a skill.
It does not load skill bodies or execute their commands. Omitted entries remain
discoverable through `list_skills`. The prompt catalog is a startup snapshot;
discovery and reading use current files on each call. Profile mode omits it.

To install a private workflow for BopBop, copy its whole skill directory to
`<context-dir>/skills/<name>/`, retaining any referenced scripts/resources.
Keep personal paths and credentials in that installed context, not this public
repository. Discovery runs on each call, so an installed skill is visible without
rebuilding the system prompt once the running engine has these tools.

`run_command` accepts an optional `cwd` (absolute or workspace-relative). Use it
when a skill requires another repository. Commands use argv splitting by default.
Set `shell` to `true` to use Bash pipelines or redirection. Bash mode enables
`pipefail`, so a failing stage contributes to the reported exit status. Set an
explicit `timeout_seconds` for long workflows and verify their completion output.
`max_output_chars` bounds the returned output tail (default/maximum 12000).
When output is longer, an explicit truncation notice precedes that tail; the
notice and exit status are additional metadata outside the body limit. A tail
cannot establish the first entries or total inventory count.
Profile mode continues to expose only selected pack tools, without skill tools.

Existing terminals need `/refresh` to load new engine code/tools. A new terminal
session also loads the revised system guidance; refresh retains old instructions.

## Selecting packs

Packs can add real model tool schemas and executable handlers. Installation
validates the manifest before replacing an existing pack. Selection is explicit:

```bash
bopbop pack install /path/to/pack
bopbop pack tools my-pack
bopbop pack call my-pack sample_count '{"window":"24h"}'
bopbop local --profile my-pack
bopbop local --packs my-pack,another-pack
bopbop agent codex --profile my-pack
bopbop agent claude --profile my-pack
```

`--profile` loads the chosen pack's short context and exposes only its native
tools in the local harness. `--packs` adds native tools to the general workspace
agent. A profile may be the pack name or its unique `profile` alias. Missing
profiles, ambiguous aliases and colliding tool names fail before a model call.

For repeat terminal use, set `BOPBOP_CLI_PACKS=ice` (or a comma-separated list)
in `~/.bopbop/env`. Plain `bopbop` and `bopbop local` then add those tools to the
workspace agent. This setting applies only through the terminal launcher;
browser and Signal preferences remain separate. Explicit `--packs` overrides
this default; `--packs ''` disables additions for one launch. Restart an open
CLI to load changes, and run `source ~/.bashrc` if that shell still has an older
alias pointing directly at the Python script.

Claude and Codex receive a per-invocation MCP server and pack instructions.
Their own built-in capabilities remain available. Selecting the Ice profile
**does not sandbox a wrapper agent**. Use the local profile when you want the
four-tool interface without workspace tools.

For the Signal/HTTP server, select the context pack in the browser's Settings,
or set `BOPBOP_AGENT_PROFILE=my-pack` as an env default and restart the service.
Saved browser preferences override those defaults; see [PWA settings](pwa.md#server-settings).
The selected harness uses the same pack. Local
persistent sessions are keyed by workspace, model, profile and pack instruction/
schema fingerprint; changing these starts fresh context. Restart/reset wrapper
sessions when changing their pack configuration.

## Bundle

```text
pack.toml
CLAUDE.fragment.md
tools.json
scripts/handler.py
```

```toml
name = "my-pack"
profile = "my-specialist"
description = "A small specialist"
fragment = "CLAUDE.fragment.md"
tools = "tools.json"
```

Existing instruction-only packs remain supported. Optional `install_hook` and
comma-separated `required_env` retain their existing behavior. Paths are
relative to the pack and cannot escape it through traversal or symlinks.

```json
{
  "schema_version": 1,
  "tools": [{
    "name": "sample_count",
    "description": "Count observations in a supported window.",
    "parameters": {
      "type": "object",
      "additionalProperties": false,
      "properties": {"window": {"type": "string", "enum": ["24h", "7d"]}},
      "required": ["window"]
    },
    "handler": "scripts/handler.py",
    "timeout_seconds": 8,
    "max_output_bytes": 8192,
    "documentation": "Missing observations are unknown, not a zero count.",
    "returns": "JSON with ok, state and count.",
    "examples": [{
      "summary": "Count observations during the past day.",
      "arguments": {"window": "24h"}
    }]
  }]
}
```

V1 supports 1–24 tools per pack, each with at most 16 flat scalar arguments:
`string`, `integer`, `number`, `boolean`; `enum`, `minimum`, `maximum`, and
`maxLength` are enforced. Nested objects/arrays are unsupported. Arguments reject
unknown keys, missing required keys, wrong types, non-finite numbers and control
characters. Tool names must use lowercase letters, digits and underscores.

Optional human reference fields are `documentation` and `returns` (strings up
to 8,000 characters each), and `examples` (up to eight objects containing
`arguments` and an optional `summary` of up to 240 characters). Examples are
validated against the same parameter schema during installation; invalid
examples fail installation. Existing packs need no new fields. The CLI derives
typed signatures, required/optional labels, enums and bounds from `parameters`.
Keep parameter descriptions useful to both humans and the model.

These reference fields appear in `/tools NAME` and the interactive browser but
are excluded from model/MCP schemas and schema fingerprints, so adding human
documentation does not increase prompt tokens or invalidate server sessions.
Changes to parameter descriptions still change the model schema. Reinstall a
pack after editing its source bundle to update the installed reference.

In the terminal, these same declarations power live help as soon as `/call`
contains a complete enabled tool name, even before its arguments form valid
JSON. F1 switches between compact and full reference, Page Up/Down scrolls, and
Esc hides help; F1 restores it. The draft and insertion point remain intact.
Inside the argument object, compact help filters parameter names by the prefix
at the cursor and omits parameters already supplied before it. A single match
shows its description, type, required flag, constraints and relevant examples;
while entering its value, enums and examples narrow by the value prefix.
Moving the cursor back into a parameter restores its details. The full F1
reference remains unfiltered. This works even with `{` touching the tool name.
New pack tools need no changes to the UI to get this behavior. Builtin tools
likewise own their reference fields in their declarations in
`bin/bopbop-local.py`; the UI consumes the runtime's enabled definitions.

Up/Down recalls submitted chat and command lines when no suggestion menu is
open. Recall restores live help without running the tool; moving down to the
current line restores the unfinished draft. This input history is kept only
for the current CLI process (up to 500 lines).

## Explicit calls in terminal chat

The optional managed terminal (`bopbop ui install`, then `bopbop local --ui split`)
also displays these declarations in its Docs inspector. Tool execution publishes
complete returned results to the Result view, with call IDs, arguments, timings,
state and source truncation metadata. Context snapshots contain the exact model
request after pruning. These are local, bounded, in-memory observations; pack
handlers and model schemas need no UI-specific fields or protocol changes.
Viewing docs/results/files never calls the model. Only explicit selections
attached with F8 or `/attach START:END` accompany the next question. See the
[inspector controls](../README.md#inspecting-evidence-and-context).

```text
/tools ice_query
/call ice_query {"report":"projects","limit":20}
/call ice_query {"report":"health"} :: Summarize what needs attention
```

`/call NAME [JSON object] [:: question]` executes one enabled tool using the same
dispatcher and telemetry as model-selected calls. You can omit the object for
tools with no required arguments. Invalid JSON, disabled tools, wrong types,
unknown keys and missing required values are rejected before execution. JSON
values containing `::` are preserved; the question separator follows the object.
Workspace strings follow their own schemas and accept escaped newlines in file
content; native pack strings retain protocol-v1 length/control-character bounds.

Without a question, the CLI prints the full result without contacting Ollama,
records one tool call and zero model tokens, and adds a normal assistant-call /
tool-result pair to conversation history. Your next question can use that
evidence; several explicit calls can prepare a combined summary. With a
question, the first model request already includes the evidence. The explicit
call counts toward the profile's four-call budget, and the model may call more
tools as needed. Failed tool results remain explicit failure evidence.
`/reset` clears the history; ordinary context pruning still applies.

This syntax is local terminal UI behavior. JSONL server chat and wrapper
harnesses do not interpret these slash commands. Workspace action tools execute
immediately when explicitly requested, using the same permissions as normal
dispatch. For native pack calls outside chat, use `bopbop pack call`.

## Handler transport

The registry starts a fixed Python file, with the pack as its working directory.
One JSON object arrives on stdin:

```json
{"tool":"sample_count","arguments":{"window":"24h"}}
```

Print exactly one JSON object on stdout. Diagnostic stderr stays out of the
model. A result should distinguish missing evidence from zero observations:

```json
{"ok":true,"state":"ready","count":5,"observed_at":"2026-10-07T12:00:00Z"}
```

Timeouts, nonzero exits, malformed/non-finite JSON, and oversized output become
`{"ok":false,"state":"unavailable","error":"…"}`. Timeout range: .05–60
seconds; output cap: 256–65,536 bytes on stdout; stderr is capped separately at 16 KiB. Tool requests are capped
at 64 KiB and supplied through a bounded temporary file, so a handler that never
reads stdin still reaches its deadline. The registry kills the
handler process group after each invocation, including leftover child processes.

Installing a pack means trusting its handler code: handlers inherit your
permissions and environment. An API client can be read-only; arbitrary Python
handlers are not isolated by this protocol. Hooks only run when explicitly
requested with `--run-hook`.

## MCP

```bash
bopbop pack mcp --packs my-pack,another-pack
```

The adapter speaks newline-delimited JSON-RPC on stdio: `initialize`, `ping`,
`tools/list`, `tools/call`. Requests are capped at 64 KiB. It opens no listener
and uses the same validation and handler bounds as local dispatch. Configure it
in another harness with the absolute path to `bin/bopbop-pack.py`, Python 3.11+,
and `--context-dir /path/to/context mcp --packs my-pack`.

## Trace and diagnostics

`/tools` groups enabled tool names/descriptions by workspace and pack, shows
installed native packs that need selection, and opens a reference browser when
stdin/stdout are terminals. Up/down select a tool; left/right page through its
reference; Enter prints the selected reference to scrollback; Esc closes it.
`/tools NAME` prints one reference directly, including the full model schema.
Neither browsing nor inspecting contacts the model or dashboard.
`/call ` and `/tools ` offer enabled tool-name suggestions. Enter on a `/call`
tool suggestion inserts editable example arguments; it does not execute until
you submit the completed command. `bopbop pack tools NAME` prints full argument
schemas as JSON. Native calls show
state, response bytes, source age, truncation, cache status and API time.
Model telemetry distinguishes first activity from first answer, and reports
load, prompt evaluation, generation, token counts and total turn duration.
When Ollama does not report cache counts, the CLI says `cache unreported`; JSONL
includes `cache_measured:false`. A zero counter alone does not prove no reuse.
GPT OSS defaults to low thinking and a 512-token per-call budget for profiles;
use `--think` or `--max-output` to change it. A generation limit stops the turn
without publishing an incomplete answer. Profiles allow four model steps per
turn and four tool calls total; general workspace turns allow 24 tool-capable model steps plus one final-answer
request with tools disabled. That last request summarizes collected evidence
and uncertainty; it cannot execute additional tools.
Old complete turns are removed together before each call. A current profile turn
that exceeds the conservative history byte budget stops explicitly rather than
sending an oversized prompt.

Run the protocol and server tests with:

```bash
server/.venv/bin/python -m pytest server/tests -q
```

### Tools in the web/Signal workspace agent

For the **Ollama** server to use native packs alongside file/command tools and
workspace skills, set `BOPBOP_AGENT_PACKS=ice` (or comma-separated pack names)
in `~/.bopbop/env`, then `systemctl --user restart bopbop`. Keep the browser's
profile on the workspace agent. `BOPBOP_CLI_PACKS` only configures terminal
launches; installing a pack alone also does not enable its native tools.

For an Ice health question, the web trace should show `ice_query` or
`ice_status`. Running repository tests or reporting missing Python packages
means the agent chose the wrong workflow: check the enabled pack configuration
first. A missing pandas installation is not evidence of dashboard project health.

For the four-tool specialist, select Ice in browser Settings instead. Saved
Settings override the `BOPBOP_AGENT_PROFILE` env default. Wrapper harnesses
(Claude/Codex) use that selected profile's MCP tools; `BOPBOP_AGENT_PACKS` is
specific to the local Ollama harness.

For base-prompt selection, workspace versus profile behavior, and offline
inspection commands, see [prompt routing](prompt-routing.md).

## Load selected workflow rules at startup

For a small set of frequently used skills, build an instruction-only pack so the
model receives their rules before choosing tools:

```bash
mkdir -p ~/.bopbop/context/packs
bopbop pack from-skills home-workflows \
  --skill /path/to/media/SKILL.md \
  --skill /path/to/backups/SKILL.md \
  --output ~/.bopbop/context/packs/home-workflows
bopbop local --packs home-workflows
```

Use your selected context directory if it differs from `~/.bopbop/context`.
Combine with existing tools using `--packs ice,home-workflows`. Use `--packs`,
not `--profile`: this pack adds instructions, not executable tools. The command
reads only the explicitly selected files, runs nothing from them, and refuses an
existing output directory. It preserves full rules, source paths, and hashes in
`sources.json`; the generated directory is private. Keep generated packs in user
context or ignored scratch space, never in this public source tree.

This is a snapshot. Source edits require building a new snapshot and selecting
or installing that version, then starting a fresh session. Relative resources
still resolve from the original skill directory; resources, credentials and
other harnesses' capabilities are not copied. Total instructions must fit the
24,000-byte pack limit; oversized selections fail without truncating policies.
A smaller task-specific selection also leaves more model context for actual work.
Building directly into the context pack directory, as above, does not modify
`CLAUDE.md`. The separate legacy `pack install` command also splices a pack's
fragment into that file; use that path only when you intend that behavior.

Keep essential workflow constraints in the model-visible pack fragment or tool
schema. Human `documentation`/`examples` fields are reference material, not
startup model instructions. See the [home assistant comparison](research/home-assistant-evaluation.md)
for evidence and the remaining limitations of supplying rules upfront.


## Tool console presentation

`bopbop console` suggests calls only from selected native packs. Suggestions do
not execute tools; a confirmed call uses the shared validated dispatcher once.
There is no model-generated result summary. F3 retains the returned object even
when the main reader lays out an `output` string separately from its metadata.

Optional tool declaration fields:

- `display_name` and `effects`: tool-owned strings, at most 160 characters each.
  Effects describe the real handler, including operational log/cache changes.
- `display_variants`: maps a declared enum parameter to labels for its values,
  e.g. `{"report":{"operations":"Scheduled units and media protection"}}`.
- `require_user_fields`: declared parameter names whose proposed values must
  occur literally (case-insensitive, at word boundaries) in the user's input.
  This rejects an invented release year; it is not a general semantic proof of
  user intent. Explicitly edited direct calls still use normal schema validation.

Without presentation fields, the console shows the tool name and says effects
are undeclared. Invalid candidates never become executable suggestions. Partial
or unmatched inputs may produce no suggestion; F2 provides tool browsing.

## Drafts, defaults, and explicit lookups

The console retains incomplete calls. Enter on a draft that needs input opens
one field; submit that value to fill the draft, then inspect and confirm the
completed call. Esc returns to the request. Neither filling a field nor selecting
a returned record executes the target call. Invalid model output is reported as
an inference/validation failure; an empty valid suggestion list means no match
was found, with F2 browsing available.

Scalar parameter `default` values are validated at pack load and identified as
defaults in the draft. Supplied text, field entries, proposed values, and selected
result fields have separate provenance. `require_user_fields` accepts an explicit
field entry or a selected resolver result as well as a literal value in the
request; it never accepts an unsupported model guess for those parameters.

A tool can declare a resolver for a missing parameter:

```json
"resolvers": {
  "project": {
    "tool": "ice_query",
    "arguments": {"report": "projects", "limit": 20},
    "items": "items",
    "fill": {"project": "project"},
    "label": ["project"]
  }
}
```

This offers a **separate call** to the enabled resolver. The user confirms the
lookup, selects an actual returned record, and confirms the resulting target
call. `items` names a top-level result list; `fill` maps target parameters to
flat record fields; `label` names up to three fields to show. The result must
have `ok: true`, match the expected call and arguments, and contain valid values.
At most twenty records are offered; original coverage/truncation remains visible
in the tool result. Editing or dismissing the request prevents late lookup
results from replacing the user's new draft. An unavailable resolver falls back
to explicit field entry. This protocol does not manufacture lookup capabilities,
resolve arbitrary prose, or prove that old observations are still current.

For more than twelve tools, discovery first selects up to six names from short
catalog descriptions, then loads only their detailed schemas to construct drafts.
The console permits up to 128 selected tools; individual packs and autonomous
agent selections retain their 24-tool limits. Use console-specific `--packs`
selections for large catalogs rather than widening a server's selection. The
100-tool routing contract is unit-tested; large-catalog real-model retrieval
quality and latency have not yet been established.
