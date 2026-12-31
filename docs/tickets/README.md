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
| [24. Project suggestions](pending/024_feature_project_picker.md) | Type to find a project in New session | Deployed |
| [25. Terminal farewell](pending/025_feature_terminal_farewell.md) | BopBop reacts when a session ends | Deployed |
| [26. Swap panes](pending/026_feature_pane_switch.md) | Return to the previous live pane with one tap | Deployed |
| [27. Draft shortcut](pending/027_feature_draft_hotkey.md) | Open or resume Draft with Ctrl+Shift+Space | Deployed |
| [28. Terminal entrance](pending/028_feature_terminal_hop.md) | Ease from Chat into the workspace as it opens | Deployed |
| [29. Gmail filters](pending/029_bug_mail_routing.md) | Keep mail questions in context and review rules for new messages | Deployed |
| [30. Desktop scrolling](pending/030_feature_desktop_scroll.md) | Match desktop wheel speed and hold the middle button to scroll | Deployed |
| [31. App context](pending/031_bug_app_context.md) | Keep unrelated apps out of Chat when the topic changes | Deployed |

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

## Household assistant

This work follows the [assistant design](../personal-assistant.md) and
[connection audit](../research/household-connections.md). It is independent
of the Terminal co-driving sequence. See the [pilot results](../research/household-connections.md#pilot-results)
and [operator guide](../pwa.md#household-tool-pilot). The 2026-12-24 rollout enabled the first
operator-selected operations after read-only checks. Further UI coverage
and production test rides remain separate from fixture results.

| Ticket | First deliverable | Status |
| --- | --- | --- |
| [11. Shared tools](011-household-tools.md) | Account-scoped calls, verified results and task telemetry across model choices | Shared dispatcher deployed |
| [12. Stirberry](012-stirberry-tools.md) | Find a recipe and append one verified note across retries | Cookbook workflow deployed |
| [13. Cross-app assistance](013-cross-app-assistance.md) | Schedule a workout after travel and consult an optional specialist | Travel workflow and app advice deployed |
| [14. Connection migration](014-connection-migration.md) | Migrate remaining capabilities with per-app checks and rollback | First operations deployed with per-app rollback |
| [15. Personal memory](015-assistant-memory.md) | Compare recall methods, privacy, speed and cost | Seven-model evaluation and persistence trial complete |
| [16. Briefs and tool review](016-briefs-and-tool-review.md) | Two daily editions and measured improvements to recurring tasks | Scheduled in-app briefs and tool review deployed |
| [18. Desktop Chat recovery](pending/018_bug_sent_prompt.md) | Keep sent text out of the next prompt and recover an unconfirmed draft explicitly | Deployed, owner test pending |
| [19. App reads](pending/019_bug_trip_tools.md) | Scope trip questions, list or filter memos and use the learner's study digest | Deployed, owner test pending |
| [20. Reference memory](pending/020_feature_reference_recall.md) | Reopen the last verified memo or recipe note from a new conversation | Deployed, owner test pending |
| [21. Calendar changes](pending/021_feature_brief_changes.md) | Highlight changes since the prior complete brief | Deployed, owner test pending |
| [22. Public repository guards](pending/022_feature_publish_guard.md) | Inspect staged bytes, approved artwork and outgoing commits before transfer | Active in this checkout |
| [23. Private library skills](pending/023_feature_private_library.md) | Search, add and check movie, show or book jobs from Chat | Household access, owner test pending |
| [33. Web updates and login](pending/033_feature_pwa_return.md) | Refresh in place and keep a web login for 30 days | Deployed, owner test pending |
