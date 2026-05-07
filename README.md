# Event Knowledge Graphs (EKG) Demo

A hands-on demonstration of **Event Knowledge Graphs** for process mining and root cause analysis (RCA). This repository builds EKGs from raw event logs and uses graph algorithms to identify why processes deviate, fail, or run slowly.

## What is an Event Knowledge Graph?

A traditional event log is a flat table: one row per event, with columns for case ID, activity, timestamp, and resources. An **Event Knowledge Graph (EKG)** lifts this into a labeled property graph where:

- **Event nodes** represent individual occurrences (one per log row)
- **Entity nodes** represent things events relate to: cases, resources, products, customers
- **`:DF` (directly-follows) edges** connect events along a single entity's timeline
- **`:CORR` (correlation) edges** connect events to the entities they involve

This lets you analyze processes from **multiple perspectives at once** (per case, per resource, per product) without rebuilding the log each time — the foundation for object-centric process mining and graph-based RCA.

## What's in this repo

```
ekg-demo/
├── data/
│   ├── synthetic_orders.csv       # Toy dataset (easy, ~200 events) for learning
│   └── bpic_loan_sample.csv       # Real-world inspired dataset (~5k events)
├── src/
│   ├── build_ekg.py               # Builds the EKG from a CSV event log
│   ├── rca.py                     # Root cause analysis algorithms
│   ├── visualize.py               # Plot graphs and RCA results
│   ├── load_to_neo4j.py           # Push the EKG into a Neo4j database
│   └── utils.py                   # Shared helpers
├── notebooks/
│   ├── 01_quickstart.ipynb        # Walkthrough on the synthetic dataset
│   ├── 02_real_world_rca.ipynb    # Full RCA workflow on loan dataset
│   └── 03_neo4j_visualization.ipynb  # Load both datasets into Neo4j + Cypher RCA
├── docs/
│   ├── SETUP.md                   # Detailed installation & environment guide
│   ├── CONCEPTS.md                # EKG theory & RCA methodology
│   └── CYPHER.md                  # Cypher cheatsheet for Neo4j Browser
├── tests/
│   └── test_ekg.py                # Sanity checks for the EKG builder
├── requirements.txt
└── README.md
```

## Quickstart

```bash
# 1. Clone and enter the repo
git clone <your-fork-url>
cd ekg-demo

# 2. Set up a virtual environment
python -m venv .venv
source .venv/bin/activate          # macOS/Linux
# .venv\Scripts\activate           # Windows

# 3. Install dependencies
pip install -r requirements.txt

# 4. Run the demo end-to-end on the synthetic dataset
python src/build_ekg.py --input data/synthetic_orders.csv --output ekg_synthetic.pkl
python src/rca.py --graph ekg_synthetic.pkl --target "Order Cancelled"

# 5. Or open the notebook walkthrough
jupyter lab notebooks/01_quickstart.ipynb
```

You should see a printed RCA report ranking activities, resources, and process patterns by their statistical association with cancelled orders.

### Want to see the graph in Neo4j?

```bash
# Start a local Neo4j (Docker) - or use Neo4j Desktop
docker run -d --name ekg-neo4j -p 7474:7474 -p 7687:7687 \
  -e NEO4J_AUTH=neo4j/yourpassword neo4j:5

# Push the EKG into it
python src/load_to_neo4j.py --graph ekg_synthetic.pkl --password yourpassword --clear
```

Then open http://localhost:7474 and run queries from [`docs/CYPHER.md`](docs/CYPHER.md), or work through `notebooks/03_neo4j_visualization.ipynb` for a guided tour.

## The two datasets

### 1. `synthetic_orders.csv` — the easy one

A small order-handling process with intentional, learnable defects:

- ~50 cases, ~200 events
- Activities: `Order Received → Stock Check → Payment → Pack → Ship` (with branches)
- Two resources (`Alice`, `Bob`) plus an unreliable third (`Carol`) who skips stock checks
- About 20% of orders end in `Order Cancelled` — and the cause is recoverable from the graph

Use this dataset to verify your setup and to see how RCA "should" feel before tackling messier data.

### 2. `bpic_loan_sample.csv` — the real one

A subset modeled on the BPI Challenge 2017 loan-application log (a public benchmark in process mining). Around 5 000 events across 500 cases covering loan applications, offers, and approvals/rejections.

- Multiple entity types: `application`, `offer`, `customer`, `resource`
- Realistic noise: rework loops, parallel offers, abandoned applications
- Target outcome: `A_Denied` vs `A_Pincomplete` — non-trivial RCA

This is where the multi-entity power of EKGs really shows up, since one customer can have many applications and one application can have many competing offers.

## Root cause analysis approach

Given a target outcome (e.g., `Order Cancelled`), `rca.py` computes:

1. **Activity association** — which activities appear disproportionately on paths leading to the target (lift, support, chi-square)
2. **Resource association** — which resources are over-represented in failing cases
3. **Pattern mining** — directly-follows pairs (`A → B`) most predictive of failure
4. **Bottleneck detection** — edges where average waiting time spikes for the target group
5. **Counterfactual reasoning** — for the worst-performing edges, what does the "good" path look like?

Results are returned as ranked DataFrames and rendered as bar charts plus a highlighted subgraph.

## Documentation

- [`docs/SETUP.md`](docs/SETUP.md) — full environment setup, Neo4j installation, troubleshooting
- [`docs/CONCEPTS.md`](docs/CONCEPTS.md) — what EKGs are, why they beat flat logs, references
- [`docs/CYPHER.md`](docs/CYPHER.md) — Cypher cheatsheet for visualizing and querying the EKG in the Neo4j Browser

## References

- Fahland, D. (2022). *Process Mining over Multiple Behavioral Dimensions with Event Knowledge Graphs*. In *Process Mining Handbook*, Springer LNBIP 448.
- van der Aalst, W. (2019). *Object-Centric Process Mining*.
- Esser, S. & Fahland, D. (2021). *Multi-Dimensional Event Data in Graph Databases*. JoDS.
- BPI Challenge 2017 dataset: https://www.tf-pm.org/competitions-awards/bpi-challenge

## License

MIT — use it freely for learning, demos, and adaptation.
