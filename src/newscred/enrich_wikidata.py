"""Link real-world entities (locations, organisations) to Wikidata and import a few verified facts.

For each non-synthetic nc:Location / nc:Organization:
  1. search Wikidata by its English label (wbsearchentities)
  2. keep a candidate only if its label matches exactly (case-insensitive)
  3. fetch the item (wbgetentities) and check that one of its P31 'instance of' values is an expected type
  4. for a location with a parent (nc:locatedIn) that is already matched, require the parent's item in the
     candidate's P17 (country), P30 (continent) or P131 (administrative area), so 'Alexandria' in Egypt is not
     confused with Alexandria, Virginia. Parents are processed before children.
  5. auto-accept when 2-4 hold; otherwise put the candidate in data/external/wikidata-review.csv

Accepted links are written to data/external/wikidata-links.ttl as:
  nc:wikidataMatch (annotation)   – the Wikidata item IRI
  rdfs:label "..."@ar             – Arabic label from Wikidata (bilingual UI), only if we have none
  schema:description "..."@en     – Wikidata description
  schema:latitude / schema:longitude (locations with P625)
Rows you have checked by hand in the review CSV (accept = yes) are added with --accept-reviewed.

Needs internet access to www.wikidata.org. Run: python -m newscred enrich
"""

from __future__ import annotations

import argparse
import csv
import os
import time
from datetime import datetime, timezone

import httpx
from rdflib import Graph, Literal, URIRef
from rdflib.namespace import PROV, RDF, RDFS, XSD

from . import config
from .config import NC, RES, SCHEMA, WD

API = "https://www.wikidata.org/w/api.php"
# instance-of (P31) values accepted without review
EXPECTED_TYPES = {
    "Location": {"Q6256", "Q3624078", "Q515", "Q1549591", "Q5107"},     # country, sovereign state, city, big city, continent
    "Organization": {"Q43229", "Q484652"},                              # organization, international organization
}
REVIEW_FILE = config.EXTERNAL_DIR / "wikidata-review.csv"


def client() -> httpx.Client:
    contact = os.environ.get("NEWSCRED_CONTACT", "student coursework project")
    return httpx.Client(headers={"User-Agent": f"NewsCred-ISM601/1.0 ({contact})"}, timeout=30)


def search(http: httpx.Client, label: str) -> list[dict]:
    response = http.get(API, params={"action": "wbsearchentities", "search": label, "language": "en",
                                     "type": "item", "limit": 5, "format": "json"})
    response.raise_for_status()
    return response.json().get("search", [])


def fetch(http: httpx.Client, qid: str) -> dict:
    response = http.get(API, params={"action": "wbgetentities", "ids": qid, "props": "labels|descriptions|claims",
                                     "languages": "en|ar", "format": "json"})
    response.raise_for_status()
    return response.json()["entities"][qid]


def claim_ids(entity: dict, prop: str) -> set[str]:
    values = set()
    for statement in entity.get("claims", {}).get(prop, []):
        value = statement.get("mainsnak", {}).get("datavalue", {}).get("value")
        if isinstance(value, dict) and "id" in value:
            values.add(value["id"])
    return values


def coordinates(entity: dict) -> tuple[float, float] | None:
    for statement in entity.get("claims", {}).get("P625", []):
        value = statement.get("mainsnak", {}).get("datavalue", {}).get("value")
        if isinstance(value, dict) and "latitude" in value:
            return float(value["latitude"]), float(value["longitude"])
    return None


def depth(kg: Graph, node: URIRef) -> int:
    return len(list(kg.transitive_objects(node, NC.locatedIn))) - 1


def targets() -> list[tuple[URIRef, str, str]]:
    """Real-world entities, parents (continents, countries) before children (cities)."""
    kg = Graph().parse(config.KG_FILE, format="turtle")
    rows = []
    for cls in ("Location", "Organization"):
        for s in kg.subjects(RDF.type, NC[cls]):
            if (s, NC.isSynthetic, Literal(False)) in kg:
                label = next((str(l) for l in kg.objects(s, RDFS.label) if l.language == "en"), None)
                if label:
                    rows.append((s, label, cls))
    return sorted(rows, key=lambda r: (depth(kg, r[0]), str(r[0])))


def add_item(out: Graph, kg_has_ar: bool, node: URIRef, qid: str, entity: dict) -> None:
    out.add((node, NC.wikidataMatch, WD[qid]))
    ar = entity.get("labels", {}).get("ar", {}).get("value")
    if ar and not kg_has_ar:
        out.add((node, RDFS.label, Literal(ar, lang="ar")))
    desc = entity.get("descriptions", {}).get("en", {}).get("value")
    if desc:
        out.add((node, SCHEMA.description, Literal(desc, lang="en")))
    coords = coordinates(entity)
    if coords:
        out.add((node, SCHEMA.latitude, Literal(coords[0], datatype=XSD.decimal)))
        out.add((node, SCHEMA.longitude, Literal(coords[1], datatype=XSD.decimal)))


def add_provenance(out: Graph, started: str | None, links: int) -> None:
    """W3C PROV-O record of the enrichment run (the DBpedia step uses this linkset as its input)."""
    linkset, activity, api = RES["linkset/wikidata"], RES["activity/wikidata-enrichment"], URIRef(API)
    out.add((linkset, RDF.type, PROV.Entity))
    out.add((linkset, RDFS.label, Literal(f"NewsCred → Wikidata matches ({links})", lang="en")))
    out.add((linkset, PROV.wasGeneratedBy, activity))
    out.add((linkset, PROV.wasDerivedFrom, api))
    out.add((activity, RDF.type, PROV.Activity))
    out.add((activity, RDFS.label, Literal("Wikidata enrichment: exact label + expected type + parent check", lang="en")))
    out.add((activity, PROV.used, api))
    out.add((activity, PROV.wasAssociatedWith, config.PIPELINE_AGENT))
    if started:
        out.add((activity, PROV.startedAtTime, Literal(started, datatype=XSD.dateTime)))
        out.add((linkset, PROV.generatedAtTime, Literal(datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                                                        datatype=XSD.dateTime)))
    out.add((api, RDF.type, PROV.Entity))
    out.add((api, RDFS.label, Literal("Wikidata API (wbsearchentities, wbgetentities)", lang="en")))


def run(accept_reviewed: bool = False) -> dict:
    started = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    config.EXTERNAL_DIR.mkdir(parents=True, exist_ok=True)
    kg = Graph().parse(config.KG_FILE, format="turtle")
    out = Graph()
    config.bind_prefixes(out)
    out.add((SCHEMA.description, RDF.type, URIRef("http://www.w3.org/2002/07/owl#AnnotationProperty")))
    out.add((SCHEMA.latitude, RDF.type, URIRef("http://www.w3.org/2002/07/owl#AnnotationProperty")))
    out.add((SCHEMA.longitude, RDF.type, URIRef("http://www.w3.org/2002/07/owl#AnnotationProperty")))

    reviewed = {}
    if accept_reviewed and REVIEW_FILE.exists():
        with REVIEW_FILE.open(encoding="utf-8-sig") as handle:
            reviewed = {r["entity"]: r["qid"] for r in csv.DictReader(handle) if r.get("accept", "").lower() == "yes"}

    accepted, review_rows = 0, []
    matched: dict[URIRef, str] = {}
    with client() as http:
        for node, label, cls in targets():
            has_ar = any(l.language == "ar" for l in kg.objects(node, RDFS.label))
            if str(node) in reviewed:
                add_item(out, has_ar, node, reviewed[str(node)], fetch(http, reviewed[str(node)]))
                matched[node] = reviewed[str(node)]
                accepted += 1
                continue
            parent = next(iter(kg.objects(node, NC.locatedIn)), None)
            candidates = [c for c in search(http, label) if c.get("label", "").lower() == label.lower()]
            decided = False
            for cand in candidates:
                entity = fetch(http, cand["id"])
                types = claim_ids(entity, "P31")
                context = claim_ids(entity, "P17") | claim_ids(entity, "P30") | claim_ids(entity, "P131")
                parent_ok = parent not in matched or matched[parent] in context
                if types & EXPECTED_TYPES[cls] and parent_ok:
                    add_item(out, has_ar, node, cand["id"], entity)
                    matched[node] = cand["id"]
                    accepted += 1
                    decided = True
                    break
                time.sleep(0.2)
            if not decided:
                for cand in candidates[:3] or [{"id": "", "description": "no exact-label match"}]:
                    review_rows.append({"entity": str(node), "label": label, "class": cls, "qid": cand["id"],
                                        "description": cand.get("description", ""), "accept": ""})
            time.sleep(0.2)

    add_provenance(out, started, accepted)
    out.serialize(config.WIKIDATA_FILE, format="turtle", encoding="utf-8")
    with REVIEW_FILE.open("w", newline="", encoding="utf-8-sig") as handle:
        writer = csv.DictWriter(handle, fieldnames=["entity", "label", "class", "qid", "description", "accept"])
        writer.writeheader()
        writer.writerows(review_rows)
    return {"accepted": accepted, "needs_review": len({r["entity"] for r in review_rows}),
            "triples_written": len(out), "output": str(config.WIKIDATA_FILE), "review_file": str(REVIEW_FILE)}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--accept-reviewed", action="store_true", help="also add rows marked accept=yes in the review CSV")
    args = parser.parse_args()
    print(run(args.accept_reviewed))


if __name__ == "__main__":
    main()
