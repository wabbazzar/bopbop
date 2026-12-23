# BopBop vocabulary

Read this file at the start of every Claude/Codex session working on this
repository, including delegated sessions. Use these names in conversation,
interface labels, documentation, and new code where practical.

| Name | Meaning |
| --- | --- |
| Chat | The conversation with BopBop, including replies and tool activity. |
| Prompt / prompt input | The area where the user drafts their next message or slash command. Long prompts wrap. |
| Side pane | The native terminal pane beside chat, containing the shell and programs launched there. |
| Shell | The interactive command line in the side pane. Commands run on the user's machine. |
| Editor | An ordinary program such as vi or nano, run from the shell. |
| Inspector | A read-only view of tool documentation, results, model request context, or file snapshots. |
| Evidence | Captured text from a file, tool result, or shell output, with its source identified. |
| Snapshot | A retained version of evidence at a particular time. |
| Pin | Keep an inspector snapshot visible as new results arrive. Does not attach it to a prompt. |
| Attach | Queue selected evidence to accompany the next question. Does not send a question by itself. |
| Artifact | A file uploaded, sent or deliberately published to a library. Viewing one does not attach it to a prompt. |
| Context | Information sent to the model. The Context view shows the actual outbound model request. |
| Key guide | The consistently placed header listing function-key actions. Mode-specific instructions are separate. |
| Harness | The backend that executes a turn: native Ollama, Claude Code, or Codex CLI. |
| Context directory | The installed user's instructions, personality, and capabilities; distinct from this source repository. |
| Pack | An installable capability bundle with instructions and optional declared tools. |

Use **side pane**, not the retired “workbench” name. “CLI” means the overall
terminal interface; **shell** is where the user runs commands.

Update this vocabulary when a name is deliberately changed. Repository
`AGENTS.md` requires this file; `CLAUDE.md` points to `AGENTS.md`. These are
instructions for agents in this repository, not a claim that arbitrary agents
launched in other working directories automatically load this file.
