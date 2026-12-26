# Reproduce a synthetic Engine 2 CI failure

This example uses the published `deterministic-scenario-engine==3.2.0` on
Python 3.11–3.14 (Engine 2 compatibility version 2.0.0). It uses the existing
module-qualified suite API and native exact replay; it adds no API, evidence
format, or CI integration. NEXT-1 measured three actions for the existing
scripted baseline and three for the experimental package: no measured action
reduction. This guide uses only the existing APIs.

## Capture and replay

Save [the example script](../examples/engine2_ci_failure_reproduction.py) in
a private working directory outside the checkout. No checkout is needed after
you have the script. From that directory, with `python3` pointing to a supported
interpreter, run (POSIX shell):

```sh
python3 -m venv .capture-env
.capture-env/bin/python -m pip install 'deterministic-scenario-engine==3.2.0'
.capture-env/bin/python -I engine2_ci_failure_reproduction.py capture "$PWD/evidence"

python3 -m venv .replay-env
.replay-env/bin/python -m pip install 'deterministic-scenario-engine==3.2.0'
.replay-env/bin/python -I engine2_ci_failure_reproduction.py verify-replay "$PWD/evidence"
```

Capture requires a new directory and prints
`suite=SUCCESS case=EXPECTED_FAILURE native=FAILED failure=InvariantViolation`.
The actor sets a value to 1 and violates the invariant that it stay at or below
0. The run uses root seed `ci-control`, schedule seed `7`, run index `2`,
a fixed clock, and the supplied synthetic mapping `{"cfg":{"synthetic":7}}`.
Verification and replay run in a separate process and print
`child evidence verified; exact replay matched Result/2 bytes`.

| File | Role |
| --- | --- |
| `source.yaml` | Exact DSL 2 source bytes; the compiled scenario hash is checked against the suite request. |
| `inputs.json` | Supplied input mapping; its canonical size and hash are checked before replay. |
| `result.json` | Native Result/2, including the failure and the schedule reference. |
| `manifest2.json` | Native Manifest/2, including execution coordinates and input resource identities. |
| `schedule.json` | Native Schedule/1 selection trace and execution coordinates. |
| `suite.json` | Canonical suite aggregate, including case expectations and native child references. |

The script uses `Engine2CaseRequest`, `Engine2SuitePlan`, and
`execute_engine2_suite` from `scenario_engine.engine2_suite`. It writes native
serializer bytes directly. From disk, it uses `read_engine2_suite` and
`verify_engine2_suite` to check the canonical aggregate, exact child set,
child hashes and identities, embedded manifest, and shared coordinates. It
then supplies the preserved source and inputs to `scenario_engine.engine2.replay_engine2`
and compares the canonical replay result to the original bytes.

## Preserve and interpret the evidence

For example, a CI job can preinstall 3.2.0, run the capture command in its
private working directory, and configure its artifact uploader to retain
`evidence/` and the exact example script even on job failure. In a clean job,
restore the files unchanged and run the replay command above. Retain the job
and commit identifiers separately. Do not rewrite JSON, change line endings,
or infer missing inputs from their hashes. Use a new destination for each run.

- Native `SUCCESS` is a completed successful run; native `FAILED` with
  `InvariantViolation` is a completed run with an invariant failure.
- Suite `EXPECTED_FAILURE` means the recognized native failure matched the
  declaration. The suite aggregate can be `SUCCESS` while its native result
  remains `FAILED`.
- Suite `UNEXPECTED_FAILURE` means the completed outcome did not match the
  declaration, for example a native failure when success was expected.
- Suite `ERROR` has no authoritative native completed-child evidence. Retain
  the suite diagnostics and investigate the error; do not invent a Result/2
  or attempt exact replay without native children.

Under the NEXT-1 invariant-failure control, ordinary `scenario run` exited
with code 4 without writing the requested native result and schedule files.
This example invokes the suite API deliberately; it neither changes the CLI
nor automatically captures failures from ordinary CI commands.

If verification fails, first inventory the six files. Restore missing source,
inputs, or children from the original capture. Compare the root seed, schedule
seed, run index, clock, and runtime version against the native manifest and
schedule. An altered child or inconsistent coordinate fails native linkage;
a changed source or input mapping fails before replay. If original material
cannot be recovered, report that exact replay cannot be established.

Use only the supplied fixture in a private directory; no plugins, discovery,
or network access are needed during capture or replay. DSE plugins are
trusted executable code, not sandboxed. Do not use secrets in this example.
In your own workflow, keep required sensitive inputs in access-controlled
storage rather than logs or public artifacts; review native evidence for
sensitive data too. Byte hashes establish consistency against trusted
references, not authorship, CI provenance, or confidentiality. Keep provenance
in trusted CI records and control who can replace the evidence and references.
