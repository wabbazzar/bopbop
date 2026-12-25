# BopBop tickets

Use the [ticket workflow and template](pending/README.md) for new work.
[017. Verification and release isolation](pending/017_chore_verification.md)
records the development gates, Terminal rollout and outstanding phone check.
The original numbered records below keep their links and test-ride decisions.

2026-12-05 product pivot: [7. Tool console](007-tool-console.md) is the next
active milestone. The approved destination is describe/type → choose a tool
call → execute → direct result. Earlier ticket statuses remain historical
implementation/acceptance records; their numeric order does not block ticket 7.
The first local slice is implemented; the next checkpoint is the user test ride.
Incorporate that feedback before expanding scope.

Work proceeds in this order. Complete and commit one ticket, provide a short
test ride, and wait for the user to try it before starting the next ticket.
Feedback belongs in the current ticket before advancing. These checkpoints are
requested by the user; a completed implementation does not imply acceptance.

2026-10-09: ticket 1 was accepted. The user authorized automatic progression
from ticket 2's anchored-composer slice into its inspector slice. The next
test-ride checkpoint was after ticket 2, before editor integration.

2026-10-10: the user authorized ticket 3 with Visual selection and contextual
key hints. That design was subsequently rejected. On 2026-10-15 the user requested its
removal and replacement with a native shell; see [terminal usage](../terminal.md).

| Ticket | Deliverable | Status |
|---|---|---|
| [1. Live call help](001-live-call-help.md) | Tool-owned docs beside the command being composed | Accepted |
| [2. Inspector pane](002-inspector-pane.md) | Results, request context and file/diff inspection | Accepted; editor integration authorized |
| [3. Neovim connection](003-neovim-connection.md) | Selected code → prompt → reviewable edit in the same session | Retired; replaced with F10 native shell |
| [4. Completion model research](004-completion-model-research.md) | Evaluate models and training objectives for fast code suggestions | Research/prototype ready; user test ride pending |
| [5. Refresh command](005-bopbop-refresh-command.md) | Reload BopBop code while preserving chat, draft, and shell | Implemented; 218 tests passed, awaiting user test ride |
| [6. Optional Vim completion](006-vim-code-completion.md) | Multiline ghost suggestions, key guide and auto toggle in Vim | UI slice and user-wide Vim installation implemented; broader quality work pending |

Ticket 4 records the research behind the optional Vim completion in ticket 6.
The schema-driven tool-name menus work independently of that integration.

## Tool console and independent requests

| Ticket | Deliverable | Status |
|---|---|---|
| [7. Tool console](007-tool-console.md) | Review a proposed tool call and run it directly | First local slice ready for a test ride |
| [8. Agent sessions](008-agent-session-state-and-messaging.md) | Session state and message delivery receipts | Implemented, test ride pending |
| [9. Artifacts and web text size](009-artifact-library.md) | Share files across sessions and adjust chat text size | Implemented and deployed |
| [10. Button usage and weekly reviews](010-button-usage.md) | Owner heat maps and layout suggestions | Implemented and deployed |

The standalone agent remains the execution engine. UI references consume tool
definitions; tools own their schemas, examples and documentation. Exact model
requests, tool evidence and shell captures must have clear provenance.

Research starting points, reviewed 2026-10-09:

- [ptpython signatures/docstrings](https://github.com/prompt-toolkit/ptpython/blob/main/examples/ptpython_config/config.py)
- [prompt_toolkit layouts](https://python-prompt-toolkit.readthedocs.io/en/stable/pages/full_screen_apps.html)
- [Textual workers](https://textual.textualize.io/guide/workers/)
- [Aider editor workflow](https://aider.chat/docs/usage/watch.html)
- [Neovim API](https://neovim.io/doc/user/api/)
- [CodeCompanion local models](https://codecompanion.olimorris.dev/guides/running-local-models)
