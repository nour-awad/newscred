"""NewsCred reasoning agent.

The agent answers the brief's Option B use case: recommend articles to a user, attach a credibility score and a bias
indicator to each recommendation, and avoid sources that are low-trust for the requested topic. It never computes from
hidden state: every number is derived from graph queries, and each result carries the evidence (graph paths) behind it.

Credibility score (governed metric, range 0-1):
    credibility = 0.5 * T + 0.5 * E
    T = trust of the source for the matched topic(s): topicTrustScore if a TrustAssessment exists, else trustScore
    E = mean claim evidence over the article's claims:
          claim with fact-checks   → mean verdictScore of its non-Unproven reports
          claim without fact-check → 0.5 (unknown: absence of a report is not evidence of falsity)
        an article without claims has E = 0.5
    label: High ≥ 0.7 > Medium ≥ 0.4 > Low
Bias indicator: the source's BiasCategory label and its rater; "Unrated" when the graph has none.
"""

from __future__ import annotations

import argparse
import json
from dataclasses import asdict, dataclass, field

from . import config, store

NEUTRAL = 0.5


@dataclass
class ClaimEvidence:
    claim: str
    text: str
    status: str                 # supported | disputed | contested | inconclusive | unverified
    score: float
    reports: list[dict] = field(default_factory=list)


@dataclass
class Assessment:
    article: str
    headline: str
    source: str
    source_name: str
    source_trust: float
    topic_trust: float
    trust_basis: str
    evidence_score: float
    credibility: float
    credibility_label: str
    bias: str
    bias_note: str
    claims: list[ClaimEvidence]
    warnings: list[str]
    evidence_paths: list[str]


def label_for(score: float) -> str:
    return "High" if score >= config.HIGH_TRUST_THRESHOLD else "Medium" if score >= config.LOW_TRUST_THRESHOLD else "Low"


def short(iri: str) -> str:
    for prefix, ns in sorted(config.PREFIXES.items(), key=lambda kv: -len(str(kv[1]))):
        if iri.startswith(str(ns)):
            return f"{prefix}:{iri[len(str(ns)):]}"
    return iri


class NewsCredAgent:
    """Calls on the ontology through SPARQL; the knowledge graph is the agent's only source of facts."""

    def article_core(self, article: str) -> dict:
        rows = store.run(f"""
            SELECT ?headline ?source ?sourceName ?trust ?biasLabel ?biasNote WHERE {{
              <{article}> nc:headline ?headline ; nc:publishedBy ?source .
              ?source rdfs:label ?sourceName ; nc:trustScore ?trust .
              OPTIONAL {{ ?source nc:hasBiasRating/rdfs:label ?biasLabel . FILTER (lang(?biasLabel) = "en") }}
              OPTIONAL {{ ?source skos:note ?biasNote }}
            }}""").rows
        if not rows:
            raise KeyError(f"Unknown article {article}")
        return rows[0]

    def topic_trust(self, source: str, topics: list[str], overall: float) -> tuple[float, str]:
        """Minimum trust over the topics in question (conservative), with the basis used."""
        if not topics:
            return overall, "overall trustScore"
        values = " ".join(f"<{t}>" for t in topics)
        rows = store.run(f"""
            SELECT ?topic ?score ?n WHERE {{
              VALUES ?topic {{ {values} }}
              ?a nc:assessesSource <{source}> ; nc:assessesTopic ?topic ; nc:topicTrustScore ?score ;
                 nc:assessmentBasis ?n .
            }}""").rows
        scored = {r["topic"]: (float(r["score"]), int(r["n"])) for r in rows}
        lowest = None
        for topic in topics:
            score, basis = scored.get(topic, (overall, None))
            text = (f"topicTrustScore for {short(topic)} based on {basis} reviewed claim(s)" if basis is not None
                    else f"overall trustScore (no assessment for {short(topic)})")
            if lowest is None or score < lowest[0]:
                lowest = (score, text)
        return lowest

    def claim_evidence(self, article: str) -> list[ClaimEvidence]:
        rows = store.run(f"""
            SELECT ?claim ?text ?report ?verdict ?score ?checker ?url ?reported WHERE {{
              <{article}> nc:makesClaim ?claim . ?claim nc:claimText ?text .
              OPTIONAL {{
                ?claim nc:hasFactCheck ?report .
                ?report nc:hasNormalizedVerdict ?verdict ; nc:reviewURL ?url ; nc:reportedVerdict ?reported ;
                        nc:issuedBy/rdfs:label ?checker .
                OPTIONAL {{ ?verdict nc:verdictScore ?score }}
              }}
            }} ORDER BY ?claim ?report""").rows
        claims: dict[str, ClaimEvidence] = {}
        for r in rows:
            c = claims.setdefault(r["claim"], ClaimEvidence(r["claim"], r["text"], "unverified", NEUTRAL))
            if r["report"]:
                c.reports.append({"report": r["report"], "verdict": short(r["verdict"]), "reported": r["reported"],
                                  "checker": r["checker"], "url": r["url"],
                                  "score": float(r["score"]) if r["score"] else None})
        for c in claims.values():
            scores = [rep["score"] for rep in c.reports if rep["verdict"] != "nc:Verdict_Unproven"]
            if not c.reports:
                continue
            if not scores:
                c.status, c.score = "inconclusive", NEUTRAL
                continue
            c.score = round(sum(scores) / len(scores), 3)
            positive = any(s >= 0.75 for s in scores)
            negative = any(s <= 0.25 for s in scores)
            c.status = ("contested" if positive and negative else "supported" if positive else
                        "disputed" if negative else "inconclusive")
        return list(claims.values())

    def article_topics(self, article: str) -> list[str]:
        return [r["t"] for r in store.run(f"SELECT ?t WHERE {{ <{article}> nc:reportsOn ?t }}").rows]

    def assess_article(self, article: str, topics: list[str] | None = None) -> Assessment:
        article = str(store.expand(article))
        core = self.article_core(article)
        overall = float(core["trust"])
        topics = topics or self.article_topics(article)
        topic_trust, basis = self.topic_trust(core["source"], topics, overall)
        claims = self.claim_evidence(article)
        evidence = round(sum(c.score for c in claims) / len(claims), 3) if claims else NEUTRAL
        credibility = round(0.5 * topic_trust + 0.5 * evidence, 3)

        warnings = []
        for c in claims:
            if c.status == "disputed":
                checkers = ", ".join(sorted({r["checker"] for r in c.reports}))
                warnings.append(f"Disputed claim: \"{c.text}\" (rated by {checkers}).")
            elif c.status == "contested":
                warnings.append(f"Fact-checkers disagree on: \"{c.text}\".")
            elif c.status == "unverified":
                warnings.append(f"No fact-check found in the graph for: \"{c.text}\" (not evidence that it is false).")
        if topic_trust < config.LOW_TRUST_THRESHOLD:
            warnings.append(f"{core['sourceName']} is low-trust for this topic ({topic_trust}).")

        paths = [
            f"{short(article)} nc:publishedBy {short(core['source'])}",
            f"{short(core['source'])} nc:trustScore {overall}",
            f"trust used: {topic_trust} ({basis})",
        ]
        for c in claims:
            paths.append(f"{short(article)} nc:makesClaim {short(c.claim)}")
            for r in c.reports:
                paths.append(f"{short(c.claim)} nc:hasFactCheck {short(r['report'])} → {r['verdict']} ({r['url']})")

        return Assessment(
            article=article, headline=core["headline"], source=core["source"], source_name=core["sourceName"],
            source_trust=overall, topic_trust=topic_trust, trust_basis=basis, evidence_score=evidence,
            credibility=credibility, credibility_label=label_for(credibility),
            bias=core["biasLabel"] or "Unrated", bias_note=core["biasNote"] or "No bias rating in the graph.",
            claims=claims, warnings=warnings, evidence_paths=paths,
        )

    def recommend(self, user: str, limit: int = 5) -> dict:
        """Run the stored recommendation query (q01), then score and rank the candidates."""
        from . import queries

        user = str(store.expand(user))
        q = queries.get("q01")
        candidates = store.run(q.render({"user": user})).rows
        interest_rows = store.run(f"""
            SELECT ?t ?label ?labelAr WHERE {{
              <{user}> nc:userInterest ?t . ?t rdfs:label ?label . FILTER (lang(?label) = "en")
              OPTIONAL {{ ?t rdfs:label ?labelAr . FILTER (lang(?labelAr) = "ar") }}
            }} ORDER BY ?label""").rows
        interests = {r["t"]: r["label"] for r in interest_rows}
        excluded = store.run(f"""
            SELECT DISTINCT ?article ?headline ?sourceName ?score WHERE {{
              <{user}> nc:userInterest ?interest .
              ?article nc:reportsOn/nc:subTopicOf* ?interest ; nc:headline ?headline ; nc:publishedBy ?source .
              ?source rdfs:label ?sourceName ; nc:trustScore ?overall .
              OPTIONAL {{ ?x nc:assessesSource ?source ; nc:assessesTopic ?interest ; nc:topicTrustScore ?ts }}
              BIND (COALESCE(?ts, ?overall) AS ?score)
              FILTER (?score < {config.LOW_TRUST_THRESHOLD})
              FILTER NOT EXISTS {{ <{user}> nc:hasRead ?article }}
            }}""").rows
        results = []
        for row in candidates:
            matched = [t for t, lbl in interests.items() if lbl in row["matchedInterests"].split(", ")]
            results.append(self.assess_article(row["article"], topics=matched))
        results.sort(key=lambda a: (-a.credibility, a.headline))
        return {
            "user": user,
            "interests": list(interests.values()),
            "interest_labels": [{"en": r["label"], "ar": r["labelAr"] or r["label"]} for r in interest_rows],
            "low_trust_threshold": config.LOW_TRUST_THRESHOLD,
            "recommendations": [asdict(a) for a in results[:limit]],
            "excluded_low_trust": excluded,
            "policy": f"Excluded: sources with trust < {config.LOW_TRUST_THRESHOLD} for a matched topic; already-read articles.",
        }


def main() -> None:
    parser = argparse.ArgumentParser(description="NewsCred agent: recommend or assess.")
    sub = parser.add_subparsers(dest="cmd", required=True)
    rec = sub.add_parser("recommend")
    rec.add_argument("user", help="e.g. res:user/amira")
    rec.add_argument("--limit", type=int, default=5)
    assess = sub.add_parser("assess")
    assess.add_argument("article", help="e.g. res:article/a09")
    args = parser.parse_args()
    agent = NewsCredAgent()
    if args.cmd == "recommend":
        out = agent.recommend(args.user, args.limit)
    else:
        out = asdict(agent.assess_article(args.article))
    print(json.dumps(out, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
