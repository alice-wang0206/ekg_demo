# Concepts: Event Knowledge Graphs and Root Cause Analysis

This is the conceptual companion to the demo code. It explains *why* the EKG construction looks the way it does and *why* the RCA approach uses lift instead of, say, a decision tree.

## 1. The problem with flat event logs

The classical event log is a table:

| case_id | activity | timestamp | resource | product |
|---|---|---|---|---|
| O0001 | Order Received | 09:05 | Carol | Widget-A |
| O0001 | Payment | 09:12 | Carol | Widget-A |
| ...   | ... | ... | ... | ... |

Every analysis using this table picks **one perspective at a time** — usually the case. "What's the average cycle time per case?" "What variants exist per case?" If you want the resource perspective, you reshape. If you want the product perspective, you reshape again. Each reshape forgets the others, so questions like *"are the same resources also handling the slow products?"* require expensive joins or new ETL.

Worse, when the real process is object-centric — one customer has many applications, one application has many offers, one offer references many products — flattening into a single case_id either duplicates events (inflating statistics) or drops them (hiding signal).

## 2. The EKG idea, in one paragraph

An Event Knowledge Graph keeps the events but explicitly models the entities they relate to. Each event becomes a node. Each unique value of every entity column (case, resource, product, customer, offer...) becomes a node too. Two edge types tie them together:

- **`:CORR` (correlation)** — event ↔ entity. "Event e7 involved Carol, Widget-A, and case O0001."
- **`:DF` (directly-follows)** — event → event, *along one entity's timeline*. "On Carol's timeline, the next event after e7 was e9. On case O0001's timeline, the next event after e7 was e8."

You get one graph that supports every perspective at once, because the perspectives are just different `entity_type` filters on `:DF` edges. Per-case analysis traverses `:DF[entity_type=case_id]`. Per-resource analysis traverses `:DF[entity_type=resource]`. Same graph, no reshuffling.

## 3. Construction, formally

Given an event log $L = \{e_1, e_2, ..., e_n\}$ where each $e_i$ has activity $a_i$, timestamp $t_i$, and entity references $\{(\tau, v)_{i,k}\}$ (entity type $\tau$ such as `case_id`, value $v$ such as `O0001`):

1. For each event $e_i$, create node $E_i$ labeled `:Event` with attributes $\{a_i, t_i\}$.
2. For each unique pair $(\tau, v)$ across all events, create node $N_{\tau,v}$ labeled `:Entity` with attribute `entity_type = τ`.
3. For each event $e_i$ and each entity reference $(\tau, v)$ it carries, add edge $E_i \xrightarrow{\text{CORR}} N_{\tau,v}$.
4. For each entity node $N_{\tau,v}$, find all events correlated to it, sort them by timestamp, and add `:DF` edges between consecutive pairs. Tag each `:DF` edge with `entity_type = τ` and the time delta.

The construction is implemented in `src/build_ekg.py`. The synthetic dataset produces a graph with 428 events, 115 entities, ~1.7k CORR edges, and ~1.6k DF edges.

## 4. Why this is more than a renamed event log

A flat log can express step 1, kind of. It can't express step 4 cleanly: the directly-follows relation only makes sense relative to *some* entity, and a single `next_activity` column commits you to one entity (almost always case). Once you commit, you can't ask a resource-perspective question without re-deriving the column.

In the graph, both perspectives coexist:

```cypher
// Per-case directly-follows
MATCH (e1:Event)-[df:DF {entity_type:'case_id'}]->(e2:Event) ...

// Per-resource directly-follows
MATCH (e1:Event)-[df:DF {entity_type:'resource'}]->(e2:Event) ...
```

Same graph. Same query language. This is what Esser and Fahland call a *labeled property graph for multi-dimensional behavior* (2021). It is also the structural basis of object-centric process mining (van der Aalst, 2019), although object-centric process mining adds further machinery on top — the EKG is the substrate.

## 5. Root cause analysis on the EKG

Once you have the graph, RCA becomes a series of structural queries.

**The target.** Pick an outcome: a "bad" activity (`Order Cancelled`, `A_Denied`) or a slow path. Label every case as target / non-target.

**Lift as the workhorse.** For any feature $F$ — an activity, an entity, a directly-follows pair — define:

$$\text{lift}(F) = \frac{P(F \mid \text{target})}{P(F \mid \neg\text{target})}$$

A lift > 1 means $F$ is over-represented in the target group. A lift < 1 means $F$ is *protective* against the target. Lift is symmetric in a useful way: low-lift features are as informative as high-lift ones.

We pair lift with a **chi-square p-value** to filter out small-sample noise, and with **support** counts so the user can see whether a "lift = ∞" result is based on 1 case or 50.

**Why lift instead of a decision tree?**

You could absolutely fit a decision tree on case-level features and read off the splits. Three reasons we don't, in this demo:

1. *Interpretability is local.* Lift gives you a per-feature, per-perspective explanation. A tree gives you a global path that mixes features. Process owners want "Carol skips stock checks → cancellations" not "if resource ∈ {Carol} and activity_count_Stock_Check ≤ 0 then ..."
2. *Multi-perspective.* A tree wants one feature matrix. The EKG naturally yields multiple ones (per entity type), each scored independently.
3. *Counterfactual reasoning is direct.* Once you know the high-lift transition `Payment → Cancelled` and the low-lift transition `Stock Check → Payment`, the recommendation writes itself: don't skip Stock Check.

A tree (or a SHAP-explained classifier) is a great *next* step on top of the lift-based filtering, when you want to explore feature interactions. The demo keeps things to lift + chi-square so the workflow is fully transparent.

**Bottlenecks.** Lift handles "did this happen?" Bottleneck analysis handles "how long did it take?" For each `:DF` edge type, we compute mean and median delta, then compare the same edge across target vs non-target cases. A `slowdown_ratio > 1` flags edges where target cases linger.

## 6. What the demo intentionally does *not* do

- **Process discovery.** No Petri nets, no BPMN reconstruction. Tools like PM4Py do this well; the EKG is upstream of them.
- **Conformance checking.** Same reasoning — that's a downstream consumer of the EKG.
- **Time-series forecasting.** RCA here is retrospective and explanatory, not predictive.
- **Causal inference.** Lift is correlational. To make causal claims you would need an intervention model (do-calculus, counterfactuals on top of the graph). The graph is the right substrate for that, but the math isn't in this demo.

If your goal is a publication-grade process-mining pipeline, this demo is a starting point — clean, dependency-light, hackable — not a replacement for established tools like PM4Py, ProM, or Celonis.

## 7. References

- **Esser, S. & Fahland, D. (2021).** *Multi-Dimensional Event Data in Graph Databases.* Journal on Data Semantics 10. The construction in §3 follows this paper directly.
- **Fahland, D. (2022).** *Process Mining over Multiple Behavioral Dimensions with Event Knowledge Graphs.* In *Process Mining Handbook* (Springer LNBIP 448). The standard reference for EKGs and their tooling.
- **van der Aalst, W. M. P. (2019).** *Object-Centric Process Mining: Dealing with Divergence and Convergence in Event Data.* SEFM 2019. Sets up the multi-entity problem the EKG is designed to solve.
- **Klijn, E. L. & Fahland, D. (2020).** *Performance Mining for Batch Processing using the Performance Spectrum.* BPM Workshops. Background on bottleneck visualization.
- **BPI Challenge 2017.** Public benchmark dataset of loan-application events from a Dutch financial institution. The synthetic loan dataset in this demo mimics its structure but is *not* a redistribution of the real data — download the original from https://www.tf-pm.org/competitions-awards/bpi-challenge if you need it.

## 8. A reading order if you're new to all this

1. Run the demo end-to-end on `synthetic_orders.csv`. See Carol show up at the top of the resource lift table.
2. Read this document.
3. Open `notebooks/01_quickstart.ipynb` and tweak the target activity.
4. Read Esser & Fahland (2021) — it's short and the diagrams are excellent.
5. Try the loan dataset and see how multi-entity RCA differs from the simple case-only version.
