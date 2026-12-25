#!/usr/bin/env python3
"""Generate Section 7 & 7.1 scaling sweeps, JSON sidecar, and offline HTML/SVG report."""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import html
import json
import math
import os
from pathlib import Path
import platform
import re
import shutil
from statistics import median
import subprocess
import sys
import tempfile
import time

DECADES = [10**e for e in range(12)]
DECADE_LABELS = ["1", "10", "100", "1K", "10K", "100K", "1M", "10M", "100M", "1B", "10B", "100B"]

# V8 64-bit String::kMaxLength and Node fs.readFileSync 2 GiB cap (ERR_FS_FILE_TOO_LARGE).
V8_MAX_STRING_BYTES = 536_870_888
I32_MAX_BYTES = 2_147_483_647
U32_MAX_BYTES = 4_294_967_295

SERIES_COLORS = {
    "opt": "#2563eb",
    "base": "#f59e0b",
    "node": "#10b981",
    "porf": "#2563eb",
}

MICRO_BENCH_JS = r"""
import { execFileSync } from "node:child_process";
import fs from "node:fs";
import { performance } from "node:perf_hooks";

const mode = process.argv[2];
const n = Number(process.argv[3]);
const samples = Number(process.argv[4] || 5);
const batch = Number(process.argv[5] || 1);
const extra = process.argv[6] || "";

if (mode === "json") {
  let payload;
  if (n <= 1) payload = 0;
  else if (n < 9) payload = "a".repeat(Math.max(0, n - 2));
  else payload = { d: "a".repeat(n - 8) };
  const warm = JSON.stringify(payload);
  if (warm.length !== n) {
    throw new Error(`JSON length mismatch: got ${warm.length}, expected ${n}`);
  }
  const times = [];
  let acc = 0;
  for (let s = 0; s < samples; s++) {
    const t0 = performance.now();
    for (let b = 0; b < batch; b++) {
      const out = JSON.stringify(payload);
      acc = (acc + out.length + out.charCodeAt(0)) | 0;
    }
    const dt = (performance.now() - t0) / batch;
    times.push(dt);
  }
  console.log(JSON.stringify({ mode, n, samples, batch, bytes: warm.length, acc, times }));
} else if (mode === "read") {
  const warm = fs.readFileSync(extra);
  if (warm.length !== n) {
    throw new Error(`readFileSync mismatch: got ${warm.length}, expected ${n}`);
  }
  const times = [];
  let acc = 0;
  for (let s = 0; s < samples; s++) {
    const t0 = performance.now();
    for (let b = 0; b < batch; b++) {
      const buf = fs.readFileSync(extra);
      acc = (acc + buf.length + buf[0] + buf[buf.length - 1]) | 0;
    }
    const dt = (performance.now() - t0) / batch;
    times.push(dt);
  }
  console.log(JSON.stringify({ mode, n, samples, batch, bytes: warm.length, acc, times }));
} else if (mode === "git") {
  const opts = { cwd: extra, encoding: "utf8", maxBuffer: 64 * 1024 * 1024 };
  execFileSync("git", ["status", "--porcelain=v1", "-z", "-uall"], opts);
  const times = [];
  let entries = 0;
  for (let s = 0; s < samples; s++) {
    const t0 = performance.now();
    const out = execFileSync("git", ["status", "--porcelain=v1", "-z", "-uall"], opts);
    const parts = out.length ? out.split("\0") : [];
    const dt = performance.now() - t0;
    entries = parts.length;
    times.push(dt);
  }
  console.log(JSON.stringify({ mode, n, samples, batch: 1, entries, times }));
} else {
  throw new Error(`Unknown mode: ${mode}`);
}
""".strip() + "\n"

HTTP_SWEEP_JS = r"""
import http from "node:http";

const port = Number(process.argv[2]);
const route = process.argv[3];
const counts = process.argv[4].split(",").map(Number);
const concurrency = Number(process.argv[5] || 8);
const maxStepMs = Number(process.argv[6] || 5000);

const agent = new http.Agent({ keepAlive: true, maxSockets: concurrency, maxFreeSockets: concurrency });

function oneReq() {
  return new Promise((resolve, reject) => {
    const t0 = performance.now();
    const req = http.request({ host: "127.0.0.1", port, path: route, method: "GET", agent }, (res) => {
      let bytes = 0;
      res.on("data", (c) => { bytes += c.length; });
      res.on("end", () => {
        const dt = performance.now() - t0;
        if (res.statusCode !== 200) return reject(new Error(`HTTP ${res.statusCode}`));
        resolve({ dt, bytes });
      });
    });
    req.on("error", reject);
    req.end();
  });
}

// Warm up keep-alive sockets and HTTP parser before timing.
await Promise.all(Array.from({ length: concurrency }, async () => {
  for (let i = 0; i < 8; i++) await oneReq();
}));

const results = [];
for (const total of counts) {
  const effConc = Math.min(concurrency, total);
  const tStart = performance.now();
  const times = [];
  let nextIdx = 0;
  let respBytes = 0;
  await Promise.all(Array.from({ length: effConc }, async () => {
    while (true) {
      const idx = nextIdx++;
      if (idx >= total) break;
      const r = await oneReq();
      times.push(r.dt);
      respBytes = r.bytes;
    }
  }));
  const wallMs = performance.now() - tStart;
  times.sort((a, b) => a - b);
  const q = (p) => times[Math.min(times.length - 1, Math.floor((times.length - 1) * p))];
  results.push({
    scale: total,
    wall_ms: wallMs,
    bytes: respBytes,
    n: times.length,
    min_ms: times[0],
    p50_ms: q(0.5),
    p95_ms: times.length >= 20 ? q(0.95) : null,
    p99_ms: times.length >= 100 ? q(0.99) : null,
    max_ms: times[times.length - 1],
  });
  if (wallMs >= maxStepMs) break;
}

agent.destroy();
console.log(JSON.stringify(results));
""".strip() + "\n"


def fmt_num(val: float | int | None, digits: int = 2) -> str:
    if val is None or (isinstance(val, float) and (math.isnan(val) or math.isinf(val))):
        return "—"
    if isinstance(val, int):
        return f"{val:,}"
    av = abs(val)
    if av == 0:
        return "0"
    if av >= 1e9:
        return f"{val:.3e}"
    if av >= 1000:
        return f"{val:,.1f}"
    if av >= 10:
        return f"{val:.{digits}f}"
    if av >= 0.01:
        return f"{val:.3f}"
    return f"{val:.3e}"


def fmt_duration_ms(ms: float | None) -> str:
    if ms is None or math.isnan(ms) or math.isinf(ms):
        return "—"
    if ms < 0.001:
        return f"{ms * 1e6:.1f} ns"
    if ms < 1.0:
        return f"{ms * 1000:.2f} µs"
    if ms < 1000.0:
        return f"{ms:.2f} ms"
    sec = ms / 1000.0
    if sec < 60.0:
        return f"{sec:.2f} s"
    if sec < 3600.0:
        return f"{sec / 60.0:.2f} min"
    if sec < 86400.0:
        return f"{sec / 3600.0:.2f} hr"
    days = sec / 86400.0
    if days < 365.25:
        return f"{days:.1f} d"
    return f"{days / 365.25:.2f} yr"


def fmt_bytes(n: int | float | None) -> str:
    if n is None:
        return "—"
    v = float(n)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if abs(v) < 1024.0 or unit == "TB":
            return f"{v:.2f} {unit}" if unit != "B" else f"{int(round(v)):,} B"
        v /= 1024.0
    return f"{n}"


def fmt_throughput(val: float | None, unit: str) -> str:
    if val is None or math.isnan(val) or math.isinf(val):
        return "—"
    if unit == "bytes":
        mb_s = val / (1024.0 * 1024.0)
        if mb_s >= 1024.0:
            return f"{mb_s / 1024.0:.2f} GB/s"
        if mb_s >= 1.0:
            return f"{mb_s:.1f} MB/s"
        kb_s = val / 1024.0
        return f"{kb_s:.1f} KB/s"
    suffix = "req/s" if unit == "requests" else "files/s"
    if val >= 1e6:
        return f"{val / 1e6:.2f}M {suffix}"
    if val >= 1e3:
        return f"{val / 1e3:.2f}K {suffix}"
    return f"{val:.1f} {suffix}"


def fmt_ratio(r: float | None) -> str:
    if r is None or math.isnan(r) or math.isinf(r):
        return "—"
    return f"{r:.2f}×"


def run_with_wait4(cmd: list[str], cwd: str | None = None, env: dict[str, str] | None = None, timeout: float = 30.0) -> dict:
    """Run subprocess using temp files + os.wait4 for exact per-process peak RSS and faults."""
    with tempfile.TemporaryFile(mode="w+t") as fout, tempfile.TemporaryFile(mode="w+t") as ferr:
        t0 = time.perf_counter()
        proc = subprocess.Popen(cmd, cwd=cwd, env=env, stdout=fout, stderr=ferr)
        deadline = t0 + timeout
        ru = None
        status = 0
        timed_out = False
        while True:
            pid, st, rusage = os.wait4(proc.pid, os.WNOHANG)
            if pid == proc.pid:
                status = st
                ru = rusage
                break
            if time.perf_counter() >= deadline:
                timed_out = True
                proc.kill()
                _, st, rusage = os.wait4(proc.pid, 0)
                status = st
                ru = rusage
                break
            time.sleep(0.005)
        wall_ms = (time.perf_counter() - t0) * 1000.0
        fout.seek(0)
        ferr.seek(0)
        rc = os.waitstatus_to_exitcode(status)
        return {
            "returncode": rc,
            "stdout": fout.read(),
            "stderr": ferr.read(),
            "wall_ms": wall_ms,
            "timeout": timed_out,
            "maxrss_mb": round(ru.ru_maxrss / 1024.0, 2) if ru else None,
            "cpu_ms": round((ru.ru_utime + ru.ru_stime) * 1000.0, 2) if ru else None,
            "minflt": ru.ru_minflt if ru else None,
            "majflt": ru.ru_majflt if ru else None,
        }


def collect_host_info(repo_root: Path, node_bin: str) -> dict:
    cpu_model = platform.processor() or "unknown"
    cores = os.cpu_count() or 1
    ram_gb = None
    avail_gb = None
    try:
        for line in Path("/proc/cpuinfo").read_text().splitlines():
            if line.startswith("model name"):
                cpu_model = line.split(":", 1)[1].strip()
                break
    except OSError:
        pass
    try:
        mem = {}
        for line in Path("/proc/meminfo").read_text().splitlines():
            k, v = line.split(":", 1)
            mem[k] = int(v.strip().split()[0])
        ram_gb = round(mem.get("MemTotal", 0) / (1024 * 1024), 2)
        avail_gb = round(mem.get("MemAvailable", 0) / (1024 * 1024), 2)
    except OSError:
        pass
    st = os.statvfs("/tmp")
    tmp_free_gb = round((st.f_bavail * st.f_frsize) / (1024**3), 2)
    tmp_free_inodes = int(st.f_favail)
    tmp_total_inodes = int(st.f_files)

    node_ver = "unknown"
    try:
        node_ver = subprocess.check_output([node_bin, "--version"], text=True, timeout=5).strip()
    except Exception:
        pass

    git_rev = "unknown"
    try:
        git_rev = subprocess.check_output(["git", "-C", str(repo_root), "rev-parse", "--short", "HEAD"], text=True, timeout=5).strip()
    except Exception:
        pass

    porffor_rev = "unknown"
    rev_file = repo_root / "porffor-revision"
    if rev_file.is_file():
        porffor_rev = rev_file.read_text().strip()[:12]

    return {
        "timestamp_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "hostname": platform.node(),
        "os": platform.platform(),
        "arch": platform.machine(),
        "cpu_model": cpu_model,
        "cpu_cores": cores,
        "ram_total_gb": ram_gb,
        "ram_avail_gb": avail_gb,
        "tmp_free_gb": tmp_free_gb,
        "tmp_free_inodes": tmp_free_inodes,
        "tmp_total_inodes": tmp_total_inodes,
        "python_version": platform.python_version(),
        "node_version": node_ver,
        "node_bin": node_bin,
        "repo_rev": git_rev,
        "porffor_rev": porffor_rev,
    }


def discover_node_bin(explicit: str | None) -> str:
    if explicit and os.access(explicit, os.X_OK):
        return explicit
    local24 = "/home/antigravity/.local-node24/bin/node"
    if os.access(local24, os.X_OK):
        return local24
    found = shutil.which("node")
    if found:
        return found
    raise RuntimeError("Node executable not found; pass --node-bin")


def discover_porffor_compiler(repo_root: Path, explicit: str | None) -> Path | None:
    if explicit:
        p = Path(explicit)
        return p if p.is_file() else None
    rev_file = repo_root / "porffor-revision"
    patch_dir = repo_root / "patches" / "porffor"
    if rev_file.is_file() and patch_dir.is_dir():
        try:
            blob = rev_file.read_bytes()
            for pf in sorted(patch_dir.glob("*.patch")):
                blob += pf.read_bytes()
            key = subprocess.check_output(["git", "hash-object", "--stdin"], input=blob).decode().strip()[:12]
            cand = repo_root / ".scratch" / "porffor" / key / "runtime" / "index.js"
            if cand.is_file():
                return cand
        except Exception:
            pass
    scratch = repo_root / ".scratch" / "porffor"
    if scratch.is_dir():
        readies = sorted(scratch.glob("*/.ready"), key=lambda p: p.stat().st_mtime, reverse=True)
        for r in readies:
            cand = r.parent / "runtime" / "index.js"
            if cand.is_file():
                return cand
    return None


def detect_target_keys(compare: dict, opt_arg: str | None, base_arg: str | None, ref_arg: str | None) -> tuple[str, str | None, str | None]:
    keys: set[str] = set()
    for section in ("cli", "daemon_start", "full_rounds", "binary_sizes"):
        if isinstance(compare.get(section), dict):
            keys.update(compare[section].keys())
    if isinstance(compare.get("meta", {}).get("binaries"), dict):
        keys.update(compare["meta"]["binaries"].keys())

    ref_key = ref_arg if ref_arg else ("node" if "node" in keys else None)

    def tp_rank(k: str) -> tuple[int, str]:
        m = re.match(r"^tp(\d+)$", k)
        return (int(m.group(1)), k) if m else (-1, k)

    non_ref = sorted([k for k in keys if k != ref_key], key=tp_rank)
    opt_key = opt_arg if opt_arg else (non_ref[-1] if non_ref else next(iter(keys), "tp"))
    base_candidates = [k for k in non_ref if k != opt_key]
    base_key = base_arg if base_arg else ("tp3" if "tp3" in base_candidates else (base_candidates[0] if base_candidates else None))
    return opt_key, base_key, ref_key


def summarize_samples(times_ms: list[float]) -> dict:
    s = sorted(times_ms)
    n = len(s)
    if n == 0:
        return {"n": 0, "min_ms": None, "p50_ms": None, "p95_ms": None, "p99_ms": None, "max_ms": None}
    q = lambda p: s[min(n - 1, int((n - 1) * p))]
    # Report p95 only for n>=20 and p99 only for n>=100 so tail quantiles are never fabricated.
    return {
        "n": n,
        "min_ms": round(s[0], 6),
        "p50_ms": round(float(median(s)), 6),
        "p95_ms": round(q(0.95), 6) if n >= 20 else None,
        "p99_ms": round(q(0.99), 6) if n >= 100 else None,
        "max_ms": round(s[-1], 6),
    }


def _ols_nonneg(fs: list[float], ys: list[float]) -> tuple[float, float] | None:
    """Fit y = a + b*f(x) via 1/y-weighted OLS with non-negative physical intercept."""
    if len(fs) < 2:
        return None
    ws = [1.0 / max(y, 1e-12) for y in ys]
    sw = sum(ws)
    sf = sum(w * f for w, f in zip(ws, fs))
    sy = sum(w * y for w, y in zip(ws, ys))
    sff = sum(w * f * f for w, f in zip(ws, fs))
    sfy = sum(w * f * y for w, f, y in zip(ws, fs, ys))
    det = sw * sff - sf * sf
    if abs(det) < 1e-24:
        return None
    a = (sff * sy - sf * sfy) / det
    b = (sw * sfy - sf * sy) / det
    if b <= 0:
        return None
    if a < 0:
        a = 0.0
        b = sfy / max(sff, 1e-24)
    return (a, b) if b > 0 else None


def _basis(model_name: str, x: float) -> float:
    if model_name == "nlogn":
        return x * math.log2(max(x, 2.0))
    return x


def fit_and_validate(points: list[tuple[int, float]], candidate_models: list[str], min_fit_x: int) -> dict | None:
    """Fit candidate complexity models on asymptotic points and validate on held-out max point."""
    fit_pts = sorted([(x, y) for x, y in points if x >= min_fit_x and y > 0])
    if len(fit_pts) < 3:
        fit_pts = sorted([(x, y) for x, y in points if y > 0])[-4:]
    if len(fit_pts) < 3:
        return None

    xs = [float(x) for x, _ in fit_pts]
    ys = [float(y) for _, y in fit_pts]
    evaluated = []
    for name in candidate_models:
        fs = [_basis(name, x) for x in xs]
        params = _ols_nonneg(fs, ys)
        if not params:
            continue
        a, b = params
        preds = [max(a + b * f, 1e-12) for f in fs]
        log_y = [math.log10(y) for y in ys]
        log_p = [math.log10(p) for p in preds]
        mean_ly = sum(log_y) / len(log_y)
        ss_tot = sum((ly - mean_ly) ** 2 for ly in log_y)
        ss_res = sum((ly - lp) ** 2 for ly, lp in zip(log_y, log_p))
        r2_log = 1.0 - (ss_res / ss_tot) if ss_tot > 0 else 0.0
        rel_errs = [abs(p - y) / y for p, y in zip(preds, ys)]
        mape_pct = 100.0 * sum(rel_errs) / len(rel_errs)

        # Held-out validation: train without the largest measured point and predict it.
        train_fs = fs[:-1]
        train_ys = ys[:-1]
        ho_params = _ols_nonneg(train_fs, train_ys)
        if ho_params:
            ho_pred = ho_params[0] + ho_params[1] * fs[-1]
            ho_err_pct = abs(ho_pred - ys[-1]) / ys[-1] * 100.0
        else:
            ho_err_pct = mape_pct

        evaluated.append({
            "model": name,
            "formula": "t(n) = a + b·n·log₂(n)" if name == "nlogn" else "t(n) = a + b·n",
            "a_ms": a,
            "b_ms": b,
            "r2_log": round(r2_log, 6),
            "mape_pct": round(mape_pct, 2),
            "holdout_scale": fit_pts[-1][0],
            "holdout_actual_ms": round(ys[-1], 6),
            "holdout_rel_err_pct": round(ho_err_pct, 2),
            "fit_range": [fit_pts[0][0], fit_pts[-1][0]],
            "fit_points": len(fit_pts),
        })

    valid = [e for e in evaluated if e["r2_log"] >= 0.85]
    if not valid:
        return None
    valid.sort(key=lambda e: (e["holdout_rel_err_pct"] + (1.0 if e["model"] == "nlogn" else 0.0), -e["r2_log"]))
    best = valid[0]
    best["all_candidates"] = [
        {"model": e["model"], "r2_log": e["r2_log"], "holdout_rel_err_pct": e["holdout_rel_err_pct"], "mape_pct": e["mape_pct"]}
        for e in evaluated
    ]
    return best


def build_12_decade_series(
    measured: dict[int, dict],
    unit: str,
    candidate_models: list[str],
    min_fit_x: int,
    na_reason_fn,
    proj_reason_fn,
    aux_points: list[tuple[int, float]] | None = None,
) -> dict:
    """Assemble all 12 powers of ten (10^0..10^11) as M, P, or N/A."""
    pts = [(DECADES[e], m["wall_ms"]) for e, m in sorted(measured.items()) if m.get("wall_ms") and m["wall_ms"] > 0]
    if aux_points:
        pts.extend((x, y) for x, y in aux_points if y > 0)
    fit = fit_and_validate(pts, candidate_models, min_fit_x)
    max_meas_exp = max(measured.keys()) if measured else -1
    rows = []
    for exp, scale in enumerate(DECADES):
        label = DECADE_LABELS[exp]
        if exp in measured:
            m = measured[exp]
            wall = m["wall_ms"]
            rows.append({
                "exponent": exp,
                "scale": scale,
                "label": label,
                "status": "M",
                "wall_ms": round(wall, 6),
                "per_op_us": round(wall * 1000.0 / scale, 6),
                "throughput": round(scale / (wall / 1000.0), 3) if wall > 0 else None,
                "n": m["n"],
                "min_ms": m["min_ms"],
                "p50_ms": m["p50_ms"],
                "p95_ms": m["p95_ms"],
                "p99_ms": m["p99_ms"],
                "max_ms": m["max_ms"],
                "batch": m.get("batch", 1),
                "peak_rss_mb": m.get("peak_rss_mb"),
                "reason": None,
            })
            continue

        na_reason = na_reason_fn(exp, scale)
        if na_reason:
            rows.append({
                "exponent": exp,
                "scale": scale,
                "label": label,
                "status": "N/A",
                "wall_ms": None,
                "per_op_us": None,
                "throughput": None,
                "n": 0,
                "reason": na_reason,
            })
            continue

        if fit and exp > max_meas_exp:
            pred = fit["a_ms"] + fit["b_ms"] * _basis(fit["model"], float(scale))
            extra_decades = max(1, exp - max_meas_exp)
            base_err = max(fit["holdout_rel_err_pct"], fit["mape_pct"], 5.0) / 100.0
            rel_band = min(0.85, base_err * (1.0 + 0.15 * (extra_decades - 1)))
            rows.append({
                "exponent": exp,
                "scale": scale,
                "label": label,
                "status": "P",
                "wall_ms": round(pred, 6),
                "ci_low_ms": round(pred * max(0.05, 1.0 - rel_band), 6),
                "ci_high_ms": round(pred * (1.0 + rel_band), 6),
                "per_op_us": round(pred * 1000.0 / scale, 6),
                "throughput": round(scale / (pred / 1000.0), 3) if pred > 0 else None,
                "n": 0,
                "model": fit["model"],
                "r2_log": fit["r2_log"],
                "reason": proj_reason_fn(exp, scale, fit),
            })
        else:
            rows.append({
                "exponent": exp,
                "scale": scale,
                "label": label,
                "status": "N/A",
                "wall_ms": None,
                "per_op_us": None,
                "throughput": None,
                "n": 0,
                "reason": "Insufficient validated fit data to project",
            })
    return {"unit": unit, "fit": fit, "rows": rows}


def compile_porffor_micro(porf_compiler: Path, node_bin: str, cache_dir: Path) -> Path:
    cache_dir.mkdir(parents=True, exist_ok=True)
    key_src = f"{porf_compiler.resolve()}|{porf_compiler.stat().st_mtime_ns}|{MICRO_BENCH_JS}".encode()
    digest = hashlib.sha256(key_src).hexdigest()[:16]
    bin_path = cache_dir / f"porffor-scale-micro-{digest}"
    if bin_path.is_file() and os.access(bin_path, os.X_OK):
        return bin_path
    js_path = cache_dir / f"porffor-scale-micro-{digest}.mjs"
    js_path.write_text(MICRO_BENCH_JS)
    tmp_out = cache_dir / f"porffor-scale-micro-{digest}.tmp"
    cmd = [node_bin, "--experimental-import-text", str(porf_compiler), "native", "-O2", "-s", str(js_path), "-o", str(tmp_out)]
    res = subprocess.run(cmd, capture_output=True, text=True, timeout=180)
    if res.returncode != 0:
        raise RuntimeError(f"Porffor microbench compile failed: {res.stderr[-600:]}")
    tmp_out.replace(bin_path)
    return bin_path


def run_json_sweep(porf_micro: Path | None, node_bin: str, micro_js: Path, max_step_s: float, max_mem_mb: int) -> dict:
    """Measure JSON.stringify payload bytes across 10^0..10^8 on Porffor vs Node 24."""
    measured: dict[str, dict[int, dict]] = {"porf": {}, "node": {}}
    aux: dict[str, list[tuple[int, float]]] = {"porf": [], "node": []}
    batch_map = {0: 5000, 1: 5000, 2: 5000, 3: 1000, 4: 200, 5: 30, 6: 5, 7: 1, 8: 1}
    sample_map = {0: 9, 1: 9, 2: 9, 3: 9, 4: 9, 5: 7, 6: 7, 7: 5, 8: 5}
    max_meas_exp = 8 if max_mem_mb >= 256 else 7

    steps: list[tuple[int | None, int, int, int]] = [(e, DECADES[e], sample_map[e], batch_map[e]) for e in range(max_meas_exp + 1)]
    if max_meas_exp == 8:
        steps.append((None, 30_000_000, 5, 1))  # Post-LLC DRAM anchor for held-out validation.

    for idx, (exp, scale, samples, batch) in enumerate(steps):
        order = [("porf", [str(porf_micro)]), ("node", [node_bin, str(micro_js)])] if idx % 2 == 0 else [("node", [node_bin, str(micro_js)]), ("porf", [str(porf_micro)])]
        for key, base_cmd in order:
            if key == "porf" and porf_micro is None:
                continue
            r = run_with_wait4([*base_cmd, "json", str(scale), str(samples), str(batch)], timeout=max(max_step_s * 3.0, 15.0))
            if r["returncode"] == 0 and not r["timeout"]:
                data = json.loads(r["stdout"].strip().splitlines()[-1])
                st = summarize_samples(data["times"])
                if exp is not None:
                    measured[key][exp] = {
                        "wall_ms": st["p50_ms"],
                        **st,
                        "batch": batch,
                        "peak_rss_mb": r["maxrss_mb"],
                    }
                else:
                    aux[key].append((scale, st["p50_ms"]))

    min_fit = 10**6 if max_meas_exp == 8 else 10**5
    porf_series = build_12_decade_series(
        measured["porf"],
        "bytes",
        ["linear"],
        min_fit,
        na_reason_fn=lambda e, s: (
            "Porffor compiler unavailable" if porf_micro is None else
            f"Exceeds Porffor i32 string length ({I32_MAX_BYTES:,} B ≈ 2 GiB) & u32 linear memory (4 GiB)" if s > I32_MAX_BYTES else None
        ),
        proj_reason_fn=lambda e, s, f: f"Exceeds {max_mem_mb} MB per-step memory budget; within Porffor i32 string limit (2 GiB), DRAM linear fit R²={f['r2_log']:.4f}",
        aux_points=aux["porf"],
    )
    node_series = build_12_decade_series(
        measured["node"],
        "bytes",
        ["linear"],
        min_fit,
        na_reason_fn=lambda e, s: f"Exceeds V8 MAX_STRING_LENGTH ({V8_MAX_STRING_BYTES:,} B ≈ 512 MiB)" if s > V8_MAX_STRING_BYTES else None,
        proj_reason_fn=lambda e, s, f: f"Exceeds {max_mem_mb} MB per-step memory budget; DRAM linear fit R²={f['r2_log']:.4f}",
        aux_points=aux["node"],
    )
    return {
        "id": "json_stringify",
        "title": "JSON.stringify Payload Scaling",
        "subtitle": "Structured JSON serialization wall time across 1 B – 100 GB",
        "unit": "bytes",
        "x_label": "Serialized Payload Size (bytes)",
        "limits": [
            {"x": 65_536, "label": "L1d 64 KiB", "kind": "cache"},
            {"x": V8_MAX_STRING_BYTES, "label": "V8 max string (512 MiB)", "kind": "limit"},
            {"x": I32_MAX_BYTES, "label": "Porffor i32 / 2 GiB", "kind": "limit"},
            {"x": U32_MAX_BYTES, "label": "u32 / 4 GiB", "kind": "limit"},
        ],
        "series": {
            "porf": {"label": "Porffor Native (-O2)", "color": SERIES_COLORS["porf"], **porf_series},
            "node": {"label": "Node v24", "color": SERIES_COLORS["node"], **node_series},
        },
    }


def run_read_sweep(porf_micro: Path | None, node_bin: str, micro_js: Path, max_step_s: float, max_mem_mb: int) -> dict:
    """Measure warm page-cache fs.readFileSync bytes across 10^0..10^8 on Porffor vs Node 24."""
    measured: dict[str, dict[int, dict]] = {"porf": {}, "node": {}}
    aux: dict[str, list[tuple[int, float]]] = {"porf": [], "node": []}
    batch_map = {0: 200, 1: 200, 2: 200, 3: 200, 4: 100, 5: 20, 6: 5, 7: 1, 8: 1}
    sample_map = {0: 9, 1: 9, 2: 9, 3: 9, 4: 9, 5: 7, 6: 7, 7: 5, 8: 5}
    max_meas_exp = 8 if max_mem_mb >= 256 else 7

    steps: list[tuple[int | None, int, int, int]] = [(e, DECADES[e], sample_map[e], batch_map[e]) for e in range(max_meas_exp + 1)]
    if max_meas_exp == 8:
        steps.append((None, 30_000_000, 5, 1))  # Post-LLC DRAM anchor for held-out validation.

    with tempfile.TemporaryDirectory(prefix="tp-read-sweep-") as td:
        for idx, (exp, scale, samples, batch) in enumerate(steps):
            fp = Path(td) / f"blob_{idx}.bin"
            chunk = b"P" * min(scale, 1024 * 1024)
            with fp.open("wb") as f:
                rem = scale
                while rem > 0:
                    w = min(rem, len(chunk))
                    f.write(chunk[:w])
                    rem -= w
            order = [("porf", [str(porf_micro)]), ("node", [node_bin, str(micro_js)])] if idx % 2 == 0 else [("node", [node_bin, str(micro_js)]), ("porf", [str(porf_micro)])]
            for key, base_cmd in order:
                if key == "porf" and porf_micro is None:
                    continue
                r = run_with_wait4([*base_cmd, "read", str(scale), str(samples), str(batch), str(fp)], timeout=max(max_step_s * 3.0, 15.0))
                if r["returncode"] == 0 and not r["timeout"]:
                    data = json.loads(r["stdout"].strip().splitlines()[-1])
                    st = summarize_samples(data["times"])
                    if exp is not None:
                        measured[key][exp] = {
                            "wall_ms": st["p50_ms"],
                            **st,
                            "batch": batch,
                            "peak_rss_mb": r["maxrss_mb"],
                        }
                    else:
                        aux[key].append((scale, st["p50_ms"]))
            fp.unlink(missing_ok=True)

    min_fit = 10**6 if max_meas_exp == 8 else 10**5
    porf_series = build_12_decade_series(
        measured["porf"],
        "bytes",
        ["linear"],
        min_fit,
        na_reason_fn=lambda e, s: (
            "Porffor compiler unavailable" if porf_micro is None else
            f"Exceeds Porffor i32 length ({I32_MAX_BYTES:,} B ≈ 2 GiB) & u32 linear memory (4 GiB)" if s > I32_MAX_BYTES else None
        ),
        proj_reason_fn=lambda e, s, f: f"Exceeds {max_mem_mb} MB per-step memory budget; within 2 GiB buffer limit, DRAM linear fit R²={f['r2_log']:.4f}",
        aux_points=aux["porf"],
    )
    node_series = build_12_decade_series(
        measured["node"],
        "bytes",
        ["linear"],
        min_fit,
        na_reason_fn=lambda e, s: f"Exceeds Node fs.readFileSync 2 GiB limit (ERR_FS_FILE_TOO_LARGE, >{I32_MAX_BYTES:,} B)" if s > I32_MAX_BYTES else None,
        proj_reason_fn=lambda e, s, f: f"Exceeds {max_mem_mb} MB per-step memory budget; within Node 2 GiB file-read limit, DRAM linear fit R²={f['r2_log']:.4f}",
        aux_points=aux["node"],
    )
    return {
        "id": "fs_read_file_sync",
        "title": "fs.readFileSync Warm Page-Cache Scaling",
        "subtitle": "Synchronous full-file buffer read across 1 B – 100 GB (callout: small-file vs large-buffer crossover)",
        "unit": "bytes",
        "x_label": "File Size (bytes)",
        "limits": [
            {"x": 65_536, "label": "L1d 64 KiB", "kind": "cache"},
            {"x": I32_MAX_BYTES, "label": "2 GiB readFileSync / i32", "kind": "limit"},
            {"x": U32_MAX_BYTES, "label": "u32 / 4 GiB", "kind": "limit"},
        ],
        "series": {
            "porf": {"label": "Porffor Native (-O2)", "color": SERIES_COLORS["porf"], **porf_series},
            "node": {"label": "Node v24", "color": SERIES_COLORS["node"], **node_series},
        },
    }


def _make_daemon_env(folder: str, is_node: bool, node_bin: str, web_ui: str | None) -> dict[str, str]:
    env = {k: os.environ[k] for k in ("PATH", "LD_LIBRARY_PATH", "NODE_PATH") if k in os.environ}
    if is_node:
        node_dir = str(Path(node_bin).parent)
        env["PATH"] = f"{node_dir}:{env.get('PATH', '')}"
    env.update(
        HOME=folder,
        USERPROFILE=folder,
        PASEO_HOME=folder,
        NO_COLOR="1",
        TERM="dumb",
        PASEO_LOCAL_SPEECH_AUTO_DOWNLOAD="0",
        PASEO_DICTATION_ENABLED="0",
        PASEO_VOICE_MODE_ENABLED="0",
    )
    if web_ui and Path(web_ui).is_dir():
        env["PASEO_WEB_UI_DIST_DIR"] = web_ui
    return env


def _measure_daemon_http_target(binary: str, is_node: bool, node_bin: str, web_ui: str | None, max_step_s: float) -> tuple[dict[int, dict], list[tuple[int, float]]]:
    """Start one Paseo daemon in an isolated temp home and run /api/health c=8 scaling sweep."""
    measured: dict[int, dict] = {}
    aux: list[tuple[int, float]] = []
    counts = [1, 10, 100, 1000, 3000, 10000]
    with tempfile.TemporaryDirectory(prefix="tp-http-sweep-") as td:
        env = _make_daemon_env(td, is_node, node_bin, web_ui)
        for k, v in (("daemon.listen", "127.0.0.1:0"), ("daemon.relay.enabled", "false"), ("features.webUi.enabled", "true")):
            subprocess.run([binary, "daemon", "config", "set", k, v], env=env, cwd=td, check=True, capture_output=True, timeout=30)
        log = Path(td) / "daemon.log"
        with log.open("w") as fout:
            daemon = subprocess.Popen([binary, "daemon", "run"], env=env, cwd=td, stdout=fout, stderr=subprocess.STDOUT, start_new_session=True)
        try:
            port = None
            t0 = time.perf_counter()
            while port is None and daemon.poll() is None and time.perf_counter() - t0 < 60:
                m = re.search(r"Listening on 127\.0\.0\.1:(\d+)", log.read_text())
                if m:
                    port = int(m.group(1))
                else:
                    time.sleep(0.02)
            if port is None:
                raise RuntimeError(f"Daemon failed to listen for {binary}: {log.read_text()[-600:]}")
            sweep_js = Path(td) / "http_sweep.mjs"
            sweep_js.write_text(HTTP_SWEEP_JS)
            res = subprocess.run(
                [node_bin, str(sweep_js), str(port), "/api/health", ",".join(map(str, counts)), "8", str(int(max_step_s * 1000))],
                capture_output=True,
                text=True,
                timeout=max(60.0, max_step_s * 6.0),
                check=True,
            )
            rows = json.loads(res.stdout.strip().splitlines()[-1])
            for r in rows:
                sc = int(r["scale"])
                if sc in DECADES:
                    exp = DECADES.index(sc)
                    measured[exp] = {
                        "wall_ms": round(r["wall_ms"], 4),
                        "n": r["n"],
                        "min_ms": round(r["min_ms"], 4),
                        "p50_ms": round(r["p50_ms"], 4),
                        "p95_ms": round(r["p95_ms"], 4) if r["p95_ms"] is not None else None,
                        "p99_ms": round(r["p99_ms"], 4) if r["p99_ms"] is not None else None,
                        "max_ms": round(r["max_ms"], 4),
                        "batch": 1,
                        "peak_rss_mb": None,
                    }
                else:
                    aux.append((sc, round(r["wall_ms"], 4)))
            subprocess.run([binary, "daemon", "stop"], env=env, cwd=td, capture_output=True, timeout=20)
            try:
                daemon.wait(timeout=10)
            except subprocess.TimeoutExpired:
                pass
        finally:
            if daemon.poll() is None:
                try:
                    os.killpg(daemon.pid, 15)
                    daemon.wait(timeout=5)
                except Exception:
                    try:
                        os.killpg(daemon.pid, 9)
                        daemon.wait(timeout=5)
                    except Exception:
                        pass
    return measured, aux


def run_http_sweep(
    targets: list[tuple[str, str, str, bool, str]],
    node_bin: str,
    web_ui: str | None,
    max_step_s: float,
) -> dict:
    """Measure live Paseo daemon HTTP /api/health operations across 10^0..10^4 and project to 10^11."""
    series_out = {}
    for key, label, binary, is_node, color in targets:
        measured, aux = _measure_daemon_http_target(binary, is_node, node_bin, web_ui, max_step_s)
        built = build_12_decade_series(
            measured,
            "requests",
            ["linear"],
            10**2,
            na_reason_fn=lambda e, s: None,  # Stateless keep-alive HTTP has O(1) memory; bounded only by wall-time budget.
            proj_reason_fn=lambda e, s, f: f"Exceeds {max_step_s:.1f}s per-step time budget; steady-state linear fit R²={f['r2_log']:.4f}",
            aux_points=aux,
        )
        series_out[key] = {"label": label, "color": color, "binary": binary, **built}
    return {
        "id": "http_operations",
        "title": "HTTP /api/health Operations Scaling (c=8 Keep-Alive)",
        "subtitle": "Live Paseo daemon cumulative response wall time across 1 – 100B requests",
        "unit": "requests",
        "x_label": "Cumulative HTTP Requests (count)",
        "limits": [
            {"x": 10_000, "label": f"Local {max_step_s:.0f}s time budget", "kind": "budget"},
        ],
        "series": series_out,
    }


def run_git_sweep(porf_micro: Path | None, node_bin: str, micro_js: Path, max_step_s: float, free_inodes: int) -> dict:
    """Measure git status --porcelain=v1 -z -uall + JS NUL-parse across 10^0..10^4 tracked files."""
    measured: dict[str, dict[int, dict]] = {"porf": {}, "node": {}}
    aux: dict[str, list[tuple[int, float]]] = {"porf": [], "node": []}
    steps: list[tuple[int | None, int, int]] = [(0, 1, 7), (1, 10, 7), (2, 100, 7), (3, 1000, 7), (None, 3000, 5), (4, 10000, 5)]

    with tempfile.TemporaryDirectory(prefix="tp-git-sweep-", ignore_cleanup_errors=True) as td:
        repo = Path(td) / "repo"
        repo.mkdir()
        subprocess.run(["git", "init", "-q"], cwd=repo, check=True)
        subprocess.run(["git", "config", "user.email", "bench@turbopaseo.local"], cwd=repo, check=True)
        subprocess.run(["git", "config", "user.name", "TurboPaseo Bench"], cwd=repo, check=True)
        subprocess.run(["git", "config", "gc.auto", "0"], cwd=repo, check=True)
        created = 0
        for idx, (exp, scale, samples) in enumerate(steps):
            if scale > free_inodes // 4:
                break
            t_setup = time.perf_counter()
            old_ts = time.time() - 10.0
            for k in range(created, scale):
                sub = repo / f"d{k // 200:03d}"
                sub.mkdir(exist_ok=True)
                fp = sub / f"f{k:05d}.txt"
                fp.write_text(f"file {k}\n")
                os.utime(fp, (old_ts, old_ts))
            created = scale
            subprocess.run(["git", "add", "."], cwd=repo, check=True)
            subprocess.run(["git", "commit", "-q", "-m", f"scale-{scale}"], cwd=repo, check=True)
            subprocess.run(["git", "update-index", "-q", "--refresh"], cwd=repo, check=True)
            (repo / "d000" / "f00000.txt").write_text(f"modified at scale {scale}\n")
            setup_s = time.perf_counter() - t_setup

            order = [("porf", [str(porf_micro)]), ("node", [node_bin, str(micro_js)])] if idx % 2 == 0 else [("node", [node_bin, str(micro_js)]), ("porf", [str(porf_micro)])]
            for key, base_cmd in order:
                if key == "porf" and porf_micro is None:
                    continue
                r = run_with_wait4([*base_cmd, "git", str(scale), str(samples), "1", str(repo)], timeout=max(max_step_s * 3.0, 20.0))
                if r["returncode"] == 0 and not r["timeout"]:
                    data = json.loads(r["stdout"].strip().splitlines()[-1])
                    st = summarize_samples(data["times"])
                    if exp is not None:
                        measured[key][exp] = {
                            "wall_ms": st["p50_ms"],
                            **st,
                            "batch": 1,
                            "peak_rss_mb": r["maxrss_mb"],
                        }
                    else:
                        aux[key].append((scale, st["p50_ms"]))
            if setup_s > max_step_s * 1.5:
                break

    def git_na_reason(e: int, s: int) -> str | None:
        if s > free_inodes:
            return f"Exceeds host /tmp filesystem free inodes ({free_inodes:,}) & single-repo Git index capacity"
        return None

    porf_series = build_12_decade_series(
        measured["porf"],
        "files",
        ["linear", "nlogn"],
        10**2,
        na_reason_fn=lambda e, s: "Porffor compiler unavailable" if porf_micro is None else git_na_reason(e, s),
        proj_reason_fn=lambda e, s, f: f"Exceeds {max_step_s:.1f}s setup/step budget; within {free_inodes:,} free inodes, {f['model']} fit R²={f['r2_log']:.4f}",
        aux_points=aux["porf"],
    )
    node_series = build_12_decade_series(
        measured["node"],
        "files",
        ["linear", "nlogn"],
        10**2,
        na_reason_fn=git_na_reason,
        proj_reason_fn=lambda e, s, f: f"Exceeds {max_step_s:.1f}s setup/step budget; within {free_inodes:,} free inodes, {f['model']} fit R²={f['r2_log']:.4f}",
        aux_points=aux["node"],
    )
    return {
        "id": "git_file_counts",
        "title": "Git Status & Porcelain Parse File-Count Scaling",
        "subtitle": "execFileSync('git', ['status', '--porcelain=v1', '-z', '-uall']) + NUL parse across 1 – 100B files",
        "unit": "files",
        "x_label": "Tracked Repository Files (count)",
        "limits": [
            {"x": 10_000, "label": "Local setup budget (10K)", "kind": "budget"},
            {"x": free_inodes, "label": f"Host free inodes ({free_inodes/1e6:.2f}M)", "kind": "limit"},
        ],
        "series": {
            "porf": {"label": "Porffor Native (-O2)", "color": SERIES_COLORS["porf"], **porf_series},
            "node": {"label": "Node v24", "color": SERIES_COLORS["node"], **node_series},
        },
    }


def _nested_get(obj: dict, *path):
    cur = obj
    for key in path:
        if not isinstance(cur, dict) or key not in cur:
            return None
        cur = cur[key]
    return cur


def extract_speedups(compare: dict, opt_key: str, base_key: str | None, ref_key: str | None) -> list[dict]:
    """Extract comparable metrics across CLI, Daemon, RSS/PSS, HTTP, WS, and Git."""
    specs = [
        ("CLI", "CLI --version (wall)", ("cli", "{t}", "version", "wall_ms", "p50"), "ms", True),
        ("CLI", "CLI --help (wall)", ("cli", "{t}", "help", "wall_ms", "p50"), "ms", True),
        ("CLI", "CLI status stopped", ("cli", "{t}", "status_stopped", "wall_ms", "p50"), "ms", True),
        ("CLI", "CLI status running", ("full_rounds", "{t}", "status_running", "wall_ms", "p50"), "ms", True),
        ("CLI", "CLI ls", ("full_rounds", "{t}", "ls", "wall_ms", "p50"), "ms", True),
        ("Daemon", "Daemon cold start (wall)", ("daemon_start", "{t}", "wall_ms", "p50"), "ms", True),
        ("Daemon", "Daemon cold start (CPU)", ("daemon_start", "{t}", "cpu_ms", "p50"), "ms", True),
        ("Daemon", "Daemon stop (wall)", ("daemon_start", "{t}", "stop_wall_ms", "p50"), "ms", True),
        ("Daemon", "Boot minor page faults", ("daemon_start", "{t}", "minflt", "p50"), "faults", True),
        ("Memory", "Idle RSS", ("full_rounds", "{t}", "idle_rss_mb"), "MB", True),
        ("Memory", "End RSS", ("full_rounds", "{t}", "end_rss_mb"), "MB", True),
        ("Memory", "Idle PSS", ("full_rounds", "{t}", "idle_pss_mb"), "MB", True),
        ("HTTP", "HTTP /api/health (p50)", ("full_rounds", "{t}", "http_health", "latency_ms", "p50"), "ms", True),
        ("HTTP", "HTTP / HTML (p50)", ("full_rounds", "{t}", "http_html", "latency_ms", "p50"), "ms", True),
        ("HTTP", "HTTP 2.52 MB Brotli (p50)", ("full_rounds", "{t}", "http_brotli", "latency_ms", "p50"), "ms", True),
        ("HTTP", "HTTP /api/health c=8 RPS", ("full_rounds", "{t}", "http_health_burst", "rps"), "req/s", False),
        ("HTTP", "HTTP Brotli c=8 Throughput", ("full_rounds", "{t}", "http_brotli_burst", "throughput_mb_s"), "MB/s", False),
        ("WS", "WS connect warm (p50)", ("full_rounds", "{t}", "ws", "ws_connect_warm", "p50"), "ms", True),
        ("WS", "WS getDaemonStatus (p50)", ("full_rounds", "{t}", "ws", "ws_status_serial", "p50"), "ms", True),
        ("WS", "WS status c=16 RPS", ("full_rounds", "{t}", "ws", "ws_status_burst", "rps"), "req/s", False),
        ("WS", "WS fetchAgents c=16 RPS", ("full_rounds", "{t}", "ws", "ws_agents_burst", "rps"), "req/s", False),
        ("Git", "Git checkoutStatus (p50)", ("full_rounds", "{t}", "ws", "git_status", "p50"), "ms", True),
        ("Git", "Git checkoutDiff (p50)", ("full_rounds", "{t}", "ws", "git_diff", "p50"), "ms", True),
        ("Git", "Git checkoutDiff warm (p50)", ("full_rounds", "{t}", "ws", "git_diff_warm", "p50"), "ms", True),
        ("Git", "Git commit (p50)", ("full_rounds", "{t}", "ws", "git_commit", "p50"), "ms", True),
    ]

    def get_for(target: str | None, path: tuple[str, ...]):
        if not target:
            return None
        resolved = tuple(target if p == "{t}" else p for p in path)
        return _nested_get(compare, *resolved)

    rows = []
    for cat, label, path, unit, lower_better in specs:
        v_opt = get_for(opt_key, path)
        v_base = get_for(base_key, path)
        v_ref = get_for(ref_key, path)
        if v_opt is None:
            continue

        def speedup(other):
            if other is None or other <= 0 or v_opt <= 0:
                return None
            return round((other / v_opt) if lower_better else (v_opt / other), 3)

        rows.append({
            "category": cat,
            "label": label,
            "unit": unit,
            "lower_is_better": lower_better,
            "opt": v_opt,
            "base": v_base,
            "ref": v_ref,
            "speedup_vs_ref": speedup(v_ref),
            "speedup_vs_base": speedup(v_base),
        })
    return rows


def extract_latency_rows(compare: dict, opt_key: str, base_key: str | None, ref_key: str | None) -> list[dict]:
    """Extract exact latency distributions (n, min, p50, p95, p99, max) without inventing missing data."""
    specs = [
        ("CLI --version", "fast", ("cli", "{t}", "version", "wall_ms")),
        ("CLI --help", "fast", ("cli", "{t}", "help", "wall_ms")),
        ("CLI status (stopped)", "slow", ("cli", "{t}", "status_stopped", "wall_ms")),
        ("CLI status (running)", "slow", ("full_rounds", "{t}", "status_running", "wall_ms")),
        ("CLI ls", "fast", ("full_rounds", "{t}", "ls", "wall_ms")),
        ("Daemon cold start", "slow", ("daemon_start", "{t}", "wall_ms")),
        ("Daemon stop", "slow", ("daemon_start", "{t}", "stop_wall_ms")),
        ("HTTP /api/health", "fast", ("full_rounds", "{t}", "http_health", "latency_ms")),
        ("HTTP /api/status", "fast", ("full_rounds", "{t}", "http_status", "latency_ms")),
        ("HTTP / HTML", "fast", ("full_rounds", "{t}", "http_html", "latency_ms")),
        ("HTTP 2.52 MB Brotli", "fast", ("full_rounds", "{t}", "http_brotli", "latency_ms")),
        ("HTTP /api/health c=8", "fast", ("full_rounds", "{t}", "http_health_burst", "latency_ms")),
        ("HTTP Brotli c=8", "slow", ("full_rounds", "{t}", "http_brotli_burst", "latency_ms")),
        ("WS getDaemonStatus", "fast", ("full_rounds", "{t}", "ws", "ws_status_serial")),
        ("WS fetchAgents", "fast", ("full_rounds", "{t}", "ws", "ws_agents_serial")),
        ("WS status c=16", "fast", ("full_rounds", "{t}", "ws", "ws_status_burst")),
        ("WS agents c=16", "fast", ("full_rounds", "{t}", "ws", "ws_agents_burst")),
        ("WS connect warm", "fast", ("full_rounds", "{t}", "ws", "ws_connect_warm")),
        ("Git checkoutStatus", "fast", ("full_rounds", "{t}", "ws", "git_status")),
        ("Git checkoutDiff", "slow", ("full_rounds", "{t}", "ws", "git_diff")),
        ("Git commit", "slow", ("full_rounds", "{t}", "ws", "git_commit")),
        ("fs.watch change", "slow", ("full_rounds", "{t}", "ws", "watch_change_latency_ms")),
    ]
    rows = []
    for label, group, path in specs:
        entry = {"label": label, "group": group, "targets": {}}
        any_found = False
        for role, tk in (("opt", opt_key), ("base", base_key), ("ref", ref_key)):
            if not tk:
                continue
            d = _nested_get(compare, *(tk if p == "{t}" else p for p in path))
            if isinstance(d, dict) and "p50" in d:
                any_found = True
                n = int(d.get("n", 0))
                entry["targets"][role] = {
                    "key": tk,
                    "n": n,
                    "min": d.get("min"),
                    "p50": d.get("p50"),
                    "p95": d.get("p95"),
                    "p99": d.get("p99"),
                    "max": d.get("max"),
                    "p95_supported": n >= 20,
                    "p99_supported": n >= 100,
                }
        if any_found:
            rows.append(entry)
    return rows


def extract_binary_breakdown(compare: dict, opt_key: str, base_key: str | None) -> dict:
    bs = compare.get("binary_sizes") or {}
    opt_bins = bs.get(opt_key) or {}
    base_bins = bs.get(base_key) if base_key else {}
    names = list(opt_bins.keys()) or list((base_bins or {}).keys())
    items = []
    tot_opt = tot_base = tot_rela_opt = tot_rela_base = 0
    for name in names:
        ob = opt_bins.get(name) or {}
        bb = (base_bins or {}).get(name) or {}
        osize = ob.get("file_bytes")
        bsize = bb.get("file_bytes")
        osecs = ob.get("sections") or {}
        bsecs = bb.get("sections") or {}
        if osize:
            tot_opt += osize
        if bsize:
            tot_base += bsize
        tot_rela_opt += osecs.get(".rela.dyn", 0)
        tot_rela_base += bsecs.get(".rela.dyn", 0)
        items.append({
            "name": name,
            "opt_bytes": osize,
            "base_bytes": bsize,
            "delta_bytes": (osize - bsize) if (osize is not None and bsize is not None) else None,
            "delta_pct": round(((osize - bsize) / bsize) * 100.0, 2) if (osize is not None and bsize) else None,
            "opt_sections": osecs,
            "base_sections": bsecs,
        })
    return {
        "opt_key": opt_key,
        "base_key": base_key,
        "binaries": items,
        "total_opt_bytes": tot_opt,
        "total_base_bytes": tot_base,
        "total_delta_pct": round(((tot_opt - tot_base) / tot_base) * 100.0, 2) if tot_base else None,
        "total_rela_opt_bytes": tot_rela_opt,
        "total_rela_base_bytes": tot_rela_base,
        "rela_reduction_pct": round((1.0 - tot_rela_opt / tot_rela_base) * 100.0, 3) if tot_rela_base else None,
    }


def extract_profile_summary(profile_path: Path | None, opt_key: str, base_key: str | None) -> dict | None:
    if not profile_path or not profile_path.is_file():
        return None
    prof = json.loads(profile_path.read_text())
    ver = prof.get("version") or {}
    out = {"source": str(profile_path), "cli_version_rusage": {}, "syscall_totals": {}}
    for role, tk in (("opt", opt_key), ("base", base_key)):
        if tk and tk in ver:
            out["cli_version_rusage"][role] = {"key": tk, **(ver[tk].get("rusage_median") or {})}
            strace_txt = ver[tk].get("strace_c") or ""
            m = re.search(r"^\s*100\.00\s+[\d.]+\s+\d+\s+(\d+)\s+(\d+)?\s*total", strace_txt, re.M)
            if m:
                out["syscall_totals"][role] = {"key": tk, "calls": int(m.group(1)), "errors": int(m.group(2) or 0)}
    return out


# ---------------- Inline SVG Chart Generators ----------------

def render_scaling_svg(sweep: dict, y_mode: str = "wall_ms") -> str:
    """Render 12-decade log-log inline SVG with solid M, dashed P, CI bands, and N/A gaps."""
    W, H = 900, 380
    PL, PR, PT, PB = 78, 28, 36, 56
    PW, PH = W - PL - PR, H - PT - PB

    x_min, x_max = 0.0, 11.0  # log10(1) .. log10(10^11)
    y_vals = []
    for sdata in sweep["series"].values():
        for r in sdata["rows"]:
            v = r.get(y_mode)
            if v is not None and v > 0:
                y_vals.append(v)
            if y_mode == "wall_ms" and r.get("status") == "P":
                for bk in ("ci_low_ms", "ci_high_ms"):
                    bv = r.get(bk)
                    if bv is not None and bv > 0:
                        y_vals.append(bv)
    if not y_vals:
        return f'<svg viewBox="0 0 {W} {H}" class="chart-svg"><text x="{W/2}" y="{H/2}" text-anchor="middle">No data</text></svg>'

    ly_min = math.floor(math.log10(min(y_vals)))
    ly_max = math.ceil(math.log10(max(y_vals)))
    if ly_max <= ly_min:
        ly_max = ly_min + 1

    sx = lambda x_val: PL + (math.log10(max(x_val, 1.0)) - x_min) / (x_max - x_min) * PW
    sy = lambda y_val: PT + PH - (math.log10(max(y_val, 1e-12)) - ly_min) / (ly_max - ly_min) * PH

    y_titles = {
        "wall_ms": "Elapsed Time (ms, log₁₀)",
        "throughput": f"Throughput ({'B/s' if sweep['unit']=='bytes' else ('req/s' if sweep['unit']=='requests' else 'files/s')}, log₁₀)",
        "per_op_us": f"Cost per {sweep['unit'].rstrip('s')} (µs, log₁₀)",
    }

    parts = [f'<svg viewBox="0 0 {W} {H}" class="chart-svg" role="img" aria-label="{html.escape(sweep["title"])}">']
    parts.append(f'<rect x="{PL}" y="{PT}" width="{PW}" height="{PH}" class="plot-bg" rx="4"/>')

    # Shade common N/A tail if all series are N/A from some exponent onward.
    na_start = None
    for exp in range(12):
        if all(sd["rows"][exp]["status"] == "N/A" for sd in sweep["series"].values()):
            na_start = exp
            break
    if na_start is not None:
        x_na = sx(DECADES[na_start]) - (PW / 22.0)
        x_na = max(PL, x_na)
        parts.append(f'<rect x="{x_na:.1f}" y="{PT}" width="{PL + PW - x_na:.1f}" height="{PH}" class="na-zone"/>')
        parts.append(f'<text x="{(x_na + PL + PW)/2:.1f}" y="{PT + 18}" text-anchor="middle" class="na-label">N/A (Hard Limit)</text>')

    # Grid lines: X decades 10^0..10^11
    for exp, lbl in enumerate(DECADE_LABELS):
        gx = PL + (exp / 11.0) * PW
        parts.append(f'<line x1="{gx:.1f}" y1="{PT}" x2="{gx:.1f}" y2="{PT+PH}" class="grid-line"/>')
        parts.append(f'<text x="{gx:.1f}" y="{PT+PH+18}" text-anchor="middle" class="axis-tick">{lbl}</text>')
        parts.append(f'<text x="{gx:.1f}" y="{PT+PH+31}" text-anchor="middle" class="axis-sub">10^{exp}</text>')

    # Grid lines: Y decades
    y_step = 1 if (ly_max - ly_min) <= 9 else 2
    for ye in range(ly_min, ly_max + 1, y_step):
        gy = PT + PH - (ye - ly_min) / (ly_max - ly_min) * PH
        parts.append(f'<line x1="{PL}" y1="{gy:.1f}" x2="{PL+PW}" y2="{gy:.1f}" class="grid-line"/>')
        parts.append(f'<text x="{PL-8}" y="{gy+4:.1f}" text-anchor="end" class="axis-tick">10^{ye}</text>')

    # Limit & cache vertical markers
    for idx, lim in enumerate(sweep.get("limits") or []):
        lx = lim["x"]
        if 1 <= lx <= 10**11:
            px = sx(lx)
            cls = "limit-line" if lim["kind"] == "limit" else "cache-line"
            parts.append(f'<line x1="{px:.1f}" y1="{PT}" x2="{px:.1f}" y2="{PT+PH}" class="{cls}"/>')
            ly_txt = PT + 14 + (idx % 3) * 14
            anchor = "end" if px > PL + PW * 0.78 else "start"
            dx = -4 if anchor == "end" else 4
            parts.append(f'<text x="{px+dx:.1f}" y="{ly_txt}" text-anchor="{anchor}" class="annot-text">{html.escape(lim["label"])}</text>')

    # Detect measured crossover between first two series (if any) on wall_ms
    s_keys = list(sweep["series"].keys())
    if y_mode == "wall_ms" and len(s_keys) == 2:
        r0 = sweep["series"][s_keys[0]]["rows"]
        r1 = sweep["series"][s_keys[1]]["rows"]
        for e in range(11):
            if r0[e]["status"] == "M" and r1[e]["status"] == "M" and r0[e+1]["status"] == "M" and r1[e+1]["status"] == "M":
                d0 = r0[e]["wall_ms"] - r1[e]["wall_ms"]
                d1 = r0[e+1]["wall_ms"] - r1[e+1]["wall_ms"]
                if d0 * d1 < 0:
                    cx = sx(math.sqrt(DECADES[e] * DECADES[e+1]))
                    cy = sy(math.sqrt(r0[e]["wall_ms"] * r0[e+1]["wall_ms"]))
                    parts.append(f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="6" fill="none" stroke="#ef4444" stroke-width="2"/>')
                    parts.append(f'<text x="{cx:.1f}" y="{max(PT+28, cy-12):.1f}" text-anchor="middle" class="crossover-lbl">Crossover ({DECADE_LABELS[e]}–{DECADE_LABELS[e+1]})</text>')
                    break

    # Plot each series: uncertainty band (P), solid measured polyline (M), dashed projected polyline (P), and interactive points.
    for skey, sdata in sweep["series"].items():
        color = sdata["color"]
        rows = sdata["rows"]

        if y_mode == "wall_ms":
            p_rows = [r for r in rows if r["status"] == "P" and r.get("ci_low_ms") and r.get("ci_high_ms")]
            if len(p_rows) >= 2:
                upper = [f"{sx(r['scale']):.1f},{sy(r['ci_high_ms']):.1f}" for r in p_rows]
                lower = [f"{sx(r['scale']):.1f},{sy(r['ci_low_ms']):.1f}" for r in reversed(p_rows)]
                parts.append(f'<polygon points="{" ".join(upper + lower)}" fill="{color}" opacity="0.12"/>')
            elif len(p_rows) == 1:
                pr = p_rows[0]
                px, ylo, yhi = sx(pr["scale"]), sy(pr["ci_low_ms"]), sy(pr["ci_high_ms"])
                parts.append(f'<line x1="{px:.1f}" y1="{yhi:.1f}" x2="{px:.1f}" y2="{ylo:.1f}" stroke="{color}" stroke-width="1.6" opacity="0.55"/>')
                parts.append(f'<line x1="{px-4:.1f}" y1="{yhi:.1f}" x2="{px+4:.1f}" y2="{yhi:.1f}" stroke="{color}" stroke-width="1.6" opacity="0.55"/>')
                parts.append(f'<line x1="{px-4:.1f}" y1="{ylo:.1f}" x2="{px+4:.1f}" y2="{ylo:.1f}" stroke="{color}" stroke-width="1.6" opacity="0.55"/>')

        # Build contiguous runs for M (solid) and bridge M->P..P (dashed); N/A naturally breaks runs.
        m_runs: list[list[tuple[float, float]]] = []
        p_runs: list[list[tuple[float, float]]] = []
        cur_m: list[tuple[float, float]] = []
        cur_p: list[tuple[float, float]] = []
        last_m_pt = None
        for r in rows:
            v = r.get(y_mode)
            if r["status"] == "M" and v is not None and v > 0:
                pt = (sx(r["scale"]), sy(v))
                cur_m.append(pt)
                last_m_pt = pt
                if cur_p:
                    p_runs.append(cur_p)
                    cur_p = []
            elif r["status"] == "P" and v is not None and v > 0:
                pt = (sx(r["scale"]), sy(v))
                if cur_m:
                    m_runs.append(cur_m)
                    cur_m = []
                if not cur_p and last_m_pt is not None:
                    cur_p.append(last_m_pt)
                cur_p.append(pt)
                last_m_pt = None
            else:
                if cur_m:
                    m_runs.append(cur_m)
                    cur_m = []
                if cur_p:
                    p_runs.append(cur_p)
                    cur_p = []
                last_m_pt = None
        if cur_m:
            m_runs.append(cur_m)
        if cur_p:
            p_runs.append(cur_p)

        for run in m_runs:
            if len(run) >= 2:
                pts_str = " ".join(f"{x:.1f},{y:.1f}" for x, y in run)
                parts.append(f'<polyline points="{pts_str}" fill="none" stroke="{color}" stroke-width="2.5"/>')
        for run in p_runs:
            if len(run) >= 2:
                pts_str = " ".join(f"{x:.1f},{y:.1f}" for x, y in run)
                parts.append(f'<polyline points="{pts_str}" fill="none" stroke="{color}" stroke-width="2.2" stroke-dasharray="6,4" opacity="0.85"/>')

        for r in rows:
            v = r.get(y_mode)
            if v is None or v <= 0:
                continue
            cx, cy = sx(r["scale"]), sy(v)
            val_txt = fmt_duration_ms(v) if y_mode == "wall_ms" else (fmt_throughput(v, sweep["unit"]) if y_mode == "throughput" else f"{fmt_num(v)} µs")
            extra_tip = f" | n={r['n']}" if r["status"] == "M" else (f" | {r.get('model','')} R²={r.get('r2_log','')}" if r["status"] == "P" else "")
            tip = html.escape(f"{sdata['label']} @ {r['label']} [{r['status']}]: {val_txt}{extra_tip}")
            if r["status"] == "M":
                parts.append(f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="4.2" fill="{color}" stroke="#ffffff" stroke-width="1.2" class="pt" data-tip="{tip}"/>')
            else:
                parts.append(f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="4" fill="#ffffff" stroke="{color}" stroke-width="2" class="pt" data-tip="{tip}"/>')

    # Axis titles & legend
    parts.append(f'<text x="{PL + PW/2:.1f}" y="{H - 8}" text-anchor="middle" class="axis-title">{html.escape(sweep["x_label"])}</text>')
    parts.append(f'<text x="18" y="{PT + PH/2:.1f}" text-anchor="middle" transform="rotate(-90 18 {PT + PH/2:.1f})" class="axis-title">{html.escape(y_titles[y_mode])}</text>')

    lx = PL
    for sdata in sweep["series"].values():
        parts.append(f'<line x1="{lx}" y1="16" x2="{lx+18}" y2="16" stroke="{sdata["color"]}" stroke-width="3"/>')
        parts.append(f'<circle cx="{lx+9}" cy="16" r="3.5" fill="{sdata["color"]}"/>')
        parts.append(f'<text x="{lx+24}" y="20" class="legend-text">{html.escape(sdata["label"])}</text>')
        lx += 24 + len(sdata["label"]) * 7.2 + 16
    parts.append(f'<line x1="{lx}" y1="16" x2="{lx+18}" y2="16" stroke="#64748b" stroke-width="2.2"/>')
    parts.append(f'<text x="{lx+22}" y="20" class="legend-sub">Solid = M (Measured)</text>')
    lx += 145
    parts.append(f'<line x1="{lx}" y1="16" x2="{lx+18}" y2="16" stroke="#64748b" stroke-width="2.2" stroke-dasharray="5,3"/>')
    parts.append(f'<text x="{lx+22}" y="20" class="legend-sub">Dashed = P (Projected)</text>')

    parts.append("</svg>")
    return "".join(parts)


def render_speedup_svg(speedups: list[dict], opt_label: str, base_label: str | None, ref_label: str | None) -> str:
    """Horizontal grouped bar chart of speedup factors (opt vs Node, opt vs baseline)."""
    items = [r for r in speedups if r["speedup_vs_ref"] is not None or r["speedup_vs_base"] is not None]
    row_h = 30
    PL, PR, PT, PB = 215, 75, 42, 42
    W = 920
    H = PT + PB + len(items) * row_h
    PW = W - PL - PR
    vals = [v for r in items for v in (r["speedup_vs_ref"], r["speedup_vs_base"]) if v is not None and v > 0]
    max_v = max(vals) if vals else 2.0
    # Use log2 scale so 0.5x..1x..2x..12x are all clearly visible without dwarfing smaller gains.
    x_min = min(-1.0, math.floor(math.log2(min(vals))) if vals else -1.0)
    x_max = max(2.0, math.ceil(math.log2(max_v) * 2) / 2.0)
    sx = lambda v: PL + (math.log2(max(v, 2**x_min)) - x_min) / (x_max - x_min) * PW
    x_one = sx(1.0)

    parts = [f'<svg viewBox="0 0 {W} {H}" class="chart-svg" role="img" aria-label="Speedup comparison">']
    parts.append(f'<rect x="{PL}" y="{PT}" width="{PW}" height="{H-PT-PB}" class="plot-bg" rx="4"/>')

    # Vertical grid at powers of 2 (0.5x, 1x, 2x, 4x, 8x, 16x)
    ticks = [0.5, 1.0, 2.0, 4.0, 8.0, 16.0, 32.0]
    for tv in ticks:
        lt = math.log2(tv)
        if x_min <= lt <= x_max:
            gx = sx(tv)
            cls = "parity-line" if tv == 1.0 else "grid-line"
            parts.append(f'<line x1="{gx:.1f}" y1="{PT}" x2="{gx:.1f}" y2="{H-PB}" class="{cls}"/>')
            parts.append(f'<text x="{gx:.1f}" y="{H-PB+16}" text-anchor="middle" class="axis-tick">{tv:g}×</text>')

    for idx, r in enumerate(items):
        y0 = PT + idx * row_h
        if idx % 2 == 1:
            parts.append(f'<rect x="{PL}" y="{y0}" width="{PW}" height="{row_h}" class="row-alt"/>')
        parts.append(f'<text x="{PL-10}" y="{y0+19}" text-anchor="end" class="bar-label">{html.escape(r["label"])}</text>')

        bars = []
        if r["speedup_vs_ref"] is not None:
            bars.append((r["speedup_vs_ref"], SERIES_COLORS["opt"], f"{opt_label} vs {ref_label or 'Node'}"))
        if r["speedup_vs_base"] is not None:
            bars.append((r["speedup_vs_base"], SERIES_COLORS["base"], f"{opt_label} vs {base_label or 'Base'}"))
        bh = 10 if len(bars) == 2 else 15
        for bi, (val, color, lbl) in enumerate(bars):
            by = y0 + (4 + bi * 12 if len(bars) == 2 else 7)
            bx = sx(val)
            left = min(x_one, bx)
            bw = max(2.0, abs(bx - x_one))
            fill = color if val >= 1.0 else "#ef4444"
            tip = html.escape(f"{r['label']} ({lbl}): {val:.2f}× (opt={fmt_num(r['opt'])} {r['unit']})")
            parts.append(f'<rect x="{left:.1f}" y="{by:.1f}" width="{bw:.1f}" height="{bh}" fill="{fill}" rx="2" class="pt" data-tip="{tip}"/>')
            tx = max(bx, x_one) + 5
            parts.append(f'<text x="{tx:.1f}" y="{by + bh - 1.5:.1f}" class="val-mini">{val:.2f}×</text>')

    # Legend
    parts.append(f'<rect x="{PL}" y="12" width="12" height="10" fill="{SERIES_COLORS["opt"]}" rx="2"/>')
    parts.append(f'<text x="{PL+18}" y="21" class="legend-text">{html.escape(opt_label)} vs {html.escape(ref_label or "Node")} (higher is faster/smaller)</text>')
    if base_label:
        parts.append(f'<rect x="{PL+310}" y="12" width="12" height="10" fill="{SERIES_COLORS["base"]}" rx="2"/>')
        parts.append(f'<text x="{PL+328}" y="21" class="legend-text">{html.escape(opt_label)} vs {html.escape(base_label)}</text>')
    parts.append(f'<rect x="{PL+510}" y="12" width="12" height="10" fill="#ef4444" rx="2"/>')
    parts.append(f'<text x="{PL+528}" y="21" class="legend-text">&lt; 1.0× (slower)</text>')
    parts.append(f'<text x="{PL+PW/2:.1f}" y="{H-6}" text-anchor="middle" class="axis-title">Speedup / Footprint Reduction Factor (log₂ scale; 1× = parity)</text>')
    parts.append("</svg>")
    return "".join(parts)


def render_latency_svg(latency_rows: list[dict], group: str, opt_label: str, base_label: str | None, ref_label: str | None) -> str:
    """Horizontal log-scale latency comparison showing p50 dot + p50–p95 whisker for each target."""
    items = [r for r in latency_rows if r["group"] == group]
    if not items:
        return ""
    row_h = 34
    PL, PR, PT, PB = 190, 40, 38, 42
    W = 900
    H = PT + PB + len(items) * row_h
    PW = W - PL - PR
    vals = []
    for r in items:
        for td in r["targets"].values():
            for k in ("min", "p50", "p95"):
                if td.get(k) and td[k] > 0:
                    vals.append(td[k])
    lx_min = math.floor(math.log10(min(vals))) if vals else -1
    lx_max = math.ceil(math.log10(max(vals))) if vals else 3
    if lx_max <= lx_min:
        lx_max = lx_min + 1
    sx = lambda v: PL + (math.log10(max(v, 10**lx_min)) - lx_min) / (lx_max - lx_min) * PW

    parts = [f'<svg viewBox="0 0 {W} {H}" class="chart-svg" role="img" aria-label="Latency p50 and p95 comparison">']
    parts.append(f'<rect x="{PL}" y="{PT}" width="{PW}" height="{H-PT-PB}" class="plot-bg" rx="4"/>')

    for e in range(lx_min, lx_max + 1):
        gx = sx(10**e)
        parts.append(f'<line x1="{gx:.1f}" y1="{PT}" x2="{gx:.1f}" y2="{H-PB}" class="grid-line"/>')
        lbl = f"{10**e:g} ms" if e >= 0 else f"{10**e} ms"
        parts.append(f'<text x="{gx:.1f}" y="{H-PB+16}" text-anchor="middle" class="axis-tick">{lbl}</text>')

    role_meta = [("opt", opt_label, SERIES_COLORS["opt"], 9), ("base", base_label or "base", SERIES_COLORS["base"], 18), ("ref", ref_label or "node", SERIES_COLORS["node"], 27)]
    for idx, r in enumerate(items):
        y0 = PT + idx * row_h
        if idx % 2 == 1:
            parts.append(f'<rect x="{PL}" y="{y0}" width="{PW}" height="{row_h}" class="row-alt"/>')
        parts.append(f'<text x="{PL-10}" y="{y0+21}" text-anchor="end" class="bar-label">{html.escape(r["label"])}</text>')
        for role, rlbl, color, dy in role_meta:
            td = r["targets"].get(role)
            if not td or not td.get("p50"):
                continue
            yp = y0 + dy
            x50 = sx(td["p50"])
            x95 = sx(td["p95"]) if td.get("p95") else x50
            xmin = sx(td["min"]) if td.get("min") else x50
            tip = html.escape(f"{r['label']} [{rlbl}, n={td['n']}]: min={td['min']} ms, p50={td['p50']} ms, p95={td['p95']} ms, max={td['max']} ms")
            parts.append(f'<line x1="{xmin:.1f}" y1="{yp}" x2="{x95:.1f}" y2="{yp}" stroke="{color}" stroke-width="2" opacity="0.7"/>')
            parts.append(f'<circle cx="{x50:.1f}" cy="{yp}" r="4" fill="{color}" class="pt" data-tip="{tip}"/>')
            parts.append(f'<line x1="{x95:.1f}" y1="{yp-3.5}" x2="{x95:.1f}" y2="{yp+3.5}" stroke="{color}" stroke-width="2" class="pt" data-tip="{tip}"/>')

    lx = PL
    for role, rlbl, color, _ in role_meta:
        if role == "base" and not base_label:
            continue
        if role == "ref" and not ref_label:
            continue
        parts.append(f'<circle cx="{lx+5}" cy="17" r="4" fill="{color}"/>')
        parts.append(f'<text x="{lx+14}" y="21" class="legend-text">{html.escape(rlbl)}</text>')
        lx += 14 + len(rlbl) * 7.5 + 18
    parts.append(f'<text x="{lx}" y="21" class="legend-sub">Dot = p50 | Whisker = min → p95</text>')
    parts.append(f'<text x="{PL+PW/2:.1f}" y="{H-6}" text-anchor="middle" class="axis-title">Latency (ms, log₁₀ scale — lower is better)</text>')
    parts.append("</svg>")
    return "".join(parts)


def render_binary_svg(bin_data: dict, opt_label: str, base_label: str | None) -> str:
    """Stacked horizontal bar chart of ELF section sizes per binary (base vs opt)."""
    bins = bin_data.get("binaries") or []
    if not bins:
        return ""
    sec_colors = [
        (".text", "#2563eb"),
        (".rodata", "#0ea5e9"),
        (".rela.dyn", "#ef4444"),
        (".bss", "#a855f7"),
        ("other", "#94a3b8"),
    ]
    W = 900
    PL, PR, PT, PB = 190, 90, 42, 42
    row_h = 46 if base_label else 28
    H = PT + PB + len(bins) * row_h
    PW = W - PL - PR
    max_b = max([b["opt_bytes"] or 0 for b in bins] + [b["base_bytes"] or 0 for b in bins] + [1])
    sx = lambda v: (v / max_b) * PW

    parts = [f'<svg viewBox="0 0 {W} {H}" class="chart-svg" role="img" aria-label="ELF binary size breakdown">']
    parts.append(f'<rect x="{PL}" y="{PT}" width="{PW}" height="{H-PT-PB}" class="plot-bg" rx="4"/>')

    step_mb = 20
    max_mb = math.ceil(max_b / (1024 * 1024) / step_mb) * step_mb
    for mb in range(0, max_mb + 1, step_mb):
        gx = PL + sx(mb * 1024 * 1024)
        if gx <= PL + PW + 2:
            parts.append(f'<line x1="{gx:.1f}" y1="{PT}" x2="{gx:.1f}" y2="{H-PB}" class="grid-line"/>')
            parts.append(f'<text x="{gx:.1f}" y="{H-PB+16}" text-anchor="middle" class="axis-tick">{mb} MB</text>')

    def draw_stacked(y: float, h: float, total: int, secs: dict, tag: str, bname: str):
        cur_x = PL
        known = sum(secs.get(k, 0) for k in (".text", ".rodata", ".rela.dyn", ".bss"))
        other = max(0, total - known)
        for sname, scol in sec_colors:
            sv = other if sname == "other" else secs.get(sname, 0)
            if sv <= 0:
                continue
            bw = sx(sv)
            tip = html.escape(f"{bname} ({tag}) {sname}: {fmt_bytes(sv)} ({sv/total*100:.1f}%)")
            parts.append(f'<rect x="{cur_x:.1f}" y="{y:.1f}" width="{max(1.0, bw):.1f}" height="{h}" fill="{scol}" class="pt" data-tip="{tip}"/>')
            cur_x += bw
        parts.append(f'<text x="{PL + sx(total) + 6:.1f}" y="{y + h - 2:.1f}" class="val-mini">{tag}: {total/(1024*1024):.2f} MB</text>')

    for idx, b in enumerate(bins):
        y0 = PT + idx * row_h
        if idx % 2 == 1:
            parts.append(f'<rect x="{PL}" y="{y0}" width="{PW}" height="{row_h}" class="row-alt"/>')
        parts.append(f'<text x="{PL-10}" y="{y0 + row_h/2 + 4:.1f}" text-anchor="end" class="bar-label">{html.escape(b["name"])}</text>')
        if base_label and b["base_bytes"]:
            draw_stacked(y0 + 6, 14, b["base_bytes"], b["base_sections"], base_label, b["name"])
            if b["opt_bytes"]:
                draw_stacked(y0 + 24, 14, b["opt_bytes"], b["opt_sections"], opt_label, b["name"])
        elif b["opt_bytes"]:
            draw_stacked(y0 + 6, 16, b["opt_bytes"], b["opt_sections"], opt_label, b["name"])

    lx = PL
    for sname, scol in sec_colors:
        parts.append(f'<rect x="{lx}" y="12" width="12" height="10" fill="{scol}" rx="2"/>')
        parts.append(f'<text x="{lx+16}" y="21" class="legend-text">{sname}</text>')
        lx += 82
    parts.append(f'<text x="{PL+PW/2:.1f}" y="{H-6}" text-anchor="middle" class="axis-title">ELF Binary Size &amp; Section Breakdown (MB)</text>')
    parts.append("</svg>")
    return "".join(parts)


# ---------------- Self-Contained Interactive HTML Renderer ----------------

def render_sweep_table(sweep: dict) -> str:
    skeys = list(sweep["series"].keys())
    headers = ["Decade", "Scale"]
    for sk in skeys:
        lbl = html.escape(sweep["series"][sk]["label"])
        headers.extend([f"{lbl} Status", f"{lbl} Wall", f"{lbl} Throughput", f"{lbl} Per-Unit"])
    headers.append("Notes / Limit / Fit")

    trs = []
    for exp in range(12):
        cells = [f"<td>10<sup>{exp}</sup></td>", f"<td><strong>{DECADE_LABELS[exp]}</strong></td>"]
        notes = []
        for sk in skeys:
            r = sweep["series"][sk]["rows"][exp]
            st = r["status"]
            badge_cls = "b-m" if st == "M" else ("b-p" if st == "P" else "b-na")
            cells.append(f'<td><span class="badge {badge_cls}">{st}</span></td>')
            if st == "M":
                cells.append(f"<td>{fmt_duration_ms(r['wall_ms'])} <span class='muted'>(n={r['n']})</span></td>")
                cells.append(f"<td>{fmt_throughput(r['throughput'], sweep['unit'])}</td>")
                cells.append(f"<td>{fmt_num(r['per_op_us'])} µs</td>")
            elif st == "P":
                cells.append(f"<td>~{fmt_duration_ms(r['wall_ms'])}</td>")
                cells.append(f"<td>~{fmt_throughput(r['throughput'], sweep['unit'])}</td>")
                cells.append(f"<td>~{fmt_num(r['per_op_us'])} µs</td>")
                if r.get("reason"):
                    notes.append(f"{sweep['series'][sk]['label']}: {r['reason']}")
            else:
                cells.extend(["<td>—</td>", "<td>—</td>", "<td>—</td>"])
                if r.get("reason"):
                    notes.append(f"{sweep['series'][sk]['label']}: {r['reason']}")
        dedup_notes = list(dict.fromkeys(notes))
        note_txt = "; ".join(dedup_notes) if dedup_notes else "Directly measured within local budgets"
        cells.append(f"<td class='note-cell'>{html.escape(note_txt)}</td>")
        trs.append("<tr>" + "".join(cells) + "</tr>")

    fit_cards = []
    for sk in skeys:
        sd = sweep["series"][sk]
        f = sd.get("fit")
        if f:
            fit_cards.append(
                f"<span><strong>{html.escape(sd['label'])}:</strong> {html.escape(f['formula'])} "
                f"(fit {fmt_num(f['fit_range'][0])}–{fmt_num(f['fit_range'][1])}, "
                f"R²<sub>log</sub>={f['r2_log']:.4f}, held-out err={f['holdout_rel_err_pct']:.1f}%)</span>"
            )
    fit_bar = f'<div class="fit-meta">{" &nbsp;•&nbsp; ".join(fit_cards)}</div>' if fit_cards else ""
    thead = "<thead><tr>" + "".join(f"<th>{h}</th>" for h in headers) + "</tr></thead>"
    return fit_bar + f'<div class="table-wrap"><table class="data-table">{thead}<tbody>{"".join(trs)}</tbody></table></div>'


def render_html_report(report: dict) -> str:
    meta = report["meta"]
    opt_key = meta["targets"]["opt"]
    base_key = meta["targets"]["base"]
    ref_key = meta["targets"]["ref"]
    opt_lbl = opt_key
    base_lbl = base_key
    ref_lbl = f"Node {meta['host']['node_version']}" if ref_key else None

    speedups = report["speedups"]
    sp_by_label = {r["label"]: r for r in speedups}

    # Headline KPI cards
    kpi_defs = [
        ("CLI --version", "CLI --version (wall)"),
        ("Daemon Cold Start", "Daemon cold start (wall)"),
        ("Idle RSS", "Idle RSS"),
        ("2.52 MB Brotli (p50)", "HTTP 2.52 MB Brotli (p50)"),
        ("WS Status c=16", "WS status c=16 RPS"),
        ("Git checkoutDiff", "Git checkoutDiff (p50)"),
    ]
    kpi_html = []
    for title, key in kpi_defs:
        r = sp_by_label.get(key)
        if not r:
            continue
        vs_ref = f"{r['speedup_vs_ref']:.2f}× vs Node" if r["speedup_vs_ref"] else ""
        vs_base = f"{r['speedup_vs_base']:.2f}× vs {base_lbl}" if r["speedup_vs_base"] and base_lbl else ""
        kpi_html.append(
            f'<div class="kpi-card"><div class="kpi-title">{html.escape(title)}</div>'
            f'<div class="kpi-val">{fmt_num(r["opt"])} <span class="kpi-unit">{html.escape(r["unit"])}</span></div>'
            f'<div class="kpi-sub">{html.escape(" • ".join(x for x in (vs_ref, vs_base) if x))}</div></div>'
        )

    # Scaling sections (4 sweeps, each with Wall / Throughput / Per-Op SVG toggle + 12-row table)
    sweep_blocks = []
    for sw in report["scaling_sweeps"]:
        sid = sw["id"]
        svg_wall = render_scaling_svg(sw, "wall_ms")
        svg_tput = render_scaling_svg(sw, "throughput")
        svg_per = render_scaling_svg(sw, "per_op_us")
        tbl = render_sweep_table(sw)
        sweep_blocks.append(f"""
        <section class="card" id="sweep-{sid}">
          <div class="card-head">
            <div>
              <h3>{html.escape(sw['title'])}</h3>
              <p class="sub">{html.escape(sw['subtitle'])}</p>
            </div>
            <div class="seg-btns" data-group="{sid}">
              <button class="seg active" data-view="wall">Elapsed (ms)</button>
              <button class="seg" data-view="tput">Throughput</button>
              <button class="seg" data-view="per">Per-Unit (µs)</button>
            </div>
          </div>
          <div class="svg-pane" data-group="{sid}" data-view="wall">{svg_wall}</div>
          <div class="svg-pane hidden" data-group="{sid}" data-view="tput">{svg_tput}</div>
          <div class="svg-pane hidden" data-group="{sid}" data-view="per">{svg_per}</div>
          {tbl}
        </section>
        """)

    # Speedup SVG & Table
    speedup_svg = render_speedup_svg(speedups, opt_lbl, base_lbl, ref_lbl)
    sp_trs = []
    for r in speedups:
        sp_trs.append(
            f"<tr><td>{html.escape(r['category'])}</td><td>{html.escape(r['label'])}</td>"
            f"<td>{fmt_num(r['opt'])} {html.escape(r['unit'])}</td>"
            f"<td>{fmt_num(r['base']) + ' ' + html.escape(r['unit']) if r['base'] is not None else '—'}</td>"
            f"<td>{fmt_num(r['ref']) + ' ' + html.escape(r['unit']) if r['ref'] is not None else '—'}</td>"
            f"<td><strong>{fmt_ratio(r['speedup_vs_ref'])}</strong></td>"
            f"<td>{fmt_ratio(r['speedup_vs_base'])}</td></tr>"
        )

    # Latency SVGs & Table
    lat_fast_svg = render_latency_svg(report["latency"], "fast", opt_lbl, base_lbl, ref_lbl)
    lat_slow_svg = render_latency_svg(report["latency"], "slow", opt_lbl, base_lbl, ref_lbl)
    lat_trs = []
    for r in report["latency"]:
        for role in ("opt", "base", "ref"):
            td = r["targets"].get(role)
            if not td:
                continue
            p95_note = "" if td["p95_supported"] else " *"
            p99_note = "" if td["p99_supported"] else " *"
            lat_trs.append(
                f"<tr><td>{html.escape(r['label'])}</td><td>{html.escape(td['key'])}</td><td>{td['n']}</td>"
                f"<td>{fmt_num(td['min'])}</td><td><strong>{fmt_num(td['p50'])}</strong></td>"
                f"<td>{fmt_num(td['p95'])}{p95_note}</td><td>{fmt_num(td['p99'])}{p99_note}</td><td>{fmt_num(td['max'])}</td></tr>"
            )

    # Binary Size SVG & Table
    bin_data = report["binary_sizes"]
    bin_svg = render_binary_svg(bin_data, opt_lbl, base_lbl)
    bin_trs = []
    for b in bin_data["binaries"]:
        os_ = b["opt_sections"]
        bs_ = b["base_sections"]
        rela_o = os_.get(".rela.dyn")
        rela_b = bs_.get(".rela.dyn")
        rela_red = f"{(1.0 - rela_o / rela_b) * 100.0:.2f}%" if (rela_o is not None and rela_b) else "—"
        rela_cmp = f" (was {fmt_bytes(rela_b)}, -{rela_red})" if rela_b is not None else ""
        delta_cell = f"<td>{b['delta_pct']:+.2f}%</td>" if b["delta_pct"] is not None else "<td>—</td>"
        bin_trs.append(
            f"<tr><td><code>{html.escape(b['name'])}</code></td>"
            f"<td>{fmt_bytes(b['opt_bytes'])}</td><td>{fmt_bytes(b['base_bytes'])}</td>{delta_cell}"
            f"<td>{fmt_bytes(os_.get('.text'))}</td><td>{fmt_bytes(os_.get('.rodata'))}</td>"
            f"<td><strong>{fmt_bytes(rela_o)}</strong>{rela_cmp}</td></tr>"
        )

    # Optional profile panel
    prof_html = ""
    if report.get("profile"):
        pr = report["profile"]
        pr_rows = []
        for role in ("opt", "base"):
            ru = pr["cli_version_rusage"].get(role)
            sc = pr["syscall_totals"].get(role)
            if ru:
                pr_rows.append(
                    f"<tr><td>{html.escape(ru['key'])}</td><td>{fmt_num(ru.get('wall_ms'))} ms</td>"
                    f"<td>{fmt_num(ru.get('user_ms'))} ms</td><td>{fmt_num(ru.get('sys_ms'))} ms</td>"
                    f"<td>{fmt_num(ru.get('maxrss_kb'))} KB</td><td>{fmt_num(ru.get('minflt'))}</td>"
                    f"<td>{sc['calls'] if sc else '—'} ({sc['errors'] if sc else '—'} err)</td></tr>"
                )
        if pr_rows:
            prof_html = f"""
            <section class="card" id="profile">
              <h3>CLI Startup Syscall &amp; rusage Profile (<code>--version</code>)</h3>
              <p class="sub">Source: <code>{html.escape(pr['source'])}</code></p>
              <div class="table-wrap"><table class="data-table">
                <thead><tr><th>Target</th><th>Wall</th><th>User</th><th>Sys</th><th>Peak RSS</th><th>Minor Faults</th><th>Syscalls (strace -c)</th></tr></thead>
                <tbody>{"".join(pr_rows)}</tbody>
              </table></div>
            </section>
            """

    # Embed raw JSON safely (escape </script> sequences) for offline inspection & download button.
    raw_json_safe = json.dumps(report, separators=(",", ":")).replace("</", "<\\/")
    host = meta["host"]
    rela_banner = (
        f"Total ELF: <strong>{fmt_bytes(bin_data['total_opt_bytes'])}</strong> "
        f"(vs {fmt_bytes(bin_data['total_base_bytes'])}, {bin_data['total_delta_pct']:+.2f}%) • "
        f"Total <code>.rela.dyn</code>: <strong>{fmt_bytes(bin_data['total_rela_opt_bytes'])}</strong> "
        f"(down from {fmt_bytes(bin_data['total_rela_base_bytes'])}, <strong>-{bin_data['rela_reduction_pct']:.2f}%</strong>)"
        if bin_data["total_base_bytes"]
        else f"Total ELF: <strong>{fmt_bytes(bin_data['total_opt_bytes'])}</strong>"
    )

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>TurboPaseo Benchmark &amp; 12-Decade Scaling Report ({html.escape(opt_lbl)})</title>
<style>
:root {{
  --bg: #f8fafc; --card: #ffffff; --ink: #0f172a; --muted: #475569; --line: #e2e8f0;
  --plot: #f8fafc; --alt: #f1f5f9; --accent: #2563eb; --na: rgba(148,163,184,0.16);
}}
[data-theme="dark"] {{
  --bg: #0b1120; --card: #111827; --ink: #f1f5f9; --muted: #94a3b8; --line: #1f2937;
  --plot: #0f172a; --alt: #162032; --accent: #60a5fa; --na: rgba(148,163,184,0.12);
}}
* {{ box-sizing: border-box; }}
body {{ margin: 0; font: 14px/1.5 system-ui, -apple-system, Segoe UI, Roboto, sans-serif; background: var(--bg); color: var(--ink); }}
header {{ background: var(--card); border-bottom: 1px solid var(--line); padding: 18px 24px; position: sticky; top: 0; z-index: 10; }}
.head-row {{ max-width: 1220px; margin: 0 auto; display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 12px; }}
h1 {{ margin: 0; font-size: 20px; }}
h2 {{ margin: 28px 0 12px; font-size: 18px; }}
h3 {{ margin: 0 0 4px; font-size: 16px; }}
.sub {{ margin: 0 0 12px; color: var(--muted); font-size: 13px; }}
nav {{ display: flex; flex-wrap: wrap; gap: 8px; align-items: center; }}
nav a, .btn {{ text-decoration: none; color: var(--ink); background: var(--alt); border: 1px solid var(--line); padding: 5px 10px; border-radius: 6px; font-size: 12px; cursor: pointer; }}
nav a:hover, .btn:hover {{ border-color: var(--accent); }}
main {{ max-width: 1220px; margin: 0 auto; padding: 20px 24px 60px; }}
.meta-strip {{ display: flex; flex-wrap: wrap; gap: 14px; font-size: 12px; color: var(--muted); margin-bottom: 16px; }}
.kpi-grid {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(180px, 1fr)); gap: 12px; margin-bottom: 22px; }}
.kpi-card {{ background: var(--card); border: 1px solid var(--line); border-radius: 10px; padding: 14px; }}
.kpi-title {{ font-size: 12px; color: var(--muted); }}
.kpi-val {{ font-size: 22px; font-weight: 700; margin: 4px 0; }}
.kpi-unit {{ font-size: 12px; font-weight: 500; color: var(--muted); }}
.kpi-sub {{ font-size: 12px; color: var(--accent); font-weight: 600; }}
.card {{ background: var(--card); border: 1px solid var(--line); border-radius: 10px; padding: 18px; margin-bottom: 18px; }}
.card-head {{ display: flex; flex-wrap: wrap; justify-content: space-between; align-items: flex-start; gap: 10px; margin-bottom: 8px; }}
.seg-btns {{ display: inline-flex; background: var(--alt); border: 1px solid var(--line); border-radius: 7px; padding: 2px; }}
.seg {{ background: transparent; border: none; color: var(--muted); padding: 5px 10px; font-size: 12px; border-radius: 5px; cursor: pointer; }}
.seg.active {{ background: var(--card); color: var(--ink); font-weight: 600; box-shadow: 0 1px 2px rgba(0,0,0,0.08); }}
.hidden {{ display: none; }}
.chart-svg {{ width: 100%; height: auto; display: block; margin: 6px 0 12px; }}
.plot-bg {{ fill: var(--plot); stroke: var(--line); stroke-width: 1; }}
.grid-line {{ stroke: var(--line); stroke-width: 1; stroke-dasharray: 2,3; }}
.parity-line {{ stroke: #64748b; stroke-width: 1.6; stroke-dasharray: 4,3; }}
.limit-line {{ stroke: #ef4444; stroke-width: 1.3; stroke-dasharray: 4,3; opacity: 0.75; }}
.cache-line {{ stroke: #8b5cf6; stroke-width: 1.1; stroke-dasharray: 3,3; opacity: 0.65; }}
.na-zone {{ fill: var(--na); }}
.na-label {{ fill: var(--muted); font-size: 11px; font-weight: 600; }}
.row-alt {{ fill: var(--alt); opacity: 0.65; }}
.axis-tick {{ fill: var(--muted); font-size: 11px; }}
.axis-sub {{ fill: var(--muted); font-size: 9px; opacity: 0.8; }}
.axis-title {{ fill: var(--ink); font-size: 12px; font-weight: 600; }}
.bar-label {{ fill: var(--ink); font-size: 11.5px; }}
.val-mini {{ fill: var(--ink); font-size: 10.5px; font-weight: 600; }}
.legend-text {{ fill: var(--ink); font-size: 11.5px; font-weight: 600; }}
.legend-sub {{ fill: var(--muted); font-size: 11px; }}
.annot-text {{ fill: var(--muted); font-size: 10px; font-weight: 600; }}
.crossover-lbl {{ fill: #ef4444; font-size: 10.5px; font-weight: 700; }}
.pt {{ cursor: pointer; }}
.fit-meta {{ background: var(--alt); border: 1px solid var(--line); border-radius: 6px; padding: 8px 12px; font-size: 12px; margin-bottom: 10px; }}
.table-wrap {{ overflow-x: auto; }}
.data-table {{ width: 100%; border-collapse: collapse; font-size: 12.5px; }}
.data-table th, .data-table td {{ padding: 6px 8px; border-bottom: 1px solid var(--line); text-align: left; white-space: nowrap; }}
.data-table th {{ background: var(--alt); font-weight: 600; }}
.note-cell {{ white-space: normal; min-width: 220px; color: var(--muted); font-size: 11.5px; }}
.muted {{ color: var(--muted); font-size: 11px; }}
.badge {{ display: inline-block; padding: 1px 6px; border-radius: 4px; font-size: 11px; font-weight: 700; }}
.b-m {{ background: #dcfce7; color: #166534; }}
.b-p {{ background: #dbeafe; color: #1e40af; }}
.b-na {{ background: #f1f5f9; color: #475569; }}
[data-theme="dark"] .b-m {{ background: #14532d; color: #86efac; }}
[data-theme="dark"] .b-p {{ background: #1e3a8a; color: #93c5fd; }}
[data-theme="dark"] .b-na {{ background: #1e293b; color: #cbd5e1; }}
#tooltip {{ position: fixed; pointer-events: none; background: #0f172a; color: #f8fafc; padding: 6px 10px; border-radius: 6px; font-size: 12px; box-shadow: 0 4px 12px rgba(0,0,0,0.25); opacity: 0; transition: opacity 0.1s; z-index: 100; max-width: 420px; }}
code {{ font-family: ui-monospace, SFMono-Regular, Menlo, monospace; font-size: 12px; }}
</style>
</head>
<body>
<header>
  <div class="head-row">
    <div>
      <h1>TurboPaseo Benchmark &amp; 12-Decade Scaling Report</h1>
      <div class="muted">Targets: <strong>{html.escape(opt_lbl)}</strong>{f' vs {html.escape(base_lbl)}' if base_lbl else ''}{f' vs {html.escape(ref_lbl)}' if ref_lbl else ''} • Generated {html.escape(meta['generated_utc'])} • Offline self-contained</div>
    </div>
    <nav>
      <a href="#scaling">12-Decade Scaling</a>
      <a href="#speedups">Speedups</a>
      <a href="#latency">Latency p50/p95</a>
      <a href="#binaries">Binary &amp; Relocations</a>
      <button class="btn" id="themeBtn">Toggle Theme</button>
      <button class="btn" id="dlBtn">Download JSON</button>
    </nav>
  </div>
</header>
<main>
  <div class="meta-strip">
    <span><strong>Host:</strong> {html.escape(host['cpu_model'])} ({host['cpu_cores']} vCPU, {host['ram_total_gb']} GB RAM)</span>
    <span><strong>OS:</strong> {html.escape(host['os'])}</span>
    <span><strong>/tmp free:</strong> {host['tmp_free_gb']} GB, {host['tmp_free_inodes']:,} inodes</span>
    <span><strong>Repo:</strong> <code>{html.escape(host['repo_rev'])}</code> • <strong>Porffor:</strong> <code>{html.escape(host['porffor_rev'])}</code></span>
    <span><strong>Budgets:</strong> ≤{meta['budgets']['max_step_seconds']}s/step, ≤{meta['budgets']['max_mem_mb']} MB/step</span>
  </div>
  <div class="kpi-grid">{"".join(kpi_html)}</div>

  <h2 id="scaling">1. Logarithmic Scaling Sweeps (10<sup>0</sup> – 10<sup>11</sup>)</h2>
  <p class="sub">Every sweep retains all 12 powers of ten: <span class="badge b-m">M</span> Directly Measured (solid line), <span class="badge b-p">P</span> Projected via validated OLS fit with held-out error (dashed line + uncertainty band), <span class="badge b-na">N/A</span> Hard limit / unsupported (gap).</p>
  {"".join(sweep_blocks)}

  <h2 id="speedups">2. Cross-Subsystem Speedup &amp; Memory Comparison</h2>
  <section class="card">
    <p class="sub">Source: <code>{html.escape(meta['compare_input'])}</code></p>
    {speedup_svg}
    <div class="table-wrap"><table class="data-table">
      <thead><tr><th>Category</th><th>Benchmark</th><th>{html.escape(opt_lbl)}</th><th>{html.escape(base_lbl or 'Baseline')}</th><th>{html.escape(ref_lbl or 'Node')}</th><th>{html.escape(opt_lbl)} vs {html.escape(ref_lbl or 'Node')}</th><th>{html.escape(opt_lbl)} vs {html.escape(base_lbl or 'Base')}</th></tr></thead>
      <tbody>{"".join(sp_trs)}</tbody>
    </table></div>
  </section>

  <h2 id="latency">3. Latency Distribution Comparison (min / p50 / p95 / p99 / max)</h2>
  <section class="card">
    <h3>Interactive &amp; RPC Workloads (&lt; 100 ms)</h3>
    {lat_fast_svg}
    <h3>Lifecycle, Burst Asset &amp; Git Workloads</h3>
    {lat_slow_svg}
    <p class="sub"><code>*</code> Sample count <code>n &lt; 20</code> (for p95) or <code>n &lt; 100</code> (for p99): exact rank value from saved benchmark JSON is shown without extrapolating unsupported tail quantiles.</p>
    <div class="table-wrap"><table class="data-table">
      <thead><tr><th>Workload</th><th>Target</th><th>n</th><th>min (ms)</th><th>p50 (ms)</th><th>p95 (ms)</th><th>p99 (ms)</th><th>max (ms)</th></tr></thead>
      <tbody>{"".join(lat_trs)}</tbody>
    </table></div>
  </section>

  <h2 id="binaries">4. Native Binary Size &amp; ELF Relocation Breakdown</h2>
  <section class="card">
    <div class="fit-meta">{rela_banner}</div>
    {bin_svg}
    <div class="table-wrap"><table class="data-table">
      <thead><tr><th>Binary</th><th>{html.escape(opt_lbl)}</th><th>{html.escape(base_lbl or 'Baseline')}</th><th>Delta</th><th>.text ({html.escape(opt_lbl)})</th><th>.rodata ({html.escape(opt_lbl)})</th><th>.rela.dyn</th></tr></thead>
      <tbody>{"".join(bin_trs)}</tbody>
    </table></div>
  </section>

  {prof_html}

  <section class="card">
    <h3>Methodology &amp; Reproducibility</h3>
    <p class="sub">All charts and tables render directly from the sidecar JSON with zero external network calls or CDN assets. Projections use 1/y-weighted OLS on asymptotic tail measurements validated by holding out the largest measured decade and never extrapolate past V8 string limits, Node 2 GiB file-read caps, Porffor 32-bit linear-memory bounds, or host filesystem inode limits.</p>
    <p><strong>Regenerate from live sweeps:</strong> <code>{html.escape(meta['command'])}</code></p>
    <p><strong>Regenerate offline from saved JSON:</strong> <code>python3 scripts/porffor-scale-report.py --from-json {html.escape(meta['out_json'])} --out-html {html.escape(meta['out_html'])}</code></p>
  </section>
</main>
<div id="tooltip"></div>
<script id="report-data" type="application/json">{raw_json_safe}</script>
<script>
(() => {{
  const tip = document.getElementById("tooltip");
  document.addEventListener("mousemove", (e) => {{
    const t = e.target.closest(".pt[data-tip]");
    if (t) {{
      tip.textContent = t.getAttribute("data-tip");
      tip.style.opacity = "1";
      tip.style.left = Math.min(window.innerWidth - 360, e.clientX + 12) + "px";
      tip.style.top = (e.clientY - 28) + "px";
    }} else {{
      tip.style.opacity = "0";
    }}
  }});
  document.querySelectorAll(".seg-btns").forEach((grp) => {{
    const gid = grp.getAttribute("data-group");
    grp.querySelectorAll(".seg").forEach((btn) => {{
      btn.addEventListener("click", () => {{
        const view = btn.getAttribute("data-view");
        grp.querySelectorAll(".seg").forEach((b) => b.classList.toggle("active", b === btn));
        document.querySelectorAll(`.svg-pane[data-group="${{gid}}"]`).forEach((p) => {{
          p.classList.toggle("hidden", p.getAttribute("data-view") !== view);
        }});
      }});
    }});
  }});
  document.getElementById("themeBtn").addEventListener("click", () => {{
    const root = document.documentElement;
    root.setAttribute("data-theme", root.getAttribute("data-theme") === "dark" ? "light" : "dark");
  }});
  document.getElementById("dlBtn").addEventListener("click", () => {{
    const blob = new Blob([document.getElementById("report-data").textContent], {{ type: "application/json" }});
    const a = document.createElement("a");
    a.href = URL.createObjectURL(blob);
    a.download = "turbopaseo-scale-report.json";
    a.click();
    URL.revokeObjectURL(a.href);
  }});
}})();
</script>
</body>
</html>
"""


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--input", type=Path, help="Saved compare benchmark JSON (e.g. compare-tp3-tp7-node.json)")
    p.add_argument("--porf-bin", type=Path, help="Target Porffor Paseo binary (e.g. ~/.local-tp7/bin/paseo)")
    p.add_argument("--baseline-bin", type=Path, help="Optional baseline Paseo binary (defaults from compare JSON)")
    p.add_argument("--node-paseo-bin", type=Path, help="Optional Node Paseo binary (defaults from compare JSON)")
    p.add_argument("--node-bin", type=Path, help="Node 24 binary for JS microbenchmarks and HTTP driver")
    p.add_argument("--porffor-compiler", type=Path, help="Porffor runtime/index.js for compiling native microbenchmarks")
    p.add_argument("--profile", type=Path, help="Optional profile-*.json for syscall/rusage panel")
    p.add_argument("--out-html", type=Path, required=True, help="Output self-contained HTML report path")
    p.add_argument("--out-json", type=Path, help="Output machine-readable JSON sidecar path")
    p.add_argument("--from-json", type=Path, help="Regenerate HTML offline from an existing sidecar JSON")
    p.add_argument("--optimized-key", type=str, help="Override optimized target key in compare JSON")
    p.add_argument("--baseline-key", type=str, help="Override baseline target key in compare JSON")
    p.add_argument("--reference-key", type=str, help="Override reference target key in compare JSON")
    p.add_argument("--max-step-seconds", type=float, default=5.0, help="Per-step wall-time budget in seconds")
    p.add_argument("--max-mem-mb", type=int, default=512, help="Per-step memory budget in MB")
    p.add_argument("--cache-dir", type=Path, default=Path("/tmp/tp-scale-cache"), help="Cache dir for compiled Porffor microbench")
    return p.parse_args()


def main() -> int:
    args = parse_args()
    if args.from_json:
        report = json.loads(args.from_json.read_text())
        args.out_html.parent.mkdir(parents=True, exist_ok=True)
        args.out_html.write_text(render_html_report(report), encoding="utf-8")
        print(f"Regenerated {args.out_html} from {args.from_json}")
        return 0

    if not args.input or not args.out_json:
        raise SystemExit("Require --input and --out-json unless --from-json is provided")

    repo_root = Path(__file__).resolve().parent.parent
    compare = json.loads(args.input.read_text())
    opt_key, base_key, ref_key = detect_target_keys(compare, args.optimized_key, args.baseline_key, args.reference_key)
    node_bin = discover_node_bin(str(args.node_bin) if args.node_bin else None)
    host = collect_host_info(repo_root, node_bin)

    meta_bins = (compare.get("meta") or {}).get("binaries") or {}
    opt_bin = str(args.porf_bin) if args.porf_bin else meta_bins.get(opt_key)
    base_bin = str(args.baseline_bin) if args.baseline_bin else (meta_bins.get(base_key) if base_key else None)
    node_paseo_bin = str(args.node_paseo_bin) if args.node_paseo_bin else (meta_bins.get(ref_key) if ref_key else None)
    web_ui = (compare.get("meta") or {}).get("web_ui_dir")

    porf_compiler = discover_porffor_compiler(repo_root, str(args.porffor_compiler) if args.porffor_compiler else None)
    porf_micro = None
    if porf_compiler:
        print(f"[scale] Preparing Porffor microbench via {porf_compiler}...", file=sys.stderr)
        porf_micro = compile_porffor_micro(porf_compiler, node_bin, args.cache_dir)

    with tempfile.TemporaryDirectory(prefix="tp-micro-js-") as td:
        micro_js = Path(td) / "micro.mjs"
        micro_js.write_text(MICRO_BENCH_JS)

        print("[scale] Running 12-decade JSON.stringify sweep...", file=sys.stderr)
        sw_json = run_json_sweep(porf_micro, node_bin, micro_js, args.max_step_seconds, args.max_mem_mb)

        print("[scale] Running 12-decade fs.readFileSync sweep...", file=sys.stderr)
        sw_read = run_read_sweep(porf_micro, node_bin, micro_js, args.max_step_seconds, args.max_mem_mb)

        print("[scale] Running 12-decade Git file-count sweep...", file=sys.stderr)
        sw_git = run_git_sweep(porf_micro, node_bin, micro_js, args.max_step_seconds, host["tmp_free_inodes"])

    http_targets = []
    if opt_bin and os.access(opt_bin, os.X_OK):
        http_targets.append((opt_key, f"{opt_key} (Porffor)", opt_bin, False, SERIES_COLORS["opt"]))
    if base_bin and os.access(base_bin, os.X_OK) and base_bin != opt_bin:
        http_targets.append((base_key or "base", f"{base_key or 'base'} (Baseline)", base_bin, False, SERIES_COLORS["base"]))
    if node_paseo_bin and os.access(node_paseo_bin, os.X_OK):
        http_targets.append((ref_key or "node", f"Node {host['node_version']}", node_paseo_bin, True, SERIES_COLORS["node"]))

    print(f"[scale] Running 12-decade live HTTP /api/health sweep ({len(http_targets)} daemons)...", file=sys.stderr)
    sw_http = run_http_sweep(http_targets, node_bin, web_ui, args.max_step_seconds)

    report = {
        "schema_version": 1,
        "meta": {
            "generated_utc": host["timestamp_utc"],
            "compare_input": str(args.input),
            "out_html": str(args.out_html),
            "out_json": str(args.out_json),
            "command": " ".join(sys.argv),
            "targets": {"opt": opt_key, "base": base_key, "ref": ref_key},
            "binaries": {"opt": opt_bin, "base": base_bin, "ref": node_paseo_bin, "porffor_compiler": str(porf_compiler) if porf_compiler else None},
            "budgets": {"max_step_seconds": args.max_step_seconds, "max_mem_mb": args.max_mem_mb, "free_inodes": host["tmp_free_inodes"]},
            "host": host,
        },
        "scaling_sweeps": [sw_json, sw_read, sw_http, sw_git],
        "speedups": extract_speedups(compare, opt_key, base_key, ref_key),
        "latency": extract_latency_rows(compare, opt_key, base_key, ref_key),
        "binary_sizes": extract_binary_breakdown(compare, opt_key, base_key),
        "profile": extract_profile_summary(args.profile, opt_key, base_key),
    }

    args.out_json.parent.mkdir(parents=True, exist_ok=True)
    args.out_json.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")

    args.out_html.parent.mkdir(parents=True, exist_ok=True)
    args.out_html.write_text(render_html_report(report), encoding="utf-8")

    print(f"Wrote JSON: {args.out_json} ({args.out_json.stat().st_size:,} bytes)")
    print(f"Wrote HTML: {args.out_html} ({args.out_html.stat().st_size:,} bytes)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
