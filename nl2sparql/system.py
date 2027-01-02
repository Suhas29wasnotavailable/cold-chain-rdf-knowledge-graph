"""Natural-language questions to SPARQL over the cold-chain graph, with an LLM and a validator.

The pipeline a question goes through:

1. **Schema grounding.** The prompt carries a compact description of the vocabulary generated from
   the graph itself -- every class with its superclass, every property with its domain, range and
   comment, plus the codes and labels of the entities a question can name. Generated, not written,
   so it cannot drift from the data.
2. **Retrieved examples.** The k benchmark questions most similar to this one (word overlap), with
   their gold queries, as few-shot demonstrations. The question itself is always excluded
   (leave-one-out), so no answer is ever shown its own gold query.
3. **Execute and repair.** The generated query is parsed and run with rdflib. A syntax error, an
   execution error, or an empty result is sent back to the model with the error and the failing
   query, for up to two repairs. The validator is the graph itself: a query that does not run is
   never returned.

Each layer is switchable so the benchmark can measure what it contributes.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

import rdflib
from rdflib.namespace import RDF, RDFS

import rdflib.plugins.sparql as rdflib_sparql
from rdflib.plugins.sparql import prepareQuery
from rdflib.plugins.sparql.parserutils import CompValue

from nl2sparql.benchmark import BENCHMARK, PREFIXES
from nl2sparql.llm import complete

# The queries run here are written by a language model, so they must not reach the network: rdflib
# executes `SERVICE <url>` by sending the query to that URL, and by default loads a graph named in
# `FROM <url>` from the web.
rdflib_sparql.SPARQL_LOAD_GRAPHS = False


class ForbiddenQuery(ValueError):
    """A generated query that would read from outside the local graph."""


def _uses_service(node) -> bool:
    if isinstance(node, CompValue):
        return node.name == "ServiceGraphPattern" or any(_uses_service(v) for v in node.values())
    if isinstance(node, (list, tuple)):
        return any(_uses_service(v) for v in node)
    return False


def check_query(query: str):
    """Parse a generated query and refuse SERVICE and FROM, which would read outside the graph."""
    prepared = prepareQuery(PREFIXES + query)
    if _uses_service(prepared.algebra):
        raise ForbiddenQuery("SERVICE is not allowed: answer from the local graph only")
    if prepared.algebra.get("datasetClause"):
        raise ForbiddenQuery("FROM / FROM NAMED is not allowed: answer from the local graph only")
    return prepared

ROOT = Path(__file__).resolve().parent.parent
CC = rdflib.Namespace("http://example.org/coldchain/vocab#")


def load_graph() -> rdflib.Graph:
    return rdflib.Graph().parse(ROOT / "cold_chain.ttl")


def _short(graph: rdflib.Graph, node) -> str:
    try:
        return graph.namespace_manager.normalizeUri(node)
    except Exception:  # noqa: BLE001
        return str(node)


def schema_text(graph: rdflib.Graph) -> str:
    """The vocabulary and the nameable entities, generated from the graph."""
    lines = ["CLASSES (subclass -> superclass):"]
    for cls in sorted(graph.subjects(RDF.type, RDFS.Class), key=str):
        if not str(cls).startswith(str(CC)):
            continue
        supers = [_short(graph, s) for s in graph.objects(cls, RDFS.subClassOf)]
        lines.append(f"  {_short(graph, cls)}" + (f" -> {', '.join(supers)}" if supers else ""))
    lines.append("PROPERTIES (domain -> range: comment):")
    for prop in sorted(graph.subjects(RDF.type, RDF.Property), key=str):
        if not str(prop).startswith(str(CC)):
            continue
        dom = ", ".join(_short(graph, d) for d in graph.objects(prop, RDFS.domain)) or "?"
        rng = ", ".join(_short(graph, r) for r in graph.objects(prop, RDFS.range)) or "?"
        comment = next(iter(graph.objects(prop, RDFS.comment)), "")
        comment = re.sub(r"\s+", " ", str(comment))[:110]
        lines.append(f"  {_short(graph, prop)}: {dom} -> {rng}" + (f": {comment}" if comment else ""))
    lines.append("ENTITIES (identifying values you can filter on):")
    for cls in (CC.Shipment, CC.RefrigeratedContainer, CC.TemperatureSensor, CC.Warehouse,
                CC.Vaccine, CC.ProductLot, CC.Carrier, CC.Distributor):
        names = []
        for entity in graph.subjects(RDF.type, cls):
            keys = [f'{_short(graph, p)} "{graph.value(entity, p)}"'
                    for p in (CC.code, CC.lotNumber) if graph.value(entity, p) is not None]
            label = graph.value(entity, RDFS.label)
            if label is not None and cls in (CC.Warehouse, CC.Vaccine, CC.Carrier, CC.Distributor):
                keys.append(f'rdfs:label "{label}"@en')
            names.append(", ".join(keys))
        lines.append(f"  {_short(graph, cls)}: {'; '.join(sorted(names))}")
    lines.append("NOTES: rdfs:label values are language-tagged (@en). Temperatures are xsd:decimal "
                 "in degrees Celsius. Times are xsd:dateTime. A reading belongs to a shipment when "
                 "it was taken in the shipment's container between its DispatchEvent and "
                 "ArrivalEvent times.")
    return "\n".join(lines)


PROMPT = """You translate questions into SPARQL 1.1 SELECT queries over an RDF graph.

{schema}

Write the query using these prefixes (they will be added for you):
{prefixes}
{examples}Question: {question}

Answer with only the SPARQL query in a ```sparql code block. Select only the variables the \
question asks for."""

REPAIR = """{previous}

The query above failed: {error}

Fix it. Answer with only the corrected SPARQL query in a ```sparql code block."""


@dataclass
class Config:
    schema: bool = True
    examples: int = 3
    repairs: int = 2


@dataclass
class Attempt:
    question: str
    query: str | None
    rows: list[tuple] | None
    error: str | None
    repairs_used: int = 0
    trace: list[str] = field(default_factory=list)


def extract_query(text: str) -> str:
    block = re.search(r"```(?:sparql)?\s*(.*?)```", text, flags=re.S | re.I)
    query = block.group(1) if block else text
    # Drop any PREFIX lines the model wrote: the canonical block is prepended instead.
    return "\n".join(line for line in query.strip().splitlines()
                     if not line.strip().upper().startswith("PREFIX")).strip()


class TextToSparql:
    def __init__(self, graph: rdflib.Graph, config: Config) -> None:
        self.graph = graph
        self.config = config
        self.schema = schema_text(graph) if config.schema else (
            "The graph describes vaccine shipments, refrigerated containers, temperature sensors, "
            "readings, products, lots, warehouses and carriers.")

    @staticmethod
    def _words(text: str) -> set[str]:
        return set(re.findall(r"[a-z0-9-]+", text.lower()))

    def _examples(self, question: str) -> str:
        k = self.config.examples
        if k == 0:
            return ""
        mine = self._words(question)

        def similarity(i: int) -> float:
            theirs = self._words(BENCHMARK[i][2])
            return len(mine & theirs) / max(len(mine | theirs), 1)

        candidates = [i for i in range(len(BENCHMARK)) if BENCHMARK[i][2] != question]
        ranked = sorted(candidates, key=lambda i: (-similarity(i), i))[:k]
        shots = "".join(f"Question: {BENCHMARK[i][2]}\n```sparql\n{BENCHMARK[i][3]}\n```\n\n"
                        for i in ranked)
        return f"\nExamples:\n\n{shots}"

    def run(self, query: str) -> list[tuple]:
        return [tuple(row) for row in self.graph.query(check_query(query))]

    def ask(self, question: str) -> Attempt:
        prompt = PROMPT.format(schema=self.schema, prefixes=PREFIXES,
                               examples=self._examples(question), question=question)
        attempt = Attempt(question, None, None, None)
        for repair in range(self.config.repairs + 1):
            reply = complete(prompt)
            query = extract_query(reply)
            attempt.trace.append(query)
            try:
                rows = self.run(query)
            except Exception as exc:  # noqa: BLE001 -- any parse or evaluation error is feedback
                error = f"{type(exc).__name__}: {str(exc)[:300]}"
            else:
                if rows or repair == self.config.repairs:
                    return Attempt(question, query, rows, None, repair, attempt.trace)
                error = ("it ran but returned no rows. Check the property paths against the schema, "
                         "literal datatypes and language tags.")
            attempt = Attempt(question, query, None, error, repair, attempt.trace)
            prompt = REPAIR.format(previous=f"{prompt}\n{reply}", error=error)
        return attempt
