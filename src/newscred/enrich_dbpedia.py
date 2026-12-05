"""Link NewsCred's real-world entities to DBpedia and import a few facts about them (Linked Open Data).

Identity is triangulated, not guessed from a label:
  1. take every individual that the Wikidata step already matched (nc:wikidataMatch in data/external/wikidata-links.ttl)
  2. ask DBpedia's SPARQL endpoint which DBpedia resource declares  owl:sameAs  that same Wikidata item
  3. auto-accept the non-redirect DBpedia resource that answers, if it is the only one; when several answer, accept the
     one whose resource name equals the NewsCred label exactly. DBpedia's own owl:sameAs links are noisy: for Wikidata's
     Alexandria (Q87, Egypt) it also returns Alexandria,_Virginia, and for London (Q84) it also returns London_Wall.
     Anything still ambiguous, or already used by another NewsCred individual, goes to the review CSV.
  4. write   res:x owl:sameAs dbr:X   plus   dbr:X owl:sameAs wd:Q…   (the cross-link exactly as DBpedia publishes it)
Two independent knowledge graphs (Wikidata and DBpedia) must agree before owl:sameAs is asserted, which is why this step
may use owl:sameAs while the Wikidata step alone only records an annotation.

Imported facts (only on the dbr: resource; the reasoner carries them over through owl:sameAs):
  rdf:type dbo:*   rdfs:label @en   rdfs:comment @en/@ar (short abstract, when DBpedia has one)   dbo:country
  dbo:populationTotal   foaf:isPrimaryTopicOf (Wikipedia page)
DBpedia is extracted automatically from Wikipedia infoboxes and has its own errors, so facts are screened first and
every rejected value is written to data/external/dbpedia-conflicts.csv instead of the graph:
  - a DBpedia type that contradicts the NewsCred class (DBpedia types the European Union and the African Union as
    dbo:Country; NewsCred models them as nc:Organization, so the type is not imported)
  - an implausible population (DBpedia gives Africa a populationTotal of 2)
  - Arabic labels (DBpedia merges labels of other resources, e.g. Alexandria, Virginia into Alexandria; Arabic labels
    come from Wikidata instead)
Real-world entities with no Wikidata match are looked up by exact name (dbr:<Label_with_underscores>) and DBpedia
class, and only written to
data/external/dbpedia-review.csv. Mark accept = yes there and run  python -m newscred enrich-dbpedia --accept-reviewed.

Every run is recorded with W3C PROV-O (linkset entity, linking activity, endpoint used, time, software agent).

Offline fallback: data/external/dbpedia-links.ttl is shipped with the project. If DBpedia cannot be reached, this
command keeps that file unchanged and exits with code 1; the rest of the pipeline keeps using the cached links.

Needs internet access to dbpedia.org. Run: python -m newscred enrich-dbpedia
"""

from __future__ import annotations

import argparse
import csv
import sys
from urllib.parse import quote, unquote
from collections import defaultdict
from datetime import datetime, timezone

import httpx
from rdflib import Graph, Literal, URIRef
from rdflib.namespace import OWL, PROV, RDF, RDFS, XSD

from . import config
from .config import DBO, DBR, FOAF, NC, RES
from .enrich_wikidata import client

ENDPOINT = "https://dbpedia.org/sparql"
REVIEW_FILE = config.EXTERNAL_DIR / "dbpedia-review.csv"
CONFLICTS_FILE = config.EXTERNAL_DIR / "dbpedia-conflicts.csv"
# DBpedia ontology classes compatible with each NewsCred class (the dbo: superclasses of what we expect).
ALLOWED_TYPES = {
    "Location": {"Place", "Location", "PopulatedPlace", "Settlement", "City", "Town", "Country", "Continent", "Region"},
    "Organization": {"Agent", "Organisation", "GovernmentAgency", "InternationalOrganisation", "Company"},
    "Person": {"Agent", "Person"},
}
MIN_PLAUSIBLE_POPULATION = 1000
LINKSET = RES["linkset/dbpedia"]
ACTIVITY = RES["activity/dbpedia-linking"]
DBPEDIA_CLASS = {"Location": "dbo:Place", "Organization": "dbo:Organisation", "Person": "dbo:Person"}
IMPORTED = {str(RDF.type), str(RDFS.label), str(RDFS.comment), str(DBO.country), str(DBO.populationTotal),
            str(FOAF.isPrimaryTopicOf)}
LANGS = {"en", "ar"}
PREFIXES = """PREFIX rdf: <http://www.w3.org/1999/02/22-rdf-syntax-ns#>
PREFIX owl: <http://www.w3.org/2002/07/owl#>
PREFIX rdfs: <http://www.w3.org/2000/01/rdf-schema#>
PREFIX dbo: <http://dbpedia.org/ontology/>
"""


def sparql(http: httpx.Client, query: str) -> list[dict]:
    response = http.get(ENDPOINT, params={"query": PREFIXES + query, "format": "application/sparql-results+json"},
                        headers={"Accept": "application/sparql-results+json"})
    response.raise_for_status()
    return response.json()["results"]["bindings"]


def to_term(binding: dict):
    """SPARQL JSON result term → RDFLib term (Virtuoso also returns the legacy 'typed-literal')."""
    if binding["type"] == "uri":
        return URIRef(binding["value"])
    if "xml:lang" in binding:
        return Literal(binding["value"], lang=binding["xml:lang"])
    if "datatype" in binding:
        return Literal(binding["value"], datatype=URIRef(binding["datatype"]))
    return Literal(binding["value"])


def targets() -> tuple[list[tuple[URIRef, str, str, URIRef]], list[tuple[URIRef, str, str]]]:
    """(matched: node, label, class, Wikidata IRI) and (unmatched real-world entities: node, label, class)."""
    kg = Graph().parse(config.KG_FILE, format="turtle")
    wikidata = Graph()
    if config.WIKIDATA_FILE.exists():
        wikidata.parse(config.WIKIDATA_FILE, format="turtle")
    matched, unmatched = [], []
    for cls in ("Location", "Organization", "Person"):
        for node in sorted(kg.subjects(RDF.type, NC[cls])):
            if (node, NC.isSynthetic, Literal(False)) not in kg:
                continue
            label = next((str(l) for l in kg.objects(node, RDFS.label) if l.language == "en"), None)
            if not label:
                continue
            item = next(iter(wikidata.objects(node, NC.wikidataMatch)), None)
            if item is not None:
                matched.append((node, label, cls, item))
            else:
                unmatched.append((node, label, cls))
    return matched, unmatched


def resources_for(http: httpx.Client, items: list[URIRef]) -> dict[URIRef, set[URIRef]]:
    values = " ".join(f"<{i}>" for i in items)
    rows = sparql(http, f"""
        SELECT DISTINCT ?wd ?r WHERE {{
          VALUES ?wd {{ {values} }}
          ?r owl:sameAs ?wd .
          FILTER (STRSTARTS(STR(?r), "{DBR}"))
          FILTER NOT EXISTS {{ ?r dbo:wikiPageRedirects ?target }}
        }}""")
    found: dict[URIRef, set[URIRef]] = defaultdict(set)
    for row in rows:
        found[URIRef(row["wd"]["value"])].add(URIRef(row["r"]["value"]))
    return found


def facts_for(http: httpx.Client, resources: list[URIRef]) -> list[tuple]:
    values = " ".join(f"<{r}>" for r in resources)
    rows = sparql(http, f"""
        SELECT ?r ?p ?o WHERE {{
          VALUES ?r {{ {values} }}
          ?r ?p ?o .
          FILTER (?p IN (rdf:type, rdfs:label, rdfs:comment, dbo:country, dbo:populationTotal,
                         <http://xmlns.com/foaf/0.1/isPrimaryTopicOf>))
          FILTER (!isLiteral(?o) || lang(?o) = "" || lang(?o) IN ("en", "ar"))
          FILTER (?p != rdf:type || STRSTARTS(STR(?o), "http://dbpedia.org/ontology/"))
        }}""")
    triples = []
    for row in rows:
        s, p, o = URIRef(row["r"]["value"]), URIRef(row["p"]["value"]), to_term(row["o"])
        if str(p) not in IMPORTED:
            continue
        if p == RDF.type and not str(o).startswith(str(DBO)):
            continue  # keep the DBpedia ontology types only (no yago:, wikidata:, umbel: classes)
        if isinstance(o, Literal) and o.language and o.language not in LANGS:
            continue
        if p in (RDFS.label, RDFS.comment) and isinstance(o, Literal) and not o.language:
            continue
        triples.append((s, p, o))
    return triples


def pick(candidates: list[URIRef], label: str) -> URIRef | None:
    """The only candidate, else the single candidate whose resource name is the label (Alexandria, not Alexandria,_Virginia)."""
    if len(candidates) == 1:
        return candidates[0]
    exact = [c for c in candidates if unquote(str(c)[len(str(DBR)):]).replace("_", " ").casefold() == label.casefold()]
    return exact[0] if len(exact) == 1 else None


def label_candidates(http: httpx.Client, label: str, cls: str) -> list[str]:
    """DBpedia resource named exactly like the label (dbr:New_York_City), if it exists, is not a redirect and has the
    expected DBpedia class. A lookup by IRI is fast on the public endpoint; a full-text label search is not."""
    candidate = DBR[quote(label.replace(" ", "_"), safe="_(),'-.")]
    rows = sparql(http, f"""
        SELECT ?r WHERE {{
          VALUES ?r {{ <{candidate}> }}
          ?r a {DBPEDIA_CLASS[cls]} .
          FILTER NOT EXISTS {{ ?r dbo:wikiPageRedirects ?target }}
        }} LIMIT 1""")
    return [row["r"]["value"] for row in rows]


def screen(triples: list[tuple], class_of: dict[URIRef, str]) -> tuple[list[tuple], list[dict]]:
    """Keep DBpedia facts that fit the NewsCred model; return the rest as documented conflicts."""
    kept, conflicts = [], []
    for s, p, o in triples:
        cls = class_of.get(s)
        reason = None
        if p == RDF.type and str(o)[len(str(DBO)):] not in ALLOWED_TYPES.get(cls, set()):
            reason = f"DBpedia type contradicts nc:{cls}"
        elif p == DBO.populationTotal and not (isinstance(o.toPython(), int) and o.toPython() >= MIN_PLAUSIBLE_POPULATION):
            reason = f"implausible population (< {MIN_PLAUSIBLE_POPULATION})"
        elif p == RDFS.label and o.language != "en":
            reason = "non-English DBpedia label skipped (Arabic labels come from Wikidata)"
        if reason is None:
            kept.append((s, p, o))
        elif p != RDFS.label:   # labels are skipped by policy, not reported as data errors
            conflicts.append({"dbpedia": str(s), "class": cls, "property": str(p), "value": str(o), "reason": reason})
    return kept, conflicts


def reviewed_links() -> dict[str, str]:
    if not REVIEW_FILE.exists():
        return {}
    with REVIEW_FILE.open(encoding="utf-8-sig") as handle:
        return {r["entity"]: r["dbpedia"] for r in csv.DictReader(handle)
                if r.get("accept", "").strip().lower() == "yes" and r.get("dbpedia")}


def add_provenance(out: Graph, started: str, links: int) -> None:
    endpoint = URIRef(ENDPOINT)
    out.add((LINKSET, RDF.type, PROV.Entity))
    out.add((LINKSET, RDFS.label, Literal(f"NewsCred → DBpedia owl:sameAs links ({links})", lang="en")))
    out.add((LINKSET, PROV.wasGeneratedBy, ACTIVITY))
    out.add((LINKSET, PROV.wasDerivedFrom, endpoint))
    out.add((LINKSET, PROV.generatedAtTime, Literal(datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                                                    datatype=XSD.dateTime)))
    out.add((ACTIVITY, RDF.type, PROV.Activity))
    out.add((ACTIVITY, RDFS.label, Literal("DBpedia linking: Wikidata item → DBpedia resource (owl:sameAs)", lang="en")))
    out.add((ACTIVITY, PROV.startedAtTime, Literal(started, datatype=XSD.dateTime)))
    out.add((ACTIVITY, PROV.used, endpoint))
    out.add((ACTIVITY, PROV.used, RES["linkset/wikidata"]))
    out.add((ACTIVITY, PROV.wasAssociatedWith, config.PIPELINE_AGENT))
    out.add((endpoint, RDF.type, PROV.Entity))
    out.add((endpoint, RDFS.label, Literal("DBpedia public SPARQL endpoint", lang="en")))


def run(accept_reviewed: bool = False) -> dict:
    if not config.KG_FILE.exists():
        raise SystemExit("Run `python -m newscred build` first: data/newscred-kg.ttl is missing.")
    started = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    matched, unmatched = targets()
    if not matched and not unmatched:
        raise SystemExit("No real-world entities to link.")
    reviewed = reviewed_links() if accept_reviewed else {}

    out = Graph()
    config.bind_prefixes(out)
    review_rows: list[dict] = []
    used: dict[URIRef, URIRef] = {}          # dbr resource → NewsCred individual (one-to-one)
    class_of: dict[URIRef, str] = {node: cls for node, _, cls, _ in matched} | {node: cls for node, _, cls in unmatched}
    conflicts: list[dict] = []

    def accept_reviewed_row(node: URIRef, label: str, cls: str, item: str) -> None:
        dbr = URIRef(reviewed[str(node)])
        if dbr in used:
            return
        used[dbr] = node
        out.add((node, OWL.sameAs, dbr))
        review_rows.append({"entity": str(node), "label": label, "class": cls, "wikidata": item, "dbpedia": str(dbr),
                            "reason": "accepted by hand", "accept": "yes"})

    with client() as http:
        found = resources_for(http, [item for *_, item in matched]) if matched else {}
        for node, label, cls, item in matched:
            if str(node) in reviewed:
                accept_reviewed_row(node, label, cls, str(item))
                continue
            candidates = sorted(found.get(item, set()))
            chosen = pick(candidates, label)
            if chosen is not None and chosen not in used:
                used[chosen] = node
                out.add((node, OWL.sameAs, chosen))
                out.add((chosen, OWL.sameAs, item))
                continue
            reason = "no DBpedia resource declares owl:sameAs this Wikidata item" if not candidates else \
                "several DBpedia resources and none named exactly like the label, or already linked to another individual"
            for cand in candidates[:3] or [""]:
                review_rows.append({"entity": str(node), "label": label, "class": cls, "wikidata": str(item),
                                    "dbpedia": str(cand), "reason": reason, "accept": ""})
        for node, label, cls in unmatched:
            if str(node) in reviewed:
                accept_reviewed_row(node, label, cls, "")
                continue
            candidates = label_candidates(http, label, cls)
            for cand in candidates or [""]:
                review_rows.append({"entity": str(node), "label": label, "class": cls, "wikidata": "",
                                    "dbpedia": cand, "reason": "no Wikidata match: exact-label candidate, check by hand"
                                    if cand else "no exact-label DBpedia resource of the expected class",
                                    "accept": ""})
        if used:
            kept, conflicts = screen(facts_for(http, sorted(used)), {dbr: class_of[node] for dbr, node in used.items()})
            for triple in kept:
                out.add(triple)

    add_provenance(out, started, len(used))
    config.EXTERNAL_DIR.mkdir(parents=True, exist_ok=True)
    out.serialize(config.DBPEDIA_FILE, format="turtle", encoding="utf-8")
    with REVIEW_FILE.open("w", newline="", encoding="utf-8-sig") as handle:
        writer = csv.DictWriter(handle, fieldnames=["entity", "label", "class", "wikidata", "dbpedia", "reason", "accept"])
        writer.writeheader()
        writer.writerows(review_rows)
    with CONFLICTS_FILE.open("w", newline="", encoding="utf-8-sig") as handle:
        writer = csv.DictWriter(handle, fieldnames=["dbpedia", "class", "property", "value", "reason"])
        writer.writeheader()
        writer.writerows(sorted(conflicts, key=lambda r: (r["dbpedia"], r["property"], r["value"])))
    pending = {r["entity"] for r in review_rows if r["accept"] != "yes"}
    return {"linked": len(used), "rejected_dbpedia_values": len(conflicts), "needs_review": len(pending),
            "triples_written": len(out), "output": str(config.DBPEDIA_FILE), "review_file": str(REVIEW_FILE),
            "conflicts_file": str(CONFLICTS_FILE)}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--accept-reviewed", action="store_true",
                        help="also link rows marked accept=yes in data/external/dbpedia-review.csv")
    args = parser.parse_args()
    try:
        print(run(args.accept_reviewed))
    except httpx.HTTPError as error:
        cached = config.DBPEDIA_FILE
        state = f"kept the cached {cached.relative_to(config.ROOT).as_posix()}" if cached.exists() else "no cached file exists"
        print(f"DBpedia could not be reached ({error.__class__.__name__}: {error}); {state}.", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
