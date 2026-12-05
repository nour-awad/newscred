"""Run a reasoner over TBox + ABox and keep the new, meaningful ABox triples.

Engines:
  hermit  – OWL 2 DL reasoning with HermiT through owlready2 (needs Java on PATH). Same reasoner as Protégé's default,
            so it also classifies LowTrustSource / HighTrustSource from the xsd:float facet restrictions.
  owlrl   – pure-Python OWL 2 RL forward chaining (no Java). Handles inverses, transitivity, symmetry, property chains,
            domain/range and the someValuesFrom/hasValue definitions, but not datatype facets.
  auto    – owlrl, plus hermit on top when Java is available (union of both closures). owlready2 keeps only the most
            specific types and does not materialise sub-property assertions, so the two engines complement each other.
"""

from __future__ import annotations

import argparse
import json
import shutil
from collections import Counter

from rdflib import BNode, Graph, Literal, URIRef
from rdflib.namespace import OWL, PROV, RDF, RDFS

from . import config
from .config import DBO, NC, RES, SCHEMA

# Inferred triples are kept when they use the NewsCred vocabulary, or one of the aligned external vocabularies
# (v1.1.0): the Schema.org / PROV-O / DBpedia view of each fact is derived from the subClassOf / subPropertyOf
# alignment axioms and from owl:sameAs links to DBpedia, so queries written in those vocabularies work too.
ALIGNED_NS = (str(SCHEMA), str(PROV), str(DBO))
KEEP_TYPES_NS = (str(NC),) + ALIGNED_NS
KEEP_PREDICATE_NS = (str(NC),) + ALIGNED_NS
SKIP_PREDICATES = {OWL.sameAs, OWL.differentFrom, RDFS.label, RDFS.comment}


def load_asserted(include_external: bool = True) -> tuple[Graph, Graph]:
    tbox = Graph().parse(config.ONTOLOGY_FILE, format="turtle")
    abox = Graph().parse(config.KG_FILE, format="turtle")
    if include_external:
        for path in config.EXTERNAL_LINK_FILES:
            if path.exists():
                abox.parse(path, format="turtle")
    return tbox, abox


def is_meaningful(triple, asserted: Graph, asserted_lexical: set) -> bool:
    s, p, o = triple
    if triple in asserted or isinstance(s, BNode) or isinstance(o, BNode):
        return False
    if isinstance(o, Literal) and (s, p, str(o)) in asserted_lexical:
        return False  # same value re-typed by the owlready2 round trip, not a new fact
    if not str(s).startswith(str(RES)) or p in SKIP_PREDICATES:
        return False
    if p == RDF.type:
        return isinstance(o, URIRef) and str(o).startswith(KEEP_TYPES_NS)
    if isinstance(o, Literal):
        return str(p).startswith(KEEP_PREDICATE_NS)
    return str(p).startswith(KEEP_PREDICATE_NS) and str(o).startswith(str(RES)) and s != o


def is_aligned(triple) -> bool:
    """True when the inferred triple is expressed in an external vocabulary (Schema.org, PROV-O, DBpedia)."""
    _, p, o = triple
    term = o if p == RDF.type else p
    return str(term).startswith(ALIGNED_NS)


def run_owlrl(tbox: Graph, abox: Graph) -> Graph:
    import owlrl

    work = Graph()
    for triple in tbox:
        work.add(triple)
    for triple in abox:
        work.add(triple)
    owlrl.DeductiveClosure(owlrl.OWLRL_Semantics, axiomatic_triples=False, datatype_axioms=False).expand(work)
    return work




def run_hermit(tbox: Graph, abox: Graph) -> Graph:
    import tempfile
    from pathlib import Path

    import owlready2

    merged = Graph()
    for triple in tbox:
        merged.add(triple)
    for triple in abox:
        merged.add(triple)

    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "merged.owl"
        merged.serialize(path, format="xml", encoding="utf-8")

        world = owlready2.World()
        onto = world.get_ontology("http://newscred.local/merged.owl")

        with path.open("rb") as source:
            onto.load(fileobj=source)

        with onto:
            owlready2.sync_reasoner_hermit(
                world,
                infer_property_values=True,
                debug=0
            )

        result = Graph()
        for s, p, o in world.as_rdflib_graph():
            result.add((s, p, o))

    return result




def materialize(engine: str = "auto") -> dict:
    if engine == "auto":
        engine = "owlrl+hermit" if shutil.which("java") else "owlrl"
    tbox, abox = load_asserted()
    closure = Graph()
    if "owlrl" in engine:
        closure += run_owlrl(tbox, abox)
    if "hermit" in engine:
        closure += run_hermit(tbox, abox)
    asserted = Graph()
    for triple in tbox:
        asserted.add(triple)
    for triple in abox:
        asserted.add(triple)

    asserted_lexical = {(s, p, str(o)) for s, p, o in asserted if isinstance(o, Literal)}
    inferred = Graph()
    config.bind_prefixes(inferred)
    for triple in closure:
        if is_meaningful(triple, asserted, asserted_lexical):
            inferred.add(triple)
    inferred.serialize(config.INFERRED_FILE, format="turtle", encoding="utf-8")

    local = [t for t in inferred if not is_aligned(t)]
    aligned = [t for t in inferred if is_aligned(t)]
    properties = Counter(inferred.qname(p) for _, p, _ in local if p != RDF.type)
    types = Counter(inferred.qname(o) for _, p, o in local if p == RDF.type)
    aligned_by_term = Counter(inferred.qname(o if p == RDF.type else p) for _, p, o in aligned)
    report = {
        "engine": engine,
        "asserted_triples": len(asserted),
        "inferred_abox_triples": len(inferred),
        "inferred_newscred_triples": len(local),
        "inferred_aligned_vocabulary_triples": len(aligned),
        "inferred_property_assertions": sum(properties.values()),
        "inferred_properties_by_predicate": dict(properties.most_common()),
        "inferred_types_by_class": dict(types.most_common()),
        "inferred_aligned_by_term": dict(aligned_by_term.most_common()),
        "output": str(config.INFERRED_FILE.relative_to(config.ROOT)),
    }
    return report


def load_reasoned_graph() -> Graph:
    """TBox + ABox + inferred triples: the graph the agent, queries and web app work on."""
    g = Graph()
    config.bind_prefixes(g)
    g.parse(config.ONTOLOGY_FILE, format="turtle")
    g.parse(config.KG_FILE, format="turtle")
    if config.INFERRED_FILE.exists():
        g.parse(config.INFERRED_FILE, format="turtle")
    for path in config.EXTERNAL_LINK_FILES:
        if path.exists():
            g.parse(path, format="turtle")
    return g


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--engine", choices=["auto", "hermit", "owlrl"], default="auto")
    args = parser.parse_args()
    print(json.dumps(materialize(args.engine), indent=2))


if __name__ == "__main__":
    main()
