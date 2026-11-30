"""Question answering: ontology-grounded (NewsCred) versus baseline (same LLM, no semantic layer)."""

from __future__ import annotations

import argparse
import json
import time

from .grounding import BASELINE_SYSTEM_PROMPT, SYSTEM_PROMPT, Retriever, build_prompt, cited_ids
from .llm import LLMClient


class QA:
    def __init__(self, client: LLMClient | None = None) -> None:
        self.client = client or LLMClient()
        self.retriever = Retriever()

    def grounded(self, question: str) -> dict:
        started = time.perf_counter()
        grounding = self.retriever.ground(question)
        valid = grounding.evidence_ids()
        by_id = {e.id: e for e in grounding.evidence}

        # Do not ask the model to answer when the graph has no evidence.
        if not valid:
            answer = "Not found in the NewsCred knowledge graph."
            citations = []
            status = "abstained_no_evidence"
        else:
            prompt = build_prompt(grounding)
            answer = self.client.chat(SYSTEM_PROMPT, prompt)
            citations = cited_ids(answer)

            # Accept only answers containing valid citations and no invalid IDs.
            valid_answer = bool(citations) and all(c in valid for c in citations)

            if not valid_answer:
                retry_prompt = (
                    f"{prompt}\n\n"
                    "IMPORTANT CORRECTION: Your previous response did not contain "
                    "valid evidence citations. Answer again using ONLY the evidence "
                    "above. Every factual statement must include its supporting "
                    "evidence ID exactly as written, such as [E3]. "
                    "Use only IDs that appear in the evidence. "
                    "If the evidence cannot answer the question, respond exactly: "
                    "\"Not found in the NewsCred knowledge graph.\""
                )
                answer = self.client.chat(SYSTEM_PROMPT, retry_prompt)
                citations = cited_ids(answer)
                valid_answer = bool(citations) and all(c in valid for c in citations)

            if valid_answer:
                status = "answered_with_valid_citations"
            else:
                answer = "Not found in the NewsCred knowledge graph."
                citations = []
                status = "abstained_untraceable"

        return {
            "mode": "grounded",
            "question": question,
            "answer": answer,
            "answer_status": status,
            "links": grounding.links,
            "intents": grounding.intents,
            "queries": grounding.sparql,
            "evidence_count": len(grounding.evidence),
            "evidence": [e.__dict__ for e in grounding.evidence],
            "citations": citations,
            "invalid_citations": sorted(set(citations) - valid),
            "cited_paths": [
                by_id[c].path for c in dict.fromkeys(citations) if c in by_id
            ],
            "seconds": round(time.perf_counter() - started, 2),
        }

    def baseline(self, question: str) -> dict:
        started = time.perf_counter()
        answer = self.client.chat(BASELINE_SYSTEM_PROMPT, question)
        return {
            "mode": "baseline",
            "question": question,
            "answer": answer,
            "citations": cited_ids(answer),
            "invalid_citations": cited_ids(answer),
            "cited_paths": [],
            "seconds": round(time.perf_counter() - started, 2),
        }


def main() -> None:
    parser = argparse.ArgumentParser(description="Ask NewsCred a question.")
    parser.add_argument("question")
    parser.add_argument("--baseline", action="store_true", help="also show the baseline LLM answer")
    parser.add_argument("--show-context", action="store_true")
    args = parser.parse_args()
    qa = QA()
    result = qa.grounded(args.question)
    if args.show_context:
        for e in result["evidence"]:
            print(f"[{e['id']}] {e['text']}{' [inferred]' if e['inferred'] else ''}")
        print()
    print(f"NewsCred ({qa.client.cfg.label()}):\n{result['answer']}\n")
    print("Traceability:", json.dumps({"citations": result["citations"], "invalid": result["invalid_citations"],
                                       "paths": result["cited_paths"]}, indent=2, ensure_ascii=False))
    if args.baseline:
        print(f"\nBaseline ({qa.client.cfg.label()}):\n{qa.baseline(args.question)['answer']}")


if __name__ == "__main__":
    main()
