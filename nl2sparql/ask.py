"""Ask the cold-chain graph a question in plain English.

    python -m nl2sparql.ask "Which shipment got too warm, and when?"

Prints the SPARQL the model wrote, how many repairs it took, and the rows the graph returned.
Uses the full pipeline (generated schema, retrieved examples, execute-and-repair) and the local
model through Ollama (``ollama pull llama3``); answers already in ``nl2sparql/cache.json`` need no
model at all, so the benchmark's questions work offline.
"""

from __future__ import annotations

import argparse
import sys
from urllib.error import URLError

from nl2sparql.system import Config, TextToSparql, load_graph


def _cell(value) -> str:
    text = str(value)
    return text.rsplit("/", 1)[-1] if text.startswith("http") else text


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m nl2sparql.ask", description=__doc__.splitlines()[0])
    parser.add_argument("question", nargs="+", help="the question, in plain English")
    parser.add_argument("--no-repair", action="store_true", help="return the first query, even if it fails")
    args = parser.parse_args(argv)

    question = " ".join(args.question)
    system = TextToSparql(load_graph(), Config(repairs=0 if args.no_repair else 2))
    try:
        attempt = system.ask(question)
    except URLError:
        print("No model available: start Ollama (ollama serve) and pull llama3.", file=sys.stderr)
        return 2

    print(attempt.query or "(no query)")
    print()
    if attempt.rows is None:
        print(f"Failed after {attempt.repairs_used} repair(s): {attempt.error}")
        return 1
    note = f", after {attempt.repairs_used} repair(s)" if attempt.repairs_used else ""
    print(f"{len(attempt.rows)} row(s){note}")
    for row in attempt.rows:
        print("  " + " | ".join(_cell(v) for v in row))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
