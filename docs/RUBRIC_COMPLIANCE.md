# Rubric self-assessment (ISM 601, 2026/27)

Each row of the marking rubric (`ISM601-26-27-Rubric.pdf`), the evidence in this repository, our own honest band
estimate, and what would still move it up. Numbers are from the reference run on 30 November 2026
(`python -m newscred all`, then `pytest -q`: 22 passed). The band column is the team's own estimate for planning,
not a prediction of the mark.

| # | Criterion | Top-band wording | Evidence | Own estimate | Remaining gap |
|---|---|---|---|---|---|
| 1 | Clarity & Scope | clear scope, purpose and domain; no logical inconsistencies | Six competency questions (CQ1–CQ6) fix the scope; each term carries `nc:competencyQuestion`; HermiT finds no unsatisfiable class; out-of-scope stated (NewsCred does not decide truth). Report §1–2. | A | Keep the CQ table on slide 3 and in the report identical. |
| 2 | Understanding of core concepts | ontology design, RDFS, OWL, SPARQL, theory + practice | ORM → OWL mapping table (`docs/LECTURE_ALIGNMENT.md` §1); open vs closed world shown three ways (§4); OWL 2 RL vs DL reasoner comparison (§3). | A | Be ready to explain in the viva *why* each construct is there (see viva guide). |
| 3 | Research depth and references | current literature, compares approaches | Report cites Noy & McGuinness, Grüninger & Fox, Suárez-Figueroa (NeOn), Shu et al., Zhou & Zafarani, Vosoughi et al., ClaimsKG, Glimm et al. (HermiT), Sequeda et al. 2025, Zhang et al. 2025 (GraphRAG survey), Bian 2025, Dai et al. 2025, Zhu et al. 2024; each is used to justify a choice. | A/B | The comparison with ClaimsKG and LLM-only fact checking could be one paragraph deeper. |
| 4 | OWL constructs usage | property characteristics, class expressions | All 23 construct kinds tracked by `validate.owl_constructs()` are in use: functional ×14, inverse-functional, transitive ×2, symmetric, irreflexive, inverses ×5, chains ×3, ∃, ∀, ¬, ⊓, ⊔, oneOf, hasValue, (qualified) cardinality, datatype facets, disjointWith, AllDisjointClasses, disjointUnionOf, AllDifferent. | A | `hasSelf`, `equivalentProperty`, `propertyDisjointWith` deliberately unused, reasons documented. |
| 5 | Ontology design and modelling | consistent, hierarchy, relations, domain/range, justified with evidence | 35 classes, 27 object + 16 datatype properties, every property has domain and range, reuse of schema.org / PROV-O / SKOS / DC by subclass and subproperty, n-ary `TrustAssessment`, SupportedClaim/DisputedClaim intentionally *not* disjoint (keeps disagreement visible). Design log in report §7. | A | — |
| 6 | Implementation of RDF/OWL | correct syntax, validates in standard tools | Turtle parsed by RDFLib, RDF/XML (`newscred-full.owl`) opens in Protégé 5.6, HermiT consistent, SHACL conforms, `shapes/invalid-example.ttl` gives 5 intended violations. 1,772 ABox + 852 TBox triples, 0 blank-node individuals. | A | Screenshot of Protégé with HermiT running belongs in the report (take it on the Windows laptop). |
| 7 | Query correctness | all queries accurate and match questions | 17 queries run in the test suite; q09 ASK is false; q04 and q06 are recomputed independently in Python and match (`test_scorecard_and_unverified_queries_match_an_independent_python_count`); checkedBy inferred = hand-computed chain (26 pairs). | A | — |
| 8 | Query complexity & efficiency | FILTER, OPTIONAL, aggregates used efficiently | All four forms; FILTER, OPTIONAL, UNION, NOT EXISTS, MINUS, BIND, VALUES, subquery, all six property-path operators, GROUP BY/HAVING, COUNT/SUM/MIN/MAX/SAMPLE/GROUP_CONCAT, LIMIT/OFFSET, federated SERVICE. Parameters are bound early with VALUES. | A | — |
| 9 | Result presentation | well formatted, labelled, sorted/limited | Every SELECT has ORDER BY; LIMIT where lists can grow; labels instead of IRIs; web UI shows typed tables with row count and time, chart toggle for numeric columns, graph view for CONSTRUCT, pass/fail verdict for ASK. | A | — |
| 10 | SPARQL design and execution | complex, efficient, functions/filters/joins | q01 (path + NOT EXISTS + COALESCE + HAVING MIN), q15 (subquery), q16 (`\|`, `^`, `*`, MINUS), q17 (REGEX, `+`, `?`), f01 (SERVICE). | A | — |
| 11 | Use of reasoning | class inference, property chains to enrich knowledge | 410 inferred triples (238 property assertions over 10 properties); 12 defined classes populated by the reasoner (q11); three property chains; owlrl + HermiT compared; TrustedSourceArticle shows closure by functional properties. | A | — |
| 12 | Integration and application (ontology browsing) | web-based ontology browser | Ontology tab: class tree, defined-class badges, individuals, asserted vs inferred statements, neighbourhood graph. | A | — |
| 13 | Application (integration) | ontology + SPARQL solve a real problem | Recommend tab runs q01 + agent: credibility score, bias indicator, warnings and an evidence path per article; low-trust-for-topic sources held back. Ask tab grounds an LLM in the graph with checked citations. | A | Grounded vs baseline on two models: llama3.2:3b (development) 78.3% vs 15.0% accuracy; Gemini flash-lite (production) 95.0% vs 6.7%, hallucination 5.0% vs 68.3%; traceability 100%; manual review of the sheet still to do. |
| 14 | Application (demonstration) | clear demonstration of applicability and innovation | `docs/demo/newscred-demo.mp4` (1:47, recorded from the running app), embedded in the final deck; four usage scenarios in the Guide tab. | A | Live demo in the viva: rehearse the 5-minute path in the viva guide. |
| 15 | Application (visualisation) | visualisation of query results | Bar chart for numeric results (q06), graph view for CONSTRUCT (q08), credibility rings, evidence-path steps. | A | — |
| 16 | Clarity of documentation | comprehensive, structured, with examples | README (install, every command with expected output, Windows and macOS), this file, `docs/LECTURE_ALIGNMENT.md`, query headers (title, features, description), docstrings, technical report. | A | — |
| 17 | Presentation and documentation | professional report, diagrams, consistent academic style | Technical report on the course template, ontology diagram, architecture diagram, tables, Harvard references. | A/B | Report figures should be checked once more in Word on Windows (fonts, page breaks). |

## Open items that only the team can close

1. **LLM evaluation, manual check.** The run on 30 Nov 2026 (llama3.2:3b, `docs/evaluation/`) is scored automatically.
   Go through `*_manual_review.csv`, fill `human_outcome`, and adjust the report only if a human judgement differs.
2. **Protégé screenshot** with HermiT's inferred hierarchy, for the report's figures.
3. **Names and IDs** on the report cover page.
4. **AI-use statement.** Parts of the code and documents were drafted with an AI assistant. Follow the module's AI-use
   policy, declare it as required, and make sure each team member can explain every part (the viva guide is written for that).
