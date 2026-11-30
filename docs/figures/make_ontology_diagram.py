"""Draw the NewsCred TBox (named classes, subclass links, object properties with domain → range) with Graphviz.

Run:  python docs/figures/make_ontology_diagram.py   (needs the `dot` program)
"""
import subprocess
from pathlib import Path

from rdflib import Graph
from rdflib.namespace import OWL, RDF, RDFS

ROOT = Path(__file__).resolve().parents[2]
NC = "https://w3id.org/newscred/ontology#"
g = Graph().parse(ROOT / "ontology" / "newscred-ontology.ttl")
short = lambda u: str(u).replace(NC, "")
named = {c for c in g.subjects(RDF.type, OWL.Class) if str(c).startswith(NC)}
defined = {c for c in named if (c, OWL.equivalentClass, None) in g and short(c) not in {"VerdictCategory", "BiasCategory"}}

lines = ['digraph onto {', 'rankdir=LR; bgcolor="white"; pad=0.3; nodesep=0.25; ranksep=0.6; splines=true;',
         'node [shape=box, style="rounded,filled", fontname="Helvetica", fontsize=10, fillcolor="#f8fafc", color="#64748b"];',
         'edge [fontname="Helvetica", fontsize=8, color="#475569", arrowsize=0.6];']
for c in sorted(named, key=short):
    if c in defined:
        lines.append(f'"{short(c)}" [fillcolor="#ede9fe", color="#7c3aed", label="{short(c)}\\n(defined ≡)"];')
    else:
        lines.append(f'"{short(c)}";')
for c in named:
    for sup in g.objects(c, RDFS.subClassOf):
        if sup in named:
            lines.append(f'"{short(c)}" -> "{short(sup)}" [arrowhead=empty, style=dashed, color="#94a3b8"];')
# a defined class points to the class its definition starts from (the first member of its intersection)
for c in defined:
    for eq in g.objects(c, OWL.equivalentClass):
        lst = g.value(eq, OWL.intersectionOf)
        first = g.value(lst, RDF.first) if lst is not None else None
        if first in named:
            lines.append(f'"{short(c)}" -> "{short(first)}" [arrowhead=empty, style=dotted, color="#7c3aed"];')
for p in sorted(g.subjects(RDF.type, OWL.ObjectProperty), key=short):
    d, r = g.value(p, RDFS.domain), g.value(p, RDFS.range)
    if d in named and r in named and (p, OWL.inverseOf, None) not in g or (d in named and r in named and short(p) in {"publishedBy", "writtenBy", "makesClaim", "hasFactCheck", "assessesSource"}):
        chars = [str(t).rsplit("#", 1)[-1].replace("Property", "") for t in g.objects(p, RDF.type) if t != OWL.ObjectProperty]
        lab = short(p) + (f" [{', '.join(chars)}]" if chars else "")
        lines.append(f'"{short(d)}" -> "{short(r)}" [label="{lab}"];')
lines.append('}')
dot = ROOT / "docs" / "figures" / "ontology-overview.dot"
dot.write_text("\n".join(lines), encoding="utf-8")
subprocess.run(["dot", "-Tpng", "-Gdpi=170", str(dot), "-o", str(dot.with_suffix(".png"))], check=True)
print("wrote", dot.with_suffix(".png"))
