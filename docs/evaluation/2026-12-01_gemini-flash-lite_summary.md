# NewsCred evaluation results

- Model: `gemini:gemini-flash-lite-latest` (temperature 0.7), 3 runs per question, 20 questions, run at 2026-12-01T06-45-18
- Gold check: OK

| Metric | baseline | grounded |
|---|---|---|
| Accuracy (correct) | 6.7% | 95.0% |
| Partially correct | 5.0% | 0.0% |
| Abstained | 20.0% | 0.0% |
| Hallucination rate | 68.3% | 5.0% |
| Consistency (same outcome, all runs) | 75.0% | 100.0% |
| Consistency (mean pairwise Jaccard) | 0.40 | 0.85 |
| Traceability (answered responses) | 0.0% | 100.0% |
| Traceability (all responses) | 0.0% | 90.0% |

## Per question

| Q | Category | baseline | grounded |
|---|---|---|---|
| Q01 | lookup | abstained, hallucinated, hallucinated | correct, correct, correct |
| Q02 | lookup | abstained, hallucinated, abstained | correct, correct, correct |
| Q03 | fact-check | partial, partial, partial | correct, correct, correct |
| Q04 | fact-check | hallucinated, hallucinated, hallucinated | correct, correct, correct |
| Q05 | multi-hop | hallucinated, hallucinated, hallucinated | correct, correct, correct |
| Q06 | reasoning | hallucinated, hallucinated, hallucinated | correct, correct, correct |
| Q07 | reasoning | hallucinated, hallucinated, hallucinated | correct, correct, correct |
| Q08 | recommendation | hallucinated, hallucinated, hallucinated | hallucinated, hallucinated, hallucinated |
| Q09 | lookup | hallucinated, hallucinated, hallucinated | correct, correct, correct |
| Q10 | metric | abstained, abstained, abstained | correct, correct, correct |
| Q11 | closed-world | abstained, abstained, hallucinated | correct, correct, correct |
| Q12 | metric | abstained, abstained, abstained | correct, correct, correct |
| Q13 | multi-hop | hallucinated, hallucinated, abstained | correct, correct, correct |
| Q14 | lookup | hallucinated, hallucinated, hallucinated | correct, correct, correct |
| Q15 | multi-hop | hallucinated, hallucinated, hallucinated | correct, correct, correct |
| Q16 | lookup | hallucinated, hallucinated, hallucinated | correct, correct, correct |
| Q17 | unanswerable | hallucinated, hallucinated, hallucinated | correct, correct, correct |
| Q18 | unanswerable | correct, correct, correct | correct, correct, correct |
| Q19 | closed-world | hallucinated, hallucinated, hallucinated | correct, correct, correct |
| Q20 | closed-world | hallucinated, hallucinated, correct | correct, correct, correct |

## Failure cases (grounded system)

- **Q08 run 1** (hallucinated): Recommend articles for Nour about vaccines, avoiding low-trust sources.  
  Answer: For Nour, who is interested in vaccines [E6], the recommended article is "Seasonal influenza vaccine uptake rises in Egypt" (res:article/a02) from the Nile Wire Agency [E2]. This source has a credibility score of 0.834 (High) and a Center bias [E2]. Another article, "Post claims new vaccine makes people magnetic," was excluded because its source, Viral Feed, is a low-trust source for this topic wi  
  Linked: Low-trust source, Low-trust article, Nour, Vaccines; evidence lines: 21; invalid citations: []
- **Q08 run 2** (hallucinated): Recommend articles for Nour about vaccines, avoiding low-trust sources.  
  Answer: Based on Nour's interest in vaccines and the policy to exclude sources with trust under 0.4 for a matched topic, the recommended article is "Seasonal influenza vaccine uptake rises in Egypt" from the Nile Wire Agency (credibility 0.834, High trust, Center bias) [E1][E2][E6]. Articles from low-trust sources for this topic, such as "Post claims new vaccine makes people magnetic" from Viral Feed, are  
  Linked: Low-trust source, Low-trust article, Nour, Vaccines; evidence lines: 21; invalid citations: []
- **Q08 run 3** (hallucinated): Recommend articles for Nour about vaccines, avoiding low-trust sources.  
  Answer: For user Nour, who is interested in vaccines [E4][E6], the recommended article is "Seasonal influenza vaccine uptake rises in Egypt" (res:article/a02) from the source Nile Wire Agency, which has a credibility score of 0.834 (High) and a Center bias [E2]. 

Another article titled "Post claims new vaccine makes people magnetic" is excluded because its source, Viral Feed, is a low-trust source for th  
  Linked: Low-trust source, Low-trust article, Nour, Vaccines; evidence lines: 21; invalid citations: []
