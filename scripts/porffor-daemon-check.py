#!/usr/bin/env python3
"""Exercise an installed Paseo CLI and its real daemon in an isolated home."""

import argparse
import json
import os
from pathlib import Path
import subprocess
import tempfile
import time
from urllib.request import Request, urlopen


def check(binary, terminal_restart, web_ui, builtins):
    with tempfile.TemporaryDirectory(prefix="paseo-porffor-daemon-") as folder:
        home = Path(folder)
        env = {key: os.environ[key] for key in ("PATH", "LD_LIBRARY_PATH", "DYLD_LIBRARY_PATH")
               if key in os.environ}
        env.update(HOME=folder, USERPROFILE=folder, PASEO_HOME=folder,
                   PASEO_LOCAL_SPEECH_AUTO_DOWNLOAD="0", PASEO_DICTATION_ENABLED="0",
                   PASEO_VOICE_MODE_ENABLED="0", NO_COLOR="1", TERM="dumb")

        def command(*args, timeout=30):
            return subprocess.run([binary, *args], env=env, cwd=home, check=True,
                                  timeout=timeout, capture_output=True, text=True).stdout

        command("daemon", "config", "set", "daemon.listen", "127.0.0.1:0")
        command("daemon", "config", "set", "daemon.relay.enabled", "false")
        if web_ui:
            command("daemon", "config", "set", "features.webUi.enabled", "true")
        output = home / "startup.log"
        with output.open("w") as log:
            process = subprocess.Popen([binary, "daemon", "run"], env=env, cwd=home,
                                       stdout=log, stderr=subprocess.STDOUT,
                                       start_new_session=True)
        try:
            deadline = time.monotonic() + 90
            while "Listening on " not in output.read_text():
                if process.poll() is not None:
                    raise RuntimeError(f"Daemon exited before readiness ({process.returncode})")
                if time.monotonic() >= deadline:
                    raise RuntimeError("Daemon never reported readiness")
                time.sleep(0.2)
            def status():
                result = json.loads(command("--json", "daemon", "status"))
                if result.get("connectedDaemon") != "reachable":
                    raise RuntimeError(f"Daemon status RPC was unreachable: {result}")
                if not isinstance(result.get("workerPid"), int):
                    raise RuntimeError(f"Daemon status RPC omitted the worker PID: {result}")
                return result

            before = status()
            print(f"Daemon {before['listen']} answered status with worker {before['workerPid']}")
            if json.loads(command("--json", "ls")) != []:
                raise RuntimeError("Fresh daemon returned an unexpected agent list")
            providers = json.loads(command("--json", "provider", "ls"))
            if not any(entry.get("provider") == "codex" for entry in providers):
                raise RuntimeError("Provider RPC omitted Codex")
            print("Agent and provider listing checks passed")
            if builtins:
                daemon_log = (home / "daemon.log").read_text()
                if "Failed to start built-in plugin" in daemon_log or "[paseo] Plugin ready" not in daemon_log:
                    raise RuntimeError("The daemon did not load its bundled built-in plugins")
                print("Bundled built-in plugins started")
            if web_ui:
                base_url = f"http://{before['listen']}"
                with urlopen(base_url, timeout=10) as response:
                    if response.headers.get_content_type() != "text/html" or b"<html" not in response.read():
                        raise RuntimeError("Daemon did not serve the browser app")
                assets = binary.parent / "web-ui"
                compressed = next(assets.glob("_expo/static/js/web/*.js.br"), None)
                if compressed is None:
                    raise RuntimeError("Packaged browser app omitted compressed JavaScript")
                route = compressed.relative_to(assets).as_posix().removesuffix(".br")
                request = Request(f"{base_url}/{route}", headers={"Accept-Encoding": "br"})
                with urlopen(request, timeout=10) as response:
                    if response.headers.get("Content-Encoding") != "br" or response.read() != compressed.read_bytes():
                        raise RuntimeError("Daemon served different bytes than the packaged Brotli asset")
                print("The daemon served web UI HTML and a packaged Brotli asset")
            if terminal_restart:
                workspace = home / "workspace"
                workspace.mkdir()
                subprocess.run(["git", "init", "--quiet", str(workspace)], env=env,
                               check=True, capture_output=True, text=True, timeout=10)
                terminal = "porffor-smoke-terminal"
                marker = "paseo-porffor-terminal-restart"
                command("terminal", "create", "--cwd", str(workspace), "--name", terminal)
                command("terminal", "send-keys", terminal, f"printf '%s\\n' {marker}", "Enter")
                command("daemon", "restart", "--timeout", "45", timeout=55)
                after = status()
                if after.get("pid") != before.get("pid") or after["workerPid"] == before["workerPid"]:
                    raise RuntimeError("Restart did not replace the worker under the same supervisor")
                captured = command("terminal", "capture", terminal)
                if marker not in captured.splitlines():
                    raise RuntimeError("Terminal output was not preserved across daemon restart")
                print("The terminal preserved shell output across daemon restart")
            command("daemon", "stop")
            if process.wait(timeout=20) != 0:
                raise RuntimeError(f"Daemon exited with status {process.returncode}")
        except (OSError, RuntimeError, ValueError, subprocess.SubprocessError) as error:
            print(output.read_text().strip())
            if isinstance(error, subprocess.CalledProcessError) and error.stderr:
                print(error.stderr.strip())
            print(error)
            return 1
        finally:
            if process.poll() is None:
                process.terminate()
                try:
                    process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    os.killpg(process.pid, 9)
                    process.wait()
        print("Daemon started, served CLI requests, and shut down")
        return 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("paseo", type=Path)
    parser.add_argument("--terminal-restart", action="store_true",
                        help="create a terminal and verify its shell output survives restart")
    parser.add_argument("--web-ui", action="store_true",
                        help="check HTML and compressed assets from the packaged web UI")
    parser.add_argument("--builtins", action="store_true", help="verify bundled plugins started")
    args = parser.parse_args()
    raise SystemExit(check(args.paseo.resolve(), args.terminal_restart, args.web_ui, args.builtins))
