# Skill discovery and execution evaluation

## Observed failure

A native terminal agent asked to use an installed user skill searched only its
source checkout, guessed a harness directory, and used shell substitution in an
argv command. It concluded the skill was unavailable because repository searches
found nothing. The skill actually existed outside the workspace.

The repair adds explicit discovery and reading across known skill locations,
keeps bodies out of the prompt until requested, and lets a command specify its
working directory. See [skill usage](../pack-tools.md#reusing-installed-skills-in-native-ollama).
This is a concrete capability map, not an attempt to reproduce all Codex/Claude
behavior or import their tools through a Markdown document.

## Repeatable model test

```sh
python3 scripts/evaluate-skills.py --model gpt-oss:20b \
  --output tmp/skill-evaluation.json
```

The evaluator uses the real native model/tool loop and a 16,384-token context.
It creates an isolated skill, service directory, and deterministic wrapper. No
media services are contacted. A test-only dispatcher prevents unrelated actions.
This restriction is part of the evaluator, not a production permissions boundary.

- **Success:** find/read the skill, execute three requested additions from the
  correct directory, receive one verification per title, and avoid duplicates.
- **Busy:** observe an existing active request, stop, and report the concrete
  block without inventing a permission error or cancelling unrelated work.

The JSON report retains calls, results, answers and individual checks. Automated
checks grade tool behavior and a limited busy-response criterion; they do not
fully grade prose accuracy. Review the answer too. Random temporary paths test
whether the model uses returned paths rather than memorized repository paths.

## Diagnostic iterations

Initial fixtures exposed incomplete command strings and unsupported recovery
actions. Clarifying that `command` contains the entire command line made the
three-title case pass in the next run. The busy case then exposed an invented
stop command. Generic runtime guidance now requires reporting that block without
interrupting the existing job. Repeated runs remain necessary; a successful
sample is not a reliability estimate.
The final two consecutive runs passed both cases (four case executions), using
the same two development prompts. The Python suite passed 249 tests with one
skip and an existing Starlette/httpx deprecation warning. Earlier failures remain
in local diagnostic output; these results do not establish held-out performance.

A separate live attempt found and read the installed skill and invoked its real
protected wrapper. The wrapper refused because another media request was active.
No verified movie additions resulted from that attempt. This infrastructure block
must not be counted as a completed end-to-end workflow or confused with the
fixture's simulated verification messages.

The existing managed terminal was refreshed with chat and shell preserved.
An unsteered follow-up still repeated its old repository searches; that turn was
stopped. After explicitly pointing it to `list_skills` and `read_skill`, it found
the installed user skill and accurately reported its wrapper and working
directory in two tool calls. This is a steered recovery, not an independent pass.
Refresh retains old instructions and history; fresh-session evaluation does not
measure recovery from that accumulated context.

## A useful optimization loop

[GEPA](https://arxiv.org/abs/2507.19457) uses execution traces and natural-language
reflection to propose and evaluate prompt changes. [Meta-Harness](https://yoonholee.com/meta-harness/)
extends the search to harness code and gives its proposer access to prior source,
scores and execution traces. These support the experiment's method; their
benchmark results do not establish reliability for this model on this host.

For BopBop, fix a narrow task family, model and resource budget. Keep development
cases separate from held-out requests. Score observable final state, incorrect
actions, unsupported success claims, latency and tokens. Preserve failed traces;
change one mechanism per candidate; rerun regressions before promotion. Keep
real external actions out of repeated optimization, then run a small authorized
live acceptance set. A stronger proposer can improve tools, retrieval and
instructions while the deployed model stays local and unchanged.

This two-case fixture is a seed for that process, not the held-out benchmark.
