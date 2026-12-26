"""Run the documented commands with an isolated public consumer installation."""

import hashlib
import os
from pathlib import Path
import shutil
import subprocess
import sys


ROOT = Path(__file__).resolve().parents[1]
SCRIPT = "engine2_ci_failure_reproduction.py"


def test_documented_ci_failure_reproduction(tmp_path):
    work = tmp_path.resolve()
    assert not work.is_relative_to(ROOT)
    shutil.copyfile(ROOT / "examples" / SCRIPT, work / SCRIPT)
    env = {k: v for k, v in os.environ.items() if k not in ("PYTHONPATH", "PYTHONHOME")}

    def run(*args, ok=True, timeout=30):
        process = subprocess.run(args, cwd=work, env=env, text=True,
                                 capture_output=True, timeout=timeout)
        assert process.returncode == (0 if ok else 1), (process.stdout, process.stderr)
        return process

    def installed(name):
        run(sys.executable, "-m", "venv", name, timeout=120)
        python = work / name / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
        run(str(python), "-m", "pip", "--disable-pip-version-check", "--retries", "0", "install",
            "--index-url", "https://pypi.org/simple", "--only-binary=:all:",
            "deterministic-scenario-engine==3.2.0", timeout=180)
        run(str(python), "-I", "-c", """
import importlib.metadata as metadata
import pathlib, sysconfig
import scenario_engine
assert metadata.version('deterministic-scenario-engine') == '3.2.0'
assert pathlib.Path(scenario_engine.__file__).resolve().is_relative_to(sysconfig.get_path('purelib'))
assert metadata.distribution('deterministic-scenario-engine').read_text('direct_url.json') is None
""")
        return str(python)

    capture_python = installed(".capture-env")
    replay_python = installed(".replay-env")
    ledger = []

    def record(operation):
        ledger.append(operation)
        with (work / "engine-ledger.txt").open("a", encoding="utf-8") as stream:
            stream.write(operation + "\n")

    def example(python, mode, directory, **kwargs):
        return run(python, "-I", SCRIPT, mode, str(directory), **kwargs)

    def contents(path):
        return {item.name: item.read_bytes() for item in path.iterdir()}

    evidence = work / "evidence"
    for target in (evidence, work / "repeat"):
        record(f"suite capture: {target.name}")
        captured = example(capture_python, "capture", target)
        assert captured.stdout.strip() == "suite=SUCCESS case=EXPECTED_FAILURE native=FAILED failure=InvariantViolation"
        original = contents(target)
        record(f"exact replay: {target.name}")
        verified = example(replay_python, "verify-replay", target)
        assert verified.stdout.strip() == "child evidence verified; exact replay matched Result/2 bytes"
        assert original == contents(target) == contents(evidence)
    (work / "native-hashes.txt").write_text("".join(
        f"{hashlib.sha256(data).hexdigest()}  {name}\n"
        for name, data in sorted(contents(evidence).items())), encoding="utf-8")

    # Create one alternate genuine case and one aggregate-only generic error.
    # Fault injection exercises the public suite's exception handling without
    # executing a plugin, modifying installed files, or forging a native result.
    record("alternate coordinate suite capture")
    run(replay_python, "-I", "-c", """
import pathlib, runpy
from unittest.mock import patch
import scenario_engine.engine2 as engine
import scenario_engine.engine2_suite as suites
from scenario_engine.schedule import canonical_schedule_bytes

example = runpy.run_path('engine2_ci_failure_reproduction.py')
scenario = engine.validate_engine2(example['SOURCE'].decode())
request = suites.Engine2CaseRequest(example['CASE'], scenario, 'ci-control', 8,
    run_index=2, inputs=example['INPUTS'], expected_classification='FAILED',
    expected_failure_code='InvariantViolation')
plan = suites.Engine2SuitePlan((request,))
alternate = suites.execute_engine2_suite(plan)
case = alternate.cases[0]
assert case.result.classification == 'FAILED'
assert case.result.failure.code == 'InvariantViolation'
children = {'result': engine.canonical_result2_bytes(case.result),
    'manifest': engine.canonical_manifest2_bytes(case.result.manifest),
    'schedule': canonical_schedule_bytes(case.schedule)}
suites.verify_engine2_suite(alternate, {example['CASE']: children})
out = pathlib.Path('alternate')
out.mkdir()
for kind, name in example['CHILDREN'].items():
    (out / name).write_bytes(children[kind])
(out / 'suite.json').write_bytes(suites.canonical_engine2_suite_bytes(alternate))
for name in ('source.yaml', 'inputs.json'):
    (out / name).write_bytes((pathlib.Path('evidence') / name).read_bytes())

with patch.object(engine, 'execute_engine2', side_effect=RuntimeError('synthetic control')) as fault:
    generic = suites.execute_engine2_suite(plan)
    fault.assert_called_once()
case = generic.cases[0]
assert case.status == 'ERROR' and case.native is None
assert case.result is None and case.schedule is None
raw = suites.canonical_engine2_suite_bytes(generic)
assert suites.verify_engine2_suite(raw, {}).cases[0].status == 'ERROR'
pathlib.Path('generic-suite.json').write_bytes(raw)
""")
    example(replay_python, "verify-replay", work / "alternate", ok=False)

    original = contents(evidence)
    for label, name, replacement in (
        ("missing-source", "source.yaml", None),
        ("modified-source", "source.yaml", original["source.yaml"] + b"# changed\n"),
        ("missing-schedule", "schedule.json", None),
        ("modified-schedule", "schedule.json", original["schedule.json"] + b"\n"),
        ("modified-result", "result.json", original["result.json"] + b"\n"),
        ("wrong-inputs", "inputs.json", b'{"cfg":{"synthetic":8}}'),
        ("mixed-coordinates", "schedule.json", (work / "alternate/schedule.json").read_bytes()),
        ("generic-error", "suite.json", (work / "generic-suite.json").read_bytes()),
        ("malformed-suite", "suite.json", b"{"),
        ("unexpected-file", "extra.txt", b"unexpected"),
    ):
        target = work / label
        shutil.copytree(evidence, target)
        if replacement is None:
            (target / name).unlink()
        else:
            (target / name).write_bytes(replacement)
        failure = example(replay_python, "verify-replay", target, ok=False)
        assert not failure.stdout and "Traceback" not in failure.stderr
    assert len(ledger) == 5  # Two captures, two replays, and one alternate capture.
