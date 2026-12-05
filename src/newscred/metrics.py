"""Governed trust metrics, computed from the graph with SPARQL and written back with provenance.

Definitions (also stored in the ontology as nc:metricDefinition):
    claimScore(c)        = mean verdictScore over c's fact-check reports (Unproven reports are ignored)
    trustScore(s)        = (Σ claimScore + 1) / (n + 2)      over the n scored claims of source s
    topicTrustScore(s,t) = same formula restricted to articles of s that cover topic t or any sub-topic of t
Laplace smoothing keeps a source with no evidence at 0.5 ("unknown"), never at 0 or 1.
"""

from __future__ import annotations

from collections import defaultdict

from rdflib import Graph, Literal
from rdflib.namespace import OWL, PROV, RDF, RDFS, XSD

from . import config
from .config import NC, RES

CLAIM_SCORES = config.SPARQL_PREFIXES + """
SELECT ?source ?claim (AVG(?score) AS ?claimScore) WHERE {
  ?article nc:publishedBy ?source ;
           nc:makesClaim ?claim .
  ?claim nc:hasFactCheck ?report .
  ?report nc:hasNormalizedVerdict ?verdict .
  ?verdict nc:verdictScore ?score .
  FILTER (?verdict != nc:Verdict_Unproven)
}
GROUP BY ?source ?claim
"""

CLAIM_REPORTS = config.SPARQL_PREFIXES + """
SELECT ?claim ?report WHERE {
  ?claim nc:hasFactCheck ?report .
  ?report nc:hasNormalizedVerdict ?verdict .
  FILTER (?verdict != nc:Verdict_Unproven)
}
"""

CLAIM_TOPICS = config.SPARQL_PREFIXES + """
SELECT DISTINCT ?claim ?topic WHERE {
  ?article nc:makesClaim ?claim ;
           nc:reportsOn/nc:subTopicOf* ?topic .
}
"""

METRIC_ACTIVITY = RES["activity/trust-metric-v1"]


def smoothed(scores: list[float]) -> float:
    return round((sum(scores) + 1.0) / (len(scores) + 2.0), 3)


def add_trust_metrics(abox: Graph, tbox: Graph) -> dict:
    work = Graph()
    for triple in tbox:
        work.add(triple)
    for triple in abox:
        work.add(triple)

    claim_score: dict = {}
    claim_source: dict = {}
    for row in work.query(CLAIM_SCORES):
        claim_score[row.claim] = float(row.claimScore)
        claim_source[row.claim] = row.source

    claim_reports = defaultdict(set)   # the reports each claim score was computed from (PROV-O derivation)
    for row in work.query(CLAIM_REPORTS):
        claim_reports[row.claim].add(row.report)

    claim_topics = defaultdict(set)
    for row in work.query(CLAIM_TOPICS):
        claim_topics[row.claim].add(row.topic)

    by_source = defaultdict(list)
    by_source_topic = defaultdict(list)
    reports_by_source_topic = defaultdict(set)
    for claim, score in claim_score.items():
        source = claim_source[claim]
        by_source[source].append(score)
        for topic in claim_topics[claim]:
            by_source_topic[(source, topic)].append(score)
            reports_by_source_topic[(source, topic)] |= claim_reports[claim]

    activity = METRIC_ACTIVITY
    abox.add((activity, RDF.type, OWL.NamedIndividual))
    abox.add((activity, RDF.type, PROV.Activity))
    abox.add((activity, RDFS.label, Literal("Trust metric computation v1", lang="en")))
    abox.add((activity, RDFS.comment, Literal(
        "trustScore = (sum of claim verdict scores + 1) / (number of scored claims + 2); "
        "topic scores use only articles covering the topic or one of its sub-topics.", lang="en")))
    abox.add((activity, PROV.used, config.KG_DATASET_IRI))
    abox.add((activity, PROV.wasAssociatedWith, config.PIPELINE_AGENT))

    for source in set(abox.subjects(RDF.type, NC.NewsAgency)) | set(abox.subjects(RDF.type, NC.Blog)) | set(
            abox.subjects(RDF.type, NC.SocialMediaPlatform)):
        abox.add((source, NC.trustScore, Literal(smoothed(by_source.get(source, [])), datatype=XSD.float)))

    for (source, topic), scores in sorted(by_source_topic.items()):
        source_slug = str(source).rsplit("/", 1)[-1]
        topic_slug = str(topic).rsplit("/", 1)[-1]
        node = RES[f"assessment/{source_slug}--{topic_slug}"]
        abox.add((node, RDF.type, OWL.NamedIndividual))
        abox.add((node, RDF.type, NC.TrustAssessment))
        abox.add((node, RDFS.label, Literal(f"Trust of {source_slug} on {topic_slug}", lang="en")))
        abox.add((node, NC.assessesSource, source))
        abox.add((node, NC.assessesTopic, topic))
        abox.add((node, NC.topicTrustScore, Literal(smoothed(scores), datatype=XSD.float)))
        abox.add((node, NC.assessmentBasis, Literal(len(scores), datatype=XSD.nonNegativeInteger)))
        abox.add((node, PROV.wasGeneratedBy, activity))
        for report in sorted(reports_by_source_topic[(source, topic)]):
            abox.add((node, PROV.wasDerivedFrom, report))
        abox.add((node, NC.isSynthetic, Literal(True)))

    return {"scored_claims": len(claim_score), "assessments": len(by_source_topic)}
