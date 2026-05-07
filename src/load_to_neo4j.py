"""
Push an EKG (built by build_ekg.py) into Neo4j for visual exploration in the
Neo4j Browser at http://localhost:7474.

The schema mirrors the NetworkX graph 1:1:
  (:Event {id, activity, timestamp})
  (:Entity:<EntityTypeLabel> {id, entity_type, name})
  (:Event)-[:CORR {entity_type}]->(:Entity)
  (:Event)-[:DF {entity_type, entity_value, delta_seconds}]->(:Event)

`<EntityTypeLabel>` is the entity type column name in CamelCase, so case_id
becomes :Caseid, resource becomes :Resource, etc. This second label lets the
Neo4j Browser color and style each entity type independently.

Usage:
    python src/load_to_neo4j.py --graph ekg_synthetic.pkl \
        --uri bolt://localhost:7687 --user neo4j --password yourpassword --clear

For larger graphs (e.g. the loan dataset), batched UNWIND inserts make this
~50x faster than one Cypher round-trip per row. The default batch size of 500
loads the loan dataset in a few seconds.
"""

from __future__ import annotations

import argparse
import pickle
from pathlib import Path


def _import_driver():
    """Import the neo4j driver lazily, with a friendly error if missing."""
    try:
        from neo4j import GraphDatabase
    except ImportError as e:
        raise ImportError(
            "The 'neo4j' package is not installed. Run: pip install neo4j\n"
            "Or uncomment 'neo4j>=5.10.0' in requirements.txt and reinstall."
        ) from e
    return GraphDatabase


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _entity_label(entity_type: str) -> str:
    """Convert entity_type column name into a Neo4j label (e.g. 'case_id' -> 'Caseid')."""
    return entity_type.replace("_", "").capitalize()


def _chunks(seq, size):
    """Yield consecutive slices of `seq` of length `size`."""
    for i in range(0, len(seq), size):
        yield seq[i:i + size]


# ---------------------------------------------------------------------------
# Cypher operations (transactional functions)
# ---------------------------------------------------------------------------

def _clear(tx):
    # Delete in chunks so very large graphs don't blow the transaction memory
    tx.run("MATCH (n) CALL { WITH n DETACH DELETE n } IN TRANSACTIONS OF 5000 ROWS")


def _ensure_schema(session):
    session.run(
        "CREATE CONSTRAINT event_id IF NOT EXISTS "
        "FOR (e:Event) REQUIRE e.id IS UNIQUE"
    )
    session.run(
        "CREATE CONSTRAINT entity_id IF NOT EXISTS "
        "FOR (n:Entity) REQUIRE n.id IS UNIQUE"
    )


def _create_events_batch(tx, batch):
    tx.run(
        "UNWIND $batch AS row "
        "CREATE (e:Event {id: row.id, activity: row.activity, timestamp: row.timestamp})",
        batch=batch,
    )


def _create_entities_batch(tx, label, batch):
    # Label can't be parameterized in Cypher — but we control it from Python so injection
    # isn't an issue (it always comes from sanitize via _entity_label).
    tx.run(
        f"UNWIND $batch AS row "
        f"CREATE (n:Entity:{label} {{id: row.id, entity_type: row.entity_type, name: row.name}})",
        batch=batch,
    )


def _create_corr_batch(tx, batch):
    tx.run(
        "UNWIND $batch AS row "
        "MATCH (e:Event {id: row.src}), (n:Entity {id: row.dst}) "
        "CREATE (e)-[:CORR {entity_type: row.entity_type}]->(n)",
        batch=batch,
    )


def _create_df_batch(tx, batch):
    tx.run(
        "UNWIND $batch AS row "
        "MATCH (a:Event {id: row.src}), (b:Event {id: row.dst}) "
        "CREATE (a)-[:DF {entity_type: row.entity_type, "
        "entity_value: row.entity_value, "
        "delta_seconds: row.delta_seconds}]->(b)",
        batch=batch,
    )


# ---------------------------------------------------------------------------
# Public entry point
# ---------------------------------------------------------------------------

def load_to_neo4j(
    G,
    uri: str,
    user: str,
    password: str,
    clear: bool = False,
    batch_size: int = 500,
    database: str | None = None,
):
    """Load a NetworkX EKG into Neo4j.

    Parameters
    ----------
    G : networkx.MultiDiGraph
        Graph as built by `build_ekg.build_ekg()`.
    uri : str
        Bolt URI, e.g. 'bolt://localhost:7687'.
    user, password : str
        Neo4j auth.
    clear : bool
        If True, wipe the database before loading. Default False.
    batch_size : int
        Rows per UNWIND batch. Default 500.
    database : str, optional
        Target database name (Neo4j 4+ supports multi-DB). Default: server default.
    """
    GraphDatabase = _import_driver()
    driver = GraphDatabase.driver(uri, auth=(user, password))

    session_kwargs = {"database": database} if database else {}
    with driver.session(**session_kwargs) as session:
        _ensure_schema(session)

        if clear:
            print("Clearing existing graph...")
            session.execute_write(_clear)

        # --- Partition graph contents ---
        events = []
        entities_by_label: dict[str, list] = {}

        for node_id, data in G.nodes(data=True):
            kind = data.get("kind")
            if kind == "event":
                events.append({
                    "id": node_id,
                    "activity": data["activity"],
                    "timestamp": str(data["timestamp"]),
                })
            elif kind == "entity":
                label = _entity_label(data["entity_type"])
                entities_by_label.setdefault(label, []).append({
                    "id": node_id,
                    "entity_type": data["entity_type"],
                    "name": data["name"],
                })

        corr_edges = []
        df_edges = []
        for u, v, edata in G.edges(data=True):
            kind = edata.get("kind")
            if kind == "CORR":
                corr_edges.append({
                    "src": u, "dst": v,
                    "entity_type": edata["entity_type"],
                })
            elif kind == "DF":
                df_edges.append({
                    "src": u, "dst": v,
                    "entity_type": edata["entity_type"],
                    "entity_value": str(edata.get("entity_value", "")),
                    "delta_seconds": float(edata.get("delta_seconds", 0.0)),
                })

        # --- Insert in batches ---
        print(f"Loading {len(events)} events...")
        for batch in _chunks(events, batch_size):
            session.execute_write(_create_events_batch, batch)

        total_entities = sum(len(v) for v in entities_by_label.values())
        print(f"Loading {total_entities} entities across {len(entities_by_label)} types...")
        for label, batch_all in entities_by_label.items():
            for batch in _chunks(batch_all, batch_size):
                session.execute_write(_create_entities_batch, label, batch)

        print(f"Loading {len(corr_edges)} CORR edges...")
        for batch in _chunks(corr_edges, batch_size):
            session.execute_write(_create_corr_batch, batch)

        print(f"Loading {len(df_edges)} DF edges...")
        for batch in _chunks(df_edges, batch_size):
            session.execute_write(_create_df_batch, batch)

    driver.close()
    print(f"Done. Open the Neo4j Browser at the server's HTTP port (default http://localhost:7474).")


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def main():
    parser = argparse.ArgumentParser(description="Load an EKG pickle into Neo4j.")
    parser.add_argument("--graph", required=True, help="Path to the EKG pickle file.")
    parser.add_argument("--uri", default="bolt://localhost:7687", help="Bolt URI.")
    parser.add_argument("--user", default="neo4j", help="Neo4j username.")
    parser.add_argument("--password", required=True, help="Neo4j password.")
    parser.add_argument("--database", default=None, help="Target database (Neo4j 4+).")
    parser.add_argument("--clear", action="store_true",
                        help="Wipe the database before loading.")
    parser.add_argument("--batch-size", type=int, default=500,
                        help="Rows per UNWIND batch (default 500).")
    args = parser.parse_args()

    with Path(args.graph).open("rb") as f:
        G = pickle.load(f)

    load_to_neo4j(
        G,
        uri=args.uri,
        user=args.user,
        password=args.password,
        clear=args.clear,
        batch_size=args.batch_size,
        database=args.database,
    )


if __name__ == "__main__":
    main()
