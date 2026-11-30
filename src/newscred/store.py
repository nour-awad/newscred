"""Single access point for SPARQL: in-memory RDFLib graph (default) or a remote triple store.

Set NEWSCRED_SPARQL_ENDPOINT to a GraphDB / Fuseki / Stardog query URL (for GraphDB:
http://localhost:7200/repositories/newscred) to run every query against that store instead.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from functools import lru_cache

from rdflib import Graph, Literal, URIRef

from . import config

READ_ONLY = re.compile(r"^\s*(SELECT|CONSTRUCT|ASK|DESCRIBE)\b", re.IGNORECASE)
FORBIDDEN = re.compile(r"\b(INSERT|DELETE|LOAD|CLEAR|DROP|CREATE|ADD|MOVE|COPY|SERVICE)\b", re.IGNORECASE)


class UnsafeQueryError(ValueError):
    pass


@dataclass
class QueryResult:
    kind: str                       # SELECT | ASK | CONSTRUCT | DESCRIBE
    variables: list[str]
    rows: list[dict[str, str]]
    boolean: bool | None = None
    graph: Graph | None = None

    def as_json(self) -> dict:
        payload = {"kind": self.kind, "variables": self.variables, "rows": self.rows}
        if self.boolean is not None:
            payload["boolean"] = self.boolean
        if self.graph is not None:
            payload["turtle"] = self.graph.serialize(format="turtle")
            payload["triples"] = [[str(s), str(p), str(o)] for s, p, o in self.graph]
        return payload


def strip_comments(query: str) -> str:
    return "\n".join(line for line in query.splitlines() if not line.lstrip().startswith("#"))


def check_read_only(query: str) -> str:
    body = re.sub(r"^\s*(PREFIX|BASE)\s+[^\n]*\n", "", strip_comments(query), flags=re.IGNORECASE | re.MULTILINE)
    if not READ_ONLY.match(body):
        raise UnsafeQueryError("Only SELECT, CONSTRUCT, ASK and DESCRIBE queries are allowed.")
    if FORBIDDEN.search(re.sub(r'"[^"]*"', '""', body)):
        raise UnsafeQueryError("Update operations and federated SERVICE calls are not allowed.")
    return body


def with_prefixes(query: str) -> str:
    return config.SPARQL_PREFIXES + query


def term_to_str(term) -> str:
    if term is None:
        return ""
    if isinstance(term, Literal):
        return str(term)
    return str(term)


@lru_cache(maxsize=1)
def local_graph() -> Graph:
    from .reason import load_reasoned_graph

    return load_reasoned_graph()


def reload() -> None:
    local_graph.cache_clear()


def run(query: str, enforce_read_only: bool = True) -> QueryResult:
    if enforce_read_only:
        check_read_only(query)
    full = query if "PREFIX nc:" in query else with_prefixes(query)
    if config.SPARQL_ENDPOINT:
        return _run_remote(full)
    result = local_graph().query(full)
    if result.type == "ASK":
        return QueryResult("ASK", [], [], boolean=bool(result.askAnswer))
    if result.type in {"CONSTRUCT", "DESCRIBE"}:
        g = Graph()
        config.bind_prefixes(g)
        for triple in result:
            g.add(triple)
        rows = [{"subject": str(s), "predicate": str(p), "object": str(o)} for s, p, o in g]
        return QueryResult(result.type, ["subject", "predicate", "object"], rows, graph=g)
    variables = [str(v) for v in result.vars]
    rows = [{v: term_to_str(row[i]) for i, v in enumerate(variables)} for row in result]
    return QueryResult("SELECT", variables, rows)


def _run_remote(query: str) -> QueryResult:
    from SPARQLWrapper import JSON, TURTLE, SPARQLWrapper

    client = SPARQLWrapper(config.SPARQL_ENDPOINT)
    client.setQuery(query)
    kind = READ_ONLY.match(re.sub(r"^\s*(PREFIX|BASE)\s+[^\n]*\n", "", query, flags=re.I | re.M)).group(1).upper()
    if kind in {"CONSTRUCT", "DESCRIBE"}:
        client.setReturnFormat(TURTLE)
        g = Graph()
        g.parse(data=client.query().convert(), format="turtle")
        rows = [{"subject": str(s), "predicate": str(p), "object": str(o)} for s, p, o in g]
        return QueryResult(kind, ["subject", "predicate", "object"], rows, graph=g)
    client.setReturnFormat(JSON)
    data = client.query().convert()
    if kind == "ASK":
        return QueryResult("ASK", [], [], boolean=bool(data["boolean"]))
    variables = data["head"]["vars"]
    rows = [{v: b.get(v, {}).get("value", "") for v in variables} for b in data["results"]["bindings"]]
    return QueryResult("SELECT", variables, rows)


def expand(curie_or_iri: str) -> URIRef:
    """Accept res:user/amira, nc:Article or a full IRI."""
    value = curie_or_iri.strip().strip("<>")
    if ":" in value and not value.startswith("http"):
        prefix, local = value.split(":", 1)
        if prefix in config.PREFIXES:
            return URIRef(str(config.PREFIXES[prefix]) + local)
    return URIRef(value)
