# Setup Guide

This guide walks through getting the EKG demo running end-to-end. It covers Python setup, optional integrations (Neo4j, pyvis), and common troubleshooting.

## 1. Prerequisites

You need:

- **Python 3.10 or newer**. Check with `python --version`.
- **pip** (comes with Python).
- About **200 MB** of disk space for dependencies.
- A terminal: PowerShell, bash, zsh, fish — anything works.

Optional:

- **Jupyter Lab** if you want to run the notebooks interactively.
- **Neo4j 5.x** if you want to push the graph to a real graph database (see §6).
- **Graphviz** if you want nicer subgraph layouts (the demo falls back to NetworkX's spring layout if missing).

## 2. Create an isolated environment

Using venv (recommended):

```bash
python -m venv .venv
source .venv/bin/activate          # macOS / Linux
.venv\Scripts\activate             # Windows PowerShell
```

Or with conda:

```bash
conda create -n ekg python=3.11 -y
conda activate ekg
```

## 3. Install dependencies

```bash
pip install -r requirements.txt
```

This installs:

| Package | Purpose |
|---|---|
| `pandas`, `numpy` | Event-log handling |
| `networkx` | Core graph data structure |
| `scipy`, `scikit-learn` | Chi-square test and helpers for RCA |
| `matplotlib` | Plotting |
| `jupyter`, `ipykernel` | Notebooks |
| `pyvis` | Optional interactive HTML graph rendering |
| `tqdm` | Progress bars on the bigger dataset |

If `pip` is slow, consider `pip install --upgrade pip` first.

## 4. Generate the datasets

The CSVs in `data/` are committed pre-built. If you want to regenerate them (e.g. with different random seeds), run:

```bash
python data/_generate_synthetic.py
python data/_generate_loan.py
```

Expected output:

```
Wrote 428 events across 80 cases (17 cancellations) -> data/synthetic_orders.csv
Wrote 5236 events across 500 applications -> data/bpic_loan_sample.csv
Outcome distribution:
  A_Approved         315
  A_Denied           120
  A_Pincomplete      47
  Abandoned          18
```

## 5. Run the demo

### From the command line

```bash
# Build the graph
python src/build_ekg.py --input data/synthetic_orders.csv --output ekg_synthetic.pkl

# Run RCA against a target outcome
python src/rca.py --graph ekg_synthetic.pkl --target "Order Cancelled"
```

Expected: a printed report where `Carol` shows the highest `lift` among resources (~3.2) and `Stock Check` has the lowest lift among activities (it protects against cancellations).

For the larger dataset:

```bash
python src/build_ekg.py --input data/bpic_loan_sample.csv --output ekg_loan.pkl
python src/rca.py --graph ekg_loan.pkl --target "A_Denied" --top 8
```

### From a notebook

```bash
jupyter lab notebooks/01_quickstart.ipynb
```

The notebook walks through loading data, building the EKG, running RCA, and visualizing both the graph and the RCA bar charts.

### Run the tests

```bash
python tests/test_ekg.py
```

Or, if you have pytest installed:

```bash
pip install pytest
python -m pytest tests/ -v
```

## 6. Push the EKG into Neo4j

The demo uses a NetworkX in-memory graph by default — fast and dependency-free. For visual exploration, larger logs, or interactive Cypher querying, mirror the same construction into Neo4j.

### 6.1. Start a Neo4j instance

**Option A — Neo4j Desktop (recommended for demos)**

1. Download Neo4j Desktop from https://neo4j.com/download/ (free, requires a one-time registration).
2. Install and launch it.
3. Click *New → Create project*, then *Add → Local DBMS*.
4. Name it `ekg-demo`, choose a password (you'll need it below), pick the latest 5.x version.
5. Click *Start*. The Browser will be available at http://localhost:7474.

**Option B — Docker (one-line install)**

```bash
docker run -d --name ekg-neo4j -p 7474:7474 -p 7687:7687 \
  -e NEO4J_AUTH=neo4j/yourpassword \
  -e NEO4J_PLUGINS='["apoc"]' \
  neo4j:5
```

The Browser is at http://localhost:7474, Bolt connection at `bolt://localhost:7687`.

### 6.2. Install the driver

`neo4j` is already in `requirements.txt`. If you skipped it earlier:

```bash
pip install neo4j
```

### 6.3. Load a dataset

After building the EKG pickle (§5), push it into Neo4j:

```bash
# Synthetic dataset
python src/load_to_neo4j.py --graph ekg_synthetic.pkl --password yourpassword --clear

# Loan dataset
python src/load_to_neo4j.py --graph ekg_loan.pkl --password yourpassword --clear
```

Flags worth knowing:

- `--clear` wipes the database first. Drop it if you want to merge multiple loads.
- `--database NAME` targets a named database (Neo4j 4+ supports multiple). Useful for keeping the synthetic and loan datasets in separate DBs.
- `--batch-size 500` (default) controls UNWIND batch size. Larger = faster, smaller = lower transaction memory.

The synthetic dataset loads in seconds; the loan dataset takes 5–10 seconds with the default batch size.

### 6.4. Explore in the Browser

Open http://localhost:7474, log in, and start with:

```cypher
// How big is the graph?
MATCH (n) RETURN labels(n) AS label, count(*) AS n ORDER BY n DESC;

// Show one full case as a graph
MATCH (case:Caseid {name: 'O0001'})<-[:CORR]-(e:Event)
WITH collect(e) AS events, case
UNWIND events AS e
OPTIONAL MATCH (e)-[c:CORR]->(ent:Entity)
OPTIONAL MATCH (e)-[df:DF {entity_type: 'case_id'}]->(e2:Event)
WHERE e2 IN events
RETURN case, e, c, ent, df, e2;
```

A full set of curated queries — including resource-perspective views, multi-entity comparisons, and Cypher-native RCA — lives in [`docs/CYPHER.md`](CYPHER.md). Notebook `03_neo4j_visualization.ipynb` walks through the same queries with explanations.

### 6.5. Schema reference

The loader produces this schema:

```
(:Event {id, activity, timestamp})
(:Entity:<EntityTypeLabel> {id, entity_type, name})
(:Event)-[:CORR {entity_type}]->(:Entity)
(:Event)-[:DF {entity_type, entity_value, delta_seconds}]->(:Event)
```

`<EntityTypeLabel>` is the entity-type column name in CamelCase, so `case_id → :Caseid`, `resource → :Resource`, `offer_id → :Offerid`, etc. The double label means you can color and style each entity type independently in the Neo4j Browser without losing the generic `:Entity` label for queries that don't care about type.

## 7. Optional: interactive HTML graphs with pyvis

```python
import pickle
from src.visualize import export_pyvis

G = pickle.load(open("ekg_synthetic.pkl", "rb"))
export_pyvis(G, "ekg_view.html", max_events=200)
```

Open `ekg_view.html` in any browser to pan, zoom, and inspect node tooltips.

## 8. Troubleshooting

**`ModuleNotFoundError: No module named 'src'`** when running tests.
The test file inserts `src/` onto `sys.path` automatically. If you've moved files around, run from the repo root: `cd ekg-demo && python tests/test_ekg.py`.

**`ValueError: Event log is missing required column(s): ['case_id', ...]`**
Your CSV must have `case_id`, `activity`, and `timestamp` columns. Other columns are optional and become entity dimensions automatically.

**Graph plots look messy / overlapping nodes.**
The demo uses `nx.spring_layout`, which is good for small subgraphs but struggles with hundreds of nodes. For bigger views, install pyvis (§7) or pyGraphviz / graphviz.

**RCA shows `inf` lift for many entities.**
Entities that touch only target cases (and no others) have undefined lift. Use the `min_support` parameter in `entity_lift()` and `df_pattern_lift()` to filter out long-tail noise — the CLI applies a sensible default automatically.

**Jupyter can't find the kernel.**
After activating the venv: `python -m ipykernel install --user --name ekg-demo`. Then choose the *ekg-demo* kernel in Jupyter.

**My event log is huge (millions of events).**
NetworkX is single-threaded and memory-bound. For larger logs, port the construction step into Neo4j (§6) or DuckDB. The RCA logic is `groupby` + a 2x2 chi-square — both translate cleanly to SQL.

**Neo4j: `neo4j.exceptions.ServiceUnavailable: ... [Errno 111] Connection refused`**
The database isn't running, or it's running but Bolt isn't on the expected port. Check `docker ps` (Docker) or the Status indicator in Neo4j Desktop. The default Bolt port is 7687.

**Neo4j: `Neo.ClientError.Security.Unauthorized: The client is unauthorized`**
Wrong password. If you forgot it on a Docker container, the easiest fix is `docker rm -f ekg-neo4j` and start a new one. Neo4j Desktop lets you reset via the database's overflow menu.

**Neo4j: load runs but the graph looks empty in the Browser.**
By default the Browser only shows the first 300 nodes per query. Click the gear icon (bottom-left) and bump *"Initial Node Display"* up. Also check you connected to the right database — `:use ekg-demo` if you used `--database ekg-demo` when loading.

**Neo4j Browser: `:DF` edges between events are too dense to read.**
Run a more selective query — start from a single case or entity rather than `MATCH ()-[:DF]->()`. The queries in [`docs/CYPHER.md`](CYPHER.md) are designed to keep result sizes small.

## 9. Where to go next

Once the demo runs:

1. Open `notebooks/02_real_world_rca.ipynb` and try a different target activity (e.g. `A_Pincomplete`).
2. Add a new entity column to your own log (e.g. `region`, `device_type`) and re-run — RCA will pick it up automatically.
3. Read [`docs/CONCEPTS.md`](CONCEPTS.md) for the theory.
4. Connect a real BPIC dataset from https://www.tf-pm.org/competitions-awards/bpi-challenge — the demo's CSV format is compatible with most exported logs.
