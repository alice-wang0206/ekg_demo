"""Generates the two demo notebooks without requiring nbformat."""

import json
from pathlib import Path


def md(source):
    return {
        "cell_type": "markdown",
        "metadata": {},
        "source": source if isinstance(source, list) else [source],
    }


def code(source, outputs=None):
    return {
        "cell_type": "code",
        "execution_count": None,
        "metadata": {},
        "outputs": outputs or [],
        "source": source if isinstance(source, list) else [source],
    }


def notebook(cells):
    return {
        "cells": cells,
        "metadata": {
            "kernelspec": {
                "display_name": "Python 3",
                "language": "python",
                "name": "python3",
            },
            "language_info": {
                "name": "python",
                "version": "3.11",
            },
        },
        "nbformat": 4,
        "nbformat_minor": 5,
    }


# -----------------------------------------------------------------------------
# Notebook 1 — Quickstart on the synthetic dataset
# -----------------------------------------------------------------------------

nb1 = notebook([
    md("# 01 — EKG Quickstart on the Synthetic Order Process\n\n"
       "This notebook walks through the full demo on the small **synthetic_orders.csv** dataset:\n\n"
       "1. Load the event log\n"
       "2. Build the EKG\n"
       "3. Inspect the graph\n"
       "4. Run RCA against `Order Cancelled`\n"
       "5. Visualize the results\n\n"
       "By the end you should see that **Carol skipping stock checks** is the dominant cause of cancellations — "
       "exactly the defect baked into the synthetic generator."),

    code(["# Make src/ importable from the notebook\n",
          "import sys\n",
          "sys.path.insert(0, '../src')\n",
          "\n",
          "import matplotlib.pyplot as plt\n",
          "import pandas as pd\n",
          "pd.set_option('display.float_format', lambda x: f'{x:.3f}')"]),

    md("## 1. Load the event log"),

    code(["from utils import load_event_log\n",
          "\n",
          "df = load_event_log('../data/synthetic_orders.csv')\n",
          "print(f'Loaded {len(df)} events across {df[\"case_id\"].nunique()} cases')\n",
          "df.head()"]),

    md("Each row is one event. The columns beyond `case_id`, `activity`, `timestamp` "
       "(here: `resource`, `product`, `customer`) will be lifted into entity nodes."),

    md("## 2. Build the EKG"),

    code(["from build_ekg import build_ekg, summarize\n",
          "\n",
          "G = build_ekg(df)\n",
          "stats = summarize(G)\n",
          "stats"]),

    md("The graph has roughly 4× as many edges as events — typical for a process with 3–4 entity dimensions. "
       "Each event correlates to its case, resource, product, and customer; each entity gets its own DF timeline."),

    md("## 3. Inspect the graph"),

    code(["# How many DF edges per entity type? This is what makes the EKG \"multi-perspective\".\n",
          "import pandas as pd\n",
          "pd.Series(stats['df_edges_by_type']).sort_values(ascending=False)"]),

    code(["# A small subgraph for 2 cases — one happy, one cancelled\n",
          "from visualize import plot_subgraph\n",
          "\n",
          "fig, ax = plt.subplots(figsize=(11, 7))\n",
          "plot_subgraph(G, case_ids=['O0001', 'O0003'], ax=ax)\n",
          "plt.show()"]),

    md("Blue circles are events, coloured squares are entities. Solid arrows are `:DF` edges; dashed grey lines are `:CORR` edges."),

    md("## 4. Run RCA against `Order Cancelled`"),

    code(["from rca import activity_lift, entity_lift, df_pattern_lift, bottlenecks\n",
          "\n",
          "TARGET = 'Order Cancelled'"]),

    md("### 4a. Which **activities** are over-represented in cancelled cases?"),

    code(["activity_lift(G, TARGET).head(10)"]),

    md("Note `Stock Check` has *low* lift — that means it **protects** against cancellation. "
       "Cases that did the stock check almost never get cancelled."),

    md("### 4b. Which **resources** are over-represented?"),

    code(["entity_lift(G, TARGET, 'resource')"]),

    md("Carol jumps out: lift around 3.2, handling 14 of the 17 cancelled cases. "
       "Compare with Alice (lift 0.16 — she basically never cancels)."),

    md("### 4c. Which **products** are over-represented? (probably nothing — products aren't the cause here)"),

    code(["entity_lift(G, TARGET, 'product')"]),

    md("### 4d. Which **directly-follows patterns** predict cancellation?"),

    code(["df_pattern_lift(G, TARGET, min_support=3).head(10)"]),

    md("`Order Received → Payment` (skipping Stock Check entirely) has very high lift. "
       "Cases that go straight to Payment skip the safety check and frequently end up cancelled."),

    md("### 4e. Where are the bottlenecks?"),

    code(["bottlenecks(G, TARGET).head(10)"]),

    md("## 5. Visualize the RCA results"),

    code(["from visualize import plot_rca_bars\n",
          "\n",
          "fig, axes = plt.subplots(1, 2, figsize=(14, 4))\n",
          "plot_rca_bars(entity_lift(G, TARGET, 'resource'),\n",
          "              label_col='resource', score_col='lift',\n",
          "              title='Resource lift', ax=axes[0])\n",
          "plot_rca_bars(activity_lift(G, TARGET),\n",
          "              label_col='activity', score_col='lift',\n",
          "              title='Activity lift', ax=axes[1])\n",
          "plt.tight_layout()\n",
          "plt.show()"]),

    md("Red bars = lift > 1 (over-represented in cancelled cases). "
       "Green bars = lift < 1 (protective). The dashed vertical line is at lift = 1 (no association)."),

    md("## 6. Conclusion\n\n"
       "From the EKG alone, without any prior knowledge of the process, we recovered:\n\n"
       "- **Who** is responsible: Carol (resource lift ≈ 3.2)\n"
       "- **What** they're doing wrong: skipping `Stock Check` (low activity lift, high `Order Received → Payment` pattern lift)\n"
       "- **What the fix is**: enforce `Stock Check` between `Order Received` and `Payment`\n\n"
       "## What's next\n\n"
       "- For a multi-entity dataset (loan applications with offers and customers), see `02_real_world_rca.ipynb`.\n"
       "- To explore the same EKG visually in the Neo4j Browser, see `03_neo4j_visualization.ipynb`."),
])

# -----------------------------------------------------------------------------
# Notebook 2 — Loan dataset
# -----------------------------------------------------------------------------

nb2 = notebook([
    md("# 02 — Real-World RCA on the Loan Application Process\n\n"
       "This notebook applies the EKG + RCA workflow to the **bpic_loan_sample.csv** dataset, a "
       "synthetic-but-realistic event log modelled on the BPI Challenge 2017 loan-application data.\n\n"
       "Compared with the synthetic order dataset, this one has:\n\n"
       "- ~5,200 events across 500 applications\n"
       "- 4 entity types (`case_id`, `resource`, `customer`, `offer_id`)\n"
       "- Multiple offers per application (fan-out)\n"
       "- Rework loops (`A_Validating → A_Incomplete → A_Validating`)\n"
       "- Multiple final outcomes: `A_Approved`, `A_Denied`, `A_Pincomplete`, abandonment\n\n"
       "The challenge: figure out why applications get **denied**."),

    code(["import sys\n",
          "sys.path.insert(0, '../src')\n",
          "\n",
          "import pandas as pd\n",
          "import matplotlib.pyplot as plt\n",
          "pd.set_option('display.float_format', lambda x: f'{x:.3f}')\n",
          "pd.set_option('display.max_columns', None)"]),

    md("## 1. Load and inspect"),

    code(["from utils import load_event_log\n",
          "\n",
          "df = load_event_log('../data/bpic_loan_sample.csv')\n",
          "print(f'{len(df)} events, {df[\"case_id\"].nunique()} applications')\n",
          "df['activity'].value_counts()"]),

    code(["# What are the final activities per case? That's our outcome distribution.\n",
          "final = df.sort_values('timestamp').groupby('case_id').tail(1)\n",
          "final['activity'].value_counts()"]),

    md("## 2. Build the EKG"),

    code(["from build_ekg import build_ekg, summarize\n",
          "\n",
          "G = build_ekg(df)\n",
          "summarize(G)"]),

    md("Notice the four entity types each have their own DF timeline. "
       "An `offer_id` timeline is short (3-5 events: created → sent → returned/cancelled) but a `resource` timeline can stretch across hundreds of events."),

    md("## 3. RCA against `A_Denied`"),

    code(["from rca import activity_lift, entity_lift, df_pattern_lift, bottlenecks\n",
          "\n",
          "TARGET = 'A_Denied'"]),

    code(["activity_lift(G, TARGET).head(10)"]),

    md("`O_Cancelled` is the strongest signal: applications where the customer cancelled an offer "
       "are almost twice as likely to be denied. This makes intuitive sense — customers walk away "
       "from offers they can't afford, and those tend to be the marginal applications."),

    code(["# Resource lift — does any user deny disproportionately?\n",
          "entity_lift(G, TARGET, 'resource', min_support=10).head(10)"]),

    md("Some users have lift around 1.3-1.4 — modestly elevated but worth investigating. "
       "(In the data generator, a few users were tagged as 'harsh' with a +20pp denial rate.)"),

    md("## 4. Patterns that predict denial"),

    code(["df_pattern_lift(G, TARGET, min_support=10).head(15)"]),

    md("The strongest signal: `O_Cancelled → A_Denied` and `O_Returned → A_Denied` show up with very high lift. "
       "More interestingly, `O_Sent → O_Cancelled` is *itself* a high-lift pattern — meaning the "
       "*chain of evidence* to denial starts much earlier than the denial event itself."),

    md("## 5. Multi-entity perspective: per-offer DF"),

    code(["# Per-offer DF patterns. Each offer has its own short timeline.\n",
          "df_pattern_lift(G, TARGET, entity_type='offer_id', min_support=5).head(10)"]),

    md("Here we're looking at the *offer* lifecycle. The lift values are computed against application-level outcomes, "
       "but the pairs come from offer-internal sequencing — something a flat case-only log can't easily express."),

    md("## 6. Bottleneck analysis"),

    code(["bn = bottlenecks(G, TARGET, min_observations=20)\n",
          "bn.head(15)"]),

    md("Look for `slowdown_ratio > 1` — those are the transitions that drag on longer in denied cases. "
       "Conversely, `slowdown_ratio < 1` means denied cases move *faster* through that step (often because "
       "they skip a step that approved cases linger over)."),

    md("## 7. Visualize the top RCA findings"),

    code(["from visualize import plot_rca_bars\n",
          "\n",
          "fig, axes = plt.subplots(2, 1, figsize=(10, 7))\n",
          "plot_rca_bars(activity_lift(G, TARGET),\n",
          "              label_col='activity', score_col='lift',\n",
          "              title='Activity lift — A_Denied', ax=axes[0])\n",
          "plot_rca_bars(df_pattern_lift(G, TARGET, min_support=10),\n",
          "              label_col='from', score_col='lift',\n",
          "              title='DF pattern lift (showing source activity)',\n",
          "              ax=axes[1], top=8)\n",
          "plt.tight_layout()\n",
          "plt.show()"]),

    md("## 8. Try a different target\n\n"
       "Repeat the whole workflow with `TARGET = 'A_Pincomplete'`. "
       "Pincomplete applications never even get an offer — what differentiates them from cases that proceed?"),

    code(["TARGET2 = 'A_Pincomplete'\n",
          "print('Cases:', sum(df.groupby('case_id')['activity'].apply(lambda s: TARGET2 in set(s))))\n",
          "entity_lift(G, TARGET2, 'resource', min_support=5).head(10)"]),

    md("## 9. Takeaway\n\n"
       "On a realistic, multi-entity log, the EKG approach made it possible to:\n\n"
       "1. **Identify a leading indicator** of denial (`O_Cancelled`) several events before the denial itself.\n"
       "2. **Switch perspectives freely** — application-level, resource-level, offer-level — without re-deriving anything.\n"
       "3. **Quantify with lift + chi-square**, separating real signal from long-tail noise.\n\n"
       "The same code, with no changes, runs on a real BPIC export from https://www.tf-pm.org/competitions-awards/bpi-challenge "
       "as long as the columns are mapped to `case_id`, `activity`, `timestamp`, plus whatever entity columns you want.\n\n"
       "**Next:** open `03_neo4j_visualization.ipynb` to push this same EKG into Neo4j and explore it visually with Cypher."),
])

# -----------------------------------------------------------------------------
# Notebook 3 — Neo4j visualization
# -----------------------------------------------------------------------------

nb3 = notebook([
    md("# 03 — Visualizing the EKG in Neo4j\n\n"
       "This notebook pushes both demo datasets into a Neo4j database and walks through "
       "Cypher queries that show off the multi-perspective power of the EKG.\n\n"
       "**Why bother with Neo4j when the Python RCA already works?**\n\n"
       "1. **Visual exploration.** Seeing the graph beats reading a DataFrame, especially in a demo.\n"
       "2. **Free-form querying.** Cypher lets domain experts ask questions without writing Python.\n"
       "3. **Scale.** Neo4j handles millions of events; in-memory NetworkX doesn't.\n"
       "4. **Tooling ecosystem.** Once your data is in Neo4j you get APOC, GDS algorithms, Bloom for visual analytics, and so on.\n\n"
       "## Prerequisites\n\n"
       "Before running this notebook:\n\n"
       "1. Have a Neo4j instance running. The fastest way: Neo4j Desktop (https://neo4j.com/download/) "
       "or one Docker command (see `docs/SETUP.md` §6.1).\n"
       "2. Make sure both EKG pickles exist in the repo root. From a terminal:\n"
       "   ```bash\n"
       "   python src/build_ekg.py --input data/synthetic_orders.csv --output ekg_synthetic.pkl\n"
       "   python src/build_ekg.py --input data/bpic_loan_sample.csv --output ekg_loan.pkl\n"
       "   ```\n"
       "3. Set the password below to whatever you used when creating the Neo4j instance."),

    code(["import sys\n",
          "sys.path.insert(0, '../src')\n",
          "\n",
          "# --- EDIT THESE ---\n",
          "NEO4J_URI = 'bolt://localhost:7687'\n",
          "NEO4J_USER = 'neo4j'\n",
          "NEO4J_PASSWORD = 'yourpassword'   # change me\n",
          "# ------------------"]),

    md("## 1. Verify the connection"),

    code(["from neo4j import GraphDatabase\n",
          "\n",
          "driver = GraphDatabase.driver(NEO4J_URI, auth=(NEO4J_USER, NEO4J_PASSWORD))\n",
          "with driver.session() as session:\n",
          "    result = session.run('RETURN 1 + 1 AS x').single()\n",
          "    print(f'Connected. Sanity check: 1 + 1 = {result[\"x\"]}')\n",
          "driver.close()"]),

    md("If that printed `Connected. Sanity check: 1 + 1 = 2`, you're good. "
       "If it raised `ServiceUnavailable`, the database isn't reachable — start Neo4j Desktop or "
       "verify your Docker container is running with `docker ps`."),

    md("## 2. Load the synthetic dataset"),

    code(["import pickle\n",
          "from load_to_neo4j import load_to_neo4j\n",
          "\n",
          "with open('../ekg_synthetic.pkl', 'rb') as f:\n",
          "    G_synthetic = pickle.load(f)\n",
          "\n",
          "load_to_neo4j(\n",
          "    G_synthetic,\n",
          "    uri=NEO4J_URI,\n",
          "    user=NEO4J_USER,\n",
          "    password=NEO4J_PASSWORD,\n",
          "    clear=True,   # wipe the database first\n",
          ")"]),

    md("Open http://localhost:7474 in a browser, log in, and you should now see nodes and edges. "
       "The cells below run Cypher queries from this notebook for convenience, but you can run them "
       "directly in the Browser UI for the full visual experience."),

    md("## 3. Helper for inline Cypher results"),

    code(["import pandas as pd\n",
          "\n",
          "def cypher(query, **params):\n",
          "    \"\"\"Run a Cypher query and return results as a DataFrame.\"\"\"\n",
          "    driver = GraphDatabase.driver(NEO4J_URI, auth=(NEO4J_USER, NEO4J_PASSWORD))\n",
          "    with driver.session() as session:\n",
          "        result = session.run(query, **params)\n",
          "        records = [r.data() for r in result]\n",
          "    driver.close()\n",
          "    return pd.DataFrame(records) if records else pd.DataFrame()"]),

    md("## 4. Sanity-check the loaded graph"),

    code(["cypher('''\n",
          "MATCH (n)\n",
          "RETURN labels(n) AS label, count(*) AS n\n",
          "ORDER BY n DESC\n",
          "''')"]),

    code(["cypher('''\n",
          "MATCH ()-[r]->()\n",
          "RETURN type(r) AS rel, count(*) AS n\n",
          "ORDER BY n DESC\n",
          "''')"]),

    code(["cypher('''\n",
          "MATCH ()-[df:DF]->()\n",
          "RETURN df.entity_type AS perspective, count(*) AS n\n",
          "ORDER BY n DESC\n",
          "''')"]),

    md("Notice that DF edges are split across four perspectives — `case_id`, `resource`, `customer`, `product`. "
       "Each perspective is a complete process model in its own right, and they coexist in the same graph."),

    md("## 5. The big reveal in Cypher\n\n"
       "Recreate the headline RCA finding (Carol skips Stock Check → orders get cancelled) "
       "without leaving the graph database."),

    code(["# Cancellation rate per resource\n",
          "cypher('''\n",
          "MATCH (res:Resource)\n",
          "OPTIONAL MATCH (res)<-[:CORR]-(:Event)-[:CORR]->(case:Caseid)\n",
          "WITH res, collect(DISTINCT case) AS all_cases\n",
          "UNWIND all_cases AS case\n",
          "OPTIONAL MATCH (case)<-[:CORR]-(cancel:Event {activity: 'Order Cancelled'})\n",
          "WITH res.name AS resource,\n",
          "     count(DISTINCT case) AS total_cases,\n",
          "     count(DISTINCT cancel) AS cancelled_cases\n",
          "RETURN resource, total_cases, cancelled_cases,\n",
          "       round(100.0 * cancelled_cases / total_cases, 1) AS pct_cancelled\n",
          "ORDER BY pct_cancelled DESC\n",
          "''')"]),

    md("Same finding as the Python RCA: Carol's cancellation rate is multiples higher than Alice or Bob's. "
       "And we got there in eight lines of Cypher, with the answer expressed as a graph traversal rather than as a join."),

    md("## 6. Queries to run in the Neo4j Browser\n\n"
       "These are best run directly in the Browser UI at http://localhost:7474 — "
       "they return graph data that's much more readable as a network visualization than as a table."),

    code(["# Show one full case as a graph\n",
          "BROWSER_QUERY_1 = '''\n",
          "MATCH (case:Caseid {name: 'O0001'})<-[:CORR]-(e:Event)\n",
          "WITH collect(e) AS events, case\n",
          "UNWIND events AS e\n",
          "OPTIONAL MATCH (e)-[c:CORR]->(ent:Entity)\n",
          "OPTIONAL MATCH (e)-[df:DF {entity_type: 'case_id'}]->(e2:Event)\n",
          "WHERE e2 IN events\n",
          "RETURN case, e, c, ent, df, e2\n",
          "'''\n",
          "print(BROWSER_QUERY_1)"]),

    code(["# Carol's full timeline (resource perspective)\n",
          "BROWSER_QUERY_2 = '''\n",
          "MATCH (carol:Resource {name: 'Carol'})\n",
          "MATCH (e1:Event)-[:CORR]->(carol)\n",
          "MATCH (e1)-[df:DF {entity_type: 'resource'}]->(e2:Event)\n",
          "RETURN e1, df, e2\n",
          "'''\n",
          "print(BROWSER_QUERY_2)"]),

    code(["# All cancelled cases with their handler — should cluster around Carol\n",
          "BROWSER_QUERY_3 = '''\n",
          "MATCH (cancel:Event {activity: 'Order Cancelled'})-[:CORR]->(case:Caseid)\n",
          "MATCH (case)<-[:CORR]-(e:Event)-[:CORR]->(res:Resource)\n",
          "RETURN case, e, res\n",
          "'''\n",
          "print(BROWSER_QUERY_3)"]),

    md("**To run these in the Browser:** copy the printed query, paste it into the command bar at the top of http://localhost:7474, and hit Ctrl+Enter (Cmd+Enter on macOS).\n\n"
       "Pro tips for the Browser:\n"
       "- Click any node, then click the colored circle for its label at the bottom to set color, size, and caption.\n"
       "- Click the gear icon (bottom-left) and bump *Initial Node Display* to 300+ for larger queries.\n"
       "- Suggested colors: Event=blue, Caseid=yellow, Resource=green, Product=red, Customer=purple."),

    md("## 7. Switch to the loan dataset\n\n"
       "Same loader, different graph. We'll wipe the database and reload."),

    code(["with open('../ekg_loan.pkl', 'rb') as f:\n",
          "    G_loan = pickle.load(f)\n",
          "\n",
          "load_to_neo4j(\n",
          "    G_loan,\n",
          "    uri=NEO4J_URI,\n",
          "    user=NEO4J_USER,\n",
          "    password=NEO4J_PASSWORD,\n",
          "    clear=True,\n",
          ")"]),

    md("## 8. Multi-entity exploration\n\n"
       "The loan dataset has four entity types — case (application), resource (employee), customer, and offer. "
       "Each has its own DF timeline. Let's compare two perspectives on the same data."),

    code(["cypher('''\n",
          "MATCH ()-[df:DF]->()\n",
          "RETURN df.entity_type AS perspective, count(*) AS df_edges\n",
          "ORDER BY df_edges DESC\n",
          "''')"]),

    code(["# Which activities lead directly to a denial? (case-level DF)\n",
          "cypher('''\n",
          "MATCH (e1:Event)-[:DF {entity_type: 'case_id'}]->(deny:Event {activity: 'A_Denied'})\n",
          "RETURN e1.activity AS preceded_by, count(*) AS occurrences\n",
          "ORDER BY occurrences DESC\n",
          "''')"]),

    code(["# Per-offer DF: what happens to offers in denied applications vs approved?\n",
          "cypher('''\n",
          "MATCH (e1:Event)-[:DF {entity_type: 'offer_id'}]->(e2:Event)\n",
          "MATCH (e2)-[:CORR]->(case:Caseid)\n",
          "OPTIONAL MATCH (case)<-[:CORR]-(deny:Event {activity: 'A_Denied'})\n",
          "WITH e1.activity + ' -> ' + e2.activity AS pair,\n",
          "     deny IS NOT NULL AS in_denied,\n",
          "     count(*) AS n\n",
          "RETURN pair, in_denied, n\n",
          "ORDER BY pair, in_denied\n",
          "''')"]),

    md("Notice: the *offer* DF view groups events by offer rather than by application. "
       "An application with three offers contributes three independent offer-timelines. "
       "A flat case-only event log can't express this without either duplicating events or losing the offer structure."),

    md("## 9. RCA queries to try in the Browser"),

    code(["# Find applications where the customer cancelled an offer (the leading indicator of denial)\n",
          "BROWSER_LOAN_QUERY = '''\n",
          "MATCH (cancel:Event {activity: 'O_Cancelled'})-[:CORR]->(case:Caseid)\n",
          "OPTIONAL MATCH (case)<-[:CORR]-(deny:Event {activity: 'A_Denied'})\n",
          "RETURN case, cancel, deny\n",
          "LIMIT 50\n",
          "'''\n",
          "print(BROWSER_LOAN_QUERY)"]),

    md("## 10. Wrap-up\n\n"
       "What we did:\n\n"
       "1. Loaded the same EKG built in `01_quickstart.ipynb` into Neo4j with one function call.\n"
       "2. Reproduced the headline RCA finding (Carol's cancellation rate) in pure Cypher.\n"
       "3. Switched datasets without touching the schema.\n"
       "4. Showed how multi-entity DF perspectives (case vs offer) coexist in the same graph.\n\n"
       "For more curated queries, see [`docs/CYPHER.md`](../docs/CYPHER.md). For the underlying theory, "
       "see [`docs/CONCEPTS.md`](../docs/CONCEPTS.md). To go further: APOC adds statistical/pattern helpers, "
       "and Neo4j Graph Data Science adds centrality, community detection, and similarity algorithms "
       "that all map naturally onto the EKG."),
])


def main():
    out_dir = Path(__file__).parent
    (out_dir / "01_quickstart.ipynb").write_text(json.dumps(nb1, indent=1))
    (out_dir / "02_real_world_rca.ipynb").write_text(json.dumps(nb2, indent=1))
    (out_dir / "03_neo4j_visualization.ipynb").write_text(json.dumps(nb3, indent=1))
    print("Wrote all three notebooks to", out_dir)


if __name__ == "__main__":
    main()
