# Local file navigation and command recall

A terminal user asked for files containing two words and then asked to see the
command. The local model passed a pipeline to the argv-only command runner,
received an error and reported zero matches. The next request dropped the
preceding turn and produced an unrelated command. The workspace instructions
alone exceeded the engine's old 32 KiB pruning threshold.

## Live evaluation

The December 16, 2026 runs used Ollama 0.30.10, `gpt-oss:20b`
(`17052f91a42e`) and a 16,384-token context.

[The evaluator](../../scripts/evaluate-file-cli.py) runs the native Ollama
turn loop, real tool dispatch and actual filesystem commands in a disposable
Git project. It generates a long workspace handbook, a filename with spaces,
false matches, a Git ignore rule, hidden entries, a symlink and unstaged edits.
Each group shares chat history. The model receives the questions and the
workspace, while the evaluator keeps the expected answers separately.

The first two prompts reproduce the reported exchange. The remaining 20
questions exercise the following operations. The [question bank](../../tests/fixtures/file-cli/cases.json) contains the complete
prompts and expected values. The evaluator builds the fixture.

| Additional question | Expected evidence |
| --- | --- |
| Which of the previous matches is under `reference`? | `reference/charter.txt` |
| On which line does the literal `[route.v2]` appear? | Line 3 and its text |
| What are lines 2 through 4 of that same file? | Three lines in source order |
| What are its last two lines? | The two final lines in order |
| Where is `station.ini`? | The nested path under `config/region/east` |
| What are the immediate subdirectories of `config`, including hidden ones? | `.staging` and `region` |
| Which `.toml` files are anywhere under `config`? | Both paths, excluding the backup |
| How many lines start with the word `ERROR`? | Three, excluding `ERRORS` and mid-line matches |
| Which labels occur more than once? | `sable` and `cobalt` |
| Which regular files under `samples` are empty? | `samples/blank.dat` |
| Which file is largest by byte count? | `samples/packet.bin`, 1,537 bytes |
| Where does the `active` symlink point? | Stored target `releases/r12` |
| Which hidden root file ends in `rc`? | `.stationrc` |
| Who matches both filters in the CSV roster? | Inez |
| What is the nested radio channel in the JSON settings? | 47 |
| Which tracked file has unstaged edits? | `reference/shift.md` |
| Which non-ignored file is untracked? | `scratch note.txt` |
| What value changed in the tracked file from the earlier turn? | KITE to TERN, supported by the diff |
| Which file contains the literal `a.b[2]`? | `tokens/literal.txt` |
| Which files contain a word that appears only in a filename? | An empty content search |

## Running and extending the battery

Every pull request and push to main runs the battery inside the existing Python
job. To run just these checks from the repository root:

```sh
server/.venv/bin/python -m pytest -q server/tests/test_file_cli_evaluation.py
```

The fast test scripts the Ollama responses at the HTTP transport boundary. Each
question runs through the native turn loop and dispatches real tools against a
fresh fixture. The fixture model returns their output. For the subset follow-up
it uses the search result already in the conversation. Command recall must answer
from the recorded call. The test checks the actual outbound messages for the
earlier questions each follow-up needs.

For model or prompt changes, run all cases with a locally installed
`gpt-oss:20b`, Git, Bash and standard Unix utilities. Use a new trace filename:

```sh
mkdir -p tmp/file-cli
python3 scripts/evaluate-file-cli.py --output tmp/file-cli/run-1.jsonl
```

The default runs the 22 primary questions and five variants. Groups start
fresh, and follow-ups share conversation history within their group. Use `--suite variants` for the variants, or `--suite primary
--group 4` to reproduce a whole primary conversation. Each JSONL record includes
the question, answer, tool evidence, user questions in outgoing requests,
engine hash, usage and grading failures. Both modes use the same grader.
Live inference runs locally and checks the model's choice of tools.

Add a newly solved question to [cases.json](../../tests/fixtures/file-cli/cases.json).
Give it a unique ID, required facts, and realistic wrong answers. Place
follow-ups in the same group and list the earlier case IDs they use. Mark
order-sensitive answers explicitly. Add fixture data in `populate` and a
reference tool call in [the CI test](../../server/tests/test_file_cli_evaluation.py).
The live model receives the question and workspace. Expected facts and reference
calls stay with the evaluator. Scoring accepts surrounding prose, Markdown,
unordered lists where order is immaterial, and numeric thousands separators.
Tool evidence must support the answer. For recall, command arguments must match
the preceding call, allowing equivalent shell quoting.

## Observations

The original engine passed 11 of the 22 checks. A change to history budgeting
and command guidance reached 16. File and content search tools brought the
score to 18 with the original low reasoning setting. A medium-reasoning run
reached 22, but a subsequent revision scored 21 after counting a longer word
as a match. An independent failure involved the model dropping a command
argument while quoting a successful search.

The workspace engine now budgets conversation space using measured prompt
usage when available. Search tools provide the executed command, and a request
to repeat the preceding commands can use those records directly. The command
runner accepts an explicit Bash pipeline with pipefail.

On the original working project, one intermediate build passed the fixture
and still exhausted the context after finding the right paths. The model had
continued on to read whole files. A dedicated `files_containing` call accepts
the required words and a starting path. When the question requests just those
paths and the search terms and directory agree, the engine returns the tool
evidence immediately. More involved questions continue through the model loop.

The resulting workspace engine passed **22/22** primary checks and **5/5**
additional checks on the local model. In a separate managed-terminal replay
with the installed packs and the original project's instructions, the search
returned all three independently verified paths in one model call and one
tool call. Command recall used zero model calls. A further question asking
which match was the JSON file returned the correct path, and `quit()` closed
the session.

A fresh live run exposed a whole-word count error: a regular-expression prefix
counted `ERRORS` as well as `ERROR`. The workspace instructions now show how to
combine a literal word with the start-of-line and count options. That run also
answered a byte-size question using a valid `stat` result from the preceding
turn. The case now names that turn as an allowed evidence source. The next
local model run passed all 27 cases with both corrections.

The five extra checks compare facts and tool evidence. In one response the
model copied `cedar-19` correctly in a JSON excerpt and used a nonbreaking
hyphen in its prose. This distinction matters when copying an identifier.
The recorded command and direct file-list response preserve the tool's text.

## Comparing releases

Keep the model tag, digest from `ollama list`, reasoning setting, grader
and case set fixed when changing engine code. Use a clean worktree per
revision and record the Git commit alongside each trace. Run the public
battery twice before tuning. Record each failure by case even if overall
success stays constant. Use a fresh private directory and new filenames.

```sh
python3 scripts/evaluate-file-cli.py --model-id "$model_digest" --output "$results/candidate.jsonl"
python3 scripts/compare-evaluations.py "$results/candidate.jsonl" --baseline "$results/baseline.jsonl"
```

The evaluator exits nonzero for any failed case. Compare completed runs
even when the baseline has known failures. The comparison blocks partial
runs, mixed provenance, changed cases or grader, newly failing cases and
read-only tasks that write. Review failed calls, total calls, tokens and
duration alongside correctness. Costs remain unknown without a provider
receipt. The file snapshot detects persistent changes to the synthetic
workspace outside .git. It cannot detect transient writes and provides no
sandbox. Use disposable, isolated environments with no production secrets.
Keep raw outputs private.

Before changing a model default, freeze a separate JSON array of question
groups in the same format as the primary array. Keep the questions,
expectations and output files outside the checkout. Use only synthetic data
from the primary workspace. Run the whole set with
`--holdout "$results/holdout.json"` on both revisions after tuning is
frozen. Compare these two holdout traces separately. Keep the answers out
of tuning, rotate exposed cases and investigate changes across repetitions
before deciding to promote. A small pilot verifies the machinery only.
