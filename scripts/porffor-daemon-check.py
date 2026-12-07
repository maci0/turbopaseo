#!/usr/bin/env python3
"""Exercise an installed Porffor CLI and its real daemon in an isolated home."""

import argparse
import os
from pathlib import Path
import subprocess
import tempfile
import time


def check(binary):
    with tempfile.TemporaryDirectory(prefix="paseo-porffor-daemon-") as folder:
        home = Path(folder)
        env = {key: os.environ[key] for key in ("PATH", "LD_LIBRARY_PATH", "DYLD_LIBRARY_PATH")
               if key in os.environ}
        env.update(HOME=folder, USERPROFILE=folder, PASEO_HOME=folder,
                   PASEO_LOCAL_SPEECH_AUTO_DOWNLOAD="0", PASEO_DICTATION_ENABLED="0",
                   PASEO_VOICE_MODE_ENABLED="0", NO_COLOR="1", TERM="dumb")

        def command(*args):
            return subprocess.run([binary, *args], env=env, cwd=home, check=True,
                                  timeout=20, capture_output=True, text=True).stdout

        command("daemon", "config", "set", "daemon.listen", "127.0.0.1:0")
        command("daemon", "config", "set", "daemon.relay.enabled", "false")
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
            for args in (("daemon", "status"), ("ls",), ("provider", "ls")):
                print(command(*args).strip())
            command("daemon", "stop")
            if process.wait(timeout=20) != 0:
                raise RuntimeError(f"Daemon exited with status {process.returncode}")
        except (RuntimeError, subprocess.SubprocessError) as error:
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
        print("Native daemon started, served CLI requests, and shut down")
        return 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("paseo", type=Path)
    raise SystemExit(check(str(parser.parse_args().paseo.resolve())))
