# Cypher Cheatsheet for the EKG Demo

A curated set of Cypher queries to run in the Neo4j Browser at http://localhost:7474 once you've loaded the EKG with `src/load_to_neo4j.py`.

The schema, recap:
- `(:Event {id, activity, timestamp})`
- `(:Entity:<EntityTypeLabel> {id, entity_type, name})` — second label is `Caseid`, `Resource`, `Product`, `Customer`, or `Offerid`
- `(:Event)-[:CORR {entity_type}]->(:Entity)`
- `(:Event)-[:DF {entity_type, entity_value, delta_seconds}]->(:Event)`

## Sanity checks

```cypher
// How big is the graph?
MATCH (n) RETURN labels(n) AS label, count(*) AS n ORDER BY n DESC;

// What entity types exist?
MATCH (n:Entity) RETURN DISTINCT n.entity_type AS entity_type, count(*) AS n;

// How many DF edges per perspective?
MATCH ()-[df:DF]->() RETURN df.entity_type AS perspective, count(*) AS n ORDER BY n DESC;
```

## Synthetic order dataset

### Show one full case as a graph

```cypher
MATCH (case:Caseid {name: 'O0001'})<-[:CORR]-(e:Event)
WITH collect(e) AS events, case
UNWIND events AS e
OPTIONAL MATCH (e)-[c:CORR]->(ent:Entity)
OPTIONAL MATCH (e)-[df:DF {entity_type: 'case_id'}]->(e2:Event)
WHERE e2 IN events
RETURN case, e, c, ent, df, e2;
```

### Carol's full timeline (resource perspective)

```cypher
MATCH (carol:Resource {name: 'Carol'})
MATCH (e1:Event)-[:CORR]->(carol)
MATCH (e1)-[df:DF {entity_type: 'resource'}]->(e2:Event)
RETURN e1, df, e2;
```

### The big reveal: cases that ended in cancellation, with their handler

```cypher
MATCH (cancel:Event {activity: 'Order Cancelled'})-[:CORR]->(case:Caseid)
MATCH (case)<-[:CORR]-(e:Event)-[:CORR]->(res:Resource)
RETURN case, e, res;
```

You'll see most cancelled cases cluster around the `Carol` node.

### Cases that skipped Stock Check

```cypher
MATCH (e1:Event {activity: 'Order Received'})
      -[:DF {entity_type: 'case_id'}]->
      (e2:Event {activity: 'Payment'})
MATCH (e1)-[:CORR]->(case:Caseid)
RETURN case.name AS case_id, e1.timestamp AS received_at
ORDER BY received_at;
```

### Compute resource-level lift in pure Cypher

```cypher
// How often does each resource handle a cancelled case?
MATCH (res:Resource)
OPTIONAL MATCH (res)<-[:CORR]-(e:Event)-[:CORR]->(case:Caseid)
WITH res, collect(DISTINCT case) AS all_cases
UNWIND all_cases AS case
OPTIONAL MATCH (case)<-[:CORR]-(cancel:Event {activity: 'Order Cancelled'})
WITH res.name AS resource,
     count(DISTINCT case) AS total_cases,
     count(DISTINCT cancel) AS cancelled_cases
RETURN resource,
       total_cases,
       cancelled_cases,
       round(100.0 * cancelled_cases / total_cases, 1) AS pct_cancelled
ORDER BY pct_cancelled DESC;
```

## Loan dataset

### One application with all its offers

```cypher
MATCH (app:Caseid {name: 'App_00042'})<-[:CORR]-(e:Event)
WITH collect(e) AS events, app
UNWIND events AS e
OPTIONAL MATCH (e)-[c:CORR]->(o:Offerid)
OPTIONAL MATCH (e)-[df:DF {entity_type: 'case_id'}]->(e2:Event)
WHERE e2 IN events
RETURN app, e, c, o, df, e2;
```

### Per-application vs per-offer perspective

```cypher
// Application timeline for one case
MATCH (app:Caseid {name: 'App_00042'})<-[:CORR]-(start:Event)
WHERE NOT ()-[:DF {entity_type: 'case_id'}]->(start)
   OR NOT ((start)<-[:DF {entity_type: 'case_id'}]-(:Event)-[:CORR]->(app))
WITH start LIMIT 1
MATCH path = (start)-[:DF*0..30 {entity_type: 'case_id'}]->(:Event)
RETURN path ORDER BY length(path) DESC LIMIT 1;
```

```cypher
// Offer timeline for the first offer of that application
MATCH (offer:Offerid {name: 'Offer_00042_1'})<-[:CORR]-(start:Event)
WHERE NOT ((start)<-[:DF {entity_type: 'offer_id'}]-(:Event)-[:CORR]->(offer))
WITH start LIMIT 1
MATCH path = (start)-[:DF*0..10 {entity_type: 'offer_id'}]->(:Event)
RETURN path ORDER BY length(path) DESC LIMIT 1;
```

### What activities precede a denial?

```cypher
MATCH (deny:Event {activity: 'A_Denied'})-[:CORR]->(case:Caseid)
MATCH (case)<-[:CORR]-(prev:Event)
WHERE prev.timestamp < deny.timestamp
RETURN prev.activity AS preceding_activity, count(*) AS occurrences
ORDER BY occurrences DESC LIMIT 10;
```

### Which directly-follows pairs predict denial?

```cypher
MATCH (e1:Event)-[:DF {entity_type: 'case_id'}]->(e2:Event)-[:CORR]->(case:Caseid)
WITH e1.activity AS from_activity, e2.activity AS to_activity, case
OPTIONAL MATCH (case)<-[:CORR]-(deny:Event {activity: 'A_Denied'})
WITH from_activity, to_activity,
     count(DISTINCT case) AS total,
     count(DISTINCT deny) AS denied
WHERE total >= 10
RETURN from_activity, to_activity, total, denied,
       round(100.0 * denied / total, 1) AS pct_denied
ORDER BY pct_denied DESC LIMIT 15;
```

### Bottleneck: slowest transitions

```cypher
MATCH ()-[df:DF {entity_type: 'case_id'}]->()
WITH df.entity_value AS case_id,
     df.delta_seconds AS delta
RETURN avg(delta) AS avg_seconds, percentileCont(delta, 0.5) AS median_seconds,
       count(*) AS n
ORDER BY avg_seconds DESC;
```

```cypher
// Slowdown ratio per (from, to) pair, target = A_Denied
MATCH (e1:Event)-[df:DF {entity_type: 'case_id'}]->(e2:Event)-[:CORR]->(case:Caseid)
OPTIONAL MATCH (case)<-[:CORR]-(deny:Event {activity: 'A_Denied'})
WITH e1.activity AS from_act, e2.activity AS to_act,
     deny IS NOT NULL AS in_target,
     df.delta_seconds AS delta
WITH from_act, to_act, in_target, avg(delta) AS avg_delta, count(*) AS n
WHERE n >= 10
WITH from_act, to_act,
     collect({in_target: in_target, avg: avg_delta}) AS rows
WITH from_act, to_act,
     [r IN rows WHERE r.in_target = true | r.avg][0] AS avg_target,
     [r IN rows WHERE r.in_target = false | r.avg][0] AS avg_other
WHERE avg_target IS NOT NULL AND avg_other IS NOT NULL
RETURN from_act, to_act, avg_target, avg_other,
       round(avg_target / avg_other, 2) AS slowdown_ratio
ORDER BY slowdown_ratio DESC LIMIT 10;
```

## Styling tips for the Browser

In the Neo4j Browser, click any node, then click the colored circle for its label at the bottom of the screen to set color, size, and caption. Suggested settings:

| Label | Color | Caption | Size |
|---|---|---|---|
| Event | blue | activity | small |
| Caseid | yellow | name | medium |
| Resource | green | name | medium |
| Product | red | name | medium |
| Customer | purple | name | small |
| Offerid | teal | name | small |

In the Browser settings (gear icon in bottom-left), set "Initial Node Display" to 300 so larger queries render fully.

## Going further

To run RCA *inside* Neo4j (rather than in Python), look up Neo4j's APOC and Graph Data Science libraries. APOC adds statistical and pattern-mining helpers; GDS adds centrality, community detection, and similarity algorithms that all map naturally onto the EKG.
