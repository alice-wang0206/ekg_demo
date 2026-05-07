"""
Build an Event Knowledge Graph from a flat event log.

Following the Esser & Fahland (2021) construction:
  1. One :Event node per row of the log.
  2. One :Entity node per unique value in each entity-typed column
     (case_id, resource, product, customer, offer_id, ...).
  3. :CORR edges from each event to the entities it references.
  4. :DF edges between consecutive events along each entity's timeline,
     ordered by event timestamp.

The result is a directed multigraph stored in NetworkX. Each node and
edge carries a `kind` attribute, plus type-specific metadata.

CLI:
    python src/build_ekg.py --input data/synthetic_orders.csv \
                            --output ekg_synthetic.pkl
"""

from __future__ import annotations

import argparse
import pickle
from pathlib import Path

import networkx as nx
import pandas as pd

from utils import detect_entity_columns, load_event_log


def build_ekg(
    df: pd.DataFrame,
    entity_columns: list[str] | None = None,
) -> nx.MultiDiGraph:
    """Construct the EKG.

    Parameters
    ----------
    df : pd.DataFrame
        Event log with at least `case_id`, `activity`, `timestamp`, `event_id`.
    entity_columns : list of str, optional
        Columns to lift into Entity nodes. If None, auto-detected.

    Returns
    -------
    nx.MultiDiGraph
        Nodes have `kind` in {"event", "entity"}.
        Edges have `kind` in {"CORR", "DF"} and DF edges have an
        `entity_type` attribute and a `delta_seconds` attribute.
    """
    if entity_columns is None:
        entity_columns = detect_entity_columns(df)

    G = nx.MultiDiGraph()

    # 1. Event nodes
    for row in df.itertuples(index=False):
        G.add_node(
            row.event_id,
            kind="event",
            activity=row.activity,
            timestamp=row.timestamp,
        )

    # 2. Entity nodes + CORR edges
    for col in entity_columns:
        for value in df[col].dropna().unique():
            if value == "" or pd.isna(value):
                continue
            ent_id = f"{col}::{value}"
            G.add_node(ent_id, kind="entity", entity_type=col, name=str(value))

        for row in df.itertuples(index=False):
            value = getattr(row, col)
            if pd.isna(value) or value == "":
                continue
            ent_id = f"{col}::{value}"
            G.add_edge(row.event_id, ent_id, kind="CORR", entity_type=col)

    # 3. DF edges per entity
    for col in entity_columns:
        # group events by entity value, ordered by timestamp
        sub = df[[col, "event_id", "timestamp"]].dropna(subset=[col])
        sub = sub[sub[col] != ""]
        sub = sub.sort_values([col, "timestamp"])
        for value, group in sub.groupby(col, sort=False):
            events = list(group.itertuples(index=False))
            for prev, curr in zip(events, events[1:]):
                delta = (curr.timestamp - prev.timestamp).total_seconds()
                G.add_edge(
                    prev.event_id,
                    curr.event_id,
                    kind="DF",
                    entity_type=col,
                    entity_value=str(value),
                    delta_seconds=delta,
                )

    return G


def summarize(G: nx.MultiDiGraph) -> dict:
    """Quick stats about the EKG."""
    n_events = sum(1 for _, d in G.nodes(data=True) if d.get("kind") == "event")
    n_entities = sum(1 for _, d in G.nodes(data=True) if d.get("kind") == "entity")

    by_type: dict[str, int] = {}
    for _, d in G.nodes(data=True):
        if d.get("kind") == "entity":
            by_type[d["entity_type"]] = by_type.get(d["entity_type"], 0) + 1

    n_corr = sum(1 for *_, d in G.edges(data=True) if d.get("kind") == "CORR")
    n_df = sum(1 for *_, d in G.edges(data=True) if d.get("kind") == "DF")

    df_by_type: dict[str, int] = {}
    for *_, d in G.edges(data=True):
        if d.get("kind") == "DF":
            t = d["entity_type"]
            df_by_type[t] = df_by_type.get(t, 0) + 1

    return {
        "events": n_events,
        "entities_total": n_entities,
        "entities_by_type": by_type,
        "corr_edges": n_corr,
        "df_edges_total": n_df,
        "df_edges_by_type": df_by_type,
    }


def main():
    parser = argparse.ArgumentParser(description="Build an Event Knowledge Graph.")
    parser.add_argument("--input", required=True, help="Path to event log CSV.")
    parser.add_argument("--output", required=True, help="Path to pickle the EKG to.")
    parser.add_argument(
        "--entities",
        nargs="*",
        default=None,
        help="Override entity columns (default: auto-detect).",
    )
    args = parser.parse_args()

    df = load_event_log(args.input)
    print(f"Loaded {len(df)} events from {args.input}")

    G = build_ekg(df, entity_columns=args.entities)
    stats = summarize(G)
    print("EKG built.")
    print(f"  Events:    {stats['events']}")
    print(f"  Entities:  {stats['entities_total']}  by type {stats['entities_by_type']}")
    print(f"  CORR edges:{stats['corr_edges']}")
    print(f"  DF edges:  {stats['df_edges_total']}  by type {stats['df_edges_by_type']}")

    out = Path(args.output)
    with out.open("wb") as f:
        pickle.dump(G, f)
    print(f"Wrote graph to {out}")


if __name__ == "__main__":
    main()
