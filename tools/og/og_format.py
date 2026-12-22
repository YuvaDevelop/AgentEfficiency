"""ObjectGraph (.og) format layer: Markdown transpiler, .og serializer/parser, fidelity check.

Implements the structural rules of "ObjectGraph: A Native File Format for the Agentic Era"
(arXiv:2604.27820) and spec v1.0 (OpenGigantic/hachi, Apache-2.0). Standard library only.

Design choice: every node keeps the verbatim source lines of its section, partitioned into typed
blocks. Rendering a document back to Markdown is the in-order join of those lines, so a conversion
is checked by exact byte equality (stronger than the paper's multiset fidelity score).
"""
from __future__ import annotations

import hashlib
import math
import re
from collections import Counter
from dataclasses import dataclass, field

CHARS_PER_TOKEN = 2.5        # measured on real Markdown: 2.2-2.56 (own transcripts and an independent setup)
TAU_MAX_TOKENS = 960          # paper 4.1: split a section further only above this size
MAX_SPLIT_LEVEL = 4
KEYWORDS_DENSE = 8
KEYWORDS_INDEX = 6

STOPWORDS = set("""a an the and or but if then else of to in on at by for with from as is are was were be been
being it its this that these those there here than so such not no nor only own same too very can will just
should would could may might must do does did doing have has had having i you he she we they them their our
your my me him her us what which who whom when where why how all any both each few more most other some
into over under again further once out up down off about above below between through during before after
also via per use used using one two new see e g ie eg etc""".split())

FENCE_RE = re.compile(r"^(\s*)(`{3,}|~{3,})(.*)$")
ATX_RE = re.compile(r"^ {0,3}(#{1,6})(?:[ \t]+(.*?))?(?:[ \t]+#+)?[ \t]*$")
SETEXT_RE = re.compile(r"^ {0,3}(=+|-+)[ \t]*$")
OL_RE = re.compile(r"^ {0,3}\d{1,9}[.)](\s|$)")
UL_RE = re.compile(r"^ {0,3}[-*+](\s|$)")
TABLE_DELIM_RE = re.compile(r"^\s*\|?\s*:?-{1,}:?\s*(\|\s*:?-{1,}:?\s*)*\|?\s*$")
ALERT_RE = re.compile(r"^\s*>\s*\[!(WARNING|CAUTION|DANGER|IMPORTANT|NOTE|TIP|INFO)\]", re.I)
WARN_LINE_RE = re.compile(r"^\s*(>\s*)?(⚠️?|\*\*(warning|caution|danger|important)\b|(warning|caution|danger|important):)", re.I)
PIN_TITLE_RE = re.compile(r"\b(warning|caution|danger|important|critical|security|safety|never|policy|rules?|limits?|constraints?|do not)\b", re.I)
TAG_RE = re.compile(r"^::([a-z_]+)(?:\[([^\]]*)\])?\s*$")
EDGE_KV_RE = re.compile(r"^->\[:([a-z_-]+)=(.*)\]\s*$")
EDGE_REL_RE = re.compile(r"^->\[:([a-z_-]+)\]\s*(.+)$")
ESCAPE_NEEDED_RE = re.compile(r"^\\*(::|->\[:)")
ESCAPED_RE = re.compile(r"^\\(\\*(::|->\[:))")
OG_COMMENT_RE = re.compile(r"<!--\s*og:\s*(.*?)\s*-->")


def est_tokens(text: str) -> int:
    """Token estimate for Markdown. Every *_TOKENS threshold uses this unit."""
    return max(1, math.ceil(len(text) / CHARS_PER_TOKEN)) if text else 0


def terms(text: str) -> list[str]:
    """Paper 3.5: lower-cased alphanumeric runs with a plural 's' removed."""
    out = []
    for t in re.findall(r"[a-z0-9]+", text.lower()):
        if len(t) > 3 and t.endswith("s") and not t.endswith("ss"):
            t = t[:-1]
        out.append(t)
    return out


def content_hash(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


@dataclass
class Block:
    tag: str            # heading, full, code, table, steps, list, warning, note, yaml, dense, ...
    text: str           # verbatim lines joined by "\n"
    attr: str = ""


@dataclass
class Node:
    id: str
    title: str = ""
    level: int = 0
    type: str = "concept"
    scope: str = "all"
    conf: str = "1.0"
    keywords: list[str] = field(default_factory=list)
    requires: list[str] = field(default_factory=list)
    contains: list[str] = field(default_factory=list)
    edges: list[tuple[str, str]] = field(default_factory=list)
    flags: set[str] = field(default_factory=set)
    blocks: list[Block] = field(default_factory=list)
    dense: str = ""
    traverse: dict[str, str] = field(default_factory=dict)

    def content_blocks(self) -> list[Block]:
        return [b for b in self.blocks if b.tag != "dense"]

    def markdown(self) -> str:
        return "\n".join(b.text for b in self.content_blocks())

    def block_text(self, tag: str) -> str:
        return "\n".join(b.text for b in self.blocks if b.tag == tag)

    @property
    def hash(self) -> str:
        return content_hash(self.markdown())

    # conformance-friendly accessors
    @property
    def name(self) -> str:
        return self.id

    @property
    def role(self) -> str:
        return self.type

    @property
    def full(self) -> str:
        return self.block_text("full")

    @property
    def warning(self) -> str:
        return self.block_text("warning")

    @property
    def note(self) -> str:
        return self.block_text("note")

    @property
    def example(self) -> str:
        return self.block_text("example")

    @property
    def steps(self) -> list[str]:
        items = [re.sub(r"^\s*\d+[.)]\s*", "", l) for l in self.block_text("steps").split("\n")]
        return [i for i in items if i.strip()]


@dataclass
class IndexRow:
    node_id: str
    node_type: str
    scope: str
    conf: str
    keywords: str


@dataclass
class Doc:
    meta: dict[str, str] = field(default_factory=dict)
    nodes: list[Node] = field(default_factory=list)
    index_rows: list[IndexRow] = field(default_factory=list)

    @property
    def index(self) -> list[IndexRow]:
        return self.index_rows or [IndexRow(n.id, n.type, n.scope, n.conf, ", ".join(n.keywords))
                                   for n in self.nodes]

    def node(self, node_id: str) -> Node | None:
        return next((n for n in self.nodes if n.id == node_id), None)

    def markdown(self) -> str:
        return "\n".join(n.markdown() for n in self.nodes if n.content_blocks())


# --------------------------------------------------------------------------- Markdown -> nodes

def _scan_structure(lines: list[str]) -> tuple[list[bool], list[tuple[int, int, str, int]]]:
    """Return per-line 'inside fence' flags and headings (line, level, title, n_lines) outside fences."""
    in_fence = [False] * len(lines)
    headings: list[tuple[int, int, str, int]] = []
    fence_char, fence_len = "", 0
    i = 0
    while i < len(lines):
        line = lines[i]
        if fence_char:
            in_fence[i] = True
            s = line.strip()
            if s and s[0] == fence_char and len(s) >= fence_len and set(s) == {fence_char}:
                fence_char = ""
            i += 1
            continue
        m = FENCE_RE.match(line)
        if m and not (m.group(2)[0] == "`" and "`" in m.group(3)):
            fence_char, fence_len = m.group(2)[0], len(m.group(2))
            in_fence[i] = True
            i += 1
            continue
        m = ATX_RE.match(line)
        if m:
            headings.append((i, len(m.group(1)), (m.group(2) or "").strip(), 1))
            i += 1
            continue
        if (i + 1 < len(lines) and line.strip() and not line.startswith((" " * 4, "\t"))
                and SETEXT_RE.match(lines[i + 1]) and not UL_RE.match(line) and not OL_RE.match(line)
                and not line.lstrip().startswith((">", "|")) and not FENCE_RE.match(lines[i + 1])):
            level = 1 if lines[i + 1].strip()[0] == "=" else 2
            headings.append((i, level, line.strip(), 2))
            i += 2
            continue
        i += 1
    return in_fence, headings


def _type_blocks(lines: list[str], fence_flags: list[bool], start: int) -> list[Block]:
    """Assign every line of a node body to exactly one typed block, in document order."""
    blocks: list[Block] = []

    def add(tag: str, chunk: list[str], attr: str = "") -> None:
        if blocks and tag == "full" and blocks[-1].tag == "full":
            blocks[-1].text += "\n" + "\n".join(chunk)
        else:
            blocks.append(Block(tag, "\n".join(chunk), attr))

    i, n = 0, len(lines)
    while i < n:
        line = lines[i]
        if not line.strip():
            if blocks:
                blocks[-1].text += "\n" + line
            else:
                add("full", [line])
            i += 1
            continue
        m = FENCE_RE.match(line)
        if m and fence_flags[start + i]:
            j = i + 1
            while j < n and fence_flags[start + j] and not (j > i and _is_fence_close(lines[j], m.group(2))):
                j += 1
            j = min(j + 1, n)
            lang = re.sub(r"[^\w.+#-]", "", m.group(3).strip().split(" ")[0]) if m.group(3).strip() else ""
            add("code", lines[i:j], lang)
            i = j
            continue
        if ALERT_RE.match(line) or (WARN_LINE_RE.match(line)):
            j = i + 1
            quoted = line.lstrip().startswith(">")
            while j < n and lines[j].strip() and (lines[j].lstrip().startswith(">") if quoted else True) \
                    and not FENCE_RE.match(lines[j]):
                j += 1
            kind = ALERT_RE.match(line)
            tag = "note" if kind and kind.group(1).upper() in ("NOTE", "TIP", "INFO") else "warning"
            add(tag, lines[i:j])
            i = j
            continue
        if "|" in line and i + 1 < n and TABLE_DELIM_RE.match(lines[i + 1]) and "-" in lines[i + 1]:
            j = i + 2
            while j < n and lines[j].strip() and "|" in lines[j]:
                j += 1
            add("table", lines[i:j])
            i = j
            continue
        if OL_RE.match(line) or UL_RE.match(line):
            ordered = bool(OL_RE.match(line))
            j = i + 1
            while j < n:
                cur = lines[j]
                if not cur.strip():
                    k = j
                    while k < n and not lines[k].strip():
                        k += 1
                    if k < n and (lines[k][:1] in (" ", "\t") or OL_RE.match(lines[k]) or UL_RE.match(lines[k])):
                        j = k
                        continue
                    break
                if cur[:1] in (" ", "\t") or OL_RE.match(cur) or UL_RE.match(cur) or fence_flags[start + j]:
                    j += 1
                    continue
                break
            add("steps" if ordered else "list", lines[i:j])
            i = j
            continue
        add("full", [line])
        i += 1
    return blocks


def _is_fence_close(line: str, opener: str) -> bool:
    s = line.strip()
    return bool(s) and s[0] == opener[0] and len(s) >= len(opener) and set(s) == {opener[0]}


def _slug(text: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return (s[:40].rstrip("-") or "section")


def transpile(src: str, title: str = "", source: str = "") -> Doc:
    """Markdown -> Doc. Content-preserving: render(doc) == src."""
    lines = src.split("\n")
    fence_flags, headings = _scan_structure(lines)
    doc = Doc(meta={"title": title, "version": "1.0.0", "scope": "all", "source": source,
                    "source_sha": content_hash(src), "generator": "og-runtime/1.0"})

    # front matter
    body_start = 0
    pre_nodes: list[Node] = []
    if lines and lines[0].strip() == "---":
        end = next((k for k in range(1, min(len(lines), 200)) if lines[k].strip() in ("---", "...")), None)
        if end:
            fm = Node(id="frontmatter", title="front matter", type="meta", flags={"pin"})
            fm.blocks = [Block("yaml", "\n".join(lines[: end + 1]))]
            pre_nodes.append(fm)
            body_start = end + 1
            headings = [h for h in headings if h[0] > end]
            m = re.search(r"^name:\s*(.+)$", "\n".join(lines[:end]), re.M)
            if m and not title:
                doc.meta["title"] = m.group(1).strip().strip("'\"")

    sections: list[tuple[int, int, int, str, int]] = []   # (start, end, level, title, n_heading_lines)

    def split(start: int, end: int, level: int, title_: str, hl: int, depth_level: int) -> None:
        inner = [h for h in headings if start <= h[0] < end and not (level and h[0] == start)]
        cut_level = min((h[1] for h in inner), default=None)
        size = est_tokens("\n".join(lines[start:end]))
        if inner and cut_level is not None and (cut_level <= depth_level or (size > TAU_MAX_TOKENS and cut_level <= MAX_SPLIT_LEVEL)):
            cuts = [h for h in inner if h[1] == cut_level]
            first = cuts[0][0]
            if first > start:
                sections.append((start, first, level, title_, hl))
            for idx, h in enumerate(cuts):
                h_end = cuts[idx + 1][0] if idx + 1 < len(cuts) else end
                split(h[0], h_end, h[1], h[2], h[3], 2)
        else:
            sections.append((start, end, level, title_, hl))

    split(body_start, len(lines), 0, "", 0, 2)

    used: set[str] = {n.id for n in pre_nodes}
    stack: list[Node] = []
    nodes: list[Node] = list(pre_nodes)
    for start, end, level, title_, hl in sections:
        while stack and stack[-1].level >= level and level:
            stack.pop()
        parent = stack[-1] if stack else None
        base = _slug(title_) if level else ("intro" if not nodes or nodes[-1].type == "meta" else "section")
        nid = base
        if nid in used and parent:
            nid = f"{parent.id}-{base}"[:60]
        k = 2
        while nid in used:
            nid = f"{base}-{k}"
            k += 1
        used.add(nid)
        node = Node(id=nid, title=title_ or ("introduction" if base == "intro" else base), level=level)
        if level:
            node.blocks.append(Block("heading", "\n".join(lines[start:start + hl])))
            node.blocks += _type_blocks(lines[start + hl:end], fence_flags, start + hl)
        else:
            node.blocks += _type_blocks(lines[start:end], fence_flags, start)
        _annotate(node)
        if parent and level > parent.level:
            parent.contains.append(nid)
            node.edges.append(("part_of", parent.id))
        nodes.append(node)
        if level:
            stack.append(node)
    doc.nodes = nodes
    _add_keywords(doc)
    return doc


def _annotate(node: Node) -> None:
    tags = {b.tag for b in node.blocks}
    if "steps" in tags:
        node.type = "step"
    if "warning" in tags or PIN_TITLE_RE.search(node.title or ""):
        node.flags.add("pin")
    for m in OG_COMMENT_RE.finditer(node.markdown()):       # author annotations: <!-- og: requires=a,b scope=worker pin -->
        for part in m.group(1).split():
            key, _, val = part.partition("=")
            if key == "requires" and val:
                node.requires += [v for v in val.split(",") if v]
            elif key == "scope" and val:
                node.scope = val
            elif key in ("pin", "skip-if-known"):
                node.flags.add(key)


def _add_keywords(doc: Doc) -> None:
    """Paper 4.2 default provider: TF-IDF over the document's nodes, extra weight on title terms."""
    bags = []
    for n in doc.nodes:
        body = [t for t in terms(n.markdown()) if t not in STOPWORDS and not t.isdigit() and len(t) > 2]
        title = [t for t in terms(n.title) if t not in STOPWORDS and len(t) > 2]
        bags.append(Counter(body) + Counter({t: 3 for t in title}))
    df = Counter(t for bag in bags for t in bag)
    N = max(1, len(bags))
    for n, bag in zip(doc.nodes, bags):
        scored = sorted(bag, key=lambda t: (-bag[t] * math.log(1 + N / df[t]), t))
        n.keywords = scored[:KEYWORDS_INDEX]
        if not n.dense:
            n.dense = "|".join(([n.title] if n.title else []) + scored[:KEYWORDS_DENSE])


# --------------------------------------------------------------------------- .og serialize / parse

def _escape(text: str) -> str:
    return "\n".join(("\\" + l) if ESCAPE_NEEDED_RE.match(l) else l for l in text.split("\n"))


def _unescape(lines: list[str]) -> list[str]:
    return [ESCAPED_RE.sub(r"\1", l) for l in lines]


def serialize(doc: Doc) -> str:
    out = ["::meta"] + [f"  {k}: {v}" for k, v in doc.meta.items() if v != ""]
    out += ["", "::index", "  # node-id | type | scope | conf | keywords"]
    out += [f"  {n.id} | {n.type} | {n.scope} | {n.conf} | {', '.join(n.keywords)}" for n in doc.nodes]
    for n in doc.nodes:
        out += ["", f"::node[{n.id}]", f"->[:role={n.type}]", f"->[:scope={n.scope}]",
                f"->[:keywords={', '.join(n.keywords)}]"]
        if n.title:
            out.append(f"->[:title={n.title.replace(']', ')')}]")
        if n.level:
            out.append(f"->[:level={n.level}]")
        if n.requires:
            out.append(f"->[:requires={','.join(n.requires)}]")
        if n.contains:
            out.append(f"->[:contains={','.join(n.contains)}]")
        if n.flags:
            out.append(f"->[:flags={','.join(sorted(n.flags))}]")
        out += ["::dense", n.dense.replace("\n", " ")]
        for b in n.content_blocks():
            out.append(f"::{b.tag}[{b.attr}]" if b.attr else f"::{b.tag}")
            out.append(_escape(b.text))
        out.append("::end")
    return "\n".join(out) + "\n"


def parse_og(text: str) -> Doc:
    lines = text.split("\n")
    if lines and lines[-1] == "":
        lines.pop()
    doc = Doc()
    cur: Node | None = None
    block: Block | None = None
    buf: list[str] = []
    zone = ""

    def flush() -> None:
        nonlocal block, buf
        if block is not None and cur is not None:
            # the serializer adds a separator blank line before the next ::node; never part of content
            block.text = "\n".join(_unescape(buf))
            if block.tag == "dense":
                cur.dense = block.text.strip()
            elif block.tag == "edges":
                for l in buf:
                    m = EDGE_REL_RE.match(l.strip())
                    if m:
                        cur.edges.append((m.group(1), m.group(2).strip()))
                        if m.group(1) == "requires" and m.group(2).strip() not in cur.requires:
                            cur.requires.append(m.group(2).strip())
            elif block.tag == "traverse":
                for l in buf:
                    k, _, v = l.replace(":", "=", 1).partition("=")
                    if k.strip():
                        cur.traverse[k.strip()] = v.strip()
            else:
                cur.blocks.append(block)
        block, buf = None, []

    for raw in lines:
        m = TAG_RE.match(raw)
        if m:
            tag, attr = m.group(1), m.group(2) or ""
            if tag == "end":
                flush()
                zone = "after-end"
                continue
            flush()
            if tag == "node":
                if cur is not None:
                    doc.nodes.append(cur)
                cur, zone = Node(id=attr.strip()), "edges-top"
            elif tag in ("meta", "index", "schema", "changelog") and cur is None:
                zone = tag
            elif cur is not None:
                block, zone = Block(tag, "", attr), "block"
            continue
        if zone == "meta":
            s = raw.strip()
            if s:
                k, sep, v = s.partition(":") if ":" in s else s.partition("=")
                doc.meta[k.strip()] = v.strip()
        elif zone == "index":
            s = raw.strip()
            if s and not s.startswith("#"):
                cols = [c.strip() for c in s.split("|")]
                cols += [""] * (5 - len(cols))
                doc.index_rows.append(IndexRow(*cols[:4], " | ".join(cols[4:]).strip(" |")))
        elif zone == "edges-top" and cur is not None:
            m2 = EDGE_KV_RE.match(raw.strip())
            if m2:
                k, v = m2.group(1), m2.group(2).strip()
                if k == "role":
                    cur.type = v
                elif k == "scope":
                    cur.scope = v
                elif k == "keywords":
                    cur.keywords = [x.strip() for x in v.split(",") if x.strip()]
                elif k == "requires":
                    cur.requires = [x.strip() for x in v.split(",") if x.strip()]
                elif k == "title":
                    cur.title = v
                elif k == "level":
                    cur.level = int(v) if v.isdigit() else 0
                elif k == "contains":
                    cur.contains = [x for x in v.split(",") if x]
                elif k == "flags":
                    cur.flags = {x for x in v.split(",") if x}
                # unknown keys are ignored (spec)
        elif zone == "block":
            buf.append(raw)
    flush()
    if cur is not None:
        doc.nodes.append(cur)
    if "scope" not in doc.meta:
        doc.meta["scope"] = "all"
    return doc


def convert_checked(src: str, title: str = "", source: str = "") -> tuple[Doc, str]:
    """Transpile, serialize, re-parse and verify the round trip is byte-exact. Raise on any loss."""
    doc = transpile(src, title=title, source=source)
    og = serialize(doc)
    back = parse_og(og).markdown()
    if back != src:
        a, b = src.split("\n"), back.split("\n")
        k = next((i for i in range(min(len(a), len(b))) if a[i] != b[i]), min(len(a), len(b)))
        raise ValueError(f"fidelity check failed at line {k + 1}: {a[k:k+1]!r} != {b[k:k+1]!r}")
    return doc, og
