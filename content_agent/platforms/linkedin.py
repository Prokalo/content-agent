"""LinkedIn: a concise technical breakdown plus a code-drawn diagram.
No image model is involved: Claude returns the graph as data and graph_svg draws it."""

from __future__ import annotations

import re
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from ..generation import banned_phrases, clean, empty, no_dashes, no_emoji, no_hashtags, no_urls, too_long, too_many_words
from ..graph_svg import GEdge, GNode, LayoutError, render_svg


class Node(BaseModel):
    id: str = Field(description="short unique id, e.g. n1")
    label: str = Field(description="one to three keywords, at most 24 characters")
    type: Literal["input", "process", "highlight", "output"] = Field(
        description="input for what goes in, output for the result, highlight for the one part the post is about")


class Edge(BaseModel):
    model_config = ConfigDict(populate_by_name=True)
    from_: str = Field(alias="from", description="id of the node the arrow starts at")
    to: str = Field(description="id of the node the arrow points to")
    label: str = Field(default="", description="optional, at most 16 characters")


class Component(BaseModel):
    name: str = Field(description="the part's name, a few words")
    function: str = Field(description="what it does, at most 18 words")


class LinkedInPost(BaseModel):
    category: str = Field(description="topic tag for the badge, 1 or 2 words, e.g. Agents")
    thesis: str = Field(description="one direct sentence, at most 140 characters")
    mechanism: str = Field(description="2 or 3 technical sentences on how it works, at most 400 characters")
    components: list[Component] = Field(description="3 or 4 parts of the system")
    result_or_tradeoff: str = Field(description="one concrete technical takeaway, at most 160 characters")
    diagram_title: str = Field(description="at most 50 characters")
    nodes: list[Node] = Field(description="4 to 7 nodes")
    edges: list[Edge] = Field(description="directed arrows between node ids")


TEXT_FIELDS = {"thesis": 140, "mechanism": 400, "result_or_tradeoff": 160, "diagram_title": 50, "category": 20}


def sentences(text: str) -> int:
    return len([s for s in re.split(r"(?<=[.!?])\s+", text.strip()) if s])


def graph(post: LinkedInPost) -> tuple[list[GNode], list[GEdge]]:
    return ([GNode(n.id.strip(), clean(n.label), n.type) for n in post.nodes],
            [GEdge(e.from_.strip(), e.to.strip(), clean(e.label)) for e in post.edges])


def diagram_svg(post: LinkedInPost) -> str:
    return render_svg(*graph(post))


def validate(post: LinkedInPost) -> list[str]:
    p: list[str] = []
    for name, limit in TEXT_FIELDS.items():
        value = getattr(post, name)
        p += empty(name, value) + too_long(name, value, limit)
    n = sentences(post.mechanism)
    if not 2 <= n <= 3:
        p.append(f"mechanism has {n} sentences; it needs 2 or 3")
    if not 3 <= len(post.components) <= 4:
        p.append(f"components has {len(post.components)} items; it needs 3 or 4")
    for i, comp in enumerate(post.components, 1):
        p += empty(f"component {i} name", comp.name) + empty(f"component {i} function", comp.function)
        p += too_many_words(f"component {i} function", comp.function, 18)
    if not 4 <= len(post.nodes) <= 7:
        p.append(f"nodes has {len(post.nodes)} items; it needs 4 to 7")
    for nd in post.nodes:
        p += empty(f"node {nd.id} label", nd.label) + too_long(f"node {nd.id} label", nd.label, 24)
    for e in post.edges:
        p += too_long(f"edge {e.from_}->{e.to} label", e.label, 16)
    if not post.edges:
        p.append("edges is empty; connect the nodes")
    texts = [("thesis", post.thesis), ("mechanism", post.mechanism), ("result_or_tradeoff", post.result_or_tradeoff),
             ("diagram_title", post.diagram_title)] + [(f"component {c.name}", c.function) for c in post.components]
    for name, value in texts:
        for check in (no_hashtags, no_emoji, no_urls, no_dashes, banned_phrases):
            p += check(name, value)
    if not p:
        try:
            diagram_svg(post)
        except LayoutError as exc:
            p.append(f"the diagram does not fit: {exc}")
    return p


def assemble(post: LinkedInPost, source_url: str = "") -> str:
    """The post text, in a fixed order: thesis, mechanism, the parts, the takeaway, the source."""
    lines = [clean(post.thesis), "", clean(post.mechanism), "", "How it fits together:"]
    lines += [f"→ {clean(c.name)}: {clean(c.function)}" for c in post.components]
    lines += ["", clean(post.result_or_tradeoff)]
    if source_url:
        lines += ["", f"Source: {source_url.strip()}"]
    return "\n".join(lines)


INSTRUCTIONS = (
    "Fill the LinkedIn post fields for engineers. thesis: one direct sentence. mechanism: how it works, "
    "2 or 3 technical sentences. components: 3 or 4 parts with what each does. result_or_tradeoff: one "
    "concrete takeaway. Then a diagram of the same system: 4 to 7 nodes with keyword labels (no sentences), "
    "typed input, process, highlight or output, and arrows between them in the order things happen; at most "
    "one or two loops. Exactly one highlight node for the part the post is about. No hashtags, emoji, links, "
    "or em or en dashes; the source link is added by code."
)
