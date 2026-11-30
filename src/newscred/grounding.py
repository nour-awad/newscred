"""Semantic layer between a natural-language question and the LLM.

    question
      │ 1. concept mapping: lexical linking of the question to ontology classes/properties and KG individuals
      │    (rdfs:label in English and Arabic, skos:altLabel, headlines, claim texts)
      │ 2. intent detection → parameterised SPARQL templates and agent calls (recommend, assess, unverified claims)
      │ 3. GraphRAG local retrieval: bounded neighbourhood expansion around linked individuals (depth ≤ 3 along
      │    evidence-bearing properties), plus closed-world notes the OWL layer cannot state (e.g. "no fact-check")
      │ 4. context = numbered, linearised triples [E1]… (unordered triples outperform prose verbalisation on
      │    fact-intensive questions: Dai et al., 2025)
      ▼
    prompt → LLM → answer with [E#] citations → citation check (traceability)
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from functools import lru_cache

from . import config, store
from .agent import NewsCredAgent, short

STOPWORDS = set("""a an the of in on at to for from by with and or is are was were be been being do does did what which who
whom whose how why when where this that these those it its as about into than then there their they them any all
some our your my me i you we he she his her has have had can could would should will shall may might not no yes
article articles claim claims source sources please tell show list give find say said says according graph knowledge
news newscred profile test""".split())

EXPAND = {
    "publishes", "makesClaim", "hasFactCheck", "hasTrustAssessment", "issuedBy", "claimMadeIn", "publishedBy",
    "hasNormalizedVerdict", "assessesTopic",
}
SKIP = {"sourceRecordID", "isSynthetic", "wasDerivedFromDataset", "verdictScore"}
DERIVED_CLASSES = {
    "LowTrustSource", "HighTrustSource", "EgyptianSource", "FlaggedArticle", "LowTrustArticle", "FactCheckedArticle",
    "CheckedClaim", "SupportedClaim", "DisputedClaim", "ContestedClaim", "NewsAgency", "Blog", "SocialMediaPlatform",
    "NewsReport", "OpinionArticle", "Person", "Organization", "Location", "UserProfile", "FactChecker", "Topic",
}

INTENTS = {
    "recommend": re.compile(r"\b(recommend|suggest|what should .* read|reading list)\b|اقترح|رشح", re.I),
    "credibility": re.compile(r"\b(credib\w*|reliab\w*|trustworth\w*|bias(ed)?|how much can i trust)\b|موثوق|مصداقية|انحياز", re.I),
    "unverified": re.compile(r"\b(unverified|no fact[- ]?check|not (been )?fact[- ]?checked|without (a )?fact[- ]?check)\b", re.I),
}
SYSTEM_PROMPT = """You are NewsCred, a news credibility assistant. Answer ONLY from the numbered evidence lines you are given.

Rules:
1. Every factual statement must cite the evidence line(s) it comes from, using citations like [E3] or [E3][E7].
2. If the evidence does not contain the answer, say exactly: "Not found in the NewsCred knowledge graph." Do not use outside knowledge or invent details.
3. A claim with no fact-check report is "unverified", never "false". The absence of a report does not prove a claim is false.
4. Attribute verdicts to the fact-checking organisation that issued them (e.g. "VeriCheck Desk rated it False"). Mention disagreements between fact-checkers when evidence shows them.
5. Distinguish article credibility, source trust, and bias. Do not treat them as interchangeable.
6. Explain that credibility scores are calculated by NewsCred's scoring method; they are not guarantees of truth or objective probabilities.
7. The knowledge graph contains synthetic test records. Never present its sample articles, publishers, authors, or fact-checks as real-world verified records.
8. If evidence is incomplete or conflicting, state that limitation clearly.
9. Be concise: at most 5 sentences or a short list."""

BASELINE_SYSTEM_PROMPT = """You are a helpful news assistant. Answer the user's question concisely (at most 5 sentences or a short list)."""


@dataclass
class Evidence:
    id: str
    text: str
    path: str
    inferred: bool = False


@dataclass
class Grounding:
    question: str
    links: list[dict]
    intents: list[str]
    evidence: list[Evidence] = field(default_factory=list)
    sparql: list[str] = field(default_factory=list)

    def context(self) -> str:
        if not self.evidence:
            return "(no evidence found)"
        return "\n".join(f"[{e.id}] {e.text}{' [inferred]' if e.inferred else ''}" for e in self.evidence)

    def evidence_ids(self) -> set[str]:
        return {e.id for e in self.evidence}


def tokens(text: str) -> list[str]:
    words = re.findall(r"[\w؀-ۿ]+(?:[.'][\w]+)*", text.lower())
    out = []
    for w in words:
        if w in STOPWORDS:
            continue
        if len(w) > 4 and w.endswith("s") and not w.endswith("ss"):
            w = w[:-1]
        out.append(w)
    return out


@lru_cache(maxsize=1)
def label_index() -> list[tuple[str, str, frozenset]]:
    rows = store.run("""
        SELECT ?s ?label WHERE {
          { ?s rdfs:label ?label } UNION { ?s skos:altLabel ?label } UNION { ?s nc:headline ?label }
          UNION { ?s nc:claimText ?label }
          FILTER (STRSTARTS(STR(?s), "https://w3id.org/newscred/"))
        }""").rows
    index = []
    for r in rows:
        variants = {r["label"], re.sub(r"\s*\(.*?\)\s*", " ", r["label"]).strip()}
        for v in variants:
            toks = frozenset(tokens(v))
            if toks:
                index.append((r["s"], v, toks))
    return index


@lru_cache(maxsize=1)
def inferred_triples() -> set:
    if config.SPARQL_ENDPOINT or not config.INFERRED_FILE.exists():
        return set()
    from rdflib import Graph

    g = Graph().parse(config.INFERRED_FILE, format="turtle")
    return {(str(s), str(p), str(o)) for s, p, o in g}


def link(question: str, limit: int = 6) -> list[dict]:
    """Rank KG resources and ontology terms whose label is (almost) contained in the question."""
    q_tokens = set(tokens(question))
    best: dict[str, dict] = {}
    for iri, label, toks in label_index():
        overlap = len(toks & q_tokens)
        if not overlap:
            continue
        coverage = overlap / len(toks)
        needed = 1.0 if len(toks) <= 2 else 0.75
        if coverage < needed:
            continue
        score = coverage * len(toks) + (0.5 if label.lower() in question.lower() else 0)
        if iri not in best or score > best[iri]["score"]:
            best[iri] = {"iri": iri, "label": label, "score": round(score, 2)}
    ranked = sorted(best.values(), key=lambda x: -x["score"])
    # drop links fully contained in a stronger link's label (e.g. 'Egypt' inside a headline already linked)
    return ranked[:limit]


def kind_of(iri: str) -> str:
    if iri.startswith(str(config.NC)):
        return "ontology"
    return iri[len(str(config.RES)):].split("/", 1)[0]


class Retriever:
    def __init__(self, max_lines: int = 90) -> None:
        self.agent = NewsCredAgent()
        self.max_lines = max_lines
        self.inferred = inferred_triples()

    def ground(self, question: str) -> Grounding:
        links = link(question)
        intents = [name for name, rx in INTENTS.items() if rx.search(question)]
        g = Grounding(question, links, intents)
        seen: set[tuple[str, str, str]] = set()

        def add(text: str, path: str, triple: tuple[str, str, str] | None = None) -> None:
            if len(g.evidence) >= self.max_lines:
                return
            key = triple or (text, path, "")
            if key in seen:
                return
            seen.add(key)
            g.evidence.append(Evidence(f"E{len(g.evidence) + 1}", text, path,
                                       inferred=bool(triple and triple in self.inferred)))

        users = [l["iri"] for l in links if kind_of(l["iri"]) == "user"]
        articles = [l["iri"] for l in links if kind_of(l["iri"]) == "article"]

        if "recommend" in intents and users:
            for user in users[:1]:
                rec = self.agent.recommend(user)
                g.sparql.append("q01 recommendations + agent credibility scoring")
                add(f"Recommendation policy | {rec['policy']}", "agent policy")
                for i, r in enumerate(rec["recommendations"], 1):
                    add(f"Recommendation {i} for {short(user)} | {r['headline']} ({short(r['article'])}) | "
                        f"source {r['source_name']}, credibility {r['credibility']} ({r['credibility_label']}), "
                        f"bias {r['bias']}", "; ".join(r["evidence_paths"][:3]))
                for e in rec["excluded_low_trust"]:
                    add(f"Excluded for {short(user)} | {e['headline']} | {e['sourceName']} is low-trust for this "
                        f"topic ({e['score']})", f"{short(e['article'])} nc:publishedBy → topicTrustScore < 0.4")

        if "credibility" in intents:
            for article in articles[:2]:
                a = self.agent.assess_article(article)
                add(f"{a.headline} ({short(a.article)}) | credibility score | {a.credibility} ({a.credibility_label}); "
                    f"source trust used {a.topic_trust} [{a.trust_basis}]; claim evidence {a.evidence_score}; "
                    f"bias {a.bias}", " ; ".join(a.evidence_paths))
                for w in a.warnings:
                    add(f"{short(a.article)} | warning | {w}", "agent warning")

        if "unverified" in intents:
            from . import queries

            g.sparql.append("q04 unverified claims")
            for r in store.run(queries.get("q04").render()).rows:
                add(f"{r['claimText']} ({short(r['claim'])}) | has no fact-check report in this graph | "
                    f"made in '{r['headline']}' by {r['sourceName']}", f"{short(r['claim'])} FILTER NOT EXISTS nc:hasFactCheck")

        for l in links:  # most specific first: individuals, then members of linked (derived) classes
            if kind_of(l["iri"]) != "ontology":
                self.neighbourhood(l["iri"], add)
        for l in links:
            if kind_of(l["iri"]) == "ontology":
                self.class_members(l["iri"], add)
        return g

    def class_members(self, term: str, add) -> None:
        local = term[len(str(config.NC)):]
        rows = store.run(f"""
            SELECT ?s ?label WHERE {{ ?s a <{term}> ; rdfs:label ?label . FILTER (lang(?label) = "en" || lang(?label) = "") }}
            ORDER BY ?label LIMIT 30""").rows
        for r in rows:
            add(f"{r['label']} ({short(r['s'])}) | type | {local}", f"{short(r['s'])} rdf:type nc:{local}",
                (r["s"], str(config.RDF.type), term))

    def neighbourhood(self, start: str, add, max_depth: int = 3) -> None:
        frontier = [(start, 0)]
        visited = set()
        while frontier:
            node, depth = frontier.pop(0)
            if node in visited:
                continue
            visited.add(node)
            node_label = self.label(node)
            rows = store.run(f"""
                SELECT ?p ?o ?olabel WHERE {{
                  <{node}> ?p ?o .
                  FILTER (STRSTARTS(STR(?p), "https://w3id.org/newscred/ontology#") || ?p = rdf:type || ?p = skos:note)
                  OPTIONAL {{ ?o rdfs:label ?olabel . FILTER (lang(?olabel) = "en" || lang(?olabel) = "") }}
                }}""").rows
            preds = {r["p"] for r in rows}
            for r in rows:
                pred = r["p"].split("#")[-1] if "#" in r["p"] else r["p"].rsplit("/", 1)[-1]
                if pred in SKIP:
                    continue
                if pred == "type":
                    cls = r["o"].split("#")[-1]
                    if not r["o"].startswith(str(config.NC)) or cls not in DERIVED_CLASSES:
                        continue
                    add(f"{node_label} ({short(node)}) | type | {cls}", f"{short(node)} rdf:type nc:{cls}",
                        (node, r["p"], r["o"]))
                    continue
                obj = f"{r['olabel']} ({short(r['o'])})" if r["olabel"] else short(r["o"])
                add(f"{node_label} ({short(node)}) | {pred} | {obj}", f"{short(node)} nc:{pred} {short(r['o'])}",
                    (node, r["p"], r["o"]))
                if pred in EXPAND and depth < max_depth and r["o"].startswith(str(config.RES)):
                    frontier.append((r["o"], depth + 1))
            self.closed_world_notes(node, node_label, preds, add)
            if depth == 0:
                self.incoming(node, node_label, add)

    def incoming(self, node: str, node_label: str, add) -> None:
        rows = store.run(f"""
            SELECT ?s ?p ?slabel WHERE {{
              ?s ?p <{node}> .
              FILTER (STRSTARTS(STR(?p), "https://w3id.org/newscred/ontology#"))
              OPTIONAL {{ ?s rdfs:label ?slabel . FILTER (lang(?slabel) = "en" || lang(?slabel) = "") }}
            }} LIMIT 40""").rows
        for r in rows:
            pred = r["p"].split("#")[-1]
            if pred in SKIP:
                continue
            subj = f"{r['slabel']} ({short(r['s'])})" if r["slabel"] else short(r["s"])
            add(f"{subj} | {pred} | {node_label} ({short(node)})", f"{short(r['s'])} nc:{pred} {short(node)}",
                (r["s"], r["p"], node))

    def closed_world_notes(self, node: str, node_label: str, preds: set[str], add) -> None:
        nc = str(config.NC)
        kind = kind_of(node)
        if kind == "claim" and f"{nc}hasFactCheck" not in preds:
            add(f"{node_label} ({short(node)}) | fact-check status | no fact-check report linked in this graph "
                f"(unverified, not evidence of falsity)", f"{short(node)} FILTER NOT EXISTS nc:hasFactCheck")
        if kind == "source" and f"{nc}hasBiasRating" not in preds:
            add(f"{node_label} ({short(node)}) | bias rating | none recorded in this graph (unrated)",
                f"{short(node)} FILTER NOT EXISTS nc:hasBiasRating")

    @lru_cache(maxsize=512)
    def label(self, iri: str) -> str:
        rows = store.run(f"""SELECT ?l WHERE {{ <{iri}> rdfs:label ?l . FILTER (lang(?l) = "en" || lang(?l) = "") }} LIMIT 1""").rows
        return rows[0]["l"] if rows else short(iri)


def build_prompt(grounding: Grounding) -> str:
    return f"Evidence from the NewsCred knowledge graph:\n{grounding.context()}\n\nQuestion: {grounding.question}"


def cited_ids(answer: str) -> list[str]:
    return re.findall(r"\[(E\d+)\]", answer)
