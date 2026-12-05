"""Command-line entry point:  python -m newscred <command>

  build      CSV/JSON → RDF knowledge graph + Protégé-ready merged ontology
  reason     materialise inferences (owlrl, plus HermiT when Java is on PATH)
  validate   SHACL validation + coursework minimum-specification check
  queries    run the SPARQL collection (add ids, e.g. q01 q09; --param user=res:user/omar)
  all        build → reason → validate → queries --save
  enrich     link real-world entities to Wikidata (needs internet)
  enrich-dbpedia  link Wikidata-matched entities to DBpedia with owl:sameAs (needs internet; cached copy included)
  federated  run the federated SERVICE query against Wikidata (needs internet and `enrich`; about 2 minutes)
  recommend  agent recommendations, e.g. recommend res:user/amira
  assess     agent credibility assessment, e.g. assess res:article/a09
  ask        grounded question answering, e.g. ask "Who published ...?" --baseline
  evaluate   NewsCred vs. baseline LLM on eval/questions.json
  serve      start the web interface on http://127.0.0.1:8000
"""

from __future__ import annotations

import json
import sys


def main() -> None:
    if len(sys.argv) < 2 or sys.argv[1] in {"-h", "--help"}:
        print(__doc__)
        return
    command, rest = sys.argv[1], sys.argv[2:]
    sys.argv = [f"newscred {command}", *rest]
    if command == "build":
        from .build_kg import run
        print(json.dumps(run(), indent=2, ensure_ascii=False))
    elif command == "reason":
        from .reason import main as reason_main
        reason_main()
    elif command == "validate":
        from .validate import main as validate_main
        validate_main()
    elif command == "queries":
        from .queries import main as queries_main
        queries_main()
    elif command == "all":
        from . import build_kg, reason, validate
        from .queries import main as queries_main

        report = build_kg.run()
        print(f"build: {report['abox_triples']} ABox triples, {report['individuals']} individuals, "
              f"{len(report['cleaning']['rejected'])} rejected records (see data/build-report.json)")
        r = reason.materialize("auto")
        print(f"reason ({r['engine']}): {r['inferred_newscred_triples']} inferred triples, "
              f"{r['inferred_property_assertions']} inferred property assertions, "
              f"+{r['inferred_aligned_vocabulary_triples']} in Schema.org / PROV-O / DBpedia terms")
        conforms, _ = validate.shacl()
        print(f"SHACL conforms: {conforms}")
        print(json.dumps(validate.coverage()["requirement_check"], indent=2))
        sys.argv = ["newscred queries", "--save"]
        queries_main()
    elif command == "federated":
        from .queries import run_federated
        run_federated()
    elif command == "enrich":
        from .enrich_wikidata import main as enrich_main
        enrich_main()
    elif command == "enrich-dbpedia":
        from .enrich_dbpedia import main as dbpedia_main
        dbpedia_main()
    elif command in {"recommend", "assess"}:
        from .agent import main as agent_main
        sys.argv = ["newscred agent", command, *rest]
        agent_main()
    elif command == "ask":
        from .qa import main as qa_main
        qa_main()
    elif command == "evaluate":
        from .evaluate import main as evaluate_main
        evaluate_main()
    elif command == "serve":
        import uvicorn
        import os

        # Hosting platforms (Render, Hugging Face Spaces) set PORT and need HOST=0.0.0.0.
        uvicorn.run("newscred.app:app", host=os.environ.get("HOST", "127.0.0.1"),
                    port=int(os.environ.get("PORT", "8000")), proxy_headers=True, forwarded_allow_ips="*")
    else:
        print(f"Unknown command '{command}'.\n{__doc__}")
        sys.exit(2)


if __name__ == "__main__":
    main()
