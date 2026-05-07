"""
Visualisations for the EKG demo.

Two kinds of plots:
  1. plot_rca_bars(df, score_col, label_col, ...) — quick bar charts of RCA results
  2. plot_subgraph(G, ...) — render a small subgraph of the EKG (events + entities)

Both use matplotlib only so the demo runs without extra deps.
For interactive HTML graphs, see export_pyvis() at the bottom.
"""

from __future__ import annotations

from typing import Iterable

import matplotlib.pyplot as plt
import networkx as nx
import pandas as pd


# ---------------------------------------------------------------------------
# RCA bar charts
# ---------------------------------------------------------------------------

def plot_rca_bars(
    df: pd.DataFrame,
    label_col: str,
    score_col: str = "lift",
    top: int = 10,
    title: str | None = None,
    ax=None,
):
    """Horizontal bar chart of the top `top` rows of an RCA dataframe."""
    if df.empty:
        if ax is None:
            _, ax = plt.subplots(figsize=(6, 3))
        ax.text(0.5, 0.5, "(no rows)", ha="center", va="center")
        ax.set_axis_off()
        return ax

    sub = df.head(top).iloc[::-1]
    if ax is None:
        _, ax = plt.subplots(figsize=(8, max(3, 0.4 * len(sub))))

    colors = ["#d9534f" if v > 1 else "#5cb85c" for v in sub[score_col]]
    ax.barh(sub[label_col].astype(str), sub[score_col], color=colors)
    ax.axvline(1.0, color="grey", linestyle="--", linewidth=1)
    ax.set_xlabel(score_col)
    ax.set_title(title or f"Top {top} by {score_col}")
    plt.tight_layout()
    return ax


# ---------------------------------------------------------------------------
# Subgraph rendering
# ---------------------------------------------------------------------------

def plot_subgraph(
    G: nx.MultiDiGraph,
    case_ids: Iterable[str] | None = None,
    max_nodes: int = 80,
    figsize=(11, 7),
    ax=None,
):
    """Plot a subgraph for one or more cases.

    Events are plotted as small circles, entities as larger squares.
    Edge style differentiates DF (solid) from CORR (dashed grey).
    """
    if case_ids is None:
        # Pick the first case as default
        case_ids = []
        for n, d in G.nodes(data=True):
            if d.get("kind") == "entity" and d.get("entity_type") == "case_id":
                case_ids.append(d["name"])
                break

    case_ids = list(case_ids)

    # Collect events that correlate to any of these cases
    keep_events = []
    for n, d in G.nodes(data=True):
        if d.get("kind") != "event":
            continue
        for _, ent_node, ed in G.out_edges(n, data=True):
            if ed.get("kind") != "CORR":
                continue
            ent = G.nodes[ent_node]
            if ent.get("entity_type") == "case_id" and ent["name"] in case_ids:
                keep_events.append(n)
                break

    keep_events = keep_events[:max_nodes]
    if not keep_events:
        raise ValueError(f"No events found for cases {case_ids}")

    # Collect all entities those events touch
    keep_entities: set[str] = set()
    for e in keep_events:
        for _, ent_node, ed in G.out_edges(e, data=True):
            if ed.get("kind") == "CORR":
                keep_entities.add(ent_node)

    sub = G.subgraph(set(keep_events) | keep_entities).copy()

    # Layout: spring works fine on graphs this small
    pos = nx.spring_layout(sub, seed=42, k=0.6)

    if ax is None:
        _, ax = plt.subplots(figsize=figsize)

    # Draw event nodes
    event_nodes = [n for n, d in sub.nodes(data=True) if d.get("kind") == "event"]
    nx.draw_networkx_nodes(
        sub, pos, nodelist=event_nodes, node_color="#4c8bf5",
        node_size=180, ax=ax, label="event",
    )

    # Draw entity nodes coloured by type
    type_colors = {
        "case_id": "#f4b400",
        "resource": "#0f9d58",
        "product": "#db4437",
        "customer": "#ab47bc",
        "offer_id": "#26a69a",
    }
    drawn_types = set()
    for et, color in type_colors.items():
        nodes = [n for n, d in sub.nodes(data=True)
                 if d.get("kind") == "entity" and d.get("entity_type") == et]
        if not nodes:
            continue
        nx.draw_networkx_nodes(
            sub, pos, nodelist=nodes, node_color=color,
            node_size=520, node_shape="s", ax=ax, label=et,
        )
        drawn_types.add(et)

    # Edges: DF solid, CORR dashed
    df_edges = [(u, v) for u, v, d in sub.edges(data=True) if d.get("kind") == "DF"]
    corr_edges = [(u, v) for u, v, d in sub.edges(data=True) if d.get("kind") == "CORR"]
    nx.draw_networkx_edges(sub, pos, edgelist=df_edges, edge_color="#222",
                           arrows=True, arrowsize=10, ax=ax)
    nx.draw_networkx_edges(sub, pos, edgelist=corr_edges, edge_color="#bbb",
                           style="dashed", arrows=False, ax=ax)

    # Labels — event activities and entity names
    labels = {}
    for n, d in sub.nodes(data=True):
        if d.get("kind") == "event":
            labels[n] = d["activity"]
        else:
            labels[n] = d["name"]
    nx.draw_networkx_labels(sub, pos, labels=labels, font_size=7, ax=ax)

    ax.set_title(f"EKG subgraph for case(s): {', '.join(case_ids)}")
    ax.legend(loc="best", fontsize=8)
    ax.set_axis_off()
    plt.tight_layout()
    return ax


# ---------------------------------------------------------------------------
# Optional: pyvis interactive export
# ---------------------------------------------------------------------------

def export_pyvis(G: nx.MultiDiGraph, output_html: str, max_events: int = 200):
    """Export the graph (or a sample) to an interactive HTML file via pyvis.

    Useful for demos. Requires `pip install pyvis`.
    """
    try:
        from pyvis.network import Network
    except ImportError as e:
        raise ImportError("pyvis is not installed. Run: pip install pyvis") from e

    net = Network(height="700px", width="100%", directed=True, notebook=False)

    # Subsample events if graph is large
    event_nodes = [n for n, d in G.nodes(data=True) if d.get("kind") == "event"]
    if len(event_nodes) > max_events:
        event_nodes = event_nodes[:max_events]
    keep = set(event_nodes)
    for e in event_nodes:
        for _, ent_node, ed in G.out_edges(e, data=True):
            if ed.get("kind") == "CORR":
                keep.add(ent_node)

    sub = G.subgraph(keep)

    for n, d in sub.nodes(data=True):
        if d.get("kind") == "event":
            net.add_node(n, label=d["activity"], color="#4c8bf5",
                         title=f"{d['activity']} @ {d['timestamp']}")
        else:
            color = {
                "case_id": "#f4b400", "resource": "#0f9d58", "product": "#db4437",
                "customer": "#ab47bc", "offer_id": "#26a69a",
            }.get(d.get("entity_type"), "#888")
            net.add_node(n, label=d["name"], color=color,
                         title=f"{d['entity_type']}: {d['name']}", shape="box")

    for u, v, d in sub.edges(data=True):
        if d.get("kind") == "DF":
            net.add_edge(u, v, color="#222",
                         title=f"DF on {d['entity_type']} (Δ={d.get('delta_seconds', 0):.0f}s)")
        else:
            net.add_edge(u, v, color="#ccc", dashes=True,
                         title=f"CORR ({d['entity_type']})")

    net.write_html(output_html, notebook=False)
    return output_html
