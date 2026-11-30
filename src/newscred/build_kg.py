"""Build the NewsCred knowledge graph (ABox) from structured inputs.

Pipeline:  data/raw/*.csv + claimreview_feed.json
             → clean + validate each record (cleaning.py, logged)
             → RDF triples with stable, readable IRIs (res:<kind>/<slug>)
             → governed trust metrics computed with SPARQL (metrics.py)
             → data/newscred-kg.ttl, ontology/newscred-full.ttl/.owl, data/build-report.json
"""

from __future__ import annotations

import json
from pathlib import Path

import pandas as pd
from rdflib import BNode, Graph, Literal, URIRef
from rdflib.namespace import DCTERMS, OWL, PROV, RDF, RDFS, XSD

from . import config
from .cleaning import (
    BIAS, CleaningLog, clean_text, is_http_url, is_slug, normalize_verdict, parse_datetime, split_list, to_bool,
)
from .config import NC, RES
from .metrics import add_trust_metrics

ENTITY_KINDS = {"Location": "location", "Organization": "organization", "Person": "person"}
SOURCE_TYPES = {"NewsAgency", "Blog", "SocialMediaPlatform"}
ARTICLE_TYPES = {"NewsReport", "OpinionArticle"}


def iri(kind: str, slug: str) -> URIRef:
    return RES[f"{kind}/{slug}"]


def read_csv(name: str) -> pd.DataFrame:
    frame = pd.read_csv(config.RAW_DIR / name, dtype=str, keep_default_na=False)
    return frame.map(clean_text)


class KGBuilder:
    def __init__(self) -> None:
        self.g = Graph()
        config.bind_prefixes(self.g)
        self.log = CleaningLog()
        self.known: dict[str, set[str]] = {}

    # ---------------------------------------------------------------- helpers
    def individual(self, node: URIRef, cls: URIRef, label: str, record_id: str, table: str,
                   synthetic: bool = True, lang: str = "en") -> None:
        g = self.g
        g.add((node, RDF.type, OWL.NamedIndividual))
        g.add((node, RDF.type, cls))
        g.add((node, RDFS.label, Literal(label, lang=lang)))
        g.add((node, NC.sourceRecordID, Literal(f"{table}:{record_id}")))
        g.add((node, NC.isSynthetic, Literal(synthetic)))
        if synthetic:
            g.add((node, NC.wasDerivedFromDataset, config.DATASET_IRI))
        self.known.setdefault(table, set()).add(record_id)

    def exists(self, table: str, record_id: str) -> bool:
        return record_id in self.known.get(table, set())

    def unique_ids(self, frame: pd.DataFrame, table: str) -> pd.DataFrame:
        bad = frame[~frame["id"].map(is_slug)]
        for rid in bad["id"]:
            self.log.reject(table, rid or "<empty>", "id is not a lowercase slug")
        frame = frame[frame["id"].map(is_slug)]
        dupes = frame[frame["id"].duplicated()]
        for rid in dupes["id"]:
            self.log.reject(table, rid, "duplicate id (first occurrence kept)")
        return frame.drop_duplicates("id")

    # ---------------------------------------------------------------- tables
    def add_dataset(self) -> None:
        d = config.DATASET_IRI
        self.g.add((d, RDF.type, OWL.NamedIndividual))
        self.g.add((d, RDF.type, PROV.Entity))
        self.g.add((d, RDFS.label, Literal("NewsCred synthetic prototype dataset v1", lang="en")))
        self.g.add((d, DCTERMS.description, Literal(
            "Hand-curated synthetic news records for the ISM 601 prototype. Sources, authors, articles, claims and "
            "fact-check reports are fictional and use example.org URLs; locations and organisations are real-world "
            "entities mentioned neutrally.", lang="en")))
        self.g.add((d, NC.isSynthetic, Literal(True)))

    def add_topics(self) -> None:
        frame = self.unique_ids(read_csv("topics.csv"), "topics")
        for row in frame.itertuples():
            node = iri("topic", row.id)
            self.individual(node, NC.Topic, row.label_en, row.id, "topics", synthetic=False)
            self.g.add((node, config.SKOS.prefLabel, Literal(row.label_en, lang="en")))
            if row.label_ar:
                self.g.add((node, RDFS.label, Literal(row.label_ar, lang="ar")))
                self.g.add((node, config.SKOS.prefLabel, Literal(row.label_ar, lang="ar")))
            self.log.accept("topics")
        for row in frame.itertuples():
            for parent in split_list(row.broader):
                if self.exists("topics", parent):
                    self.g.add((iri("topic", row.id), NC.subTopicOf, iri("topic", parent)))
                else:
                    self.log.fix("topics", row.id, f"unknown broader topic '{parent}' dropped")
            for other in split_list(row.related):
                if self.exists("topics", other) and other != row.id:
                    self.g.add((iri("topic", row.id), NC.relatedTopic, iri("topic", other)))

    def add_entities(self) -> None:
        frame = self.unique_ids(read_csv("entities.csv"), "entities")
        for row in frame.itertuples():
            kind = ENTITY_KINDS.get(row.type)
            if not kind:
                self.log.reject("entities", row.id, f"unknown entity type '{row.type}'")
                continue
            self.individual(iri(kind, row.id), NC[row.type], row.label, row.id, "entities",
                            synthetic=not to_bool(row.is_real_world))
            self.log.accept("entities")
        self.entity_kind = {r.id: ENTITY_KINDS[r.type] for r in frame.itertuples() if r.type in ENTITY_KINDS}
        for row in frame.itertuples():
            parent = row.located_in
            if parent and self.entity_kind.get(parent) == "location" and row.type == "Location":
                self.g.add((iri("location", row.id), NC.locatedIn, iri("location", parent)))

    def entity_iri(self, slug: str) -> URIRef | None:
        kind = self.entity_kind.get(slug)
        return iri(kind, slug) if kind else None

    def add_sources(self) -> None:
        frame = self.unique_ids(read_csv("sources.csv"), "sources")
        for row in frame.itertuples():
            if row.type not in SOURCE_TYPES:
                self.log.reject("sources", row.id, f"unknown source type '{row.type}'")
                continue
            node = iri("source", row.id)
            self.individual(node, NC[row.type], row.name, row.id, "sources")
            if is_http_url(row.homepage):
                self.g.add((node, NC.homepage, Literal(row.homepage, datatype=XSD.anyURI)))
            if row.based_in:
                if self.entity_kind.get(row.based_in) == "location":
                    self.g.add((node, NC.basedIn, iri("location", row.based_in)))
                else:
                    self.log.fix("sources", row.id, f"unknown location '{row.based_in}' dropped")
            if row.bias_rating:
                if row.bias_rating in BIAS:
                    self.g.add((node, NC.hasBiasRating, NC[f"Bias_{row.bias_rating}"]))
                    if row.bias_rated_by:
                        self.g.add((node, config.SKOS.note, Literal(f"Bias rating source: {row.bias_rated_by}", lang="en")))
                else:
                    self.log.fix("sources", row.id, f"invalid bias rating '{row.bias_rating}' dropped")
            self.log.accept("sources")

    def add_authors(self) -> None:
        frame = self.unique_ids(read_csv("authors.csv"), "authors")
        for row in frame.itertuples():
            node = iri("author", row.id)
            self.individual(node, NC.Author, row.name, row.id, "authors")
            if self.exists("sources", row.affiliated_with):
                self.g.add((node, NC.affiliatedWith, iri("source", row.affiliated_with)))
            self.log.accept("authors")

    def add_factcheckers(self) -> None:
        frame = self.unique_ids(read_csv("factcheckers.csv"), "factcheckers")
        self.factchecker_by_name = {}
        for row in frame.itertuples():
            node = iri("factchecker", row.id)
            self.individual(node, NC.FactChecker, row.name, row.id, "factcheckers")
            if is_http_url(row.homepage):
                self.g.add((node, NC.homepage, Literal(row.homepage, datatype=XSD.anyURI)))
            self.factchecker_by_name[row.name.lower()] = row.id
            self.log.accept("factcheckers")

    def add_articles(self) -> None:
        frame = self.unique_ids(read_csv("articles.csv"), "articles")
        for row in frame.itertuples():
            published = parse_datetime(row.published)
            problems = []
            if row.type not in ARTICLE_TYPES:
                problems.append(f"unknown article type '{row.type}'")
            if not self.exists("sources", row.source):
                problems.append(f"unknown source '{row.source}'")
            if published is None:
                problems.append(f"invalid date '{row.published}'")
            topics = [t for t in split_list(row.topics) if self.exists("topics", t)]
            if not topics:
                problems.append("no valid topic (ontology requires reportsOn min 1)")
            if problems:
                self.log.reject("articles", row.id, "; ".join(problems))
                continue
            node = iri("article", row.id)
            self.individual(node, NC[row.type], row.headline, row.id, "articles")
            g = self.g
            g.add((node, NC.headline, Literal(row.headline)))
            g.add((node, NC.publishedBy, iri("source", row.source)))
            g.add((node, NC.publicationDate, Literal(published.strftime("%Y-%m-%dT%H:%M:%SZ"), datatype=XSD.dateTime)))
            g.add((node, NC.articleURL, Literal(f"https://{row.source}.example.org/articles/{row.id}", datatype=XSD.anyURI)))
            g.add((node, NC.inLanguage, Literal(row.language or "en", datatype=XSD.language)))
            if self.exists("authors", row.author):
                g.add((node, NC.writtenBy, iri("author", row.author)))
            for topic in topics:
                g.add((node, NC.reportsOn, iri("topic", topic)))
            for slug in split_list(row.mentions):
                entity = self.entity_iri(slug)
                if entity is not None:
                    g.add((node, NC.mentions, entity))
                else:
                    self.log.fix("articles", row.id, f"unknown mentioned entity '{slug}' dropped")
            self.log.accept("articles")

    def add_claims(self) -> None:
        frame = self.unique_ids(read_csv("claims.csv"), "claims")
        for row in frame.itertuples():
            if not self.exists("articles", row.article) or not row.text:
                self.log.reject("claims", row.id, "missing article or claim text")
                continue
            node = iri("claim", row.id)
            self.individual(node, NC.Claim, row.text, row.id, "claims")
            self.g.add((node, NC.claimText, Literal(row.text)))
            self.g.add((iri("article", row.article), NC.makesClaim, node))
            if row.about:
                entity = self.entity_iri(row.about)
                if entity is not None:
                    self.g.add((node, NC.claimAbout, entity))
            self.log.accept("claims")

    def add_report(self, rid: str, claim: str, checker: str, reported: str, normalized: str | None,
                   date_value: str, url: str, reviewed_text: str, table: str) -> None:
        verdict = normalize_verdict(reported, normalized)
        reviewed = parse_datetime(date_value)
        problems = []
        if not self.exists("claims", claim):
            problems.append(f"claim '{claim}' not in graph")
        if not self.exists("factcheckers", checker):
            problems.append(f"unknown fact-checker '{checker}'")
        if verdict is None:
            problems.append(f"cannot normalise verdict '{reported}'")
        if reviewed is None:
            problems.append(f"invalid review date '{date_value}'")
        if not is_http_url(url):
            problems.append(f"invalid review URL '{url}'")
        if problems:
            self.log.reject(table, rid, "; ".join(problems))
            return
        node = iri("factcheck", rid)
        self.individual(node, NC.FactCheckReport, f"Fact-check {rid}: {reported}", rid, "factchecks")
        g = self.g
        g.add((iri("claim", claim), NC.hasFactCheck, node))
        g.add((node, NC.issuedBy, iri("factchecker", checker)))
        g.add((node, NC.reportedVerdict, Literal(reported)))
        g.add((node, NC.hasNormalizedVerdict, NC[f"Verdict_{verdict}"]))
        g.add((node, NC.reviewDate, Literal(reviewed.strftime("%Y-%m-%dT%H:%M:%SZ"), datatype=XSD.dateTime)))
        g.add((node, NC.reviewURL, Literal(url, datatype=XSD.anyURI)))
        if reviewed_text:
            g.add((node, NC.reviewedClaimText, Literal(reviewed_text)))
        self.log.accept(table)

    def add_factchecks_csv(self) -> None:
        frame = self.unique_ids(read_csv("factchecks.csv"), "factchecks")
        for row in frame.itertuples():
            self.add_report(row.id, row.claim, row.factchecker, row.reported_verdict, row.normalized_verdict,
                            row.review_date, row.url, row.reviewed_claim_text, "factchecks")

    def add_claimreview_feed(self, path: Path | None = None) -> None:
        """Convert schema.org ClaimReview JSON-LD records (second structured input format)."""
        path = path or config.RAW_DIR / "claimreview_feed.json"
        if not path.exists():
            return
        items = json.loads(path.read_text(encoding="utf-8")).get("@graph", [])
        seen = set()
        for item in items:
            rid = clean_text(item.get("identifier"))
            if not is_slug(rid):
                self.log.reject("claimreview_feed", rid or "<empty>", "missing or invalid identifier")
                continue
            if rid in seen or self.exists("factchecks", rid):
                self.log.reject("claimreview_feed", rid, "duplicate review (first occurrence kept)")
                continue
            seen.add(rid)
            original = item.get("claimReviewed", "")
            if original != clean_text(original):
                self.log.fix("claimreview_feed", rid, "whitespace normalised in claimReviewed")
            checker_name = clean_text(item.get("author", {}).get("name")).lower()
            self.add_report(
                rid=rid,
                claim=clean_text(item.get("itemReviewed", {}).get("identifier")),
                checker=self.factchecker_by_name.get(checker_name, checker_name or "<none>"),
                reported=clean_text(item.get("reviewRating", {}).get("alternateName")),
                normalized=None,
                date_value=item.get("datePublished", ""),
                url=clean_text(item.get("url")),
                reviewed_text=clean_text(original),
                table="claimreview_feed",
            )

    def add_users(self) -> None:
        frame = self.unique_ids(read_csv("users.csv"), "users")
        for row in frame.itertuples():
            interests = [t for t in split_list(row.interests) if self.exists("topics", t)]
            if not interests:
                self.log.reject("users", row.id, "profile needs at least one valid topic interest")
                continue
            node = iri("user", row.id)
            self.individual(node, NC.UserProfile, row.name, row.id, "users")
            for topic in interests:
                self.g.add((node, NC.userInterest, iri("topic", topic)))
            for article in split_list(row.has_read):
                if self.exists("articles", article):
                    self.g.add((node, NC.hasRead, iri("article", article)))
            self.g.add((node, NC.inLanguage, Literal(row.language or "en", datatype=XSD.language)))
            self.log.accept("users")

    # ---------------------------------------------------------------- run
    def build(self) -> Graph:
        self.add_dataset()
        self.add_topics()
        self.add_entities()
        self.add_sources()
        self.add_authors()
        self.add_factcheckers()
        self.add_articles()
        self.add_claims()
        self.add_factchecks_csv()
        self.add_claimreview_feed()
        self.add_users()
        tbox = load_ontology()
        add_trust_metrics(self.g, tbox)
        return self.g


def load_ontology() -> Graph:
    g = Graph()
    g.parse(config.ONTOLOGY_FILE, format="turtle")
    return g


def write_full_ontology(abox: Graph) -> Graph:
    """TBox + ABox (+ reviewed Wikidata links if present) in one file that Protégé can open directly."""
    full = load_ontology()
    for triple in abox:
        full.add(triple)
    if config.WIKIDATA_FILE.exists():
        full.parse(config.WIKIDATA_FILE, format="turtle")
    config.bind_prefixes(full)
    full.serialize(config.FULL_TTL, format="turtle", encoding="utf-8")
    full.serialize(config.FULL_OWL, format="xml", encoding="utf-8")
    return full


def run() -> dict:
    builder = KGBuilder()
    abox = builder.build()
    config.DATA_DIR.mkdir(parents=True, exist_ok=True)
    abox.serialize(config.KG_FILE, format="turtle", encoding="utf-8")
    full = write_full_ontology(abox)
    individuals = {s for s in abox.subjects(RDF.type, OWL.NamedIndividual)}
    report = {
        "kg_file": str(config.KG_FILE.relative_to(config.ROOT)),
        "abox_triples": len(abox),
        "tbox_triples": len(load_ontology()),
        "full_ontology_triples": len(full),
        "individuals": len(individuals),
        "blank_nodes_in_abox": sum(1 for s, _, _ in abox if isinstance(s, BNode)),
        "cleaning": builder.log.as_dict(),
    }
    config.BUILD_REPORT.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    return report


if __name__ == "__main__":
    print(json.dumps(run(), indent=2, ensure_ascii=False))
