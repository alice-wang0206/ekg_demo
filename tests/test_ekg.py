"""
Sanity tests for the EKG demo.

Run with:
    cd ekg-demo
    python -m pytest tests/ -v

Or as a plain script:
    python tests/test_ekg.py
"""

from __future__ import annotations

import sys
from pathlib import Path

# Make src/ importable when running as a script
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

import pandas as pd

try:
    import pytest
    HAS_PYTEST = True
except ImportError:
    HAS_PYTEST = False
    # Tiny shim so the @pytest.fixture decorators still work
    class _PytestShim:
        @staticmethod
        def fixture(fn=None, **_kwargs):
            if fn is None:
                return lambda f: f
            return fn
        @staticmethod
        def skip(reason):
            raise RuntimeError(f"SKIPPED: {reason}")
    pytest = _PytestShim()  # type: ignore

from build_ekg import build_ekg, summarize
from rca import activity_lift, df_pattern_lift, entity_lift, events_dataframe, label_cases
from utils import load_event_log


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

@pytest.fixture
def tiny_log():
    """A handcrafted 3-case log where Carol always causes failures."""
    rows = [
        # Case 1 — happy path with Alice
        ("c1", "Start", "2025-01-01T09:00", "Alice", "Wid"),
        ("c1", "Check", "2025-01-01T09:05", "Alice", "Wid"),
        ("c1", "End",   "2025-01-01T09:30", "Alice", "Wid"),
        # Case 2 — failure with Carol (skips Check)
        ("c2", "Start", "2025-01-01T10:00", "Carol", "Wid"),
        ("c2", "Fail",  "2025-01-01T10:30", "Carol", "Wid"),
        # Case 3 — failure with Carol (skips Check)
        ("c3", "Start", "2025-01-01T11:00", "Carol", "Wid"),
        ("c3", "Fail",  "2025-01-01T11:30", "Carol", "Wid"),
    ]
    df = pd.DataFrame(rows, columns=["case_id", "activity", "timestamp",
                                     "resource", "product"])
    df["timestamp"] = pd.to_datetime(df["timestamp"])
    df["event_id"] = ["e" + str(i) for i in range(len(df))]
    return df


@pytest.fixture
def tiny_graph(tiny_log):
    return build_ekg(tiny_log, entity_columns=["case_id", "resource", "product"])


# ---------------------------------------------------------------------------
# Build tests
# ---------------------------------------------------------------------------

def test_event_count(tiny_graph, tiny_log):
    n_events = sum(1 for _, d in tiny_graph.nodes(data=True) if d.get("kind") == "event")
    assert n_events == len(tiny_log)


def test_entity_nodes_created(tiny_graph):
    s = summarize(tiny_graph)
    assert s["entities_by_type"]["case_id"] == 3
    assert s["entities_by_type"]["resource"] == 2  # Alice + Carol
    assert s["entities_by_type"]["product"] == 1   # Wid


def test_corr_edges_complete(tiny_graph, tiny_log):
    # every event correlates to case + resource + product => 3 edges per event
    s = summarize(tiny_graph)
    assert s["corr_edges"] == 3 * len(tiny_log)


def test_df_edges_per_case(tiny_graph):
    # Cases have lengths 3, 2, 2 -> 2 + 1 + 1 = 4 DF edges along case_id
    s = summarize(tiny_graph)
    assert s["df_edges_by_type"]["case_id"] == 4


def test_df_edges_have_delta(tiny_graph):
    for _, _, d in tiny_graph.edges(data=True):
        if d.get("kind") == "DF":
            assert d["delta_seconds"] >= 0
            assert "entity_type" in d


# ---------------------------------------------------------------------------
# RCA tests
# ---------------------------------------------------------------------------

def test_outcome_labelling(tiny_graph):
    events = events_dataframe(tiny_graph)
    is_target = label_cases(events, "Fail")
    assert is_target["c1"] is False or bool(is_target["c1"]) is False
    assert bool(is_target["c2"]) is True
    assert bool(is_target["c3"]) is True


def test_resource_lift_finds_carol(tiny_graph):
    df = entity_lift(tiny_graph, "Fail", "resource")
    top = df.iloc[0]
    assert top["resource"] == "Carol"
    assert top["lift"] > 1.0
    assert top["cases_in_target"] == 2
    assert top["cases_in_other"] == 0


def test_activity_lift_check_protects(tiny_graph):
    df = activity_lift(tiny_graph, "Fail")
    check_row = df[df["activity"] == "Check"].iloc[0]
    # 'Check' never appears in failing cases -> lift < 1
    assert check_row["lift"] < 1.0
    assert check_row["cases_in_target"] == 0


def test_df_pattern_lift_runs(tiny_graph):
    df = df_pattern_lift(tiny_graph, "Fail", min_support=1)
    # The pattern Start -> Fail should appear with high lift
    direct = df[(df["from"] == "Start") & (df["to"] == "Fail")]
    assert len(direct) == 1
    assert direct.iloc[0]["lift"] > 1.0


# ---------------------------------------------------------------------------
# Loader tests (helper-only — no live Neo4j required)
# ---------------------------------------------------------------------------

def test_entity_label_helper():
    from load_to_neo4j import _entity_label
    assert _entity_label("case_id") == "Caseid"
    assert _entity_label("resource") == "Resource"
    assert _entity_label("offer_id") == "Offerid"
    assert _entity_label("customer") == "Customer"


def test_chunks_helper():
    from load_to_neo4j import _chunks
    assert list(_chunks([1, 2, 3, 4, 5], 2)) == [[1, 2], [3, 4], [5]]
    assert list(_chunks([], 3)) == []
    assert list(_chunks([1, 2, 3], 10)) == [[1, 2, 3]]


# ---------------------------------------------------------------------------
# End-to-end smoke test on shipped synthetic dataset
# ---------------------------------------------------------------------------

def test_synthetic_dataset_pipeline():
    csv_path = ROOT / "data" / "synthetic_orders.csv"
    if not csv_path.exists():
        pytest.skip("Synthetic dataset not yet generated.")

    df = load_event_log(str(csv_path))
    G = build_ekg(df)
    res = entity_lift(G, "Order Cancelled", "resource")
    # Carol should have the highest lift in the synthetic dataset by design
    assert res.iloc[0]["resource"] == "Carol"
    assert res.iloc[0]["lift"] > 1.5


if __name__ == "__main__":
    if HAS_PYTEST:
        sys.exit(pytest.main([__file__, "-v"]))

    # Manual runner — invokes each test_* function with the right fixtures
    log = tiny_log()
    graph = tiny_graph(log)

    tests = [
        ("test_event_count", lambda: test_event_count(graph, log)),
        ("test_entity_nodes_created", lambda: test_entity_nodes_created(graph)),
        ("test_corr_edges_complete", lambda: test_corr_edges_complete(graph, log)),
        ("test_df_edges_per_case", lambda: test_df_edges_per_case(graph)),
        ("test_df_edges_have_delta", lambda: test_df_edges_have_delta(graph)),
        ("test_outcome_labelling", lambda: test_outcome_labelling(graph)),
        ("test_resource_lift_finds_carol", lambda: test_resource_lift_finds_carol(graph)),
        ("test_activity_lift_check_protects", lambda: test_activity_lift_check_protects(graph)),
        ("test_df_pattern_lift_runs", lambda: test_df_pattern_lift_runs(graph)),
        ("test_entity_label_helper", test_entity_label_helper),
        ("test_chunks_helper", test_chunks_helper),
        ("test_synthetic_dataset_pipeline", test_synthetic_dataset_pipeline),
    ]
    failed = 0
    for name, fn in tests:
        try:
            fn()
            print(f"PASS  {name}")
        except RuntimeError as e:
            print(f"SKIP  {name}: {e}")
        except AssertionError as e:
            print(f"FAIL  {name}: {e}")
            failed += 1
        except Exception as e:
            print(f"ERROR {name}: {type(e).__name__}: {e}")
            failed += 1
    sys.exit(0 if failed == 0 else 1)
