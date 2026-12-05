# NewsCred against the ISM 601 lectures

This file maps every OWL construct and SPARQL feature in NewsCred to the lecture where it was taught, using the
lecture's own names. Numbers come from `validate.owl_constructs()` and the reference run of `python -m newscred all`
on 30 November 2026 (HermiT + owlrl, 1,772 asserted ABox triples, 410 inferred, 852 TBox triples).

## 1. From ORM to OWL (Lectures 2, 4, 6)

The conceptual model was drawn in ORM first (`docs/NewsCred_ORM2_Model.orm.json`). Lecture 6 states the split we
followed: "OWL viewpoint is for reasoning, ORM viewpoint is for the integrity constraints". Each ORM construct went
to the place that can actually enforce or use it:

| ORM construct (Lectures 2, 4) | OWL 2 counterpart (Lecture 6) | In NewsCred | Integrity side (closed world) |
|---|---|---|---|
| Entity type | `owl:Class` | `Article`, `Claim`, `Source`, … (35 named classes) | SHACL node shapes |
| Value type | `owl:DatatypeProperty` with an XSD range | `headline` → `xsd:string`, `trustScore` → `xsd:float` | `sh:datatype` |
| Binary fact type between entity types | `owl:ObjectProperty` with `rdfs:domain` / `rdfs:range` | `publishedBy` Article → Source | `sh:class` |
| Internal uniqueness on one role ("at most one") | `owl:FunctionalProperty` ("similar to the uniqueness constraint in ORM") | `publishedBy`, `trustScore`, `issuedBy` (14 functional properties) | `sh:maxCount 1` |
| Uniqueness on the other role | `owl:InverseFunctionalProperty` | `hasFactCheck` (a report reviews one claim) | — |
| Mandatory role | existential or min-cardinality restriction | `Claim ⊑ ∃claimMadeIn.Article`, `UserProfile ⊑ ≥1 userInterest.Topic` | `sh:minCount 1` (OWL cannot detect the missing value) |
| Frequency constraint | (qualified) cardinality | `Article ⊑ =1 publishedBy.Source` | `sh:minCount` / `sh:maxCount` |
| Subtype | `rdfs:subClassOf` | `NewsAgency ⊑ Source` | — |
| Exclusive subtypes (exclusion constraint) | `owl:AllDisjointClasses`, `owl:disjointWith` | NewsAgency / Blog / SocialMediaPlatform | — |
| Exclusive and exhaustive subtypes | `owl:disjointUnionOf` | `VerdictCategory = Positive ⊔ Negative ⊔ Neutral` (disjoint) | — |
| Role subset constraint | `rdfs:subPropertyOf` ("similar to the subset constraint in ORM") | `reportsOn ⊑ coversTopic`, `issuedBy ⊑ prov:wasAttributedTo` | — |
| Value constraint (enumeration) | `owl:oneOf` (closed class / enumerated set) | six verdicts, five bias categories | `sh:in` |
| Range value constraint | datatype facet | `trustScore` in `xsd:float[< 0.4]` for LowTrustSource | `sh:minInclusive 0`, `sh:maxInclusive 1` |
| Ring constraint (acyclic) | not expressible in OWL 2 | topic hierarchy | SPARQL-based SHACL constraint (no `subTopicOf` cycle) |
| Ternary fact type | n-ary relation pattern (Lecture 6: "there is no ternary relationship in OWL") | `TrustAssessment`: source × topic → score | `sh:minCount 1 ; sh:maxCount 1` on each leg |

## 2. OWL 2 constructs used, in the lecture's order (Lectures 6 and 7)

### Class expression axioms
| Lecture name | Count | Where |
|---|---|---|
| Subclass axioms | many | `NewsReport ⊑ Article`, `Article ⊑ schema:NewsArticle ⊓ prov:Entity` |
| Equivalent classes | 14 | the 12 defined classes below plus 2 enumerations |
| Disjoint classes (`owl:AllDisjointClasses`, `owl:disjointWith`) | 4 + 2 | top-level classes, source kinds, entity kinds, verdict groups; `OpinionArticle` vs `NewsReport`; `HighTrustSource` vs `LowTrustSource` |
| Disjoint union of class expressions | 1 | `VerdictCategory` |

### Object property axioms
| Lecture name | Where |
|---|---|
| Object subproperties | 23 `rdfs:subPropertyOf` axioms, 18 of them mappings to schema.org and 4 to PROV-O (v1.1.0) |
| Inverse object properties | `publishedBy`/`publishes`, `writtenBy`/`authorOf`, `makesClaim`/`claimMadeIn`, `hasFactCheck`/`reviewsClaim`, `assessesSource`/`hasTrustAssessment` |
| Domain and range | every object and datatype property |
| Functional object properties | 14 (object and datatype) |
| Inverse-functional object properties | `hasFactCheck` |
| Transitive, symmetric, irreflexive (OWL 2 property characteristics) | `subTopicOf`, `locatedIn`; `relatedTopic` |
| Property chains (OWL 2) | `reportsOn ∘ subTopicOf ⊑ coversTopic`, `makesClaim ∘ hasFactCheck ∘ issuedBy ⊑ checkedBy`, `basedIn ∘ locatedIn ⊑ basedIn` |

### Class expressions (constructors)
| Lecture name | DL notation | NewsCred class |
|---|---|---|
| Intersection | C ⊓ D | every defined class below |
| Union | C ⊔ D | domain of `homepage`: `Source ⊔ FactChecker` |
| Complement | ¬C | `TrustedSourceArticle` |
| Enumeration of individuals (closed class) | {a, b, …} | `VerdictCategory`, `BiasCategory`, with `owl:AllDifferent` as in Lecture 7 Example 2 |
| Existential quantification | ∃R.C | `CheckedClaim`, `FlaggedArticle`, `LowTrustArticle` |
| Universal quantification | ∀R.C | `Source ⊑ ∀hasBiasRating.BiasCategory`; `TrustedSourceArticle` |
| Individual value restriction | ∃R.{a} | `EgyptianSource` |
| Min / max / exact cardinality | ≥n R, ≤n R, =n R | `Article ⊑ =1 headline`, `Source ⊑ ≤1 trustScore`, `FactCheckReport ⊑ ≥1 reviewURL` |
| Qualified cardinality | =n R.C, ≥n R.C | `Article ⊑ =1 publishedBy.Source`, `FactCheckReport ⊑ =1 issuedBy.FactChecker` |
| Datatype restriction (facets) | ∃R.xsd:float[<0.4] | `LowTrustSource`, `HighTrustSource` |

The defined classes in DL notation (Lecture 7 writes `AvailableBook ≡ Book ⊓ ∀lentTo.¬Member`; ours follow the same form):

```
CheckedClaim        ≡ Claim ⊓ ∃hasFactCheck.FactCheckReport
SupportedClaim      ≡ Claim ⊓ ∃hasFactCheck.(∃hasNormalizedVerdict.PositiveVerdict)
DisputedClaim       ≡ Claim ⊓ ∃hasFactCheck.(∃hasNormalizedVerdict.NegativeVerdict)
ContestedClaim      ≡ SupportedClaim ⊓ DisputedClaim
FlaggedArticle      ≡ Article ⊓ ∃makesClaim.DisputedClaim
ContestedArticle    ≡ Article ⊓ ∃makesClaim.ContestedClaim
FactCheckedArticle  ≡ Article ⊓ ∃makesClaim.CheckedClaim
LowTrustSource      ≡ Source ⊓ ∃trustScore.xsd:float[< 0.4]
HighTrustSource     ≡ Source ⊓ ∃trustScore.xsd:float[≥ 0.7]
LowTrustArticle     ≡ Article ⊓ ∃publishedBy.LowTrustSource
TrustedSourceArticle≡ Article ⊓ ∀publishedBy.¬LowTrustSource
EgyptianSource      ≡ Source ⊓ ∃basedIn.{egypt}
```

### Assertions
| Lecture name | Where |
|---|---|
| Individual inequality (`owl:differentFrom` / `owl:AllDifferent`) | the six verdicts and five bias categories |
| Individual equality (`owl:sameAs`) | used for the 20 DBpedia links (v1.1.0), and only when two independent graphs agree: the DBpedia resource must itself declare `owl:sameAs` the Wikidata item we matched, and be named exactly like our label. A Wikidata match alone stays the annotation `nc:wikidataMatch`, so a single unreviewed external match cannot change reasoning (Lecture 6 shows `owl:sameAs` for linking datasets; Lecture 9 discusses the risk of wrong links, and DBpedia's own links show it: it equates Alexandria, Egypt with Alexandria, Virginia). SHACL rejects a DBpedia link that contradicts the Wikidata match. |

### Constructs we chose not to use, and why
| Construct | Reason |
|---|---|
| `owl:hasSelf` (Lecture 7 Example 6) | No NewsCred relation is meaningfully reflexive. `relatedTopic` is declared irreflexive instead. |
| `owl:equivalentProperty` | We map to schema.org and PROV-O with `rdfs:subPropertyOf`, because our meaning is narrower than theirs; equivalence would import their wider meaning. |
| `owl:propertyDisjointWith` | Every candidate pair already has disjoint domains or ranges, so the axiom would add nothing a reasoner could use. |
| `owl:sameAs` | See above. |

## 3. OWL 2 profiles and the two reasoners (Lectures 4, 5, 6)

Lecture 6 lists the OWL 2 profiles EL, QL and RL. NewsCred is an OWL 2 DL ontology (SROIQ(D)), checked consistent by
HermiT, the reasoner Protégé uses. The pipeline also runs owlrl, a forward-chaining OWL 2 RL engine, and keeps the union of
both results. What each one derives:

| Inference | owlrl (OWL 2 RL) | HermiT (OWL 2 DL) |
|---|---|---|
| inverses, transitivity, symmetry, property chains, sub-properties | yes | yes (owlready2 does not write sub-property assertions back) |
| `∃R.C` defined classes | yes | yes |
| datatype facets (`LowTrustSource`, `HighTrustSource`, `LowTrustArticle`) | no | yes |
| `∀R.¬C` with closure by functional properties (`TrustedSourceArticle`) | no | yes |
| `owl:disjointUnionOf` | not in RL (so the pairwise `AllDisjointClasses` is kept as well) | yes |

## 4. Open world vs closed world (Lecture 7, Example 1)

Lecture 7 warns that for "Book C has no loans recorded", a reasoner "will not automatically accept" that it is
available: "OWL does not assume that missing information means none". NewsCred shows the same effect three ways:

1. `TrustedSourceArticle ≡ Article ⊓ ∀publishedBy.¬LowTrustSource` is inferred for 19 of 24 articles only because the
   publisher is closed off: `publishedBy` is functional (and `Article ⊑ =1 publishedBy.Source`), and `trustScore` is
   functional (and `Source ⊑ ≤1 trustScore`). We tested this: with the trust-score closure removed, HermiT infers only the
   8 articles whose publisher is a `HighTrustSource` (declared disjoint from `LowTrustSource`).
2. "Claims with no fact-check" cannot be an OWL class. Query q04 answers it with `FILTER NOT EXISTS`, for this graph only,
   and the agent words the result as "no fact-check found", never "false".
3. Cardinality restrictions such as `Article ⊑ =1 headline` never flag a missing headline in OWL. SHACL
   (`sh:minCount 1`) does, and `shapes/invalid-example.ttl` shows five violations being caught.

## 5. SPARQL features (Lecture 8)

| Lecture 8 topic | Queries |
|---|---|
| Four query forms: SELECT, CONSTRUCT, ASK, DESCRIBE | 15 SELECT (q01–q06, q11–q19), 3 CONSTRUCT (q07, q08, q20), ASK (q09), DESCRIBE (q10) |
| Basic graph patterns and joins | all |
| FILTER (comparison, logical, `lang`, `REGEX`) | q01, q09, q13, q15, q16, q17 |
| OPTIONAL (left outer join) | q01, q02, q06, q07, q08, q11, q14, q17 |
| UNION | q03, q05, q09, q17 |
| Negation: `FILTER NOT EXISTS` | q01, q04, q09 |
| Negation: `MINUS` | q16 (opinion articles removed) |
| Aggregates and solution modifiers: `COUNT`, `SUM`, `MIN`, `MAX`, `SAMPLE`, `GROUP_CONCAT`, `GROUP BY`, `HAVING`, `ORDER BY`, `LIMIT`, `OFFSET` | q01, q05, q06, q11–q17 |
| `BIND`, `VALUES`, subqueries | BIND: q01, q03, q11, q13, q16; VALUES: q11 and every parameterised query (`#PARAMS` → `VALUES`); subquery: q15 |
| Property paths: sequence `/`, alternative `\|`, inverse `^`, `*`, `+`, `?` | `/` and `*` q01; `\|`, `^`, `*` q16; `+` and `?` q17 |
| Federated queries with `SERVICE` | `queries/federated/f01_wikidata_population.rq` (run with `python -m newscred federated`) |
| Entailment ("SPARQL can query RDF, RDFS and OWL entailments") | queries run over asserted + inferred triples; q11, q12, q14 only return rows because of reasoning |

Lecture 8's tip for `SERVICE` is "keep remote patterns selective, bind early". f01 sends only the Wikidata IRIs already
linked in the local graph. The web endpoint refuses `SERVICE` (and every update keyword) so a visitor cannot make the
server call arbitrary URLs; the federated query runs from the command line only.

## 6. Linked data and ontology engineering (Lectures 1, 9, 10)

- Linked Data principles (Lecture 1, 9): HTTP IRIs under `https://w3id.org/newscred/`, readable slugs, reuse of
  schema.org, PROV-O, SKOS and Dublin Core, links to Wikidata and DBpedia (`owl:sameAs`, q18), and q07 / q20
  republish fact-checks and articles as schema.org ClaimReview / NewsArticle. q20 is written only in schema.org terms
  and q19 only in PROV-O terms for its provenance chain; both are answered through the alignment axioms by reasoning.
- Ontology Development 101 (Noy and McGuinness; Lecture 10): scope and competency questions first (CQ1–CQ6, attached
  to terms with `nc:competencyQuestion`), reuse of existing vocabularies, class hierarchy, properties, facets
  (restrictions), then individuals.
- Types of ontologies (Lecture 5, 10): NewsCred is an application ontology that sits under domain vocabularies
  (schema.org, PROV-O) and does not try to be an upper ontology.
- SKOS vs OWL (Lecture 9): topics are `skos:Concept`s for labelling, but the hierarchy that the reasoner uses is the
  local transitive `subTopicOf`, because `skos:broader` is not transitive and is not meant for OWL inference.
