# Benchmark

The Khmer benchmark's tasks, items and harness configuration. The harness itself is
`pheasa.bench` (decision D-014); run it with `pheasa bench`. What v1 covers, its splits,
the reviewer protocol and release targets are in [`SCOPE.md`](SCOPE.md).

## Layout

| Path | What it holds |
|---|---|
| `tasks/<name>.toml` | A task: prompt template, scorer, output token limit, version |
| `tasks/<name>.md` | The task's one-page spec: purpose, item format, scoring, risks |
| `CANARY` | The canary string (BIG-bench style) for test files |
| `tasks/versions.lock.json` | Prompt hash per task version (`scripts/lock_tasks.py`) |
| `items/<name>/dev.jsonl` | Verified dev items, one JSON object per line (public) |
| `items/<name>/test.jsonl` | Verified public test items, after the canary header line |
| `items/<name>/heldout.jsonl` | Verified held-out test items; git-ignored and kept privately |
| `drafts/<name>/` | Unverified draft items, local only; never scored as results |
| `cache/` | Raw model responses (not committed) |

Benchmark v1 has five tasks (D-017): encoding-equivalence, numbers-and-dates,
register-vocabulary, spelling-correction and word-segmentation. reading-comprehension,
translation-en-km and translation-km-en are deferred to v2; their specs stay here, marked
deferred. Every task is a draft (version 0.x) until a native speaker approves it.

## Running

```bash
pheasa bench bench/tasks/NAME.toml bench/items/NAME/dev.jsonl --model MODEL --dry-run
pheasa bench bench/tasks/NAME.toml bench/items/NAME/dev.jsonl --model MODEL --max-usd 5 --out results.jsonl
```

- `--dry-run` prints the item count, how many are already cached, and upper bounds on
  input tokens, output tokens and USD. It spends nothing.
- `--max-usd` is required for paid models. Before every uncached call, the harness checks
  that the call's worst case (its prompt's token bound plus the full output limit) fits
  in the remaining budget, and stops otherwise.
- Responses are cached permanently, keyed by model, task, task version, prompt hash and
  generation parameters, so a rerun never pays twice.
- Only the offline `fake:echo` and `fake:constant:TEXT` models exist until an API budget
  is approved.

### In Inspect

The same tasks run in [Inspect](https://inspect.aisi.org.uk/) with Pheasa's prompts,
items and scorers (install `inspect-ai` first):

```bash
inspect eval src/pheasa/bench/inspect_task.py@pheasa \
  -T task=bench/tasks/NAME.toml -T items=bench/items/NAME/dev.jsonl -T lang=en --model MODEL
```

Inspect's own cache and limits apply there; the `--dry-run` estimate and the run-wide
budget are `pheasa bench` features.

## Scoring

Every scorer compares text after `pheasa.normalize`, so encoding variants never count
as errors. Each result also has `score_raw`, the same scorer without
`pheasa.normalize`, as a plain exact-match evaluation would compare strings. The summary
reports the raw mean and how many items score higher only after normalization, with a
paired confidence interval for the difference (the analysis in `SCOPE.md`). Scores are means with 95% bootstrap confidence intervals. With about 100 items
per task, many differences between models will not be significant, and results say so.

| Scorer | Used for |
|---|---|
| `exact` | Equal after normalization, ZWSP removal, whitespace collapsing, casefolding |
| `choice` | Multiple choice: the letter after "Answer:", else the first standalone capital |
| `chrf` | chrF++ (character 6-grams, word bigrams, beta 2), tested equal to sacreBLEU |
| `boundary_f1` | Word-boundary F1 for segmentation; 0 if other characters changed |

## Agreement

Second reviewers return one JSONL file each, one line per item they re-checked
(`SCOPE.md`, "Reviewer protocol"):

```json
{"id": "<task>-0007", "reviewer": "R2", "answer": "...", "valid": true}
```

`scripts/agreement.py TASK REVIEWS.jsonl ...` reports, before adjudication, agreement on
the answer (the maintainer's reference counts as one annotator) and on the valid/invalid
judgment: percent agreement, Cohen's kappa when exactly two annotators labelled every
item, and Krippendorff's alpha (nominal, missing labels allowed). Word segmentation
reports mean pairwise boundary F1 instead. A coefficient with no label variation is
undefined and shows as `n/a`. The measures are in `pheasa.bench.agreement`.

## Rules

- An item enters a test split only with `verified_by` and `verified_at`
  (`scripts/validate_items.py`). Draft items go to `drafts/` and only a person promotes
  them, with `scripts/promote_drafts.py` and the summary from a review page; it splits kept
  items into dev, test and held-out, stratified by item type.
- Every test-split file starts with the canary from `CANARY` as a header line,
  `{"canary": "..."}`. The canary is fixed and never regenerated; a test pins it.
- Changing a task's prompt requires a new version (checked by `make check`) and a
  CHANGELOG entry.
