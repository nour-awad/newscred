# NewsCred final presentation: speaker script

A script for the 16-slide deck (`docs/deliverables/NewsCred-Final-Presentation.pptx`), followed by spoken answers to the
four discussion questions. It is written to be said aloud. Timings add up to about 15 minutes for the slides; split them
between the two of us as marked (**[U]** Ummulkhair, **[N]** Nour), or change the split as you like.

Read it in your own words rather than word for word. The doctor will ask follow-ups, so make sure you can explain every
sentence; the viva guide (`docs/VIVA_GUIDE.md`) has the reasons behind each choice.

---

## Part 1: The slides

### Slide 1 · Title and agenda (30 s) [U]
> Good morning. We are Ummulkhair and Nour, and our project is NewsCred: an ontology-grounded news recommender with
> traceable credibility evidence. It is our answer to Option B of the coursework, personalised news and misinformation
> detection. We'll go from the problem, through the ontology, the data, reasoning and SPARQL, to the running application
> and how we evaluated it. The right-hand list is our route for the next fifteen minutes.

### Slide 2 · Problem, goals and scope (1 min) [U]
> News quality differs by publisher and by topic. A source can be careful about economics and careless about health.
> Most recommenders ignore that, fact-check verdicts come in different scales, and when you ask a language model whether
> a story is reliable, it can simply invent an answer.
>
> Our answer is one semantic layer in which every credibility statement can be traced to a fact-check report, the
> fact-checker who issued it, and a URL. We set four goals: recommend unread articles by topic and sub-topic; show a
> credibility score and a bias indicator; avoid sources that are low-trust *for the requested topic*; and let a language
> model answer only from graph evidence.
>
> Out of scope: full article text, automatic claim detection and social-network spread. And one honesty point: all
> sources, articles and fact-checks are synthetic records on example.org, so nothing we show is a judgement about a real
> outlet.

### Slide 3 · Competency questions (1 min) [U]
> Before writing any OWL we fixed six competency questions, following Grüninger and Fox and the Ontology Development 101
> method from Lecture 10. CQ1: which unread articles match a reader's interests, and how trusted is each source on that
> topic? CQ2 is provenance, CQ3 is evidence for and against a claim, CQ4 is related articles, CQ5 is which claims have
> *no* fact-check, and CQ6 is what deserves a warning and why.
>
> The right column shows the SPARQL queries that answer each one. Every ontology term carries an annotation saying which
> question it serves, so a term no question needs is a candidate for removal.

### Slide 4 · Related work and methodology (1 min) [U]
> Surveys of fake-news detection, Shu et al. and Zhou and Zafarani, separate content-based classifiers from methods that
> use external evidence and source reputation. Evidence-based methods are explainable by construction, which is what a
> reader-facing warning needs. Vosoughi et al. showed false news spreads faster, so the warning has to come *before*
> reading. ClaimsKG already collects fact-checks as linked data; we add the link back to the reader: their topics, the
> article in front of them and the source's trust on that topic.
>
> Our method: competency questions, reuse of existing vocabularies, an ORM conceptual model, OWL 2 in Protégé, then
> population from CSV and a ClaimReview feed, validation with SHACL and two reasoners, and finally SPARQL, the agent and
> the language model.

### Slide 5 · Conceptual model (1 min) [N]
> Four groups of classes. Content: Article, with NewsReport and OpinionArticle, plus Claim, Topic and Entity. Agents:
> Source, with its three kinds, Author and FactChecker, all under PROV-O's Agent, because they are responsible for what
> they publish. Evidence and trust: FactCheckReport, VerdictCategory, TrustAssessment and BiasCategory. And the reader:
> UserProfile.
>
> Thirty-five classes, 27 object and 16 datatype properties, labelled in English and Arabic. The key decision is that a
> Claim is separate from the Article: a fact-check reviews a *statement*, not a web page, and one claim can be reviewed
> twice. One AllDisjointClasses axiom keeps the eleven top-level classes apart, so a typing error makes the ontology
> inconsistent straight away. The diagram shows the core: from Article to Claim, to FactCheckReport, to FactChecker.

### Slide 6 · Properties and OWL 2 constructs (1 min 15 s) [N]
> Every construct is here for a reason, not to tick a box. publishedBy is functional: one publisher per article, which is
> the ORM uniqueness constraint. hasFactCheck is inverse-functional: a report reviews one claim. subTopicOf and
> locatedIn are transitive. Three property chains turn multi-hop joins into single facts; for example
> makesClaim, then hasFactCheck, then issuedBy gives "checked by".
>
> Defined classes let the reasoner classify. We use existential and universal restrictions, a complement, hasValue,
> qualified cardinality ("exactly one publisher that is a Source"), datatype facets for the trust thresholds, two
> enumerations, and a disjoint union for verdict groups. All 23 construct kinds our checker tracks are in use.

### Slide 7 · Defined classes in Turtle (1 min) [N]
> Here are two definitions as they appear in the file. Nobody types these classes: an article becomes a FlaggedArticle
> because it makes a claim that a fact-checker disputed.
>
> The important decision is on the right. SupportedClaim and DisputedClaim are deliberately *not* disjoint. If they
> were, two fact-checkers who disagree would make the whole ontology inconsistent and the conflict would disappear behind
> an error. Instead the claim is inferred to be a ContestedClaim, and its article a ContestedArticle. In our data that is
> the hospital ransomware claim: one report says mostly accurate, another says exaggerated.

### Slide 8 · Data pipeline and SHACL (1 min) [U]
> The inputs are nine CSV files and a schema.org ClaimReview feed. The pipeline normalises text, checks dates, URLs and
> references, and logs every decision. We planted bad records on purpose: a duplicate, an unknown fact-checker, the date
> 31 February and a review of a claim that doesn't exist. All three bad ones were rejected and logged.
>
> OWL is open-world, so it can't tell us a headline is *missing*. SHACL closes that gap: required fields, URL patterns,
> trust between 0 and 1, allowed verdicts, and two SPARQL rules: a review can't predate its article, and topics can't form
> a cycle. The graph conforms, and a broken copy produces exactly five violations, which proves the shapes fire.
> Wikidata links are added only after exact label, type and country checks, as annotations, not owl:sameAs.

### Slide 9 · The governed trust model (1 min) [U]
> Trust is computed, never typed in. Each verdict has a score, True 1 down to False 0, and a source's trust is the sum
> plus one, over the number of claims plus two. That is Laplace smoothing: with no evidence a source sits at 0.5,
> unknown, rather than 0 or 1.
>
> Trust is also stored per topic, in a TrustAssessment individual, because "trust of this source on this topic" has
> three parts and OWL properties are binary. Below 0.4 is low trust and 0.7 or more is high trust; those thresholds are
> written once, as datatype facets in the ontology. The chart shows two sources below the line, Daily Spark Blog and
> Viral Feed. Query q06 produces this scorecard.

### Slide 10 · Reasoning results (1 min 15 s) [N]
> We run two reasoners. owlrl, a pure-Python OWL 2 RL engine, handles inverses, transitivity, chains and existential
> definitions. HermiT, the OWL 2 DL reasoner Protégé uses, adds the datatype-facet classes and the universal restriction.
> Together they add 410 triples, and the ontology is consistent.
>
> The table is produced by query q11; none of these memberships is asserted. Two examples: checkedBy is never asserted,
> it comes from the chain. Three sources become EgyptianSource only because they are based in Cairo, Alexandria or Giza.
>
> And the last line is the open-world lesson from Lecture 7: 19 of 24 articles are *provably* not from a low-trust source.
> The reasoner can prove that only because publishedBy and trustScore are functional, which closes the world for those
> articles. Remove that and it can prove it for only eight.

### Slide 11 · The SPARQL collection (1 min) [U]
> Seventeen stored queries, covering all four forms: thirteen SELECT, two CONSTRUCT, one ASK and one DESCRIBE. They use
> every property-path operator, OPTIONAL, UNION, both kinds of negation (FILTER NOT EXISTS and MINUS), REGEX, VALUES,
> subqueries, aggregates with GROUP BY and HAVING, and LIMIT and OFFSET.
>
> q07 exports our fact-checks as schema.org ClaimReview, q08 extracts the evidence subgraph for the language model, and
> q09 is an integrity check that must return false. A federated SERVICE query to Wikidata runs from the command line; the
> web endpoint is read-only, so a visitor can't make the server call other sites.

### Slide 12 · An advanced query and results (1 min) [U]
> This is q01, the heart of the recommender. It walks from the reader's interests down the topic tree with
> subTopicOf-star, removes articles already read with FILTER NOT EXISTS, prefers the topic-specific trust and falls back
> to overall trust with COALESCE, and keeps an article only if the *minimum* trust across matched topics is at least 0.4.
> MIN is deliberate: if an article touches two of your topics, the weaker one decides.
>
> Results: eight articles for our test reader. q13 shows Meridian Press is 0.75 overall but 0.625 on Politics. q14 finds
> the contested claim. q15 shows Elections is our weakest topic. q16 finds seven Egypt-related reports through Cairo,
> Aswan and Alexandria.

### Slide 13 · The application and the agent (45 s) [N]
> The web interface puts all of this in front of a user: an ontology browser that marks inferred statements, a SPARQL
> workbench with tables, charts and graph views, the recommender, the question box and a guide, in English and Arabic.
> The agent runs q01, applies the low-trust rule per topic and keeps the reason, then attaches the credibility label,
> the bias with its rater, and the fact-check evidence. No score comes from the language model, so the same input always
> gives the same recommendations.

### Slide 14 · Live demo (1 min 45 s, or live) [N]
> This is the application running. *(Play the video, or switch to the browser.)* We open "Flagged article" and the coffee
> article: the purple rows are inferred, for example "checked by VeriCheck Desk". In SPARQL, q06 as a chart, then the
> reasoning showcase, then the place query. In Recommend, Amira's feed: the top article scores 0.88, each card has an
> evidence path, and the held-back articles say why. Finally the Arabic, right-to-left view.

### Slide 15 · Language model grounding (1 min) [N]
> The language model never sees the whole graph. We map the question to ontology terms in English or Arabic, fetch a
> bounded neighbourhood, and give it numbered evidence lines. It must cite them. If there is no evidence we don't call the
> model at all; if its citations are invalid it gets one retry and then abstains.
>
> One honest limit: we check that a citation exists, not that it supports the sentence. Our evaluation set has 20
> questions in eight categories, each with a gold answer that is re-checked against the graph before every run.

### Slide 16 · Results, lessons and limitations (1 min 15 s) [U]
> We ran the same 20 questions, three times each, on two models, with and without the graph. In development we used a
> small local model, llama 3.2 with 3 billion parameters: accuracy rose from 15% to 78% and hallucination fell from 40%
> to 12%. In production, on the website, we use Google's Gemini flash-lite: with the graph it was right 95% of the time,
> gave the same outcome on every run, and every answer cited valid evidence; without the graph the same model invented an
> answer 68% of the time, for example a confident reliability verdict on Reuters, which isn't in our data. Gemini's
> remaining 5% is one question where it correctly named an excluded article and our scorer counted that as an error.
>
> Lessons: the open world shaped everything, so we used SHACL and SPARQL negation where OWL can't help; non-disjoint
> verdict classes turn disagreement into knowledge; datatype facets need HermiT. Limitations: small synthetic data, a
> simple score, uneven fact-check coverage, a simplified bias scale. Next: real ClaimReview feeds, semantic citation
> checking and a larger evaluation. Thank you, we're happy to take questions.

---

## Part 2: Answers to the four discussion questions

Each answer has a short spoken version (about one minute) and the detail you can fall back on if the doctor asks more.

### Q1. How will we connect our ontology with other ontologies?

**Spoken answer**
> We connect at two levels: the schema and the data.
>
> At the schema level, we reuse four standard vocabularies and link to them with subclass and sub-property axioms. Our
> Article is a subclass of schema.org NewsArticle and of PROV-O Entity; our FactCheckReport is a subclass of schema.org
> ClaimReview; Source, Author and FactChecker are PROV-O Agents; Topic is a SKOS Concept; headline is a sub-property of
> schema:headline and issuedBy a sub-property of prov:wasAttributedTo. We chose subclass, not equivalentClass, on purpose:
> our classes are narrower, an Article must have exactly one publisher, so declaring them equivalent would import a wider
> meaning and could make wrong inferences. Lecture 6 says equivalentClass is for when two terms mean exactly the same.
>
> At the data level, our real places and organisations are linked to Wikidata: 20 links, for example Egypt to Q79 and
> the WHO to Q7817. A match is accepted only if the label matches exactly, the Wikidata type is expected, and for a place
> the parent country agrees. Doubtful matches go to a review file; one candidate for "NASA" was a plant genus. We store
> the link as an annotation, nc:wikidataMatch, not owl:sameAs, so an unreviewed link can't change our reasoning. Once a
> person has checked it, it can be promoted to owl:sameAs, which is the Linked Data way of saying two IRIs name the same
> thing.
>
> And we connect outwards: query q07 rewrites our fact-checks as schema.org ClaimReview, the format Google and fact-check
> aggregators read.

**Detail you can show** (`ontology/newscred-ontology.ttl`, `data/external/wikidata-links.ttl`)

```turtle
nc:Article         rdfs:subClassOf schema:NewsArticle , prov:Entity .
nc:FactCheckReport rdfs:subClassOf schema:ClaimReview , prov:Entity .
nc:Source          rdfs:subClassOf prov:Agent .
nc:Topic           rdfs:subClassOf skos:Concept .
nc:issuedBy        rdfs:subPropertyOf prov:wasAttributedTo .

res:location/egypt nc:wikidataMatch wd:Q79 .          # annotation, reviewed before any owl:sameAs
```

| Alignment axiom | Meaning | When we use it |
|---|---|---|
| `rdfs:subClassOf` / `rdfs:subPropertyOf` | ours is narrower than theirs | schema.org, PROV-O, SKOS |
| `owl:equivalentClass` / `owl:equivalentProperty` | exactly the same meaning | only if both definitions match (we found no such case) |
| `owl:sameAs` | two IRIs name the same individual | Wikidata/DBpedia links after human review |
| `skos:exactMatch` / `skos:closeMatch` | concept mapping without OWL semantics | possible for our topics against another topic scheme |

### Q2. How can DBpedia be connected with other databases that provide richer information?

**Spoken answer**
> DBpedia is the hub of the Linked Open Data cloud from Lectures 1 and 9: it turns Wikipedia into RDF, and it links each
> resource to the same thing in other datasets with owl:sameAs. We checked this live. DBpedia's Egypt is linked to
> Wikidata Q79, to GeoNames 357994, to YAGO, to Freebase and to the VIAF library authority file. Each of those adds what
> DBpedia lacks: GeoNames has precise geography, Wikidata has curated statements with references, VIAF has library
> records, YAGO adds a clean type hierarchy.
>
> The links work at the schema level too. DBpedia's Country class is declared equivalent to schema.org Country and to
> Wikidata Q6256, "country". So a program that understands schema.org already understands part of DBpedia.
>
> To combine them you follow the sameAs links and join, either by downloading the linked descriptions, or with a
> federated SPARQL query using SERVICE, as in Lecture 8. We already do this in NewsCred: query f01 takes our places, follows
> our Wikidata links and asks the Wikidata endpoint for their populations, all in one query. For DBpedia the same pattern
> works, because DBpedia links back to Wikidata.

**Live results** (DBpedia SPARQL endpoint, 1 December 2026)

```sparql
SELECT ?same WHERE {
  dbr:Egypt owl:sameAs ?same .
  FILTER (CONTAINS(STR(?same), "wikidata") || CONTAINS(STR(?same), "geonames") ||
          CONTAINS(STR(?same), "yago")     || CONTAINS(STR(?same), "viaf")     || CONTAINS(STR(?same), "freebase"))
}
```
→ `wikidata.org/entity/Q79`, `sws.geonames.org/357994/`, `yago-knowledge.org/resource/Egypt`,
`viaf.org/viaf/130890862`, two Freebase IDs.

`dbo:Country owl:equivalentClass` → `schema:Country`, `wikidata:Q6256`.

**How we would join DBpedia into NewsCred** (same shape as our working f01 query):

```sparql
PREFIX dbo: <http://dbpedia.org/ontology/>
SELECT ?placeLabel ?dbp ?abstract WHERE {
  ?place a nc:Location ; rdfs:label ?placeLabel ; nc:wikidataMatch ?wd .
  FILTER (lang(?placeLabel) = "en")
  SERVICE <https://dbpedia.org/sparql> {
    ?dbp owl:sameAs ?wd ;                        # DBpedia → Wikidata link, followed backwards
         dbo:abstract ?abstract .
    FILTER (lang(?abstract) = "en")
  }
}
```

Caveat worth saying: `owl:sameAs` links in the LOD cloud are produced automatically and are sometimes wrong (Lecture 9
discusses this), which is why we keep ours as annotations until reviewed.

### Q3. Explore the RDFS of these datasets in relation to our work

**Spoken answer**
> "Exploring the RDFS" means asking a dataset for its schema: subClassOf, domain and range, just like the example queries
> at the end of Lecture 8. We did this on DBpedia for the classes that matter to us.
>
> Country sits under PopulatedPlace, under Place, under owl:Thing. Newspaper sits under PeriodicalLiterature, WrittenWork
> and Work. The property dbo:capital has domain PopulatedPlace and range City; dbo:headquarter goes from Organisation to
> PopulatedPlace; populationTotal is a nonNegativeInteger.
>
> That tells us how to map. Our Location lines up with dbo:Place, our Organization with dbo:Organisation, and a news
> outlet in our model is closer to dbo:Newspaper or schema:NewsMediaOrganization than to a generic Organisation. Our basedIn
> plays the role of dbo:headquarter. And because domain and range drive inference, we must map carefully: if we declared
> our basedIn a sub-property of dbo:headquarter, every Source would be inferred to be a dbo:Organisation, which is fine,
> but every place it points to would become a dbo:PopulatedPlace, which is not always true for a region or continent.
> That is the same mistake we made, and fixed, with the domain of homepage.

**Queries to run in the demo** (DBpedia endpoint)

```sparql
SELECT ?c WHERE { dbo:Country rdfs:subClassOf* ?c }                 # Country ⊑ PopulatedPlace ⊑ Place ⊑ Thing
SELECT ?c WHERE { dbo:Newspaper rdfs:subClassOf* ?c }               # ⊑ PeriodicalLiterature ⊑ WrittenWork ⊑ Work
SELECT ?p ?d ?r WHERE {
  VALUES ?p { dbo:capital dbo:headquarter dbo:populationTotal }
  OPTIONAL { ?p rdfs:domain ?d } OPTIONAL { ?p rdfs:range ?r } }
```

| NewsCred term | DBpedia | schema.org | Wikidata | Relation we would assert |
|---|---|---|---|---|
| nc:Location | dbo:Place | schema:Place | Q2221906 (geographic location) | subClassOf (already to schema:Place) |
| nc:Organization | dbo:Organisation | schema:Organization | Q43229 | subClassOf (already to schema:Organization) |
| nc:Source | (dbo:Newspaper is a Work, not an agent) | schema:NewsMediaOrganization | — | subClassOf schema:NewsMediaOrganization |
| nc:Article | dbo:WrittenWork | schema:NewsArticle | — | subClassOf (already to schema:NewsArticle) |
| nc:basedIn | dbo:headquarter (domain Organisation, range PopulatedPlace) | schema:location | P159 | closeMatch only: the ranges differ |

The same exploration on Wikidata uses P31 (instance of) and P279 (subclass of) instead of rdf:type and rdfs:subClassOf;
our enrichment script already checks P31 before it accepts a match.

### Q4. How do we use inference to build another RDF graph?

**Spoken answer**
> Inference is how we turn the graph we wrote into a bigger graph we can use. We do it in three ways.
>
> First, OWL reasoning. reason.py loads the ontology and the 1,772 asserted triples, runs owlrl and HermiT, and writes
> the *new* triples, 410 of them, into a separate RDF file, newscred-inferred.ttl. For example, from "the coffee article
> makes claim c10", "c10 has fact-check f11" and "f11 was issued by VeriCheck", the property chain produces "the coffee
> article is checked by VeriCheck". From the claim's False verdict, the defined classes produce "c10 is a DisputedClaim"
> and "the article is a FlaggedArticle". Keeping the inferred graph separate means we can always show which facts were
> derived, which the website marks in purple.
>
> Second, SPARQL CONSTRUCT, which Lecture 8 describes as building a new graph from a pattern. q07 builds a schema.org
> ClaimReview graph, 343 triples, from our vocabulary; q08 builds the evidence subgraph the language model reads. A
> CONSTRUCT can also act as a rule, for example to write the inferred checkedBy links into a store that has no reasoner.
>
> Third, computation that we record as RDF with provenance: the trust scores. They are calculated from the graph and
> stored back as triples, each one saying which activity generated it, with PROV-O. So the graph is: asserted data, plus
> reasoned triples, plus computed metrics, plus exported views, and each layer is traceable.

**Detail you can show**

```bash
PYTHONPATH=src python -m newscred reason      # writes data/newscred-inferred.ttl (410 triples)
```

```turtle
# data/newscred-inferred.ttl (excerpt): none of these is in the input data
res:article/a09 a nc:FlaggedArticle , nc:FactCheckedArticle , nc:TrustedSourceArticle ;
    nc:checkedBy res:factchecker/vericheck ;               # chain makesClaim ∘ hasFactCheck ∘ issuedBy
    nc:coversTopic res:topic/health .                      # chain reportsOn ∘ subTopicOf
res:claim/c10 a nc:DisputedClaim ; nc:claimMadeIn res:article/a09 .   # defined class; inverse property
res:source/nile-wire nc:basedIn res:location/egypt , res:location/africa .   # chain basedIn ∘ locatedIn
```

A CONSTRUCT that materialises the same chain as a rule, for a store without OWL reasoning:

```sparql
CONSTRUCT { ?article nc:checkedBy ?checker }
WHERE     { ?article nc:makesClaim/nc:hasFactCheck/nc:issuedBy ?checker }
```

| Way to build the new graph | Tool in NewsCred | Output |
|---|---|---|
| OWL 2 RL forward chaining | owlrl in `reason.py` | inverses, transitive closure, chains, ∃ classes |
| OWL 2 DL classification | HermiT through owlready2 | datatype-facet classes, ∀ + ¬ class |
| SPARQL CONSTRUCT | q07, q08 | ClaimReview export (343 triples), GraphRAG subgraph (18 triples for a09) |
| Computed metrics with provenance | `metrics.py` | trustScore, 36 TrustAssessments, `prov:wasGeneratedBy` |
| Store-side reasoning | GraphDB with the OWL2-RL ruleset | the same inferences, computed by the triple store |

Inferred counts to quote: coversTopic 50, hasTrustAssessment 36, claimMadeIn 30, reviewsClaim 27, checkedBy 26,
publishes 24, authorOf 24, basedIn 12, locatedIn 8, relatedTopic 1 (238 property assertions), plus class memberships.
