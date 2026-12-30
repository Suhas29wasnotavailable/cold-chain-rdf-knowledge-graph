# Cold-Chain Shipment Records – RDF Knowledge Graph

[![validate](https://github.com/Suhas29wasnotavailable/cold-chain-rdf-knowledge-graph/actions/workflows/validate.yml/badge.svg)](https://github.com/Suhas29wasnotavailable/cold-chain-rdf-knowledge-graph/actions/workflows/validate.yml)

**[▶ Run the queries live](https://suhas29wasnotavailable.github.io/cold-chain-rdf-knowledge-graph/)**: every competency question runs against the graph in your browser, with an RDFS-inference toggle. The [report](https://suhas29wasnotavailable.github.io/cold-chain-rdf-knowledge-graph/report/report.html) is online too.

**CSE4007 Semantic Web – Option 2: From Case Description to Turtle – Case 2A: Cold-Chain Shipment Records**

An RDF graph with a small RDFS vocabulary for vaccine shipments (S101, S102), refrigerated containers (C7, C8), temperature sensors (T91, T92), timed readings, products (Vaccine-A, Vaccine-B) with permitted temperature ranges, warehouses (Bengaluru-North, Mysuru-Central), a carrier, and dispatch/arrival events. All data is fictional.

![S101 subgraph: shipment, container, sensor readings, product and warehouses](figures/s101_subgraph.png)

## Files

| File | Description |
|---|---|
| `cold_chain.ttl` | RDFS vocabulary (18 classes, 28 properties) and instance data in Turtle. 334 triples |
| `queries.rq` | 10 SPARQL queries: triple count, CQ1–CQ8 and a data-quality validation query, each with its expected result |
| `validate.py` | Parses the file, checks the vocabulary and domain/range, computes the RDFS closure, runs every query and checks each row count |
| `shapes.ttl` | SHACL shapes: cardinalities, datatypes, value bounds and min < max, which RDFS cannot express, plus a SHACL-SPARQL rule that reports in-transit excursions as `sh:Warning` |
| `shacl_check.py` | Validates the data against `shapes.ttl` with pySHACL (RDFS inference on) |
| `exports/` | The same graph as N-Triples, JSON-LD and RDF/XML, written by `export_formats.py` (CI checks they are isomorphic to the Turtle) |
| `results.txt` | Output of `validate.py` |
| `tests/` | pytest checks of the actual competency-question answers, and that Q8 catches a deliberately broken range |
| `draw_graph.py` | Draws the S101 subgraph and checks each drawn edge against the data |
| `figures/s101_subgraph.png` / `.svg` | Graph figure used in the report |
| `web/index.html` | The live demo: loads `cold_chain.ttl` and `queries.rq` and runs them with rdflib in the browser. Deployed by `.github/workflows/pages.yml` |
| `report/report.html` | 5-page report: problem, CQs, vocabulary, 5 modelling decisions, results and limitations |

## Tools
- Python 3.11+ (matplotlib 3.11 needs it) with rdflib 7, owlrl 7, pySHACL and matplotlib (`requirements.txt`)
- Optional: GraphDB Free, for a triple store, RDFS inference and a visual graph; Protégé, for browsing classes and properties

## Reproduce (command line)

```bash
python3 -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt
python validate.py                 # prints checks and all query results, writes results.txt
python validate.py --csv out       # also saves each query result as out/Qn.csv
python draw_graph.py               # regenerates figures/s101_subgraph.png
python shacl_check.py              # SHACL validation report
pip install -r requirements-dev.txt && pytest   # checks the CQ answers
make all PY=python                 # or run every check CI runs in one go
```

`validate.py` exits with code 0 only if the vocabulary and domain/range checks pass and every query returns its expected number of rows.

## Reproduce in GraphDB (optional)
1. Open `http://localhost:7200`, then **Setup → Repositories → Create new repository → GraphDB Repository**. Use ID `cold_chain` and ruleset **RDFS (Optimized)**.
2. **Import → Upload RDF files** → `cold_chain.ttl` → Import into the default graph.
3. In the **SPARQL** tab, paste the PREFIX block from `queries.rq` together with one query. Use the **Include inferred** (`>>`) toggle on Q7 to see the inferred results (0 rows without inference, 14 with it).
   Note: GraphDB's Q1 count with inference enabled will differ from owlrl, because each reasoner adds its own axiomatic triples.
4. **Explore → Visual graph** → search `S101`.

## Open in Protégé (optional)
**File → Open → `cold_chain.ttl`.** The vocabulary is plain RDFS (`rdfs:Class`, `rdf:Property`), so Protégé shows the classes and the hierarchy. Properties may be listed as annotation properties, because RDFS does not separate object and datatype properties.

## Expected results

| Query | Question | Expected |
|---|---|---|
| Q1 | Triple count | 334 explicit |
| Q2 | CQ1 – contents, container, carrier, responsible warehouse | 2 rows |
| Q3 | CQ2 – permitted range per shipment | S101 2.0..8.0, S102 −25.0..−15.0 (DEG_C) |
| Q4 | CQ3 – excursions **during transit** | 1 row: S101 / T91 / 11:00 / 9.4 °C (the 1.6 °C pre-dispatch reading is excluded) |
| Q5 | CQ4 – dispatch and arrival times and places | 2 rows |
| Q6 | CQ5 – sensor, calibration date and reading count | T91: 5 readings, T92: 3 readings |
| Q7 | CQ6 – RDFS inference | 0 rows without inference, 14 with inference |
| Q8 | Data-quality validation | 0 rows |
| Q9 | CQ7 – last in-range reading before and first after each excursion | 1 row: S101, 10:00 → 11:00 (9.4 °C) → 12:00, so out of range for at most 2 h |
| Q10 | CQ8 – in-transit reading count, min, max, mean and out-of-range count per shipment | S101: 4 readings, 4.2–9.4 °C, mean 6.18, 1 out of range; S102: 3 readings, −20.4 to −18.7 °C, 0 out of range |

## Asking the graph in plain English (text-to-SPARQL)

[`nl2sparql/`](nl2sparql/) turns a question like *"Did any shipment get too warm while it was on
the road?"* into a SPARQL query, runs it, and returns the rows. It uses a local LLM (Llama 3 8B
through Ollama), and the graph does the checking:

1. **Schema grounding.** The prompt carries a description of the vocabulary *generated from the
   graph*: classes, properties with domain, range and comment, and the codes and labels a question
   can name. It cannot drift from the data.
2. **Retrieved examples.** The three most similar benchmark questions, with their gold queries, are
   shown as few-shot examples, always leave-one-out.
3. **Execute and repair.** The query is parsed and run with rdflib. A syntax error, an execution
   error or an empty result goes back to the model with the error, for up to two repairs.

Scored on 24 analyst questions in [`nl2sparql/benchmark.py`](nl2sparql/benchmark.py): 8 lookups,
8 joins/filters, and 8 that need the dispatch–arrival time window, aggregation or negation. The
metric is execution accuracy: the result rows must equal those of a hand-written gold query
([`nl2sparql/results.md`](nl2sparql/results.md)).

| Pipeline | Lookup | Join | Reasoning | All |
|---|---|---|---|---|
| No schema, no examples, no repair | 0/8 | 0/8 | 0/8 | 0% |
| Generated schema | 3/8 | 0/8 | 0/8 | 12% |
| + 3 retrieved examples | 3/8 | 1/8 | 0/8 | 17% |
| **+ execution repair (full pipeline)** | **5/8** | **2/8** | **1/8** | **33%** |
| Schema + repair, no examples | 3/8 | 0/8 | 0/8 | 12% |

Each layer adds accuracy, and the ablation isolates the interaction. Repair alone barely helps
(12% → 12%), but repair with examples doubles accuracy (17% → 33%): the model needs to have seen the
graph's idioms (property paths, language-tagged labels) before an error message is actionable. The
absolute ceiling is the 8-billion-parameter model. Lookups mostly work, while the time-window
reasoning that makes this graph interesting mostly does not. The harness is model-agnostic
(`NL2SPARQL_MODEL`), and every model call is cached in `nl2sparql/cache.json`, so the table
reproduces exactly without a model installed.

```bash
python -m nl2sparql.ask "Which shipment got too warm, and when?"   # one question
python -m nl2sparql.evaluate        # writes nl2sparql/results.md
pytest tests/test_nl2sparql.py      # offline checks of the harness itself
```

## Acknowledgements
- W3C RDF 1.1 Turtle, RDF Schema 1.1, SOSA/SSN; QUDT units vocabulary.
- AI assistance: Claude (Anthropic) helped draft the model, queries, scripts and report. See report section 8.
