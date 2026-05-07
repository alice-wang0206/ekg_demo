"""
Root cause analysis on an Event Knowledge Graph.

Given a target outcome activity (e.g. "Order Cancelled" or "A_Denied"),
this module identifies factors statistically associated with that outcome
by traversing the EKG.

Methods implemented:
  - activity_lift:    activities that occur disproportionately in target cases
  - resource_lift:    resources that handle disproportionately many target cases
  - df_pattern_lift:  directly-follows pairs that predict the target
  - bottlenecks:      DF edges where the per-target waiting time is highest
  - entity_lift:      lift for any entity type passed in (e.g. product, offer)

All methods return a pandas DataFrame ranked by a chosen score, plus
support and counts so the user can sanity-check small-sample results.

CLI:
    python src/rca.py --graph ekg_synthetic.pkl --target "Order Cancelled"
"""

from __future__ import annotations

import argparse
import pickle
from collections import defaultdict
from pathlib import Path

import networkx as nx
import numpy as np
import pandas as pd
from scipy.stats import chi2_contingency


# ---------------------------------------------------------------------------
# Helpers — extract event-level frame and case outcomes from the graph
# ---------------------------------------------------------------------------

def events_dataframe(G: nx.MultiDiGraph) -> pd.DataFrame:
    """Reconstruct an event-centric dataframe with each event's correlated entities."""
    rows = []
    for n, d in G.nodes(data=True):
        if d.get("kind") != "event":
            continue
        ent: dict[str, str] = {}
        for _, ent_node, ed in G.out_edges(n, data=True):
            if ed.get("kind") == "CORR":
                etype = G.nodes[ent_node]["entity_type"]
                ent[etype] = G.nodes[ent_node]["name"]
        rows.append({
            "event_id": n,
            "activity": d["activity"],
            "timestamp": d["timestamp"],
            **ent,
        })
    df = pd.DataFrame(rows).sort_values(["case_id", "timestamp"]).reset_index(drop=True)
    return df


def label_cases(events: pd.DataFrame, target_activity: str) -> pd.Series:
    """Series indexed by case_id, True if target_activity occurs in that case."""
    return (
        events.groupby("case_id")["activity"]
        .apply(lambda s: target_activity in set(s))
    )


# ---------------------------------------------------------------------------
# Lift / chi-square helper
# ---------------------------------------------------------------------------

def _lift_table(in_target: int, in_other: int, total_target: int, total_other: int):
    """Return (lift, support, p_value) for a 2x2 contingency table.

    Lift = P(feature | target) / P(feature | not target).
    A lift > 1 means the feature is over-represented in the target group.
    """
    p_t = in_target / total_target if total_target else 0.0
    p_o = in_other / total_other if total_other else 0.0
    lift = (p_t / p_o) if p_o > 0 else (np.inf if p_t > 0 else 1.0)

    table = np.array([
        [in_target, total_target - in_target],
        [in_other, total_other - in_other],
    ])
    try:
        _, p, _, _ = chi2_contingency(table)
    except ValueError:
        p = 1.0
    return lift, in_target, p


# ---------------------------------------------------------------------------
# RCA methods
# ---------------------------------------------------------------------------

def activity_lift(G: nx.MultiDiGraph, target_activity: str) -> pd.DataFrame:
    """Which activities are over-represented in cases that hit the target?"""
    events = events_dataframe(G)
    is_target = label_cases(events, target_activity)
    target_cases = set(is_target[is_target].index)
    other_cases = set(is_target[~is_target].index)
    n_t, n_o = len(target_cases), len(other_cases)

    rows = []
    for activity in events["activity"].unique():
        if activity == target_activity:
            continue
        cases_with_act = set(events.loc[events["activity"] == activity, "case_id"])
        in_t = len(cases_with_act & target_cases)
        in_o = len(cases_with_act & other_cases)
        if in_t + in_o == 0:
            continue
        lift, support, p = _lift_table(in_t, in_o, n_t, n_o)
        rows.append({
            "activity": activity,
            "lift": lift,
            "p_value": p,
            "cases_in_target": in_t,
            "cases_in_other": in_o,
            "support_in_target": in_t / n_t if n_t else 0,
        })

    return (
        pd.DataFrame(rows)
        .sort_values("lift", ascending=False)
        .reset_index(drop=True)
    )


def entity_lift(
    G: nx.MultiDiGraph,
    target_activity: str,
    entity_type: str,
    min_support: int = 1,
) -> pd.DataFrame:
    """Lift for entities of a given type (e.g. 'resource', 'product').

    Entities touching fewer than `min_support` cases (target+non-target combined)
    are dropped — these produce noisy infinite lifts.
    """
    events = events_dataframe(G)
    if entity_type not in events.columns:
        raise ValueError(f"Entity type '{entity_type}' not found in events.")

    is_target = label_cases(events, target_activity)
    target_cases = set(is_target[is_target].index)
    other_cases = set(is_target[~is_target].index)
    n_t, n_o = len(target_cases), len(other_cases)

    # Map each entity value to the cases it touches
    entity_to_cases = (
        events.dropna(subset=[entity_type])
        .groupby(entity_type)["case_id"]
        .apply(set)
    )

    rows = []
    for value, cases in entity_to_cases.items():
        in_t = len(cases & target_cases)
        in_o = len(cases & other_cases)
        if in_t + in_o < min_support:
            continue
        lift, support, p = _lift_table(in_t, in_o, n_t, n_o)
        rows.append({
            entity_type: value,
            "lift": lift,
            "p_value": p,
            "cases_in_target": in_t,
            "cases_in_other": in_o,
            "support_in_target": in_t / n_t if n_t else 0,
        })

    if not rows:
        return pd.DataFrame(columns=[entity_type, "lift", "p_value",
                                      "cases_in_target", "cases_in_other",
                                      "support_in_target"])

    return (
        pd.DataFrame(rows)
        .sort_values("lift", ascending=False)
        .reset_index(drop=True)
    )


def df_pattern_lift(
    G: nx.MultiDiGraph,
    target_activity: str,
    entity_type: str = "case_id",
    min_support: int = 3,
) -> pd.DataFrame:
    """Directly-follows pairs (A -> B) on `entity_type` timelines that predict the target.

    For each DF edge in the graph along the chosen entity type, we record the
    (activity_prev, activity_next) pair and which cases that pair occurred in.
    Then we compute lift versus the case-level outcome.
    """
    events = events_dataframe(G)
    is_target = label_cases(events, target_activity)
    target_cases = set(is_target[is_target].index)
    other_cases = set(is_target[~is_target].index)
    n_t, n_o = len(target_cases), len(other_cases)

    # Map event_id -> (activity, case_id) for fast lookup
    event_meta = events.set_index("event_id")[["activity", "case_id"]].to_dict("index")

    pair_to_cases: dict[tuple[str, str], set[str]] = defaultdict(set)
    for u, v, d in G.edges(data=True):
        if d.get("kind") != "DF" or d.get("entity_type") != entity_type:
            continue
        a_u = event_meta[u]["activity"]
        a_v = event_meta[v]["activity"]
        case_u = event_meta[u]["case_id"]
        case_v = event_meta[v]["case_id"]
        # Tie the DF pair to a case for outcome labelling. If the entity is
        # case_id this is trivially the same; otherwise we credit both endpoints.
        for c in {case_u, case_v}:
            pair_to_cases[(a_u, a_v)].add(c)

    rows = []
    for (a, b), cases in pair_to_cases.items():
        in_t = len(cases & target_cases)
        in_o = len(cases & other_cases)
        if in_t + in_o < min_support:
            continue
        lift, support, p = _lift_table(in_t, in_o, n_t, n_o)
        rows.append({
            "from": a,
            "to": b,
            "lift": lift,
            "p_value": p,
            "cases_in_target": in_t,
            "cases_in_other": in_o,
        })

    return (
        pd.DataFrame(rows)
        .sort_values("lift", ascending=False)
        .reset_index(drop=True)
    )


def bottlenecks(
    G: nx.MultiDiGraph,
    target_activity: str | None = None,
    entity_type: str = "case_id",
    min_observations: int = 3,
) -> pd.DataFrame:
    """Slowest directly-follows transitions, optionally split by target outcome.

    Returns mean / median delta_seconds per (from, to) pair. If target_activity
    is given, also reports the slowdown ratio for target vs non-target cases.
    """
    events = events_dataframe(G)
    event_meta = events.set_index("event_id")[["activity", "case_id"]].to_dict("index")

    is_target = (
        label_cases(events, target_activity) if target_activity else pd.Series(dtype=bool)
    )

    records = []
    for u, v, d in G.edges(data=True):
        if d.get("kind") != "DF" or d.get("entity_type") != entity_type:
            continue
        records.append({
            "from": event_meta[u]["activity"],
            "to": event_meta[v]["activity"],
            "delta_seconds": d.get("delta_seconds", 0.0),
            "case_id": event_meta[u]["case_id"],
        })

    if not records:
        return pd.DataFrame(columns=["from", "to", "n", "mean_seconds", "median_seconds"])

    df = pd.DataFrame(records)
    if target_activity:
        df["in_target"] = df["case_id"].map(is_target).fillna(False)

    grouped = df.groupby(["from", "to"]).agg(
        n=("delta_seconds", "size"),
        mean_seconds=("delta_seconds", "mean"),
        median_seconds=("delta_seconds", "median"),
    ).reset_index()

    if target_activity:
        per_pair = (
            df.groupby(["from", "to", "in_target"])["delta_seconds"]
            .mean()
            .unstack("in_target")
            .rename(columns={True: "mean_target", False: "mean_other"})
            .reset_index()
        )
        grouped = grouped.merge(per_pair, on=["from", "to"], how="left")
        grouped["slowdown_ratio"] = grouped["mean_target"] / grouped["mean_other"]

    grouped = grouped[grouped["n"] >= min_observations]
    sort_col = "slowdown_ratio" if target_activity else "mean_seconds"
    return grouped.sort_values(sort_col, ascending=False).reset_index(drop=True)


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def _print_top(df: pd.DataFrame, title: str, n: int = 10):
    print(f"\n=== {title} ===")
    if df.empty:
        print("  (no rows)")
        return
    with pd.option_context("display.max_columns", None,
                           "display.width", 120,
                           "display.float_format", lambda x: f"{x:.3f}"):
        print(df.head(n).to_string(index=False))


def main():
    parser = argparse.ArgumentParser(description="Run RCA against a target activity.")
    parser.add_argument("--graph", required=True, help="Pickled EKG (output of build_ekg.py).")
    parser.add_argument("--target", required=True, help="Target activity, e.g. 'Order Cancelled'.")
    parser.add_argument("--top", type=int, default=10, help="Rows to show per section.")
    parser.add_argument("--min-support", type=int, default=3, help="Min support for DF patterns.")
    args = parser.parse_args()

    with Path(args.graph).open("rb") as f:
        G = pickle.load(f)

    events = events_dataframe(G)
    is_target = label_cases(events, args.target)
    n_total = len(is_target)
    n_target = int(is_target.sum())
    print(f"Loaded EKG with {len(events)} events across {n_total} cases.")
    print(f"Cases hitting target '{args.target}': {n_target} ({n_target/n_total:.1%})")

    if n_target == 0:
        print("\nNo cases match the target activity — nothing to analyse.")
        return

    _print_top(activity_lift(G, args.target), "Activities most associated with target", args.top)

    # entity-type-aware lift for every non-case entity discovered in the graph
    entity_types = sorted({
        d["entity_type"] for _, d in G.nodes(data=True)
        if d.get("kind") == "entity" and d["entity_type"] != "case_id"
    })
    for et in entity_types:
        # bigger entity-pool types (customer, offer_id) get a higher support
        # threshold to filter long-tail noise
        ent_min = max(args.min_support, 5) if et in {"customer", "offer_id"} else args.min_support
        _print_top(entity_lift(G, args.target, et, min_support=ent_min),
                   f"Entities of type '{et}' most associated with target",
                   args.top)

    _print_top(df_pattern_lift(G, args.target, min_support=args.min_support),
               "Directly-follows patterns most associated with target", args.top)

    _print_top(bottlenecks(G, args.target),
               "Slowest transitions (target vs non-target)", args.top)


if __name__ == "__main__":
    main()
