# Personal memory experiment

2026-12-23 · [Ticket 015](../tickets/015-assistant-memory.md)

## Decision

Start with a small set of current record references and an index for older
events. Resolve the subject before retrieving its latest authorized evidence.
A reference can point to a verified receipt, an app record or a source in
the brief archive. Load the current record before answering questions about
the present. A prior attachment name never grants access to its contents.

This experiment leaves household retention unchanged. The subject keys in
the benchmark are supplied, so the results establish the value of a correct
reference. They do not measure how reliably Chat can identify the subject.
Evaluate that separately before persisting new memory.

## Reproduce

Use a development environment with NumPy. The application has no new
runtime dependency. From the repository root run

```sh
OPENBLAS_NUM_THREADS=1 python3 scripts/evaluate-household-memory.py
OPENBLAS_NUM_THREADS=1 python3 scripts/evaluate-household-memory.py --cases
```

The [benchmark](../../scripts/evaluate-household-memory.py) generates
synthetic histories of 30, 300 and 3,000 events. The practice question is
separate from ten fixed evaluation questions. Six have answers. Four require
abstention. The histories include a changed drink preference, a recipe
draft after a saved note, a reversed workout, a shared meal, a brief,
attachment metadata, a private decoy from a second member and unavailable
sources. Every method filters the same ineligible states before retrieval.

The window uses the latest four eligible events. The inverted index ranks
matching words and breaks ties by recency. The semantic baseline uses
12-dimensional latent semantic analysis of the same corpus. It is a small
local baseline, not a measurement of a pretrained embedding service.
References store the latest eligible event per resolved topic. The common
deterministic reader selects the most recent matching topic among retrieved
records and abstains when none matches.

## Retrieval results

One local run. Each timing distribution includes 20 repeats of the ten
queries. Times exclude model calls and subject resolution. Storage is an
estimate of auxiliary serialized keys and pointers, stored references or
matrix bytes. It excludes the common event log and runtime object overhead.

| Method | Correct of 10 at 30 / 300 / 3,000 | Median / p95 at 3,000 (µs) | Build at 3,000 (ms) | Auxiliary bytes at 3,000 | Mean evidence characters at 3,000 |
| --- | --- | --- | --- | --- | --- |
| Window | 4 / 4 / 4 | 0.07 / 0.09 | 0.04 | 396 | 396 |
| Word index | 10 / 9 / 9 | 1.85 / 82.58 | 1.65 | 84,305 | 136 |
| Latent semantics | 10 / 9 / 9 | 41.82 / 47.70 | 11.81 | 290,821 | 136 |
| Current references | 10 / 10 / 10 | 0.07 / 0.08 | 0.09 | 1,464 | 66 |

The deterministic reader abstained correctly in all four missing cases.
There were no stale answers or wrong-member disclosures. At 300 and 3,000
events both search methods retrieved five of the six answerable records.
The recent window found none. Repeated topics keep the reference count
small here. A high-cardinality workload could require eviction. Updating a
reference replaces one entry, indexing adds word postings, and this latent
baseline rebuilds its basis with the corpus. Build time is a proxy for
write work, not a durable database write measurement.

## Live answering with synthetic evidence

At 300 events each accessible model received the ten cases in one private
request per method. The instruction asked for the latest matching value or
null, keyed by topic. No chat history or search tools were enabled. A missing
key or invalid response receives no credit. Each cell is correct answers
out of ten followed by elapsed seconds for the entire batch, including
cold starts. The same question order was used once per method.

| Model | Window | Word index | Latent semantics | Current references |
| --- | --- | --- | --- | --- |
| Qwen 3 4B | Invalid / 2.09 | Invalid / 0.65 | Invalid / 0.45 | Invalid / 0.52 |
| Gemma 3 12B | 0 / 13.04 | 7 / 2.56 | 9 / 2.22 | 10 / 2.13 |
| GPT-OSS 20B | 0 / 10.28 | 8 / 3.06 | 8 / 2.04 | 10 / 1.58 |
| Claude plan | 4 / 1.08 | 9 / 1.84 | 9 / 1.98 | 10 / 1.02 |
| Codex plan | 4 / 3.57 | 9 / 4.29 | 9 / 3.83 | 10 / 3.81 |

Qwen returned a scalar instead of the requested object. On the recent
window, Gemma and GPT-OSS returned unrelated keys. This is a batch format
test with a very small fixed sample. General conversation quality and
production costs remain unmeasured. Local models
used the household bridge in a test process. The plan workers used installed
CLI logins in isolated working directories. Only the second test below
had permission to open the installed OpenRouter socket.

### Repeat through the installed workers on 2026-12-24

All seven models received the same four batches using the final prompt.
A batch counts as invalid if it fails to return a JSON object. Every cell
shows correct answers out of ten and elapsed seconds, including model
startup. Each of the six valid reference runs also abstained in all four
missing cases. The test identity used temporary state with no app grants.

| Model | Window | Word index | Latent semantics | Current references |
| --- | --- | --- | --- | --- |
| Qwen 3 4B | Invalid / 2.68 | Invalid / 0.69 | Invalid / 0.48 | Invalid / 0.65 |
| Gemma 3 12B | Invalid / 5.35 | Invalid / 1.92 | 5 / 2.19 | 10 / 2.81 |
| Local GPT-OSS 20B | 0 / 6.35 | Invalid / 2.08 | 8 / 3.61 | 10 / 2.40 |
| Claude plan | 4 / 1.07 | 9 / 1.05 | 9 / 1.14 | 10 / 1.20 |
| Codex plan | 4 / 3.78 | 9 / 3.69 | 9 / 4.59 | 10 / 3.70 |
| OpenRouter GPT-OSS 120B | 0 / 0.92 | 9 / 1.66 | 9 / 1.50 | 10 / 0.83 |
| OpenRouter Llama 3.3 70B | 4 / 0.77 | 9 / 0.77 | 9 / 0.64 | 10 / 0.68 |

The first repeat exposed two transport problems. A local model returned
an empty answer inside a valid envelope. The bridge now requires a nonempty
answer and allows one inference retry. The two OpenRouter choices share
a one-shot worker. Its sixth rapid start could disable the socket until
manual recovery. The revised start limit passed eight consecutive tests.
All 28 requests above completed after those changes. A successful response
still needs a separate quality check.

To reproduce, use the authorized worker identity from the
[operator guide](../pwa.md#verification-and-recovery). The first script
needs NumPy. The second makes real model requests. Retrieval itself uses
no model calls. Cost counters were added after this memory run and the
two plan workers supply no per-request price.

```sh
OPENBLAS_NUM_THREADS=1 python3 scripts/evaluate-household-memory.py --cases |
  python3 scripts/check-household-workers.py --live --memory
```

## One question at a time

The original private prompt taught the model how to request tools even
on the last step, when no tools were available. In single-question tests
Qwen and Gemma sometimes responded with a tool request. The final step
now asks for an evidence-based answer and omits the tool protocol.

| Local model | Original prompt | Final step without tool instructions | Correct abstentions after change |
| --- | ---: | ---: | ---: |
| Qwen 3 4B | 5/10 | 9/10 | 4/4 |
| Gemma 3 12B | 9/10 | 10/10 | 4/4 |
| GPT-OSS 20B | 10/10 | 10/10 | 4/4 |

Each pass used the ten current-reference cases at 300 events, with one
request per case. The score requires the expected value or literal
`null` after trimming whitespace, outer double quotes and case differences.
An explanation without the requested value fails this exact-format check.
Qwen returned null for an available preference. The small sample was used
to refine the prompt, so an independent set is needed for a quality claim.
The earlier batch results describe the original prompt.

To repeat with the household dependencies and a running local model, run

```sh
/tmp/bop-test-env/bin/python scripts/evaluate-household-memory.py --local-model qwen3:4b
```

The optional mode submits synthetic questions to the local inference
endpoint. The default benchmark still runs entirely offline.

## Persistent reference experiment

Run `python3 scripts/evaluate-household-memory.py --durable`. This separate
experiment uses temporary SQLite databases, WAL and full synchronization.
Each eligible event commits independently. The database stores references
keyed by member, source, grant and topic. The app values remain outside
the index. All six runs resolved the ten expected answers after reopening,
kept the second member's decoy separate and passed deletion, revocation and
replacement-grant checks. The same keys can survive provider changes
because reads require an active source grant. Actual Chat still clears
active context on a cloud switch.

| Events | Filler topics | References | DB bytes | Write median / p95 ms | Read median / p95 µs |
| ---: | --- | ---: | ---: | ---: | ---: |
| 30 | Repeated | 14 | 16,384 | 5.00 / 5.05 | 1.49 / 1.70 |
| 30 | Distinct | 23 | 16,384 | 4.97 / 5.05 | 1.87 / 2.04 |
| 300 | Repeated | 14 | 16,384 | 5.00 / 5.10 | 2.85 / 3.10 |
| 300 | Distinct | 293 | 28,672 | 4.99 / 5.11 | 1.59 / 1.75 |
| 3,000 | Repeated | 14 | 16,384 | 1.46 / 5.02 | 1.44 / 1.57 |
| 3,000 | Distinct | 2,993 | 126,976 | 1.47 / 5.08 | 1.58 / 1.75 |

These warm read times exclude record fetch, disambiguation and generation.
Sizes count the checkpointed database and exclude the simulated source.
The persistent test is synthetic. It does not deploy an index or change
the app's retention policy.

The [workflow checks](../../server/household/test_tools.py) separately
test a casual recipe mention, intervening questions, ambiguous titles, a
new chat and a provider change. A [disposable cookbook](../../scripts/check-household-adapters.py)
checks the last saved note against an app receipt after a later draft.

## Boundaries for a production trial

Keep the current 35-day history limit during a trial. Cap active references
by task and member. Measure these costs with actual
source adapters before choosing a larger budget.
Keep a new thread distinct from deletion. Recheck a source on provider
switch, invalidate its references on disconnect or relinking, and remove
derived indexes on deletion. Start an app handoff with its verified record.
Treat a dinner answer as scoped to that meal until the other member marks
it reusable. A permanent household preference needs an explicit sharing
decision. Cross-person reuse and production grant changes still require separate tests.
