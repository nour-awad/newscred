"""Validate the knowledge graph with SHACL (pySHACL) and check the coursework's minimum ontology specification."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from pyshacl import validate
from rdflib import Graph
from rdflib.namespace import OWL, RDF, RDFS

from . import config
from .config import NC


def shacl(data_file: Path | None = None) -> tuple[bool, str]:
    data = Graph()
    data.parse(data_file or config.KG_FILE, format="turtle")
    if data_file is None:  # the Wikidata / DBpedia link files are validated together with the KG they link
        for path in config.EXTERNAL_LINK_FILES:
            if path.exists():
                data.parse(path, format="turtle")
    ontology = Graph().parse(config.ONTOLOGY_FILE, format="turtle")
    shapes = Graph().parse(config.SHAPES_FILE, format="turtle")
    conforms, _, text = validate(
        data, shacl_graph=shapes, ont_graph=ontology, inference="rdfs", advanced=True, allow_warnings=True,
    )
    return conforms, text


def coverage() -> dict:
    """Coursework Part 1 minimums: classes, properties, individuals, and every term used at least once."""
    tbox = Graph().parse(config.ONTOLOGY_FILE, format="turtle")
    data = Graph()
    data.parse(config.KG_FILE, format="turtle")
    if config.INFERRED_FILE.exists():
        data.parse(config.INFERRED_FILE, format="turtle")
    data += tbox  # enumerated individuals and their scores live in the TBox

    local = lambda term: str(term).startswith(str(NC))  # noqa: E731
    classes = sorted({c for c in tbox.subjects(RDF.type, OWL.Class) if local(c)})
    obj_props = sorted({p for p in tbox.subjects(RDF.type, OWL.ObjectProperty) if local(p)})
    data_props = sorted({p for p in tbox.subjects(RDF.type, OWL.DatatypeProperty) if local(p)})
    individuals = {s for s in data.subjects(RDF.type, OWL.NamedIndividual)}

    def has_instances(cls) -> bool:  # an instance of a subclass is also an instance of the class
        return any(next(data.triples((None, RDF.type, sub)), None) is not None
                   for sub in tbox.transitive_subjects(RDFS.subClassOf, cls))

    unused_classes = [tbox.qname(c) for c in classes if not has_instances(c)]
    unused_props = [tbox.qname(p) for p in obj_props + data_props if next(data.triples((None, p, None)), None) is None]
    asserted = Graph().parse(config.KG_FILE, format="turtle")
    rich = [s for s in individuals
            if sum(1 for _, p, _ in asserted.triples((s, None, None)) if p != RDF.type) >= 8]
    return {
        "user_classes": len(classes),
        "object_properties": len(obj_props),
        "datatype_properties": len(data_props),
        "named_individuals": len(individuals),
        "individuals_with_8plus_asserted_properties": len(rich),
        "unused_classes": unused_classes,
        "unused_properties": unused_props,
        "requirement_check": {
            "7+ classes": len(classes) >= 7,
            "7+ properties with >=1 object and >=1 data property": len(obj_props) + len(data_props) >= 7
            and bool(obj_props) and bool(data_props),
            "7+ individuals with 8+ asserted properties": len(rich) >= 7,
            "all classes and properties used": not unused_classes and not unused_props,
        },
    }


def owl_constructs() -> dict:
    """Evidence for the rubric's 'OWL constructs' criterion: how often each OWL 2 construct occurs in the TBox."""
    tbox = Graph().parse(config.ONTOLOGY_FILE, format="turtle")

    def typed(owl_type) -> int:
        return len(set(tbox.subjects(RDF.type, owl_type)))

    def used(predicate) -> int:
        return len(list(tbox.triples((None, predicate, None))))

    return {
        "class expressions": {
            "owl:equivalentClass (defined classes)": used(OWL.equivalentClass),
            "owl:intersectionOf": used(OWL.intersectionOf),
            "owl:unionOf": used(OWL.unionOf),
            "owl:oneOf (enumerated classes)": used(OWL.oneOf),
            "owl:someValuesFrom": used(OWL.someValuesFrom),
            "owl:allValuesFrom": used(OWL.allValuesFrom),
            "owl:complementOf": used(OWL.complementOf),
            "owl:hasValue": used(OWL.hasValue),
            "owl:cardinality / maxCardinality": used(OWL.cardinality) + used(OWL.maxCardinality),
            "qualified cardinality (exact / min)": used(OWL.qualifiedCardinality) + used(OWL.minQualifiedCardinality),
            "datatype restriction (owl:withRestrictions)": used(OWL.withRestrictions),
            "owl:disjointWith": used(OWL.disjointWith),
            "owl:AllDisjointClasses": typed(OWL.AllDisjointClasses),
            "owl:disjointUnionOf": used(OWL.disjointUnionOf),
            "owl:AllDifferent": typed(OWL.AllDifferent),
        },
        "property characteristics": {
            "owl:FunctionalProperty": typed(OWL.FunctionalProperty),
            "owl:InverseFunctionalProperty": typed(OWL.InverseFunctionalProperty),
            "owl:TransitiveProperty": typed(OWL.TransitiveProperty),
            "owl:SymmetricProperty": typed(OWL.SymmetricProperty),
            "owl:IrreflexiveProperty": typed(OWL.IrreflexiveProperty),
            "owl:inverseOf": used(OWL.inverseOf),
            "owl:propertyChainAxiom": used(OWL.propertyChainAxiom),
            "rdfs:subPropertyOf": used(RDFS.subPropertyOf),
        },
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, help="Turtle file to validate (default: data/newscred-kg.ttl)")
    args = parser.parse_args()
    conforms, text = shacl(args.data)
    print(text)
    if args.data is None:
        print(json.dumps(coverage(), indent=2))
        print(json.dumps(owl_constructs(), indent=2))
    sys.exit(0 if conforms else 1)


if __name__ == "__main__":
    main()
