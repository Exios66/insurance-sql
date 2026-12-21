"""Chapter 13 (M6c): the committed timings must be whole, and the fixes they time must stay on.

The timings themselves depend on the machine, so `make all` does not remake them; it
checks that results/performance.json holds every case the page tells, that each pair of
results agreed, and that the two dbt variables the study turns off are on by default.
"""
import copy
import json
import pathlib
import statistics
import sys

import pytest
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
                assert statistics.median(s["runs"]) == pytest.approx(s["seconds"]), "the median is reported"


def test_the_record_names_its_machine_and_versions():
    m = PERF["machine"]
    assert m["cpus"] > 0 and m["duckdb"] and m["postgres"] and PERF["repeats"] >= 3


def test_the_fixes_the_study_turns_off_are_on_by_default():
    project = yaml.safe_load((ROOT / "dbt" / "dbt_project.yml").read_text())
    assert project["vars"]["postgres_tuning"] is True
    assert project["vars"]["materialize_hashes"] is True
    staging = project["models"]["loss_ledger"]["staging"]["+materialized"]
    assert "var('postgres_tuning', true)" in staging


def stopped(perf):
    """The record as it would be had the untuned a-priori query hit the study's time limit."""
    perf = copy.deepcopy(perf)
    c = next(c for c in perf["cases"] if c["id"] == "planner_statistics")
    c["before"].update(seconds=None, runs=[], finished=False, stopped_after=1200, repeated=None)
    c["same_answer"] = None
    return perf, c


def test_the_page_renders_when_the_slow_query_was_stopped():
    perf, _ = stopped(PERF)
    page = build_report.render_performance(perf)
    assert "stopped after 1,200 seconds" in page and "&gt;1,200" in page
    assert "Every pair that finished gives the same answer" in page
    assert page.count("give the same answer wherever both finished") == 2  # the description and the lede
    assert "has no answer to compare" in page


def test_a_finished_record_claims_every_pair_was_compared():
    page = build_report.render_performance(PERF)
    assert "wherever both finished" not in page and "has no answer to compare" not in page


def test_an_answer_left_uncompared_is_refused_unless_the_query_was_stopped():
    perf, c = stopped(PERF)
    c["before"]["finished"] = True  # claims to have finished, yet nothing was compared
    with pytest.raises(AssertionError, match="same answer"):
        build_report.render_performance(perf)
    perf, c = stopped(PERF)
    c["plan"]["same_as_main_build"] = False  # stopped, and the tuned answer is wrong too
    with pytest.raises(AssertionError, match="main Postgres build"):
        build_report.render_performance(perf)


def test_a_hash_call_is_counted_once_however_deep_its_node():
    import performance_study
    plan = {"Node Type": "Hash Join", "Output": ["a"], "Plans": [
        {"Node Type": "Subquery Scan", "Output": ["b"], "Plans": [
            {"Node Type": "Seq Scan", "Output": ["md5(concat_ws('|', x))"]}]}]}
    assert performance_study.hash_calls(list(performance_study.walk_pg(plan))) == 1


def test_a_slower_duckdb_build_is_called_slower():
    perf = copy.deepcopy(PERF)
    c = next(c for c in perf["cases"] if (c["id"], c["engine"]) == ("repeated_hash", "DuckDB"))
    c["after"]["seconds"] = 2 * c["before"]["seconds"]
    sentences = build_report.performance_sentences(perf, {(c["id"], c["engine"]): c for c in perf["cases"]})
    assert "made it slower there" in sentences["duck_hash_sentence"]
    assert "slower" in sentences["duck_note"] and "about the same" not in sentences["duck_hash_sentence"]


def test_the_layout_example_reads_the_files_it_writes():
    html = (ROOT / "docs" / "performance.html").read_text()
    block = html[html.index("The two files and the query"):]
    block = block[:block.index("</details>")]
    for name in ("draws_by_draw.parquet", "draws_by_book.parquet"):
        assert block.count(name) == 2, name  # written by a copy statement, then read by the query
    assert "'draws.parquet'" not in block
