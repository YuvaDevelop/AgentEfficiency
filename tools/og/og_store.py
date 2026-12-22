"""Persistent workspace store: content-hash cache of converted documents, incremental updates,
per-node hashes checked on fetch, session de-duplication shared by every agent, workspace search.

One SQLite file (WAL mode, safe for parallel agents) at $OG_HOME or ~/.claude/og-cache/og.sqlite.
"""
from __future__ import annotations

import json
import os
import re
import sqlite3
import time
from collections import Counter
from pathlib import Path

import og_engine as E
from og_format import Doc, content_hash, convert_checked, est_tokens, parse_og, terms

OG_HOME = Path(os.environ.get("OG_HOME", Path.home() / ".claude" / "og-cache"))
DB_PATH = OG_HOME / "og.sqlite"
MIRROR = OG_HOME / "og"
DOC_EXT = {".md", ".mdx", ".markdown", ".txt", ".og"}
SKIP_DIRS = {".git", "node_modules", "__pycache__", ".venv", "venv", "dist", "build", "og-cache"}
SESSION_TTL_S = 12 * 3600
CACHE_VERSION = 2                # raise when parsing or the token estimate changes: cached documents are rebuilt on use
REREAD_WINDOW_S = 15 * 60        # a full Read this soon after a hook block means the block saved nothing

_SCHEMA = """
create table if not exists files(path text primary key, size int, mtime real, sha text, og text,
  tokens int, n_nodes int, updated real);
create table if not exists nodes(path text, id text, ord int, hash text, tokens int, type text, scope text,
  flags text, title text, dense text, tf text, primary key(path, id));
create table if not exists delivered(session text, path text, id text, hash text, ts real,
  primary key(session, path, id));
create table if not exists kb(id integer primary key, topic text, fact text, evidence text, ev_sha text,
  agent text, ts real);
create table if not exists claims(topic text primary key, agent text, ts real);
create table if not exists events(ts real, session text, op text, path text, mode text, tokens int,
  file_tokens int, detail text);
"""


def norm(path: str | Path) -> str:
    return str(Path(path).expanduser().resolve()).replace("\\", "/")


class Store:
    def __init__(self, db: Path = DB_PATH):
        db.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(str(db), timeout=30)
        self.db.execute("pragma journal_mode=wal")
        self.db.executescript(_SCHEMA)
        if self.db.execute("pragma user_version").fetchone()[0] < CACHE_VERSION:
            with self.db:                                  # derived data only; kb, claims and events stay
                self.db.execute("delete from files")
                self.db.execute("delete from nodes")
                self.db.execute(f"pragma user_version={CACHE_VERSION}")
        self._docs: dict[str, tuple[str, Doc]] = {}

    # ------------------------------------------------------------------ documents
    def load(self, path: str | Path) -> Doc:
        """Return the parsed document, converting only when the file content hash changed."""
        p = norm(path)
        st = os.stat(p)
        row = self.db.execute("select size, mtime, sha, og from files where path=?", (p,)).fetchone()
        if row and row[0] == st.st_size and abs(row[1] - st.st_mtime) < 1e-6:
            return self._parse_cached(p, row[2], row[3])
        raw = Path(p).read_bytes()
        text = raw.decode("utf-8", errors="replace").replace("\r\n", "\n")
        sha = content_hash(text)
        if row and row[2] == sha:                      # touched, not changed
            self.db.execute("update files set size=?, mtime=? where path=?", (st.st_size, st.st_mtime, p))
            self.db.commit()
            return self._parse_cached(p, sha, row[3])
        if p.endswith(".og"):
            doc, og = parse_og(text), text
        else:
            doc, og = convert_checked(text, title=Path(p).stem, source=p)
        self._write(p, st, sha, og, doc)
        self._docs[p] = (sha, doc)
        return doc

    def _parse_cached(self, p: str, sha: str, og: str) -> Doc:
        hit = self._docs.get(p)
        if hit and hit[0] == sha:
            return hit[1]
        doc = parse_og(og)
        self._docs[p] = (sha, doc)
        return doc

    def _write(self, p: str, st: os.stat_result, sha: str, og: str, doc: Doc) -> None:
        T = sum(est_tokens(n.markdown()) for n in doc.nodes)
        with self.db:
            self.db.execute("insert or replace into files values(?,?,?,?,?,?,?,?)",
                            (p, st.st_size, st.st_mtime, sha, og, T, len(doc.nodes), time.time()))
            self.db.execute("delete from nodes where path=?", (p,))
            self.db.executemany("insert into nodes values(?,?,?,?,?,?,?,?,?,?,?)", [
                (p, n.id, i, n.hash, est_tokens(n.markdown()), n.type, n.scope, ",".join(sorted(n.flags)),
                 n.title, n.dense, json.dumps(Counter(terms(n.title + "\n" + n.markdown()))))
                for i, n in enumerate(doc.nodes)])
        mirror = MIRROR / (p.replace(":", "").lstrip("/") + ".og")
        if not p.endswith(".og"):
            mirror.parent.mkdir(parents=True, exist_ok=True)
            mirror.write_text(og, encoding="utf-8")

    def mirror_path(self, path: str | Path) -> Path:
        return MIRROR / (norm(path).replace(":", "").lstrip("/") + ".og")

    def get_node(self, path: str, node_id: str):
        """Fetch one node; refuse it if its stored hash no longer matches (paper 7.7)."""
        doc = self.load(path)
        node = doc.node(node_id)
        if node is None:
            return None
        row = self.db.execute("select hash from nodes where path=? and id=?", (norm(path), node_id)).fetchone()
        if row and row[0] != node.hash:
            raise RuntimeError(f"hash mismatch for {path}#{node_id}; re-index")
        return node

    # ------------------------------------------------------------------ workspace
    def index_roots(self, roots: list[str]) -> dict:
        stats = Counter()
        for root in roots:
            rp = Path(root).expanduser()
            files = [rp] if rp.is_file() else [
                Path(d) / f for d, dirs, fs in os.walk(rp) if not dirs.__setitem__(slice(None), [x for x in dirs if x not in SKIP_DIRS])
                for f in fs if Path(f).suffix.lower() in DOC_EXT]
            for f in files:
                try:
                    if f.stat().st_size > 2_000_000:
                        stats["skipped_large"] += 1
                        continue
                    before = self.db.execute("select sha from files where path=?", (norm(f),)).fetchone()
                    self.load(f)
                    after = self.db.execute("select sha from files where path=?", (norm(f),)).fetchone()
                    stats["unchanged" if before and before == after else "converted"] += 1
                except Exception as e:                          # a file that fails fidelity is not indexed
                    stats["failed"] += 1
                    self.log("", "index-fail", str(f), "", 0, 0, repr(e))
        live = {r[0] for r in self.db.execute("select path from files")}
        gone = [p for p in live if not Path(p).exists()]
        with self.db:
            for p in gone:
                self.db.execute("delete from files where path=?", (p,))
                self.db.execute("delete from nodes where path=?", (p,))
        stats["removed"] = len(gone)
        return dict(stats)

    def search(self, query: str, roots: list[str] | None = None, k: int = 5, role: str = "all") -> list[dict]:
        """BM25 over the reader's view of the whole workspace (Prop. 10); duplicate content shown once."""
        q = E.query_terms(query)
        sql = "select path, id, hash, tokens, scope, title, dense, tf from nodes"
        rows = [r for r in self.db.execute(sql) if (r[4] == "all" or r[4] == role or role == "*")
                and (not roots or any(r[0].startswith(norm(x)) for x in roots))]
        if not rows or not q:
            return []
        tfs = [json.loads(r[7]) for r in rows]
        N = len(rows)
        lens = [sum(t.values()) for t in tfs]
        avg = sum(lens) / N
        df = Counter(t for tf in tfs for t in tf if t in q)
        if role == "*" or all(r[4] == "all" for r in rows):   # prune only over a full view (no leak)
            rare = [t for t in q if df[t] <= N / 5]
            if rare:
                q = rare                                   # paper 7.7 pruning of very common terms
        scored = []
        for i, tf in enumerate(tfs):
            s = 0.0
            for t in q:
                f = tf.get(t, 0)
                if f:
                    idf = E.math.log(1 + (N - df[t] + 0.5) / (df[t] + 0.5))
                    s += idf * f * (E.K1 + 1) / (f + E.K1 * (1 - E.B + E.B * lens[i] / avg))
            if s > 0:
                scored.append((s, i))
        scored.sort(reverse=True)
        out, seen = [], set()
        for s, i in scored:
            r = rows[i]
            if r[2] in seen:
                continue                                    # context dedup: same content in two files
            seen.add(r[2])
            out.append(dict(ref=f"{r[0]}#{r[1]}", score=round(s, 2), tokens=r[3], title=r[5], dense=r[6]))
            if len(out) >= k:
                break
        return out

    # ------------------------------------------------------------------ sessions
    def delivered(self, session: str, path: str) -> set[str]:
        if not session:
            return set()
        cutoff = time.time() - SESSION_TTL_S
        return {r[0] for r in self.db.execute(
            "select id from delivered where session=? and path=? and ts>?", (session, norm(path), cutoff))}

    def mark(self, session: str, path: str, ids: list[str]) -> None:
        if not session or not ids:
            return
        doc = self.load(path)
        with self.db:
            self.db.executemany("insert or replace into delivered values(?,?,?,?,?)",
                                [(session, norm(path), i, (doc.node(i).hash if doc.node(i) else ""), time.time()) for i in ids])

    def log(self, session: str, op: str, path: str, mode: str, tokens: int, file_tokens: int, detail: str = "") -> None:
        with self.db:
            self.db.execute("insert into events values(?,?,?,?,?,?,?,?)",
                            (time.time(), session or "", op, norm(path) if path else "", mode, tokens, file_tokens, detail[:300]))

    def gain(self) -> dict:
        rows = self.db.execute("select op, mode, count(*), sum(tokens), sum(file_tokens) from events group by op, mode").fetchall()
        out = {f"{op}:{mode}": dict(calls=c, delivered=t or 0, full=f or 0,
                                    saved_pct=round(100 * (1 - (t or 0) / f), 1) if f else 0)
               for op, mode, c, t, f in rows if not op.startswith("hook-")}
        return {**out, "read-hook": self._hook_gain()}

    def _hook_gain(self) -> dict:
        """A blocked Read saves tokens only if the file is not read in full right after. "at most": a paged Read
        (offset/limit) after a block is not logged, so it cannot be subtracted here."""
        blocks = self.db.execute("select ts, session, path, tokens, file_tokens from events where op='hook-deny'").fetchall()
        reread = net = 0
        for ts, session, path, index_tokens, full in blocks:
            later = self.db.execute("select op, tokens from events where path=? and ts>=? and ts<? and (op!='hook-allow' or session=?)"
                                    " and op!='hook-deny'", (path, ts, ts + REREAD_WINDOW_S, session)).fetchall()
            again = any(op == "hook-allow" for op, _ in later)
            reread += again
            net += -index_tokens if again else full - index_tokens - sum(t for _, t in later)
        return dict(blocked=len(blocks), read_in_full_anyway=reread, net_saved_at_most=net)


    # ------------------------------------------------------------------ shared knowledge ledger
    # Reusable facts shared by parallel agents. Not session state: no de-dup marks, no context assumptions.
    @staticmethod
    def _ev_path(evidence: str) -> str:
        """'<path>', '<path>:12', '<path>:12-20' or '<path>#node' -> path (a Windows drive colon is kept)."""
        return re.sub(r":\d+(-\d+)?$", "", evidence.split("#")[0])

    def _ev_sha(self, evidence: str) -> str:
        path = self._ev_path(evidence)
        if path and Path(path).is_file():
            return content_hash(Path(path).read_text(encoding="utf-8", errors="replace").replace("\r\n", "\n"))
        return ""

    def kb_add(self, topic: str, fact: str, evidence: str = "", agent: str = "") -> int:
        if not fact.strip():
            raise ValueError("empty fact")
        path = self._ev_path(evidence)
        if path and Path(path).is_file():                  # absolute, so agents in other folders check the same file
            evidence = norm(path) + evidence[len(path):]
        with self.db:
            cur = self.db.execute("insert into kb(topic, fact, evidence, ev_sha, agent, ts) values(?,?,?,?,?,?)",
                                  (topic, fact.strip(), evidence, self._ev_sha(evidence), agent, time.time()))
            self.db.execute("delete from claims where topic=?", (topic,))
        return cur.lastrowid

    def kb_find(self, query: str, k: int = 8) -> list[dict]:
        rows = self.db.execute("select id, topic, fact, evidence, ev_sha, agent, ts from kb").fetchall()
        if not rows:
            return []
        bm = E.BM25([f"{r[1]} {r[2]}" for r in rows])
        out = []
        for i, sc in bm.rank(E.query_terms(query))[:k]:
            r = rows[i]
            stale = bool(r[4]) and self._ev_sha(r[3]) != r[4]      # evidence file changed since the fact was recorded
            out.append(dict(id=r[0], topic=r[1], fact=r[2], evidence=r[3], agent=r[5], stale=stale, score=round(sc, 2)))
        return out

    def kb_claim(self, topic: str, agent: str, ttl_s: int = 900) -> tuple[bool, str]:
        """Claim a research topic so parallel agents do not repeat it. Returns (granted, holder)."""
        now = time.time()
        with self.db:                                      # one atomic statement: two agents cannot both win
            self.db.execute("insert into claims values(?,?,?) on conflict(topic) do update set agent=excluded.agent, "
                            "ts=excluded.ts where claims.agent=excluded.agent or claims.ts<=?", (topic, agent, now, now - ttl_s))
            holder = self.db.execute("select agent from claims where topic=?", (topic,)).fetchone()[0]
        return holder == agent, holder
