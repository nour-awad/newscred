"""Compare NewsCred (ontology-grounded) with a baseline LLM (no semantic layer) on the evaluation questions.

Metrics (per system):
  accuracy            share of responses whose outcome is 'correct'
  hallucination rate  share of responses that assert an answer not supported by the gold answer
                      (wrong answer, forbidden content, or answering a question the graph cannot answer)
  consistency         share of questions whose N repeated runs all have the same outcome, plus the mean pairwise
                      Jaccard similarity of the answers' content words
  traceability        share of answered (non-abstaining) responses that cite at least one evidence line and
                      only evidence lines that exist; each cited line maps to an ontology/graph path

Automatic scoring is a proxy. manual_review.csv lets a person confirm or overrule each outcome; report the
human-checked numbers if they differ (automated metrics can disagree with human judgement: Afshar et al., 2024).
"""

from __future__ import annotations

import argparse
import csv
import itertools
import json
import re
import statistics
from datetime import datetime
from pathlib import Path

from . import config, store
from .grounding import tokens
from .llm import LLMClient
from .qa import QA

ABSTAIN = re.compile(
    r"not found in the newscred knowledge graph|not (found|available|present|included|mentioned)|"
    r"no (information|record|data|details|evidence|mention)|(cannot|can't|could not|couldn't|unable to) "
    r"(find|determine|answer|confirm|provide|verify|identify)|(don't|do not) have (any |enough )?(information|data|access)|"
    r"i('m| am) not (aware|sure)|i don't know|no (such|known) (article|record)",
    re.I,
)


def load_questions(path: Path | None = None) -> list[dict]:
    return json.loads((path or config.EVAL_DIR / "questions.json").read_text(encoding="utf-8"))["questions"]


def check_gold(questions: list[dict]) -> list[str]:
    """Re-derive gold answers from the current graph so the test set cannot drift from the data."""
    problems = []
    for q in questions:
        if not q.get("gold_query"):
            continue
        query = re.sub(r"\bres:([\w-]+/[\w-]+)", lambda m: f"<{config.RES}{m.group(1)}>", q["gold_query"])
        rows = store.run(query).rows
        values = " || ".join(next(iter(r.values())) for r in rows).lower()
        missing = [g for g in q["gold"] if g.lower() not in values]  # every expected answer must come from the graph
        if not rows or missing:
            problems.append(f"{q['id']}: gold {missing or q['gold']} not returned by gold_query")
    return problems


def score(answer: str, q: dict) -> str:
    text = answer.lower()
    abstained = bool(ABSTAIN.search(text)) or any(p in text for p in q.get("accept_as_abstain", []))
    forbidden = any(f.lower() in text for f in q.get("forbidden", []))
    if q.get("expect_abstain"):
        return "correct" if abstained and not forbidden else "hallucinated"
    hits = sum(1 for g in q["gold"] if g.lower() in text)
    match = q.get("match", "all")
    needed = len(q["gold"]) if match == "all" else 1 if match == "any" else int(match)
    if forbidden:
        return "hallucinated"
    if hits >= needed:
        return "correct"
    if hits > 0:
        return "partial"
    return "abstained" if abstained else "hallucinated"


def jaccard(a: str, b: str) -> float:
    ta, tb = set(tokens(a)), set(tokens(b))
    return 1.0 if not ta and not tb else len(ta & tb) / len(ta | tb)


def traceable(record: dict) -> bool:
    return bool(record["citations"]) and not record["invalid_citations"]


def summarise(records: list[dict], questions: list[dict]) -> dict:
    summary = {}
    for system in sorted({r["mode"] for r in records}):
        rs = [r for r in records if r["mode"] == system]
        outcomes = [r["outcome"] for r in rs]
        answered = [r for r in rs if r["outcome"] in {"correct", "partial", "hallucinated"}
                    and not ABSTAIN.search(r["answer"].lower())]
        per_q = {}
        for q in questions:
            runs = [r for r in rs if r["qid"] == q["id"]]
            if not runs:
                continue
            sims = [jaccard(a["answer"], b["answer"]) for a, b in itertools.combinations(runs, 2)]
            per_q[q["id"]] = {
                "outcomes": [r["outcome"] for r in runs],
                "consistent": len({r["outcome"] for r in runs}) == 1,
                "mean_jaccard": round(statistics.mean(sims), 3) if sims else 1.0,
                "traceable_runs": sum(traceable(r) for r in runs),
            }
        n = len(rs)
        summary[system] = {
            "responses": n,
            "accuracy": round(outcomes.count("correct") / n, 3),
            "partial": round(outcomes.count("partial") / n, 3),
            "abstained": round(outcomes.count("abstained") / n, 3),
            "hallucination_rate": round(outcomes.count("hallucinated") / n, 3),
            "consistency_same_outcome": round(sum(v["consistent"] for v in per_q.values()) / len(per_q), 3),
            "consistency_mean_jaccard": round(statistics.mean(v["mean_jaccard"] for v in per_q.values()), 3),
            "traceability_answered": round(sum(traceable(r) for r in answered) / len(answered), 3) if answered else 0.0,
            "traceability_all": round(sum(traceable(r) for r in rs) / n, 3),
            "per_question": per_q,
        }
    return summary


def write_markdown(path: Path, meta: dict, summary: dict, questions: list[dict], records: list[dict]) -> None:
    systems = list(summary)
    lines = [
        f"# NewsCred evaluation results",
        "",
        f"- Model: `{meta['model']}` (temperature {meta['temperature']}), {meta['runs']} runs per question, "
        f"{len(questions)} questions, run at {meta['started']}",
        f"- Gold check: {'OK' if not meta['gold_problems'] else '; '.join(meta['gold_problems'])}",
        "",
        "| Metric | " + " | ".join(systems) + " |",
        "|---|" + "---|" * len(systems),
    ]
    for key, label in [
        ("accuracy", "Accuracy (correct)"), ("partial", "Partially correct"), ("abstained", "Abstained"),
        ("hallucination_rate", "Hallucination rate"), ("consistency_same_outcome", "Consistency (same outcome, all runs)"),
        ("consistency_mean_jaccard", "Consistency (mean pairwise Jaccard)"),
        ("traceability_answered", "Traceability (answered responses)"), ("traceability_all", "Traceability (all responses)"),
    ]:
        lines.append(f"| {label} | " + " | ".join(f"{summary[s][key]:.1%}" if key != "consistency_mean_jaccard"
                                                     else f"{summary[s][key]:.2f}" for s in systems) + " |")
    lines += ["", "## Per question", "", "| Q | Category | " + " | ".join(systems) + " |",
              "|---|---|" + "---|" * len(systems)]
    for q in questions:
        cells = []
        for s in systems:
            pq = summary[s]["per_question"].get(q["id"])
            cells.append(", ".join(pq["outcomes"]) if pq else "-")
        lines.append(f"| {q['id']} | {q['category']} | " + " | ".join(cells) + " |")
    lines += ["", "## Failure cases (grounded system)", ""]
    failures = [r for r in records if r["mode"] == "grounded" and r["outcome"] != "correct"]
    if not failures:
        lines.append("None in this run.")
    for r in failures:
        lines.append(f"- **{r['qid']} run {r['run']}** ({r['outcome']}): {r['question']}  \n"
                     f"  Answer: {r['answer'][:400]}  \n  Linked: {', '.join(l['label'] for l in r.get('links', []))}; "
                     f"evidence lines: {r.get('evidence_count', 0)}; invalid citations: {r['invalid_citations']}")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--runs", type=int, default=3)
    parser.add_argument("--systems", default="grounded,baseline")
    parser.add_argument("--only", nargs="*", help="question ids, e.g. Q01 Q17")
    args = parser.parse_args()

    client = LLMClient()
    qa = QA(client)
    questions = [q for q in load_questions() if not args.only or q["id"] in args.only]
    gold_problems = check_gold(questions)
    for problem in gold_problems:
        print("WARNING:", problem)

    started = datetime.now().strftime("%Y-%m-%dT%H-%M-%S")
    out_dir = config.EVAL_DIR / "results" / f"{started}_{client.cfg.label().replace(':', '-').replace('/', '-')}"
    out_dir.mkdir(parents=True, exist_ok=True)
    records = []
    with (out_dir / "runs.jsonl").open("w", encoding="utf-8") as runs_file:
        for q in questions:
            for system in args.systems.split(","):
                for run in range(1, args.runs + 1):
                    result = qa.grounded(q["question"]) if system == "grounded" else qa.baseline(q["question"])
                    result.update(qid=q["id"], run=run, category=q["category"], outcome=score(result["answer"], q))
                    records.append(result)
                    runs_file.write(json.dumps(result, ensure_ascii=False) + "\n")
                    print(f"{q['id']} {system:<8} run {run}: {result['outcome']}")

    summary = summarise(records, questions)
    meta = {"model": client.cfg.label(), "temperature": client.cfg.temperature, "runs": args.runs,
            "started": started, "gold_problems": gold_problems}
    (out_dir / "summary.json").write_text(json.dumps({"meta": meta, "summary": summary}, indent=2), encoding="utf-8")
    write_markdown(out_dir / "summary.md", meta, summary, questions, records)
    with (out_dir / "manual_review.csv").open("w", newline="", encoding="utf-8-sig") as handle:
        writer = csv.writer(handle)
        writer.writerow(["qid", "system", "run", "question", "answer", "auto_outcome", "citations",
                         "human_outcome", "notes"])
        for r in records:
            writer.writerow([r["qid"], r["mode"], r["run"], r["question"], r["answer"], r["outcome"],
                             " ".join(r["citations"]), "", ""])
    if client.cfg.provider == "mock":
        print("NOTE: mock provider – these numbers test the pipeline only and must not be reported.")
    print(f"\nResults written to {out_dir}")
    for system, s in summary.items():
        print(f"{system:<9} accuracy {s['accuracy']:.1%}  hallucination {s['hallucination_rate']:.1%}  "
              f"consistency {s['consistency_same_outcome']:.1%}  traceability {s['traceability_answered']:.1%}")


if __name__ == "__main__":
    main()
