#!/usr/bin/env python3
"""AgentEfficiency kit installer (Windows, macOS, Linux; Python 3.9+, stdlib only).

  python install.py --claude                 # Claude Code, global: skills, agents, og tool + hook + MCP, CLAUDE.md core
  python install.py --project <repo>         # any IDE/AI: drop rules into a repo (AGENTS.md, Cursor, Copilot, ...)
  python install.py --project <repo> --only cursor,copilot
  python install.py --og                     # just the og CLI + launcher (use with any tool)
  python install.py --mcp                    # print MCP config snippets with real paths (Cursor, VS Code, Claude Desktop, Codex)
  python install.py --build                  # regenerate adapters/ from rules/CORE.md + the skill
  add --dry-run to any command to see what would change. Edited files get a .bak-ae copy; replaced folders go to ~/.agent-efficiency-backups.

Edits are idempotent: text goes between <!-- AgentEfficiency:begin --> / <!-- AgentEfficiency:end --> markers.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

KIT = Path(__file__).resolve().parent
HOME = Path.home()
CLAUDE = HOME / ".claude"
BACKUPS = HOME / ".agent-efficiency-backups"
BEGIN, END = "<!-- AgentEfficiency:begin -->", "<!-- AgentEfficiency:end -->"
DRY = False


def find_python(path: str, venv: str = "") -> str:
    """Command that hooks can use later: Python 3.9+, outside the active virtual environment (hooks do not run in it)."""
    dirs = [d for d in path.split(os.pathsep) if d and not (venv and Path(venv) in (Path(d), Path(d).parent))]
    for name in ("python", "python3"):                       # many Linux/macOS systems have only python3
        exe = shutil.which(name, path=os.pathsep.join(dirs)) if dirs else None
        if not exe:
            continue
        try:
            r = subprocess.run([exe, "-c", "import sys; print(sys.version_info >= (3, 9))"], capture_output=True, text=True, timeout=15)
        except (OSError, subprocess.SubprocessError):
            continue
        if r.stdout.strip() == "True":
            return name
    return f'"{Path(sys.executable).as_posix()}"'            # nothing usable on PATH: this interpreter works


PY = find_python(os.environ.get("PATH", ""), os.environ.get("VIRTUAL_ENV", ""))

# target -> (path inside the repo, header placed before the core rules)
ADAPTERS = {
    "agents":   ("AGENTS.md", ""),                                   # Codex, Cursor, Jules, Aider, Zed, Amp, opencode...
    "claude":   ("CLAUDE.md", ""),
    "gemini":   ("GEMINI.md", ""),
    "copilot":  (".github/copilot-instructions.md", ""),
    "cursor":   (".cursor/rules/agent-efficiency.mdc", "---\ndescription: AgentEfficiency core rules\nalwaysApply: true\n---\n"),
    "windsurf": (".windsurf/rules/agent-efficiency.md", "---\ntrigger: always_on\n---\n"),
    "cline":    (".clinerules/agent-efficiency.md", ""),
    "kiro":     (".kiro/steering/agent-efficiency.md", "---\ninclusion: always\n---\n"),
}


def log(msg: str) -> None:
    print(("[dry-run] " if DRY else "") + msg)


BACKED_UP: set[Path] = set()      # a second edit in one run must not overwrite the copy of the original


def backup(p: Path) -> None:
    if p.exists() and not DRY and p not in BACKED_UP:
        BACKED_UP.add(p)
        shutil.copy2(p, p.with_name(p.name + ".bak-ae"))


def write(p: Path, text: str) -> None:
    log(f"write {p}")
    if not DRY:
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")


def copy_tree(src: Path, dst: Path, keep_backup: bool = True) -> None:
    """Copy a kit folder. An existing folder is backed up OUTSIDE its parent (a skills/X.bak copy would load as a skill)."""
    log(f"copy {src.relative_to(KIT)} -> {dst}")
    if DRY:
        return
    if dst.exists() and keep_backup:
        backup_dir = BACKUPS / dst.parent.name / dst.name
        shutil.rmtree(backup_dir, ignore_errors=True)
        shutil.copytree(dst, backup_dir, ignore=shutil.ignore_patterns("__pycache__"))
        log(f"  previous version saved in {backup_dir}")
    shutil.copytree(src, dst, dirs_exist_ok=True, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))


def upsert_block(p: Path, body: str, header: str = "") -> None:
    """Insert or replace the marked AgentEfficiency block; keep everything else in the file."""
    block = f"{BEGIN}\n{body.strip()}\n{END}\n"
    old = p.read_text(encoding="utf-8") if p.exists() else ""
    if BEGIN in old and END in old:
        new = old[:old.index(BEGIN)] + block + old[old.index(END) + len(END):].lstrip("\n")
    elif old:
        new = old.rstrip() + "\n\n" + block
    else:
        new = header + block
    if new != old:
        backup(p)
        write(p, new)
    else:
        log(f"unchanged {p}")


def core() -> str:
    return (KIT / "rules" / "CORE.md").read_text(encoding="utf-8")


def og_dir() -> Path:
    return CLAUDE / "tools" / "og" if CLAUDE.exists() else HOME / ".agent-efficiency" / "og"


def install_og() -> Path:
    dst = og_dir()
    copy_tree(KIT / "tools" / "og", dst)
    bin_dir = HOME / ".local" / "bin"
    write(bin_dir / "og", f'#!/bin/sh\nexec python3 "{dst.as_posix()}/og.py" "$@"\n')
    if not DRY and os.name != "nt":
        (bin_dir / "og").chmod(0o755)
    if os.name == "nt":
        write(bin_dir / "og.cmd", f'@python "{dst}\\og.py" %*\n')
    if str(bin_dir) not in os.environ.get("PATH", ""):
        log(f"NOTE: add {bin_dir} to PATH so `og` works in every shell")
    return dst


def install_claude() -> None:
    copy_tree(KIT / "skills" / "AgentEfficiency", CLAUDE / "skills" / "AgentEfficiency")
    for f in (KIT / "agents").glob("*.md"):
        install_agent(f)
    dst = install_og()
    add_read_hook(dst)
    wrap_rtk_hook(dst)
    register_mcp(dst)
    upsert_block(CLAUDE / "CLAUDE.md", core())
    companions()
    lean_companions()
    log("done. Restart Claude Code: open sessions may keep the old agent tools. Check: og --help ; python " + str(dst / "test_og.py"))


def install_agent(src: Path) -> None:
    """Install or update one agent file. A `model:` line you added (for example `model: opus`) is kept."""
    dst = CLAUDE / "agents" / src.name
    new = src.read_text(encoding="utf-8")
    old = dst.read_text(encoding="utf-8") if dst.exists() else ""
    model = next((x for x in old.split("\n---\n")[0].splitlines() if x.startswith("model:")), "")
    if model and "\nmodel:" not in new.split("\n---\n")[0]:
        new = new.replace("\ntools:", f"\n{model}\ntools:", 1)
    if new == old:
        log(f"unchanged {dst}")
        return
    backup(dst)
    write(dst, new)


COMPANIONS = {  # optional; the skill falls back to built-in agents/rules when they are missing
    "caveman": ("skills/caveman", "https://github.com/JuliusBrussee/caveman"),
    "cavecrew agents": ("agents/cavecrew-investigator.md", "https://github.com/JuliusBrussee/caveman"),
    "ponytail": ("skills/ponytail", "https://github.com/DietrichGebert/ponytail"),
    "rtk": ("", "https://github.com/rtk-ai/rtk"),
}


def companions() -> None:
    for name, (rel, url) in COMPANIONS.items():
        present = shutil.which(name) if not rel else (CLAUDE / rel).exists()
        log(f"companion {name:16} {'found' if present else 'optional, not found -> ' + url}")


# cavecrew agents ship without a tools: line, so each one loads every tool schema (~61K tokens before any work).
COMPANION_TOOLS = {
    "cavecrew-investigator.md": "Read, Grep, Glob, Bash",
    "cavecrew-reviewer.md": "Read, Grep, Glob, Bash",
    "cavecrew-builder.md": "Read, Edit, Write, Grep, Glob",      # its own rules say: no Bash
}


def lean_companions() -> None:
    """Add a tools: line to installed cavecrew agents that have none; never change an existing one."""
    for name, tools in COMPANION_TOOLS.items():
        p = CLAUDE / "agents" / name
        text = p.read_text(encoding="utf-8") if p.exists() else ""
        head, sep, body = text[4:].partition("\n---\n")
        if not text.startswith("---\n") or not sep or any(x.startswith("tools:") for x in head.splitlines()):
            continue
        backup(p)
        write(p, f"---\n{head}\ntools: {tools}\n---\n{body}")


RTK_HOOK = re.compile(r"""(^|[\\/"'\s])rtk(\.exe)?["']?\s+hook\s+claude\s*$""")
PROGRAM = re.compile(r'"([^"]+)"|(\S+)')          # first word of a command, quoted or not


def program(command: str) -> str:
    m = PROGRAM.match(command.strip())
    return os.path.expandvars(os.path.expanduser("".join(m.groups("")))) if m else ""


def runs(command: str) -> bool:
    return bool(shutil.which(program(command)))


def wrap_rtk_hook(dst: Path) -> None:
    """Point an existing `rtk hook claude` entry at rtk_hook.py, which skips auto mode and pytest."""
    sp = CLAUDE / "settings.json"
    s = json.loads(sp.read_text(encoding="utf-8")) if sp.exists() else {}
    hits = [h for e in s.get("hooks", {}).get("PreToolUse", []) for h in e.get("hooks", [])
            if RTK_HOOK.search(h.get("command", ""))]
    if not hits:
        return
    for h in hits:
        rtk = program(h["command"])
        path = f' "{rtk}"' if "/" in rtk or "\\" in rtk else ""       # a full path may not be on PATH
        h.update(command=f'{PY} "{(dst / "rtk_hook.py").as_posix()}"{path}', timeout=15)
    s.setdefault("env", {}).setdefault("RTK_SUPPRESS_HOOK_WARNING", "1")     # rtk does not recognize the wrapper
    backup(sp)
    write(sp, json.dumps(s, indent=2) + "\n")


def add_read_hook(dst: Path) -> None:
    sp = CLAUDE / "settings.json"
    s = json.loads(sp.read_text(encoding="utf-8")) if sp.exists() else {}
    pre = s.setdefault("hooks", {}).setdefault("PreToolUse", [])
    cmd = f'{PY} "{(dst / "og_hook.py").as_posix()}"'
    mine = [h for e in pre for h in e.get("hooks", []) if "og_hook.py" in h.get("command", "")]
    broken = [h for h in mine if not runs(h["command"])]
    if mine and not broken:
        log("Read hook already present")
        return
    for h in broken:                       # for example `python` on a machine that only has `python3`
        h["command"] = cmd
    if not mine:
        pre.append({"matcher": "Read", "hooks": [{"type": "command", "command": cmd, "timeout": 15}]})
    backup(sp)
    write(sp, json.dumps(s, indent=2) + "\n")


def register_mcp(dst: Path) -> None:
    args = ["claude", "mcp", "add", "-s", "user", "og", "--", PY.strip('"'), (dst / "og_mcp.py").as_posix()]
    if not shutil.which("claude"):
        log("claude CLI not found; register MCP later: " + " ".join(args))
        return
    log("run " + " ".join(args))
    if DRY:
        return
    try:                                   # use the resolved path: on Windows `claude` is a .cmd shim
        r = subprocess.run([shutil.which("claude")] + args[1:], capture_output=True, text=True, timeout=60)
        log((r.stdout + r.stderr).strip() or "MCP registered")
    except (OSError, subprocess.SubprocessError) as e:
        log(f"MCP registration failed ({e}); run it yourself: " + " ".join(args))


def install_project(repo: Path, only: list[str]) -> None:
    if not repo.is_dir():
        sys.exit(f"not a folder: {repo}")
    copy_tree(KIT / "skills" / "AgentEfficiency", repo / ".agent-efficiency", keep_backup=False)
    copy_tree(KIT / "agents", repo / ".agent-efficiency" / "agents", keep_backup=False)
    body = core().replace("see the AgentEfficiency SKILL.md shipped with this kit.",
                          "read .agent-efficiency/SKILL.md (only the section you need).")
    for key in only or list(ADAPTERS):
        if key not in ADAPTERS:
            sys.exit(f"unknown target {key}; choose from {', '.join(ADAPTERS)}")
        rel, header = ADAPTERS[key]
        upsert_block(repo / rel, body, header)
    log("done. Install the og CLI too (python install.py --og) for doc selection.")


def mcp_snippets(py: str = "", srv: str = "") -> str:
    py = py or sys.executable.replace("\\", "/")
    srv = srv or (og_dir() / "og_mcp.py").as_posix()
    one = {"command": py, "args": [srv]}
    return "\n".join([
        "# Claude Desktop: claude_desktop_config.json  /  Cursor: ~/.cursor/mcp.json  /  Windsurf, Cline, Kiro: same shape",
        json.dumps({"mcpServers": {"og": one}}, indent=2),
        "\n# VS Code (Copilot agent mode): .vscode/mcp.json",
        json.dumps({"servers": {"og": {"type": "stdio", **one}}}, indent=2),
        "\n# Codex CLI: ~/.codex/config.toml",
        f'[mcp_servers.og]\ncommand = "{py}"\nargs = ["{srv}"]',
        "\n# Gemini CLI: ~/.gemini/settings.json",
        json.dumps({"mcpServers": {"og": one}}, indent=2),
    ])


def build_adapters() -> None:
    out = KIT / "adapters"
    body = core().replace("see the AgentEfficiency SKILL.md shipped with this kit.",
                          "read .agent-efficiency/SKILL.md (only the section you need).")
    for rel, header in ADAPTERS.values():
        write(out / rel, header + f"{BEGIN}\n{body.strip()}\n{END}\n")
    skill = (KIT / "skills" / "AgentEfficiency" / "SKILL.md").read_text(encoding="utf-8")
    skill = skill.split("---", 2)[2].strip() if skill.startswith("---") else skill
    write(out / "SYSTEM_PROMPT.md",
          "Paste into any chat AI as custom instructions / system prompt (ChatGPT, Gemini, Claude.ai Projects, local LLMs).\n"
          "If the AI has no shell, ignore og/rtk lines and keep the rest.\n\n" + core().split("Full rules")[0].strip()
          + "\n\n---\n\n" + skill + "\n")
    write(out / "MCP_CONFIGS.md", "Replace the paths with yours, or run `python install.py --mcp`.\n\n```\n" + mcp_snippets("python", "/ABSOLUTE/PATH/TO/og/og_mcp.py") + "\n```\n")


def main() -> None:
    global DRY
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--claude", action="store_true")
    ap.add_argument("--project", type=Path)
    ap.add_argument("--only", default="", help=",".join(ADAPTERS))
    ap.add_argument("--og", action="store_true")
    ap.add_argument("--mcp", action="store_true")
    ap.add_argument("--build", action="store_true")
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    DRY = a.dry_run
    if not any([a.claude, a.project, a.og, a.mcp, a.build]):
        ap.print_help()
        return
    if a.build:
        build_adapters()
    if a.claude:
        install_claude()
    elif a.og:
        install_og()
    if a.project:
        install_project(a.project.expanduser().resolve(), [x for x in a.only.split(",") if x])
    if a.mcp:
        print(mcp_snippets())


if __name__ == "__main__":
    main()
