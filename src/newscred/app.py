"""NewsCred web interface (FastAPI): ontology browser, form-based SPARQL, visualisation, agent and grounded Q&A.

Run:  python -m newscred serve   →  http://127.0.0.1:8000
"""

from __future__ import annotations

import os
import time
from collections import defaultdict, deque
from dataclasses import asdict

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from rdflib import BNode, Literal, URIRef
from rdflib.namespace import OWL, RDF, RDFS

from . import config, queries, store
from .agent import NewsCredAgent, short
from .grounding import inferred_triples

app = FastAPI(title="NewsCred", version="1.0.0")
app.mount("/static", StaticFiles(directory=config.WEB_DIR), name="static")
agent = NewsCredAgent()


class SparqlIn(BaseModel):
    query: str


class StoredIn(BaseModel):
    params: dict[str, str] = {}


class AskIn(BaseModel):
    question: str
    baseline: bool = False


# A public deployment shares one hosted-LLM key, so Ask is rate limited per visitor (0 disables the limit).
ASK_LIMIT_PER_MINUTE = int(os.environ.get("ASK_RATE_LIMIT", "8"))
MAX_QUESTION_CHARS = 500
_ask_log: dict[str, deque] = defaultdict(deque)


def client_ip(request: Request) -> str:
    forwarded = request.headers.get("x-forwarded-for", "")
    return forwarded.split(",")[0].strip() or (request.client.host if request.client else "unknown")


def check_ask_rate(request: Request) -> None:
    if ASK_LIMIT_PER_MINUTE <= 0:
        return
    now, window = time.monotonic(), _ask_log[client_ip(request)]
    while window and now - window[0] > 60:
        window.popleft()
    if len(window) >= ASK_LIMIT_PER_MINUTE:
        raise HTTPException(429, "Too many questions in the last minute. Please wait a moment and try again.")
    window.append(now)


def labels(iri: str) -> dict[str, str]:
    g = store.local_graph()
    out = {}
    for lit in g.objects(URIRef(iri), RDFS.label):
        out[lit.language or "en"] = str(lit)
    return out or {"en": short(iri).split(":", 1)[-1]}


def is_local(term) -> bool:
    return isinstance(term, URIRef) and str(term).startswith("https://w3id.org/newscred/")


@app.get("/")
def index() -> FileResponse:
    return FileResponse(config.WEB_DIR / "index.html")


@app.get("/healthz")
def healthz() -> dict:
    return {"ok": True}


@app.get("/api/stats")
def stats() -> dict:
    g = store.local_graph()
    return {
        "triples_total": len(g),
        "triples_inferred": len(inferred_triples()),
        "classes": sum(1 for c in g.subjects(RDF.type, OWL.Class) if is_local(c)),
        "object_properties": sum(1 for p in g.subjects(RDF.type, OWL.ObjectProperty) if is_local(p)),
        "datatype_properties": sum(1 for p in g.subjects(RDF.type, OWL.DatatypeProperty) if is_local(p)),
        "individuals": sum(1 for s in g.subjects(RDF.type, OWL.NamedIndividual) if is_local(s)),
        "endpoint": config.SPARQL_ENDPOINT or "in-memory RDFLib",
    }


@app.get("/api/classes")
def classes() -> list[dict]:
    """Flat list with parent links; the client builds the tree. Counts include inferred instances."""
    g = store.local_graph()
    result = []
    for c in sorted({c for c in g.subjects(RDF.type, OWL.Class) if is_local(c)}, key=str):
        parents = [str(p) for p in g.objects(c, RDFS.subClassOf) if is_local(p)]
        defined = (c, OWL.equivalentClass, None) in g
        result.append({
            "iri": str(c), "id": short(str(c)), "labels": labels(str(c)), "parents": parents,
            "defined": defined, "count": sum(1 for _ in g.subjects(RDF.type, c)),
            "definition": next((str(d) for d in g.objects(c, config.SKOS.definition)), ""),
        })
    return result


@app.get("/api/properties")
def properties() -> list[dict]:
    g = store.local_graph()
    result = []
    for kind, cls in (("object", OWL.ObjectProperty), ("datatype", OWL.DatatypeProperty)):
        for p in sorted({p for p in g.subjects(RDF.type, cls) if is_local(p)}, key=str):
            characteristics = [short(str(t)).split(":")[-1] for t in g.objects(p, RDF.type)
                               if t in {OWL.FunctionalProperty, OWL.InverseFunctionalProperty, OWL.TransitiveProperty,
                                        OWL.SymmetricProperty, OWL.IrreflexiveProperty}]
            domain = [short(str(d)) for d in g.objects(p, RDFS.domain) if isinstance(d, URIRef)]
            rng = [short(str(r)) for r in g.objects(p, RDFS.range) if isinstance(r, URIRef)]
            inverse = [short(str(i)) for i in g.objects(p, OWL.inverseOf)]
            chain = (p, OWL.propertyChainAxiom, None) in g
            result.append({"iri": str(p), "id": short(str(p)), "kind": kind, "labels": labels(str(p)),
                           "domain": domain, "range": rng, "characteristics": characteristics,
                           "inverse": inverse, "chain": chain,
                           "uses": sum(1 for _ in g.triples((None, p, None)))})
    return result


@app.get("/api/instances")
def instances(cls: str) -> list[dict]:
    g = store.local_graph()
    target = store.expand(cls)
    rows = [{"iri": str(s), "id": short(str(s)), "labels": labels(str(s))}
            for s in set(g.subjects(RDF.type, target)) if is_local(s)]
    return sorted(rows, key=lambda r: r["labels"].get("en", r["id"]))


@app.get("/api/resource")
def resource(iri: str) -> dict:
    g = store.local_graph()
    node = store.expand(iri)
    inferred = inferred_triples()
    if (node, None, None) not in g and (None, None, node) not in g:
        raise HTTPException(404, "Unknown resource")

    def term(t) -> dict:
        if isinstance(t, Literal):
            return {"value": str(t), "literal": True, "lang": t.language, "datatype": short(str(t.datatype or ""))}
        return {"value": str(t), "id": short(str(t)), "labels": labels(str(t)) if is_local(t) else {}, "literal": False}

    outgoing = [{"p": short(str(p)), "o": term(o), "inferred": (str(node), str(p), str(o)) in inferred}
                for p, o in g.predicate_objects(node) if not isinstance(o, BNode)]
    incoming = [{"s": term(s), "p": short(str(p)), "inferred": (str(s), str(p), str(node)) in inferred}
                for s, p in g.subject_predicates(node) if is_local(s)]
    return {"iri": str(node), "id": short(str(node)), "labels": labels(str(node)),
            "outgoing": outgoing, "incoming": incoming[:200]}


@app.get("/api/graph")
def graph(iri: str, hops: int = 1) -> dict:
    """Neighbourhood for Cytoscape.js: nodes with class and label, edges flagged asserted/inferred."""
    g = store.local_graph()
    inferred = inferred_triples()
    start = store.expand(iri)
    nodes, edges, frontier = {}, [], [start]

    def add_node(n) -> None:
        if str(n) not in nodes:
            types = [short(str(t)).split(":")[-1] for t in g.objects(n, RDF.type)
                     if is_local(t) and str(t).startswith(str(config.NC))]
            nodes[str(n)] = {"id": str(n), "label": labels(str(n)), "kind": short(str(n)).split(":")[-1].split("/")[0],
                             "types": types}

    add_node(start)
    for _ in range(max(1, min(hops, 2))):
        nxt = []
        for n in frontier:
            for p, o in g.predicate_objects(n):
                if is_local(o) and str(p).startswith(str(config.NC)) and str(o).startswith(str(config.RES)):
                    add_node(o)
                    edges.append({"source": str(n), "target": str(o), "label": short(str(p)).split(":")[-1],
                                  "inferred": (str(n), str(p), str(o)) in inferred})
                    nxt.append(o)
            for s, p in g.subject_predicates(n):
                if is_local(s) and str(p).startswith(str(config.NC)) and str(s).startswith(str(config.RES)):
                    add_node(s)
                    edges.append({"source": str(s), "target": str(n), "label": short(str(p)).split(":")[-1],
                                  "inferred": (str(s), str(p), str(n)) in inferred})
                    nxt.append(s)
        frontier = nxt[:60]
    unique = {(e["source"], e["target"], e["label"]): e for e in edges}
    return {"nodes": list(nodes.values())[:150], "edges": list(unique.values())[:300]}


@app.get("/api/queries")
def list_queries() -> list[dict]:
    return [q.as_json() for q in queries.load_all()]


@app.post("/api/queries/{query_id}")
def run_stored(query_id: str, body: StoredIn) -> dict:
    try:
        q = queries.get(query_id)
    except KeyError:
        raise HTTPException(404, "Unknown query") from None
    rendered = q.render(body.params)
    return {"sparql": rendered, **store.run(rendered).as_json()}


@app.post("/api/sparql")
def run_sparql(body: SparqlIn) -> dict:
    try:
        return store.run(body.query).as_json()
    except store.UnsafeQueryError as exc:
        raise HTTPException(400, str(exc)) from None
    except Exception as exc:  # parse errors are shown to the user, not swallowed
        raise HTTPException(400, f"SPARQL error: {exc}") from None


@app.get("/api/recommend")
def recommend(user: str, limit: int = 5) -> dict:
    return agent.recommend(user, limit)


@app.get("/api/assess")
def assess(article: str) -> dict:
    return asdict(agent.assess_article(article))


def web_llm_client():
    """LLM client for the web app: hosted providers get a fast default model and overload fallbacks."""
    from dataclasses import replace

    from .llm import WEB_DEFAULTS, LLMClient, LLMConfig

    cfg = LLMConfig.from_env()
    if cfg.provider in WEB_DEFAULTS:
        primary, fallbacks = WEB_DEFAULTS[cfg.provider]
        cfg = replace(cfg,
                      model=cfg.model if os.environ.get("LLM_MODEL") else primary,
                      fallback_models=cfg.fallback_models or fallbacks,
                      timeout=cfg.timeout if os.environ.get("LLM_TIMEOUT") else 20.0)
    return LLMClient(cfg)


@app.post("/api/ask")
def ask(body: AskIn, request: Request) -> dict:
    from .qa import QA

    if len(body.question) > MAX_QUESTION_CHARS:
        raise HTTPException(400, f"Please keep questions under {MAX_QUESTION_CHARS} characters.")
    check_ask_rate(request)
    hosted = os.environ.get("LLM_PROVIDER", "ollama").strip().lower() not in {"ollama", "mock"}
    try:
        qa = QA(web_llm_client())
        result = {"grounded": qa.grounded(body.question)}
        if body.baseline:
            result["baseline"] = qa.baseline(body.question)
        return {"model": qa.client.label(), **result}
    except Exception as exc:
        # X-LLM-Hosted tells the page to show "busy, try again" instead of local Ollama set-up instructions.
        raise HTTPException(503, f"LLM unavailable: {exc}. Check LLM_PROVIDER / LLM_MODEL (see README).",
                            headers={"X-LLM-Hosted": "1" if hosted else "0"}) from None
