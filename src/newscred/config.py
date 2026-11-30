"""Paths, namespaces and shared constants."""

from __future__ import annotations

import os
from pathlib import Path

from rdflib import Namespace
from rdflib.namespace import DCTERMS, OWL, PROV, RDF, RDFS, SKOS, XSD

ROOT = Path(os.environ.get("NEWSCRED_HOME", Path(__file__).resolve().parents[2]))

ONTOLOGY_DIR = ROOT / "ontology"
DATA_DIR = ROOT / "data"
RAW_DIR = DATA_DIR / "raw"
EXTERNAL_DIR = DATA_DIR / "external"
SHAPES_DIR = ROOT / "shapes"
QUERIES_DIR = ROOT / "queries"
EVAL_DIR = ROOT / "eval"
WEB_DIR = ROOT / "web"

ONTOLOGY_FILE = ONTOLOGY_DIR / "newscred-ontology.ttl"   # TBox (hand-written)
KG_FILE = DATA_DIR / "newscred-kg.ttl"                    # ABox (generated from data/raw)
INFERRED_FILE = DATA_DIR / "newscred-inferred.ttl"        # triples added by the reasoner
FULL_TTL = ONTOLOGY_DIR / "newscred-full.ttl"             # TBox + ABox, for Protégé
FULL_OWL = ONTOLOGY_DIR / "newscred-full.owl"             # same, RDF/XML
WIKIDATA_FILE = EXTERNAL_DIR / "wikidata-links.ttl"       # optional, written by enrich_wikidata
BUILD_REPORT = DATA_DIR / "build-report.json"
SHAPES_FILE = SHAPES_DIR / "newscred-shapes.ttl"

NC = Namespace("https://w3id.org/newscred/ontology#")
RES = Namespace("https://w3id.org/newscred/resource/")
SCHEMA = Namespace("https://schema.org/")
WD = Namespace("http://www.wikidata.org/entity/")

ONTOLOGY_IRI = "https://w3id.org/newscred/ontology"
DATASET_IRI = RES["dataset/newscred-synthetic-v1"]

PREFIXES = {
    "nc": NC, "res": RES, "schema": SCHEMA, "skos": SKOS, "prov": PROV, "dcterms": DCTERMS,
    "rdf": RDF, "rdfs": RDFS, "owl": OWL, "xsd": XSD, "wd": WD,
}

SPARQL_PREFIXES = "\n".join(f"PREFIX {p}: <{ns}>" for p, ns in PREFIXES.items()) + "\n"

# Governed metric settings (documented in the ontology as nc:metricDefinition).
LOW_TRUST_THRESHOLD = 0.4
HIGH_TRUST_THRESHOLD = 0.7

# Optional remote triple store (GraphDB / Fuseki / Stardog SPARQL endpoint). Empty = in-memory RDFLib.
SPARQL_ENDPOINT = os.environ.get("NEWSCRED_SPARQL_ENDPOINT", "").strip()


def bind_prefixes(graph) -> None:
    for prefix, ns in PREFIXES.items():
        graph.bind(prefix, ns, override=True)
