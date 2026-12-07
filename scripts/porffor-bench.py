#!/usr/bin/env python3
"""Compare isolated Linux Paseo binaries with matched serial workloads."""

import argparse
import http.client
import json
import os
from pathlib import Path
import re
import resource
from statistics import median
import subprocess
import tempfile
import time

CLOCK_TICKS = os.sysconf("SC_CLK_TCK")


def child_cpu():
    usage = resource.getrusage(resource.RUSAGE_CHILDREN)
    return usage.ru_utime + usage.ru_stime


def tree_usage(root):
    parents = {}
    processes = {}
    for proc in Path("/proc").iterdir():
        if not proc.name.isdecimal():
            continue
        try:
            fields = (proc / "stat").read_text().rsplit(")", 1)[1].split()
        except (FileNotFoundError, ProcessLookupError, PermissionError):
            continue
        pid = int(proc.name)
        parents.setdefault(int(fields[1]), []).append(pid)
        processes[pid] = (int(fields[11]) + int(fields[12]), int(fields[21]))
    if root not in processes:
        raise RuntimeError(f"Cannot sample daemon PID {root}")
    pending = [root]
    ticks = rss = 0
    for pid in pending:
        pending.extend(parents.get(pid, ()))
        cpu, memory = processes[pid]
        ticks += cpu
        rss += memory
    return ticks / CLOCK_TICKS, rss * os.sysconf("SC_PAGE_SIZE")


def measure(binary, web_ui, runs, requests, idle_seconds, daemon_only):
    with tempfile.TemporaryDirectory(prefix="paseo-bench-") as folder:
        env = {name: os.environ[name] for name in ("PATH", "LD_LIBRARY_PATH", "NODE_PATH") if name in os.environ}
        env.update(HOME=folder, USERPROFILE=folder, PASEO_HOME=folder, NO_COLOR="1", TERM="dumb",
                   PASEO_LOCAL_SPEECH_AUTO_DOWNLOAD="0", PASEO_DICTATION_ENABLED="0",
                   PASEO_VOICE_MODE_ENABLED="0", PASEO_WEB_UI_DIST_DIR=str(web_ui))

        def cli(*args):
            return subprocess.run([binary, *args], env=env, cwd=folder, check=True,
                                  capture_output=True, timeout=45).stdout

        def cli_samples(*args):
            cli(*args)
            samples = []
            for _ in range(runs):
                cpu = child_cpu()
                start = time.perf_counter()
                cli(*args)
                samples.append((time.perf_counter() - start, child_cpu() - cpu))
            return dict(wall_ms=round(1000 * median(x[0] for x in samples), 2),
                        cpu_ms=round(1000 * median(x[1] for x in samples), 2))

        cli("daemon", "config", "set", "daemon.listen", "127.0.0.1:0")
        cli("daemon", "config", "set", "daemon.relay.enabled", "false")
        cli("daemon", "config", "set", "features.webUi.enabled", "true")
        results = {} if daemon_only else {name: cli_samples(*args) for name, args in {
            "version": ("--version",),
            "help": ("--help",),
            "status_stopped": ("daemon", "status", "--json"),
        }.items()}

        asset = max(web_ui.glob("_expo/static/js/web/*.js.br"), key=lambda path: path.stat().st_size)
        asset_route = "/" + asset.relative_to(web_ui).as_posix().removesuffix(".br")
        expected_asset = asset.read_bytes()
        log = Path(folder, "startup.log")
        for _ in range(runs):
            with log.open("w") as output:
                before = child_cpu()
                start = time.perf_counter()
                daemon = subprocess.Popen([binary, "daemon", "run"], env=env, cwd=folder,
                                          stdout=output, stderr=subprocess.STDOUT, start_new_session=True)
            try:
                match = None
                while not match and daemon.poll() is None and time.perf_counter() - start < 90:
                    match = re.search(r"Listening on (127\.0\.0\.1:\d+)", log.read_text())
                    if not match:
                        time.sleep(0.02)
                if not match:
                    raise RuntimeError(log.read_text())
                result = results.setdefault("daemon_start", {})
                result.setdefault("wall_ms", []).append(1000 * (time.perf_counter() - start))
                result.setdefault("cpu_ms", []).append(1000 * (child_cpu() - before + tree_usage(daemon.pid)[0]))
                if len(result["wall_ms"]) == runs:
                    time.sleep(2)
                    before_cpu, results["daemon_rss_bytes"] = tree_usage(daemon.pid)
                    time.sleep(idle_seconds)
                    results["idle_cpu_ms"] = round((tree_usage(daemon.pid)[0] - before_cpu) * 1000, 2)
                    for name, args in {
                        "status_running": ("daemon", "status", "--json"),
                        "agents": ("ls", "--json"),
                        "workspaces": ("workspace", "ls", "--json"),
                        "terminals": ("terminal", "ls", "--json"),
                    }.items():
                        json.loads(cli(*args))
                        if not daemon_only:
                            results[name] = cli_samples(*args)
                    _, port = match[1].split(":")
                    conn = http.client.HTTPConnection("127.0.0.1", int(port), timeout=15)
                    try:
                        for name, route in (("http_html", "/"), ("http_brotli", asset_route)):
                            samples = []
                            cpu = tree_usage(daemon.pid)[0]
                            for _ in range(requests):
                                start = time.perf_counter()
                                conn.request("GET", route, headers={"Accept-Encoding": "br"})
                                response = conn.getresponse()
                                body = response.read()
                                samples.append(time.perf_counter() - start)
                                valid = (response.getheader("Content-Encoding") == "br" and body == expected_asset
                                         if route != "/" else b"<html" in body)
                                if response.status != 200 or not valid:
                                    raise RuntimeError(f"Invalid response for {route}: {response.status}")
                            results[name] = dict(wall_ms=round(1000 * median(samples), 2),
                                                 batch_cpu_ms=round(1000 * (tree_usage(daemon.pid)[0] - cpu), 2),
                                                 bytes=len(body))
                    finally:
                        conn.close()

                start = time.perf_counter()
                cli("daemon", "stop")
                if daemon.wait(timeout=20):
                    raise RuntimeError(log.read_text())
                results.setdefault("daemon_stop_wall_ms", []).append(1000 * (time.perf_counter() - start))
            finally:
                if daemon.poll() is None:
                    os.killpg(daemon.pid, 15)
                    try:
                        daemon.wait(timeout=5)
                    except subprocess.TimeoutExpired:
                        os.killpg(daemon.pid, 9)
                        daemon.wait()

        for key, samples in results["daemon_start"].items():
            results["daemon_start"][key] = round(median(samples), 2)
        results["daemon_stop_wall_ms"] = round(median(results["daemon_stop_wall_ms"]), 2)
        return results


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("paseo", type=Path)
    parser.add_argument("web_ui", type=Path, help="unpacked release web-ui directory")
    parser.add_argument("--runs", type=int, default=5)
    parser.add_argument("--requests", type=int, default=30)
    parser.add_argument("--idle-seconds", type=int, default=10)
    parser.add_argument("--daemon-only", action="store_true", help="skip CLI timings")
    args = parser.parse_args()
    if min(args.runs, args.requests, args.idle_seconds) < 1:
        parser.error("sample counts and idle seconds must be positive")
    print(json.dumps(measure(args.paseo.absolute(), args.web_ui.resolve(), args.runs,
                             args.requests, args.idle_seconds, args.daemon_only), indent=2))
