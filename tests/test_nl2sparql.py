"""The text-to-SPARQL harness, checked offline (no language model needed)."""
import rdflib

from nl2sparql.benchmark import BENCHMARK, PREFIXES
from nl2sparql.evaluate import same_answer
from nl2sparql.system import Config, TextToSparql, extract_query, load_graph, schema_text


def test_every_gold_query_runs_and_answers_something():
    graph = load_graph()
    for qid, _, _, sparql in BENCHMARK:
        rows = list(graph.query(PREFIXES + sparql))
        assert rows, f"{qid} returns nothing, so any broken query would match it"


def test_schema_is_generated_from_the_graph():
    text = schema_text(load_graph())
    for term in ("cc:Shipment", "cc:transportedIn", "cc:celsiusValue", 'cc:code "S101"',
                 'cc:lotNumber "VA-2609-01"', 'rdfs:label "Mysuru-Central"@en'):
        assert term in text


def test_query_extraction_drops_prefixes_and_fences():
    reply = "Here you go:\n```sparql\nPREFIX cc: <x>\nSELECT ?s WHERE { ?s a cc:Shipment }\n```"
    assert extract_query(reply) == "SELECT ?s WHERE { ?s a cc:Shipment }"


def test_answers_match_as_bags_of_values_with_numbers_normalised():
    gold = [(rdflib.Literal("S101"), rdflib.Literal("6.175"))]
    assert same_answer([(rdflib.Literal("6.18"), rdflib.Literal("S101"))], gold)
    assert not same_answer([(rdflib.Literal("S102"), rdflib.Literal("6.175"))], gold)
    assert not same_answer(None, gold)


def test_resolved_matching_accepts_an_iri_for_its_code():
    graph = load_graph()
    sensor = rdflib.URIRef("http://example.org/coldchain/id/sensor/T91")
    assert not same_answer([(sensor,)], [(rdflib.Literal("T91"),)])
    assert same_answer([(sensor,)], [(rdflib.Literal("T91"),)], graph)


def test_examples_never_include_the_question_itself():
    system = TextToSparql(load_graph(), Config(examples=3))
    for _, _, question, _ in BENCHMARK:
        assert f"Question: {question}\n```" not in system._examples(question)


def test_ask_answers_a_cached_question_offline(capsys):
    from nl2sparql.ask import main

    # l01 is answered correctly by the full pipeline and its model calls are cached.
    assert main(["Which carrier transports shipment S101?"]) == 0
    out = capsys.readouterr().out
    assert "FrostLine Logistics" in out


def test_generated_queries_cannot_reach_the_network():
    # The queries come from a language model. rdflib sends a SERVICE query to its URL, and can load a
    # FROM graph from the web, so both are refused before execution.
    import socket
    import threading

    import pytest

    from nl2sparql.system import ForbiddenQuery

    requests = []
    server = socket.socket()
    server.bind(("127.0.0.1", 0))
    server.listen(5)
    port = server.getsockname()[1]

    def serve():
        while True:
            try:
                conn, _ = server.accept()
            except OSError:
                return
            requests.append(conn.recv(200))
            conn.close()

    threading.Thread(target=serve, daemon=True).start()
    system = TextToSparql(load_graph(), Config())
    url = f"http://127.0.0.1:{port}/sparql"
    for query in (f"SELECT * WHERE {{ SERVICE <{url}> {{ ?s ?p ?o }} }}",
                  f"SELECT * WHERE {{ ?a ?b ?c OPTIONAL {{ SERVICE SILENT <{url}> {{ ?s ?p ?o }} }} }}",
                  f"SELECT * FROM <{url}> WHERE {{ ?s ?p ?o }}",
                  f"SELECT * FROM NAMED <{url}> WHERE {{ GRAPH ?g {{ ?s ?p ?o }} }}"):
        with pytest.raises(ForbiddenQuery):
            system.run(query)
    server.close()
    assert requests == []
