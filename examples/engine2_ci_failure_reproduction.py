"""Capture and replay one fixed synthetic Engine 2 invariant failure."""

import argparse
import hashlib
import json
from pathlib import Path

import scenario_engine.engine2 as engine2
import scenario_engine.engine2_suite as engine2_suite
import scenario_engine.schedule as schedule
from scenario_engine.canonical import canonical_scenario_hash
from scenario_engine.values import canonical_bytes


SOURCE = b"""dsl_version: 2
scenario: ci-failure-control
clock: {start: '2026-01-01T00:00:00Z'}
initial_state: {value: 0}
resources:
  cfg: {$input: cfg}
actors:
  - id: target
    steps:
      - id: set-value
        write: {value: {$literal: 1}}
        transition: null
invariants:
  - id: stays-zero
    check: {$lte: [{$state: value}, {$literal: 0}]}
"""
INPUTS = {"cfg": {"synthetic": 7}}
CASE = "ci-failure"
COORDINATES = {"root_seed": "ci-control", "schedule_seed": 7, "run_index": 2}
CHILDREN = {"result": "result.json", "manifest": "manifest2.json", "schedule": "schedule.json"}
FILES = {"source.yaml", "inputs.json", "suite.json", *CHILDREN.values()}


class ExampleError(ValueError):
    """A diagnostic that never includes supplied source or input data."""


def require(condition, message):
    if not condition:
        raise ExampleError(message)


def capture(destination):
    # Require a new directory; never overwrite artifacts or follow member links.
    destination.mkdir()
    scenario = engine2.validate_engine2(SOURCE.decode("utf-8"))
    request = engine2_suite.Engine2CaseRequest(
        CASE, scenario, **COORDINATES, inputs=INPUTS,
        expected_classification="FAILED", expected_failure_code="InvariantViolation",
    )
    suite = engine2_suite.execute_engine2_suite(engine2_suite.Engine2SuitePlan((request,)))
    case = suite.cases[0]
    require(case.native is not None, "no authoritative native completed-child evidence")
    require(case.status == "EXPECTED_FAILURE", "fixture did not produce the expected failure")
    files = {
        "source.yaml": SOURCE,
        "inputs.json": canonical_bytes(INPUTS),
        "suite.json": engine2_suite.canonical_engine2_suite_bytes(suite),
        "result.json": engine2.canonical_result2_bytes(case.result),
        "manifest2.json": engine2.canonical_manifest2_bytes(case.result.manifest),
        "schedule.json": schedule.canonical_schedule_bytes(case.schedule),
    }
    for name, data in files.items():
        with (destination / name).open("xb") as stream:
            stream.write(data)
    print("suite=SUCCESS case=EXPECTED_FAILURE native=FAILED failure=InvariantViolation")


def verify_replay(destination):
    require(destination.is_dir() and not destination.is_symlink(), "expected an evidence directory")
    paths = {p.name: p for p in destination.iterdir()}
    require(paths.keys() == FILES, "missing or unexpected evidence files")
    for p in paths.values():
        require(not p.is_symlink() and p.is_file() and p.stat().st_size <= 16384,
                "expected small regular evidence files")
    files = {name: p.read_bytes() for name, p in paths.items()}
    suite = engine2_suite.read_engine2_suite(files["suite.json"])
    require(engine2_suite.canonical_engine2_suite_bytes(suite) == files["suite.json"],
            "suite bytes are not canonical")
    require(len(suite.cases) == 1, "expected exactly one case")
    case = suite.cases[0]
    require(case.native is not None, "no authoritative native completed-child evidence")
    require(suite.status == "SUCCESS" and case.status == "EXPECTED_FAILURE",
            "not the expected-failure control")
    children = {kind: files[name] for kind, name in CHILDREN.items()}
    engine2_suite.verify_engine2_suite(suite, {CASE: children})
    require(case.observed["failure_code"] == "InvariantViolation", "wrong failure code")
    require(not case.request["plugin_versions"], "plugins are not supported by this example")
    require(all(case.request[key] == value for key, value in COORDINATES.items()),
            "wrong fixture execution coordinates")
    require(files["source.yaml"] == SOURCE, "source bytes differ from the original fixture")
    scenario = engine2.validate_engine2(files["source.yaml"].decode("utf-8"))
    require(canonical_scenario_hash(scenario) == case.request["scenario_hash"], "source identity mismatch")
    inputs = json.loads(files["inputs.json"])
    raw = canonical_bytes(inputs)
    require(raw == files["inputs.json"] and len(raw) == case.request["input_bytes"]
            and hashlib.sha256(raw).hexdigest() == case.request["input_hash"], "input mapping mismatch")
    result = engine2.replay_engine2(children["result"], children["schedule"], scenario, inputs=inputs)
    require(engine2.canonical_result2_bytes(result) == children["result"], "replay bytes differ")
    print("child evidence verified; exact replay matched Result/2 bytes")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("capture", "verify-replay"))
    parser.add_argument("destination", type=Path, help="absolute path in a private working directory")
    args = parser.parse_args()
    if not args.destination.is_absolute():
        parser.error("destination must be an absolute path")
    try:
        (capture if args.mode == "capture" else verify_replay)(args.destination)
    except ExampleError as error:
        parser.exit(1, f"example: {error}\n")
    except (ValueError, OSError) as error:
        parser.exit(1, f"example rejected evidence or could not complete ({type(error).__name__})\n")


if __name__ == "__main__":
    main()
