"""Load the SPARQL query collection (queries/*.rq), fill parameters and run it.

Each .rq file starts with '# key: value' header lines (title, type, features, param, description). A '#PARAMS' marker
inside the WHERE clause is replaced with a VALUES block, which works identically on RDFLib and on remote stores.
"""

from __future__ import annotations

import argparse
import json
from dataclasses import dataclass, field
from pathlib import Path

from . import config, store


@dataclass
class Param:
    name: str
    cls: str
    default: str


@dataclass
class StoredQuery:
    id: str
    path: Path
    title: str
    kind: str
    features: str
    description: str
    params: list[Param] = field(default_factory=list)
    body: str = ""

    def render(self, values: dict[str, str] | None = None) -> str:
        values = values or {}
        lines = []
        for p in self.params:
            iri = store.expand(values.get(p.name) or p.default)
            lines.append(f"VALUES ?{p.name} {{ <{iri}> }}")
        return self.body.replace("#PARAMS", "\n  ".join(lines))

    def as_json(self) -> dict:
        return {
            "id": self.id, "title": self.title, "type": self.kind, "features": self.features,
            "description": self.description,
            "params": [{"name": p.name, "class": p.cls, "default": p.default} for p in self.params],
            "sparql": self.body,
        }


def parse(path: Path) -> StoredQuery:
    meta: dict[str, list[str]] = {}
    body_lines = []
    last_key = None
    for line in path.read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if stripped.startswith("#") and not stripped.startswith("#PARAMS") and not body_lines:
            text = stripped.lstrip("#").strip()
            if ":" in text and text.split(":", 1)[0].isidentifier():
                last_key, value = (part.strip() for part in text.split(":", 1))
                meta.setdefault(last_key, []).append(value)
            elif last_key:
                meta[last_key][-1] += " " + text
            continue
        body_lines.append(line)
    params = []
    for spec in meta.get("param", []):
        name, cls, default = (part.strip() for part in spec.split("|"))
        params.append(Param(name, cls, default))
    return StoredQuery(
        id=path.stem.split("_")[0],
        path=path,
        title=meta.get("title", [path.stem])[0],
        kind=meta.get("type", ["SELECT"])[0],
        features=meta.get("features", [""])[0],
        description=meta.get("description", [""])[0],
        params=params,
        body="\n".join(body_lines).strip() + "\n",
    )


def load_all() -> list[StoredQuery]:
    return [parse(p) for p in sorted(config.QUERIES_DIR.glob("q*.rq"))]


def get(query_id: str) -> StoredQuery:
    for q in load_all():
        if q.id == query_id:
            return q
    raise KeyError(query_id)


def run_federated() -> None:
    """Run queries/federated/*.rq. These use SERVICE, so they bypass the read-only guard that protects the web endpoint."""
    out_dir = config.QUERIES_DIR / "results"
    for path in sorted((config.QUERIES_DIR / "federated").glob("f*.rq")):
        q = parse(path)
        print(f"\n=== {q.id} [{q.kind}] {q.title}")
        try:
            result = store.run(q.render(), enforce_read_only=False)
        except Exception as exc:  # the public endpoint is often busy (HTTP 429/502); keep the last saved result
            print(f"  remote endpoint failed ({exc}); try again later. Last saved result: queries/results/{q.id}.json")
            continue
        for row in result.rows:
            print("  " + " | ".join(row[v] for v in result.variables))
        print(f"  ({len(result.rows)} rows)")
        out_dir.mkdir(exist_ok=True)
        (out_dir / f"{q.id}.json").write_text(json.dumps(result.as_json(), indent=2, ensure_ascii=False), encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description="Run the NewsCred SPARQL query collection.")
    parser.add_argument("ids", nargs="*", help="query ids such as q01 (default: all)")
    parser.add_argument("--param", action="append", default=[], help="name=value, e.g. user=res:user/omar")
    parser.add_argument("--save", action="store_true", help="write results to queries/results/<id>.json")
    args = parser.parse_args()
    values = dict(item.split("=", 1) for item in args.param)
    out_dir = config.QUERIES_DIR / "results"
    for q in load_all():
        if args.ids and q.id not in args.ids:
            continue
        result = store.run(q.render(values))
        print(f"\n=== {q.id} [{q.kind}] {q.title}")
        if result.kind == "ASK":
            print("answer:", result.boolean)
        elif result.kind == "SELECT":
            for row in result.rows:
                print("  " + " | ".join(row[v] for v in result.variables))
            print(f"  ({len(result.rows)} rows)")
        else:
            print(f"  ({len(result.rows)} triples)")
        if args.save:
            out_dir.mkdir(exist_ok=True)
            (out_dir / f"{q.id}.json").write_text(json.dumps(result.as_json(), indent=2, ensure_ascii=False),
                                                  encoding="utf-8")


if __name__ == "__main__":
    main()
