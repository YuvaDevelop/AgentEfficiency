"""PreToolUse hook for Bash: runs `rtk hook claude`, except where rewriting costs more than it saves.

- Auto mode: Claude Code reviews the command before hooks run and refuses one that a hook then changed, along
  with other calls in the same message. Every refusal is an extra model turn. Agents type `rtk <cmd>` instead.
- pytest: rtk's filter can print "No tests collected" when tests ran. A wrong result costs more than tokens.
Any error -> no output, so the original command runs unchanged.
"""
from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys

UNSAFE = re.compile(r"\b(pytest|py\.test)\b")       # commands whose rtk filter is known to report wrong results


def main() -> int:
    try:
        raw = sys.stdin.buffer.read()
        data = json.loads(raw.decode("utf-8"))
        if data.get("permission_mode") == "auto" or UNSAFE.search(data["tool_input"]["command"]):
            return 0
        rtk = shutil.which(sys.argv[1] if len(sys.argv) > 1 else "rtk")
        if rtk:
            out = subprocess.run([rtk, "hook", "claude"], input=raw, capture_output=True, timeout=10)
            if out.returncode == 0:
                sys.stdout.buffer.write(out.stdout)
            elif out.returncode == 2:                       # a hook's "block this command" signal
                sys.stderr.buffer.write(out.stderr)
                return 2
    except Exception:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
