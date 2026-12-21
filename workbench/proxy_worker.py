"""Builds proxies in a process of its own, for the Create proxy panel (proxy_panel.py): the window stays
responsive, and a build that's out of date can be stopped at once.

Reads one JSON request a line, {"id", "render", "out", "settings"}, and answers each with one line,
@@{"id", "stats"} or @@{"id", "error"}. Ends when its input closes.
"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import conda_env  # noqa: F401,E402  (before pxr)

import proxy  # noqa: E402


def main():
    for line in sys.stdin:
        if not line.strip():
            continue
        job = json.loads(line)
        try:
            reply = {"id": job["id"], "stats": proxy.build(job["render"], job["out"], proxy.Settings(**job["settings"]))}
        except Exception as ex:
            reply = {"id": job["id"], "error": str(ex) or type(ex).__name__}
        sys.stdout.write("@@" + json.dumps(reply) + "\n")
        sys.stdout.flush()


if __name__ == "__main__":
    main()
