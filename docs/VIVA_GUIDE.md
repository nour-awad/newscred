# NewsCred viva and discussion guide

This guide is for the oral discussion. For every design choice it gives the decision, why we made it, what we
rejected and why, and the questions an examiner is likely to ask, with short answers you can say in your own words.
Numbers are from the reference build of 30 November 2026 (`python -m newscred all`, `pytest -q` → 22 passed).

Each of us should be able to explain every section, not only the part we built. Read it aloud together once, and
answer the questions without looking.

---

## 0. The 60-second pitch

> News feeds rank by engagement, so a reader cannot see how reliable a story is. NewsCred is an OWL 2 ontology and
> knowledge graph that connects every article to its publisher, its claims and the fact-checks of those claims. A
> reasoner derives the warnings: an article is *flagged* because one of its claims was disputed, a claim is
> *contested* when fact-checkers disagree, and a source is *low-trust* when its computed trust is below 0.4. SPARQL
> queries answer six competency questions, and a recommender uses them to suggest unread articles with a credibility
> score, a bias indicator and an evidence path, while holding back sources that are low-trust for the reader's topic.
> A language model can answer questions, but only from numbered graph evidence that it must cite.

Key numbers to remember: **35 classes, 27 object + 16 datatype properties, 1,772 asserted triples, 410 inferred
(238 property assertions), 12 defined classes, 17 SPARQL queries + 1 federated, 22 tests, SHACL conforms, HermiT
consistent.**

---

## 1. Scope and competency questions

**Decision.** Six competency questions (CQ1–CQ6) fixed the scope before any OWL was written; each term is annotated with
the CQ it serves (`nc:competencyQuestion`).

**Why.** Noy and McGuinness (2001) and Lecture 10 put scope and CQs first; Grüninger and Fox (1995) use CQs as the test
of an ontology. The annotation gives a simple rule: a term no CQ needs is a candidate for removal.

**Rejected.** Starting from an existing large ontology (for example the full schema.org news vocabulary) and pruning:
it would bring in hundreds of terms we cannot populate or test.

**Likely questions**
- *Why these six questions?* They are the brief's use case broken into answerable parts: recommend by topic (CQ1),
  provenance (CQ2), evidence (CQ3), relatedness (CQ4), what is unchecked (CQ5), what deserves a warning (CQ6).
- *What is out of scope?* Deciding whether a claim is true, article full text, automatic claim extraction, social
  network propagation.
- *Is any term unused?* No: `validate.coverage()` reports no unused class or property.

---

## 2. Conceptual modelling: ORM first, then OWL

**Decision.** The domain was drawn in ORM2 (Lectures 2 and 4), then encoded in OWL 2; ORM integrity constraints that
must *reject* data went to SHACL, constraints that should *produce knowledge* went to OWL.

**Why.** Lecture 6: "OWL viewpoint is for reasoning, ORM viewpoint is for the integrity constraints". ORM verbalisation
made us agree on facts ("each Article is published by exactly one Source") before syntax.

**Mapping you should be able to recite** (full table in `docs/LECTURE_ALIGNMENT.md` §1):
uniqueness → `owl:FunctionalProperty` / `sh:maxCount 1`; mandatory → `∃` or `≥1` / `sh:minCount 1`; exclusive subtypes →
`AllDisjointClasses`; subset constraint → `rdfs:subPropertyOf`; value constraint → `owl:oneOf` / `sh:in`; ring
(acyclic) → not in OWL, so a SPARQL-based SHACL rule; ternary fact type → n-ary class (`TrustAssessment`).

**Likely questions**
- *Why not model directly in Protégé?* We did encode in Protégé, but ORM forced the constraints into the open first;
  several (acyclic topics, a review not before its article) turned out not to be expressible in OWL at all.
- *What is lost going from ORM to OWL?* Closed-world integrity (OWL is open-world), ring constraints, and n-ary fact
  types, which need reification as a class.

---

## 3. Classes and hierarchy

**Decisions and reasons**
- **Claim is separate from Article.** A fact-check reviews a statement, not a page; one claim can have several reviews.
  *Rejected:* a `hasVerdict` on Article, which cannot say *which* statement was false or keep two reviews.
- **Source ⊑ prov:Agent** (not prov:Entity). A source is responsible for what it publishes. Fact-checkers and authors are
  agents too. This came from our D1 → D2 revision.
- **Subclass of schema.org / PROV-O, never equivalent.** `nc:Article ⊑ schema:NewsArticle`: every NewsCred article is a
  news article, but not every schema.org article meets our constraints. Equivalence would import their wider meaning.
- **AllDisjointClasses over eleven top-level classes.** A typing mistake (an individual that is both a Claim and an
  Article) makes the ontology inconsistent immediately, which is cheap error detection.
- **Topic ⊑ skos:Concept, but the hierarchy is our own transitive `subTopicOf`.** `skos:broader` is not transitive and is
  not intended for OWL inference (Lecture 9: SKOS vs OWL).

**Likely questions**
- *Why are NewsReport and OpinionArticle disjoint?* An article is either reporting or argument; q16 uses this
  distinction (MINUS removes opinion).
- *Why are SupportedClaim and DisputedClaim **not** disjoint?* See §5. This is the most important design question.

---

## 4. Properties and characteristics

| Characteristic | Where | Why | Rejected alternative |
|---|---|---|---|
| Functional | publishedBy, issuedBy, trustScore … (14) | ORM uniqueness; also lets the reasoner close the world (§6) | none: these really are single-valued |
| Inverse-functional | hasFactCheck | a report reviews exactly one claim | modelling report → claim only, losing the claim's view |
| Inverse pairs | publishedBy/publishes, makesClaim/claimMadeIn … | data asserted once, both directions available to queries and the LLM | asserting both directions in the data (duplicated, can drift) |
| Transitive | subTopicOf, locatedIn | Vaccines ⊑ Health; Cairo ⊂ Egypt ⊂ Africa | SPARQL `*` paths only (works, but the LLM and Protégé would not see the closure) |
| Symmetric + irreflexive | relatedTopic | association both ways, never to itself | — |
| Property chains | coversTopic, checkedBy, basedIn | turn 2–3 hop joins into one citable fact | SWRL rules (not part of OWL 2 DL, extra engine) |
| Union domain | homepage: Source ⊔ FactChecker | an earlier domain of Source made fact-checkers inferred to be news sources | no domain at all (loses a useful check) |

**Likely questions**
- *Why is checkedBy a chain and not asserted?* It is fully determined by makesClaim ∘ hasFactCheck ∘ issuedBy. Asserting
  it would let it disagree with the data. q12 audits it: the 26 inferred pairs equal the hand-computed pairs.
- *Can a transitive property have a cardinality restriction?* No. OWL 2 DL requires simple properties in cardinality
  restrictions; we checked that none of the transitive or chained properties is restricted, otherwise HermiT would
  reject the ontology.
- *basedIn is used in its own chain (basedIn ∘ locatedIn ⊑ basedIn). Is that legal?* Yes, OWL 2 allows a property on
  the left end of its own chain (it must still be regular); it says "based in a place inside X ⇒ based in X".

---

## 5. Defined classes: let the reasoner classify

Twelve classes are `owl:equivalentClass` definitions, so nobody asserts their members (Table 7-2 of the report).

**The non-disjointness decision.** If SupportedClaim and DisputedClaim were disjoint, the ransomware claim reviewed
"Mostly true" by one fact-checker and "Exaggerated" by another would make the **whole ontology inconsistent**, and
nothing could be inferred. We left them overlapping and defined `ContestedClaim ≡ SupportedClaim ⊓ DisputedClaim`
(1 member), then `ContestedArticle ≡ Article ⊓ ∃makesClaim.ContestedClaim` (1 member): two levels of inferred classes.

**Datatype facets.** `LowTrustSource ≡ Source ⊓ ∃trustScore.xsd:float[< 0.4]`. The threshold lives once, in the ontology.
*Rejected:* asserting `a nc:LowTrustSource` from Python, which would put the rule in code nobody can inspect.

**hasValue.** `EgyptianSource ≡ Source ⊓ ∃basedIn.{egypt}`. Three sources are based in Cairo, Alexandria and Giza; the
chain basedIn ∘ locatedIn makes them based in Egypt, then hasValue classifies them. Nothing says "Egyptian" in the data.

**Likely questions**
- *Difference between subClassOf and equivalentClass?* (Lecture 7) subClassOf is a necessary condition ("every X is a
  Y"); equivalentClass is necessary and sufficient ("something is an X iff …"), so the reasoner can classify into it.
- *Why does LowTrustSource need HermiT?* owlrl implements OWL 2 RL rules and does not reason over datatype facets.

---

## 6. ∀ + complement and the open world (the strongest viva topic)

`TrustedSourceArticle ≡ Article ⊓ ∀publishedBy.¬LowTrustSource` is the same pattern as Lecture 7's
`AvailableBook ≡ Book ⊓ ∀lentTo.¬Member`.

Lecture 7 says that for a book with no recorded loans, a reasoner will *not* conclude it is available, because OWL does
not treat missing information as "none". So why does HermiT put 19 articles into our class?

**Answer.** Because the world is closed locally by functional properties. To prove ∀publishedBy.¬LowTrustSource, HermiT
must rule out *any* publisher that is low-trust:
1. publishedBy is functional (and Article ⊑ =1 publishedBy.Source), so the known publisher is the only one;
2. trustScore is functional (and Source ⊑ ≤1 trustScore), so a known score of, say, 0.5 is the only score;
3. LowTrustSource needs a score < 0.4, which would be a second score: contradiction.

**We tested it.** Remove the trust-score closure and HermiT infers only 8 members, the articles from HighTrustSource
publishers (HighTrustSource is declared disjoint from LowTrustSource). Every article is now in exactly one of
LowTrustArticle (5) and TrustedSourceArticle (19); a test checks this.

**Where we did *not* use OWL because of the open world**
- "Claims with no fact-check" (CQ5) is not an OWL class; q04 uses `FILTER NOT EXISTS` and the wording is "no fact-check
  found in this graph", never "false".
- `Article ⊑ =1 headline` never detects a missing headline; SHACL `sh:minCount 1` does.

**Likely questions**
- *Why not define UncheckedClaim ≡ Claim ⊓ ¬∃hasFactCheck.⊤?* Under the OWA it would never get a member: absence of a
  report is not knowledge that there is none. We would have to assert `hasFactCheck max 0` per claim, which is closing
  the world by hand.
- *Is SPARQL negation "cheating"?* No. It answers a different question: "in this graph, is there a report?" That is a
  closed-world question about the data, which is exactly what CQ5 asks.

---

## 7. Data, IRIs and cleaning

**Decisions.** Synthetic records written by us; stable IRIs `https://w3id.org/newscred/resource/{type}/{slug}`; no
blank-node individuals; a cleaning log for every fix and rejection.

**Why synthetic.** (1) Every case the ontology must handle is present on purpose: disagreement, unchecked claims,
topic-specific trust, broken feed records. (2) No result is a judgement about a real outlet. (3) An LLM cannot know these
facts from pre-training, so a correct answer must come from the graph (Zhu et al., 2024).
*Rejected:* FakeNewsNet, LIAR, ISOT. Their labels are dataset-specific (not ClaimReview), licences and fields needed
checking, and they carry no per-topic structure we could test.

**The five planted feed records.** f26 accepted after trimming whitespace; f27 duplicate dropped; f28 rejected (unknown
fact-checker, date 31/02/2026, URL "not-a-url"); f29 rejected (claim c99 does not exist).

**Likely questions**
- *Why w3id.org?* A persistent identifier service, so IRIs survive a change of host. The redirect is not registered yet;
  that is listed as future work.
- *Why not owl:sameAs for Wikidata?* An unreviewed wrong match (the review file shows "NASA" matching a plant genus)
  would let external statements change our inferences. `nc:wikidataMatch` is an annotation, so it does not reason.

---

## 8. The trust model

`trustScore(s) = (Σ verdictScore(c) + 1) / (n + 2)` over the n fact-checked claims in s's articles; verdict scores True
1.0, Mostly true 0.75, Mixture 0.5, Mostly false 0.25, False 0; Unproven excluded; a claim with several reviews uses
their mean. `topicTrustScore` applies the same formula to articles covering a topic or any sub-topic.

**Why Laplace smoothing.** With no evidence the score is 0.5 (unknown), not 0 (condemned) or 1 (trusted). One False
review gives 1/3, not 0.
**Why per topic (n-ary TrustAssessment).** Global Brief is 0.583 overall, 0.333 on Health, 0.688 on Economy. A single
score would recommend its health article "Study says coffee prevents all cancers", which a fact-checker rated False.
**Why an n-ary class.** "Trust of source s on topic t is v, based on n claims" has four parts; OWL properties are binary
(Lecture 6: no ternary relations), so the relation becomes a class.
**Provenance.** Each score has `prov:wasGeneratedBy res:activity/trust-metric-v1` and the formula is stored as
`nc:metricDefinition`.

**Rejected.** Weighting by fact-checker reputation or recency: no defensible weights with this data. A machine-learned
score: not explainable, and explainability is the point.

**Likely questions**
- *Is 0.4 arbitrary?* It is a policy threshold, written once as a datatype facet and documented. With smoothing, a
  source needs a clear majority of negative verdicts to fall below it.
- *Weakness?* Few claims per topic (assessmentBasis = 1 or 2). We show the basis so the reader can judge.

---

## 9. Reasoning: two reasoners

| | owlrl (OWL 2 RL) | HermiT (OWL 2 DL) |
|---|---|---|
| inverses, transitivity, chains, sub-properties | yes | yes (owlready2 does not write sub-property facts back) |
| ∃ defined classes | yes | yes |
| datatype facets, ∀ + ¬ closure | no | yes |
| needs Java | no | yes |

**Why both.** HermiT is the reference (it is what Protégé uses, Glimm et al. 2014) but needs Java and owlready2 drops some
facts; owlrl runs anywhere. The pipeline keeps the union and stores only new facts about our individuals in a separate
file, so every inferred statement can be shown as inferred.
**`disjointUnionOf` is outside OWL 2 RL**, so the pairwise `AllDisjointClasses` is kept as well for owlrl.

**Likely questions**
- *What are OWL 2 EL, QL, RL?* (Lecture 6) Tractable profiles: EL for large class hierarchies, QL for query rewriting over
  databases, RL for rule-based forward chaining. We are in OWL 2 DL; RL is what owlrl and GraphDB's OWL2-RL ruleset run.
- *How many inferences?* 410 triples: 238 property assertions over 10 properties (coversTopic 50, hasTrustAssessment 36,
  claimMadeIn 30, reviewsClaim 27, checkedBy 26, publishes 24, authorOf 24, basedIn 12, locatedIn 8, relatedTopic 1),
  the rest class memberships.
- *Is the ontology consistent?* Yes, HermiT finds no unsatisfiable class, in Protégé and in the pipeline.

---

## 10. SPARQL

Know three queries well enough to explain line by line: **q01**, **q16** and **q15**.

**q01 (recommendations).** `reportsOn/subTopicOf*` follows the topic tree; `FILTER NOT EXISTS` removes read articles;
`OPTIONAL` + `COALESCE` prefers topic trust and falls back to overall trust; `GROUP BY` + `HAVING (MIN(?effectiveTrust)
>= 0.4)`: if an article matches two interests, the **strictest** trust decides. *Rejected:* `AVG`, which would let a
strong topic hide a weak one.

**q16 (paths + MINUS).** `(nc:mentions|^nc:claimMadeIn/nc:claimAbout)` = mentions the place, or makes a claim about it
(walking claimMadeIn backwards); `locatedIn*` reaches Cairo from Egypt; `MINUS { ?article a nc:OpinionArticle }` removes
opinion pieces.

**q15 (subquery).** Inner query aggregates per topic (`COUNT`, `MAX(trust)`), outer query filters topics whose best
source is below 0.7. *Why a subquery:* you cannot `FILTER` on an aggregate in the same group without `HAVING`, and we
also need the topic label joined after aggregation.

**Likely questions**
- *NOT EXISTS vs MINUS?* (Lecture 8) Both remove solutions. MINUS removes solutions *compatible* with the second pattern
  and does nothing if no variable is shared; NOT EXISTS evaluates the inner pattern with the current bindings. We use
  NOT EXISTS for "no report for this claim" and MINUS for "remove opinion articles", where both share `?article`.
- *How do you know the queries are correct?* Tests run all 17; q04 and q06 are recomputed in Python and match exactly;
  checkedBy (inferred) equals the hand-computed chain; q09 returns false.
- *Efficiency?* Parameters are bound first with `VALUES` (Lecture 8: "bind early"); `LIMIT` where lists can grow;
  property paths start from a bound node.
- *Why is SERVICE not in the web app?* Security: a public endpoint that accepts SERVICE lets any visitor make the server
  call any URL. The federated query f01 runs from the command line and returned Wikidata populations for all 15 linked
  places. It is slow (about two minutes) because RDFLib sends one remote request per local binding.
- *Why CONSTRUCT q07?* It republishes our reports as schema.org ClaimReview, the format search engines and fact-check
  aggregators read: data transformation, a SPARQL use from Lecture 8.

---

## 11. SHACL

Seven node shapes, plus two SPARQL-based constraints (review not before the article; no topic cycle). The graph
conforms; `shapes/invalid-example.ttl` gives exactly five violations.

*Why both OWL and SHACL?* Different jobs: OWL infers under the open world, SHACL validates under the closed world. The
same rule appears in both (`=1 publishedBy` and `sh:minCount 1 ; sh:maxCount 1`) because only SHACL catches a missing
publisher.

---

## 12. The application

**Recommend.** Credibility = 0.5 × topic trust + 0.5 × mean verdict score of the article's claims (0.5 for an unchecked
claim). High ≥ 0.7, Medium ≥ 0.4, Low below. Bias = the source's BiasCategory with its rater. No LLM is involved, so the
same input gives the same output.
**Ontology tab.** Class tree, defined-class badges, asserted vs inferred statements, neighbourhood graph.
**SPARQL tab.** Every stored query with a parameter form, table, chart for numeric columns, graph for CONSTRUCT, pass/fail
for ASK; a read-only custom editor.
**Ask.** GraphRAG: map words to ontology labels → run an intent template or retrieve a bounded neighbourhood (depth ≤ 3,
≤ 90 lines) → numbered evidence `[E1]…` → the model must cite; no evidence ⇒ no model call; bad citations ⇒ one retry,
then abstain.

**Likely questions**
- *What does the LLM add, if the agent already recommends?* Natural-language questions in English or Arabic over the same
  evidence. It never computes scores or writes triples.
- *Why not let the LLM build the knowledge graph?* (Bian, 2025 surveys LLM-based KG construction.) Extracted triples
  would need the same verification the system exists to provide.
- *Limitation of the citation check?* It confirms that cited lines exist, not that they support the sentence.
- *Did grounding help?* Two models, 20 questions × 3 runs each. Ollama llama3.2:3b (development): accuracy 78.3% vs 15.0%,
  hallucination 11.7% vs 40.0%. Gemini flash-lite (production): accuracy 95.0% vs 6.7%, hallucination 5.0% vs 68.3%,
  same outcome in 100% of questions. Traceability 100% vs 0% for both. Gemini's 5% is Q08, a scorer false positive
  (it named the excluded article to explain why it was held back). The baseline only got the unanswerable questions right (by
  refusing) and invented answers for every reasoning question, because those facts exist only after inference.
- *Why is the baseline more "consistent" (90% vs 55%)?* It refuses or invents the same way every time. On the answer
  text the grounded system is more stable (Jaccard 0.52 vs 0.33).
- *Grounded failures?* A 3B model sometimes cited a valid line but answered the wrong thing (Q04 quoted a review date),
  got lost in a 90-line context (Q11), or confused excluded sources (Q08). This is the citation-check limit in practice.
  Scores are automatic; the manual-review sheet is in docs/evaluation/.

**Five-minute live demo path** (rehearse it; the recording `docs/demo/newscred-demo.mp4` is the fallback):
1. `python -m newscred serve`, open http://127.0.0.1:8000.
2. Ontology → Flagged article → "Study says coffee prevents all cancers": point at the inferred rows (checkedBy VeriCheck
   Desk, coversTopic Health) and the dashed edges.
3. Ontology → Trusted-source article: 19 members; explain §6 in two sentences.
4. SPARQL → q01 (8 rows), q06 → Chart, q11 (what reasoning added), q16 (paths + MINUS), q09 (passed).
5. Recommend → Amira: top article 0.88 High; open an evidence path; scroll to the held-back panel.
6. Switch to Arabic to show the right-to-left layout.

---

## 13. Lecture vocabulary to use

Say the lecture's words: *class expression axioms, object property axioms, existential / universal quantification,
individual value restriction, qualified cardinality, enumeration of individuals (closed class), disjoint union,
functional (≈ ORM uniqueness), sub-property (≈ ORM subset constraint), open-world assumption, OWL 2 profiles, basic graph
pattern, solution modifiers, property paths, federated query.* The mapping is in `docs/LECTURE_ALIGNMENT.md`.

## 14. Constructs we chose not to use (examiners like this question)

- `owl:hasSelf`: nothing in the domain is meaningfully self-related; relatedTopic is declared irreflexive instead.
- `owl:equivalentProperty`: we align with schema.org / PROV-O by sub-property, because our meaning is narrower.
- `owl:propertyDisjointWith`: every candidate pair already has disjoint domains or ranges, so it would infer nothing.
- `owl:sameAs`: see §7.
- SWRL: property chains and defined classes covered every rule we needed while staying in OWL 2 DL.

## 15. Honest limitations (say them before you are asked)

Synthetic, small data; a simple smoothed trust score with little evidence per topic; uneven fact-check coverage; a
simplified left/right bias scale from one synthetic panel; lexical concept linking; citation existence ≠ support; the
LLM comparison used one small local model with automatic scoring.

## 16. About AI assistance

Parts of the code, documents and this guide were drafted with an AI assistant. Follow the ISM 601 / BUE policy on
generative AI: declare the use where the policy requires it (the report has a section for this), and make sure each of
you can explain and defend every decision above in your own words. That is what the viva tests.
