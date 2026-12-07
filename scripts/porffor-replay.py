#!/usr/bin/env python3
"""Record or replay observable Paseo CLI behavior in an isolated home."""

import argparse
import base64
import difflib
import json
import os
from pathlib import Path
import subprocess
import tempfile


CASES = [
    ["--version"],
    ["--help"],
    ["daemon", "--help"],
    ["this-command-does-not-exist"],
    ["daemon", "status"],
    ["daemon", "config", "set", "daemon.listen", "127.0.0.1:47130"],
    ["daemon", "config", "get", "daemon.listen"],
    ["daemon", "config", "unset", "daemon.listen"],
]


def observe(command):
    with tempfile.TemporaryDirectory(prefix="paseo-replay-") as folder:
        home = Path(folder)
        env = {key: val for key, val in os.environ.items() if not key.startswith("PASEO_")}
        env.update(HOME=folder, USERPROFILE=folder, PASEO_HOME=folder,
                   NO_COLOR="1", TERM="dumb", LC_ALL="C")
        config = home / "config.json"
        observations = []
        for args in CASES:
            result = subprocess.run(
                [*command, *args], cwd=folder, env=env, stdin=subprocess.DEVNULL,
                capture_output=True, timeout=30, check=False,
            )

            def encode(data):
                normalized = data.replace(os.fsencode(folder), b"<PASEO_HOME>")
                return base64.b64encode(normalized).decode("ascii")

            observations.append({
                "args": args,
                "exit": result.returncode,
                "stdout": encode(result.stdout),
                "stderr": encode(result.stderr),
                "config": encode(config.read_bytes()) if config.exists() else None,
            })
        return observations


def render(value):
    if value is None or isinstance(value, (int, list)):
        return value
    return base64.b64decode(value).decode("utf-8", errors="backslashreplace")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=["record", "replay"])
    parser.add_argument("recording", type=Path)
    parser.add_argument("cli", type=Path)
    args = parser.parse_args()
    cli = str(args.cli.resolve())
    if args.mode == "record":
        results = observe(["node", cli])
        if results[0]["exit"] != 0 or results[1]["exit"] != 0:
            parser.error("the Node baseline failed --version or --help")
        args.recording.write_text(json.dumps(results, indent=2) + "\n")
        print(f"Recorded {len(results)} Node CLI cases")
        return 0

    expected = json.loads(args.recording.read_text())
    if [case["args"] for case in expected] != CASES:
        parser.error("the recording uses a different case list")

    actual = observe([cli])
    matched = 0
    for baseline, candidate in zip(expected, actual, strict=True):
        if baseline == candidate:
            matched += 1
            continue
        print(f"Mismatch for paseo {' '.join(baseline['args'])}")
        for key in ("exit", "stdout", "stderr", "config"):
            if baseline[key] == candidate[key]:
                continue
            left = repr(render(baseline[key]))
            right = repr(render(candidate[key]))
            print("\n".join(difflib.unified_diff(
                [left], [right], fromfile=f"Node {key}", tofile=f"Porffor {key}", lineterm="",
            )))
    print(f"{matched}/{len(expected)} cases matched")
    return 0 if matched == len(expected) else 1


if __name__ == "__main__":
    raise SystemExit(main())
