"""Smoke tests for the coursework minimums. Run:  pytest -q   (after `python -m newscred all`)."""

from newscred import config, queries, store, validate
from newscred.agent import NewsCredAgent
from newscred.evaluate import check_gold, load_questions, score
from newscred.queries import load_all


def test_shacl_conforms():
    conforms, report = validate.shacl()
    assert conforms, report


def test_ontology_minimums():
    checks = validate.coverage()["requirement_check"]
    assert all(checks.values()), checks


def test_kg_size_and_inference():
    assert len(store.local_graph()) >= 300
    assert config.INFERRED_FILE.exists()


def test_query_collection_shape():
    kinds = [q.kind for q in load_all()]
    assert kinds.count("SELECT") >= 5 and kinds.count("CONSTRUCT") >= 2
    assert "ASK" in kinds and "DESCRIBE" in kinds
    for q in load_all():
        store.run(q.render())


def test_integrity_ask_is_false():
    ask = next(q for q in load_all() if q.kind == "ASK")
    assert store.run(ask.render()).boolean is False


def test_agent_excludes_low_trust_for_topic():
    rec = NewsCredAgent().recommend("res:user/amira", limit=20)
    sources = {r["source_name"] for r in rec["recommendations"]}
    assert "Daily Spark Blog" not in sources and "Viral Feed" not in sources
    assert any(e["sourceName"] == "Global Brief Agency" for e in rec["excluded_low_trust"])


def test_gold_answers_match_graph():
    assert check_gold(load_questions()) == []


def test_scoring_rules():
    q = {"gold": ["Global Brief Agency"], "match": "all"}
    assert score("It was published by Global Brief Agency [E3].", q) == "correct"
    assert score("Not found in the NewsCred knowledge graph.", q) == "abstained"
    assert score("Reuters published it.", q) == "hallucinated"
    assert score("Not found in the NewsCred knowledge graph.", {"gold": [], "expect_abstain": True}) == "correct"


def _rows(query_id: str, **params) -> list[dict]:
    return store.run(queries.get(query_id).render(params)).rows


def test_inference_showcase_lists_defined_classes():
    classes = {row["inferredClass"].rsplit("#", 1)[-1] for row in _rows("q11")}
    assert {"FlaggedArticle", "ContestedClaim", "ContestedArticle", "EgyptianSource"} <= classes


def test_property_chain_checked_by_is_inferred_and_auditable():
    rows = _rows("q12")
    assert rows and all(int(r["checkedClaims"]) >= 1 for r in rows)


def test_contested_claim_has_reports_on_both_sides():
    rows = _rows("q14")
    assert rows and all(int(r["supporting"]) >= 1 and int(r["disputing"]) >= 1 for r in rows)


def test_owl_constructs_are_diverse():
    constructs = validate.owl_constructs()
    flat = {k: v for group in constructs.values() for k, v in group.items()}
    assert sum(1 for v in flat.values() if v > 0) >= 18, flat


def test_query_collection_covers_advanced_sparql_features():
    features = " ".join(q.features.lower() for q in queries.load_all())
    for needle in ("subquery", "values", "optional", "filter", "count", "group_concat", "construct", "property path",
                   "minus", "regex", "inverse path", "alternative path", "limit/offset"):
        assert needle in features, needle


def test_universal_restriction_with_complement_is_inferred():
    """TrustedSourceArticle ≡ Article ⊓ ∀publishedBy.¬LowTrustSource: every article is in exactly one of the two classes
    here, because every source has exactly one trust score (functional property closes the open world)."""
    g = store.local_graph()
    from rdflib.namespace import RDF
    from newscred.config import NC
    articles = set(g.subjects(RDF.type, NC.Article))
    trusted = set(g.subjects(RDF.type, NC.TrustedSourceArticle))
    low = set(g.subjects(RDF.type, NC.LowTrustArticle))
    if not low:  # owlrl only (no Java): datatype facets are not reasoned, so neither class is populated
        return
    assert trusted and not (trusted & low) and trusted | low == articles


def test_place_query_follows_paths_and_minus_removes_opinion():
    rows = _rows("q16", place="res:location/egypt")
    headlines = {r["headline"] for r in rows}
    assert "Cairo metro expansion opens three new stations" in headlines  # Cairo locatedIn Egypt (path *)
    q = "SELECT ?h WHERE { ?a a nc:OpinionArticle ; nc:headline ?h }"
    opinion = {r["h"] for r in store.run(q).rows}
    assert not (headlines & opinion)


def test_keyword_search_is_case_insensitive_and_reports_missing_checks_honestly():
    rows = _rows("q17")
    assert any("5G" in r["claimText"] for r in rows)
    assert all(r["verdict"] for r in rows)


class _NeverCalledClient:
    def chat(self, *args, **kwargs):
        raise AssertionError("the LLM must not be called when the graph has no evidence")


class _InventedCitationClient:
    def __init__(self) -> None:
        self.calls = 0

    def chat(self, *args, **kwargs):
        self.calls += 1
        return "An invented answer [E999]."


def test_no_evidence_abstains_without_calling_llm():
    from newscred.qa import QA

    question = next(q for q in load_questions() if q["id"] == "Q18")["question"]
    out = QA(client=_NeverCalledClient()).grounded(question)
    assert out["answer_status"] == "abstained_no_evidence" and out["citations"] == []


def test_untraceable_answer_is_retried_once_then_replaced_by_abstention():
    from newscred.qa import QA

    question = next(q for q in load_questions() if q["id"] == "Q01")["question"]
    client = _InventedCitationClient()
    out = QA(client=client).grounded(question)
    assert client.calls == 2
    assert out["answer_status"] == "abstained_untraceable" and out["invalid_citations"] == []


def test_grounded_prompt_fits_context_window():
    """Prompts must stay below the Ollama context size set in llm.py, or the start of the prompt is cut off."""
    from newscred.grounding import SYSTEM_PROMPT, Retriever, build_prompt

    retriever = Retriever()
    longest = max(len(SYSTEM_PROMPT) + len(build_prompt(retriever.ground(q["question"]))) for q in load_questions())
    assert longest / 3 < 8192 - 700, longest  # about 3 characters per token, 700 tokens reserved for the answer


def test_check_gold_detects_an_answer_the_graph_does_not_contain():
    q03 = next(dict(q) for q in load_questions() if q["id"] == "Q03")
    assert check_gold([q03]) == []                                    # verdict and checker both come from the graph
    assert check_gold([{**q03, "gold": q03["gold"] + ["Pulitzer"]}])  # an invented extra answer is flagged
    checker_only = {**q03, "gold_query": "SELECT ?x WHERE { res:claim/c10 nc:hasFactCheck/nc:issuedBy/rdfs:label ?x }"}
    assert check_gold([checker_only])                                 # 'false' is no longer exempt


def test_none_is_a_wildcard_in_graph_membership_checks():
    """validate.coverage() relies on this RDFLib behaviour to find unused properties; guard it against library changes."""
    from rdflib import Graph, Namespace, OWL, RDF

    nc = Namespace("https://w3id.org/newscred/ontology#")
    sparse = Graph()
    sparse.add((nc.Ghost, RDF.type, OWL.DatatypeProperty))
    assert next(sparse.triples((None, nc.neverUsedProperty, None)), None) is None
    assert (None, nc.neverUsedProperty, None) not in sparse           # RDFLib treats None as a wildcard
    assert (None, RDF.type, OWL.DatatypeProperty) in sparse


def test_scorecard_and_unverified_queries_match_an_independent_python_count():
    """Query correctness: recompute q04 and q06 by walking the graph in Python and compare."""
    from collections import defaultdict

    from rdflib.namespace import RDF, RDFS

    from newscred.config import NC

    g = store.local_graph()
    articles, checked, negative = defaultdict(set), defaultdict(set), defaultdict(int)
    for article, source in g.subject_objects(NC.publishedBy):
        articles[source].add(article)
        for claim in g.objects(article, NC.makesClaim):
            for report in g.objects(claim, NC.hasFactCheck):
                checked[source].add(claim)
                if (g.value(report, NC.hasNormalizedVerdict), RDF.type, NC.NegativeVerdict) in g:
                    negative[source] += 1
    rows = {r["source"]: r for r in _rows("q06")}
    for source in articles:
        r = rows[str(source)]
        assert (int(r["articles"]), int(r["checkedClaims"]), int(r["negativeReports"])) == \
               (len(articles[source]), len(checked[source]), negative[source]), g.value(source, RDFS.label)
    unverified = {str(c) for c in g.subjects(RDF.type, NC.Claim) if g.value(c, NC.hasFactCheck) is None}
    assert {r["claim"] for r in _rows("q04")} == unverified


# ---------------------------------------------------------------- v1.1.0: Schema.org, PROV-O and DBpedia alignment

def test_ontology_is_aligned_to_three_external_vocabularies():
    from rdflib import Graph
    from rdflib.namespace import RDFS

    tbox = Graph().parse(config.ONTOLOGY_FILE, format="turtle")
    targets = [str(o) for p in (RDFS.subClassOf, RDFS.subPropertyOf) for o in tbox.objects(None, p)]
    for namespace, minimum in ((str(config.SCHEMA), 15), (str(config.PROV), 8), (str(config.DBO), 3)):
        assert sum(t.startswith(namespace) for t in targets) >= minimum, namespace


def test_schema_org_view_is_derived_by_reasoning():
    """q20 is written only in schema.org terms; every article must still come back as a schema:NewsArticle."""
    from rdflib import URIRef
    from rdflib.namespace import RDF

    graph = store.run(queries.get("q20").render()).graph
    articles = set(store.local_graph().subjects(RDF.type, config.NC.Article))
    exported = set(graph.subjects(RDF.type, config.SCHEMA.NewsArticle))
    assert articles and articles <= exported
    assert (URIRef(str(config.RES) + "article/a09"), config.SCHEMA.publisher,
            URIRef(str(config.RES) + "source/global-brief")) in graph


def test_prov_trace_links_score_to_reports_and_agent():
    rows = _rows("q19")
    assert rows, "q19 should trace a09's source trust back to fact-check reports"
    assert all(r["agentLabel"] and r["checkerLabel"] and r["report"] for r in rows)


def test_dbpedia_links_agree_with_wikidata_and_geography():
    import pytest

    if not config.DBPEDIA_FILE.exists():
        pytest.skip("no data/external/dbpedia-links.ttl (run python -m newscred enrich-dbpedia)")
    rows = _rows("q18")
    assert len(rows) >= 10
    assert all(r["agrees"] in {"yes", "n/a"} for r in rows), [r for r in rows if r["agrees"] == "no"]
    assert any(r["agrees"] == "yes" for r in rows)


def test_shacl_rejects_dbpedia_link_that_contradicts_wikidata():
    from pyshacl import validate as shacl_validate
    from rdflib import Graph, URIRef
    from rdflib.namespace import OWL


    cairo = URIRef(str(config.RES) + "location/cairo")
    data = Graph().parse(config.KG_FILE, format="turtle")
    data.add((cairo, config.NC.wikidataMatch, config.WD.Q85))
    data.add((cairo, OWL.sameAs, config.DBR.Cairo))
    data.add((config.DBR.Cairo, OWL.sameAs, config.WD.Q90))   # Q90 is Paris: DBpedia and Wikidata now disagree
    conforms, _, text = shacl_validate(
        data, shacl_graph=Graph().parse(config.SHAPES_FILE, format="turtle"),
        ont_graph=Graph().parse(config.ONTOLOGY_FILE, format="turtle"), inference="rdfs", advanced=True)
    assert not conforms and "different Wikidata item" in text
