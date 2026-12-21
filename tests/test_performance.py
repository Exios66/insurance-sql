"""Chapter 13 (M6c): the committed timings must be whole, and the fixes they time must stay on.

The timings themselves depend on the machine, so `make all` does not remake them; it
checks that results/performance.json holds every case the page tells, that each pair of
results agreed, and that the two dbt variables the study turns off are on by default.
"""
import json
import pathlib
import sys

import yaml

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import build_report  # noqa: E402

PERF = json.loads((ROOT / "results" / "performance.json").read_text())


def test_every_case_the_page_tells_was_timed_once():
    timed = [(c["id"], c["engine"]) for c in PERF["cases"]]
    assert sorted(timed) == sorted((i, e) for i, e, _, _ in build_report.PERF_ORDER)


def test_every_case_gave_the_same_answer_both_ways():
    for c in PERF["cases"]:
        # None only where the slow side was stopped before it finished
        assert c["same_answer"] is True or (c["same_answer"] is None and not c["before"].get("finished", True)), c["id"]


def test_every_timing_is_a_positive_number_with_its_runs():
    for c in PERF["cases"]:
        for side in ("before", "after"):
            s = c[side]
            if s["seconds"] is None:
                assert s.get("finished") is False and s["stopped_after"] > 0
                continue
            assert s["seconds"] > 0 and s["runs"] and all(r > 0 for r in s["runs"])
            if len(s["runs"]) > 1:
                assert sorted(s["runs"])[len(s["runs"]) // 2] == s["seconds"], "the median is reported"


def test_the_record_names_its_machine_and_versions():
    m = PERF["machine"]
    assert m["cpus"] > 0 and m["duckdb"] and m["postgres"] and PERF["repeats"] >= 3


def test_the_fixes_the_study_turns_off_are_on_by_default():
    project = yaml.safe_load((ROOT / "dbt" / "dbt_project.yml").read_text())
    assert project["vars"]["postgres_tuning"] is True
    assert project["vars"]["materialize_hashes"] is True
    staging = project["models"]["loss_ledger"]["staging"]["+materialized"]
    assert "var('postgres_tuning', true)" in staging
