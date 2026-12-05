# Task evaluation

Deterministic evidence decides measurable outcomes, the model only advises, and the backend hard gate decides the result.

## Declaring checks

Checks live in the requirement's `formal_spec_json`, keyed by criterion code, so approving the requirement approves how it is verified:

```json
{"evaluation_checks": {"AC-01": [
  {"type": "command", "tool_name": "run_tests", "arguments": {"arguments": ["-q"]}},
  {"type": "file_exists", "path": "src/app.py"}
]}}
```

- `command`: matched to a recorded `/api/tools/execute` call with the same tool and arguments (including any non-default timeout or working directory). The latest matching call counts.
- `file_exists`, `file_changed`, `file_unchanged`: read from the PRE/POST change manifest.

Every check on a criterion must pass for the criterion to pass.

## Order of work

Approve the requirement, take the pre-snapshot (`POST /api/tasks/{id}/snapshot`), change files through the tools, run the declared commands, then take the post-snapshot (`POST /api/tasks/{id}/snapshots/post`).

## Command results

| Observation | Criterion result |
|---|---|
| Exit 0 | `PASS` |
| Non-zero exit | `FAIL` |
| Exit 0 but the output summary reports failures | `CONFLICTING` |
| Timeout, command could not start, missing module, no tests collected | `INCONCLUSIVE` |
| Files changed after the run, or changed outside recorded tools | `INCONCLUSIVE` |
| Declared command never run | `NOT_ASSESSED` |

## Hard gate (mandatory and critical criteria only)

- Any `FAIL`: `FAIL`.
- Otherwise anything other than `PASS`, including a missing result: `INCONCLUSIVE`.
- All `PASS`: `PASS`.
- No evaluation rows, or no mandatory or critical criteria: `NOT_ASSESSED`.

## Model and manual input

- Qwen can never produce `PASS`. Without a declared check, its `PASS` or `FAIL` is recorded as advice and the criterion is `INCONCLUSIVE`.
- A response with a missing, repeated or unknown criterion, or one that breaks the schema, is rejected whole.
- `POST /api/evaluations` treats submitted statuses as claims: a reported `FAIL` is honoured, an unverified `PASS` becomes `INCONCLUSIVE`. Submitting `{}` re-evaluates from stored evidence.

## Audit

Each run adds new `evaluation_run` and `criterion_evaluation` rows and an `EVALUATION_COMPLETED` execution event (snapshots, manifest hash, tool operations, mutations, model, usage, errors). History: `GET /api/tasks/{id}/evaluations?user_id=...`.

## Known limitations

- The UI cannot declare checks yet, so UI-created tasks evaluate as `INCONCLUSIVE`.
- Reviews accepted through `/api/requirements/reviews` do not carry checks yet.
- The Docker sandbox uses `python:3.11-slim`, which lacks pytest and project dependencies, and mounts the workspace read-only. Test commands need a suitable image first.
- Changes made outside the tools make command results inconclusive.
- Secret redaction is pattern based. The API still has no authentication.
- The model sees the change manifest and tool output, not file contents.
