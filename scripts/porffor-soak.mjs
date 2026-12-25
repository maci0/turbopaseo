#!/usr/bin/env node
// Runs one isolated Paseo daemon under a steady light load and samples its memory and CPU.
//   node scripts/porffor-soak.mjs <paseo> <web-ui-dir> <output.jsonl> [--minutes 180]
//     [--agents 10000] [--idle-minutes 5] [--max-rss-mb 1500] [--round-ms 2000] [--no-turns]
// Needs a built paseo submodule for its daemon client. Exits 1 if a request fails, the daemon
// dies, or its process tree passes --max-rss-mb.
import { spawn, execFileSync } from "node:child_process";
import { randomUUID } from "node:crypto";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { parseArgs } from "node:util";
import { DaemonClient } from "../paseo/packages/client/dist/daemon-client.js";

const { values, positionals } = parseArgs({
  allowPositionals: true,
  options: {
    minutes: { type: "string", default: "180" },
    agents: { type: "string", default: "10000" },
    "idle-minutes": { type: "string", default: "5" },
    "max-rss-mb": { type: "string", default: "1500" },
    "round-ms": { type: "string", default: "2000" },
    "no-turns": { type: "boolean", default: false },
  },
});
const [paseo, webUi, output] = positionals.map((value) => path.resolve(value));
const [minutes, agents, idleMinutes, maxRssMb, roundMs] = [
  values.minutes, values.agents, values["idle-minutes"], values["max-rss-mb"], values["round-ms"],
].map(Number);
if (!output || ![minutes, agents, idleMinutes, maxRssMb, roundMs].every((n) => Number.isFinite(n) && n > 0)) {
  console.error("usage: porffor-soak.mjs <paseo> <web-ui-dir> <output.jsonl> [options]");
  process.exit(2);
}

const TICKS = Number(execFileSync("getconf", ["CLK_TCK"], { encoding: "utf8" }));
const PAGE = Number(execFileSync("getconf", ["PAGESIZE"], { encoding: "utf8" }));
const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));
const cache = path.join(os.homedir(), ".cache", "paseo-soak");
fs.mkdirSync(cache, { recursive: true });
const home = fs.mkdtempSync(path.join(cache, "home-"));
const started = Date.now();
const record = (entry) => {
  const line = JSON.stringify({ t: Math.round((Date.now() - started) / 1000), ...entry });
  fs.appendFileSync(output, `${line}\n`);
};

function seedAgents() {
  for (let i = 0; i < agents; i++) {
    const cwd = path.join(home, "projects", `p${i % 50}`);
    const dir = path.join(home, "agents", `soak-p${i % 50}`);
    if (i < 50) {
      fs.mkdirSync(cwd, { recursive: true });
      fs.mkdirSync(dir, { recursive: true });
    }
    const id = randomUUID();
    const at = new Date(started - i * 60_000).toISOString();
    fs.writeFileSync(path.join(dir, `${id}.json`), JSON.stringify({
      id, provider: "mock", cwd, createdAt: at, updatedAt: at, lastUserMessageAt: at,
      title: `Soak agent ${i} with a title of ordinary length`, labels: { batch: String(i % 7) },
      lastStatus: "closed", config: { model: "ten-second-stream", modeId: "load-test" },
      persistence: { provider: "mock", sessionId: id },
    }));
  }
}

function usage(root) {
  const processes = new Map();
  for (const name of fs.readdirSync("/proc")) {
    if (!/^\d+$/.test(name)) continue;
    try {
      const stat = fs.readFileSync(`/proc/${name}/stat`, "utf8");
      const fields = stat.slice(stat.lastIndexOf(")") + 2).split(" ");
      processes.set(Number(name), {
        parent: Number(fields[1]), cpu: (Number(fields[11]) + Number(fields[12])) / TICKS,
        rss: Number(fields[21]) * PAGE,
      });
    } catch {}
  }
  if (!processes.has(root)) throw new Error("daemon exited");
  const tree = [root];
  for (const pid of tree) for (const [child, p] of processes) if (p.parent === pid) tree.push(child);
  const rss = tree.map((pid) => processes.get(pid).rss);
  return {
    rssMb: Math.round(rss.reduce((a, b) => a + b, 0) / 1e6),
    largestMb: Math.round(Math.max(...rss) / 1e6),
    cpuSeconds: tree.reduce((total, pid) => total + processes.get(pid).cpu, 0),
    processes: tree.length,
  };
}

const env = {
  PATH: "/usr/bin:/bin", HOME: home, PASEO_HOME: home, SHELL: "/bin/sh", LANG: "C.UTF-8", TERM: "dumb",
  PASEO_NODE_ENV: "development", PASEO_LOCAL_SPEECH_AUTO_DOWNLOAD: "0", PASEO_DICTATION_ENABLED: "0",
  PASEO_VOICE_MODE_ENABLED: "0", PASEO_WEB_UI_DIST_DIR: webUi,
};
const cli = (...args) => execFileSync(paseo, args, { env, cwd: home, timeout: 60_000, stdio: "pipe" });

const latencies = {};
const failures = [];
async function step(name, action) {
  const from = performance.now();
  try {
    const value = await action();
    (latencies[name] ??= []).push(performance.now() - from);
    return value;
  } catch (error) {
    failures.push(name);
    record({ event: "failure", name, message: String(error?.message ?? error).slice(0, 300) });
  }
}
function drainLatencies() {
  const result = {};
  for (const [name, samples] of Object.entries(latencies)) {
    samples.sort((a, b) => a - b);
    result[name] = {
      n: samples.length, p50: +samples[samples.length >> 1].toFixed(1), max: +samples.at(-1).toFixed(1),
    };
    delete latencies[name];
  }
  return result;
}
const check = (condition, message) => { if (!condition) throw new Error(message); };

let daemon;
let client;
let stopping = false;
for (const signal of ["SIGINT", "SIGTERM"]) process.on(signal, () => { stopping = true; });
try {
  seedAgents();
  cli("daemon", "config", "set", "daemon.listen", "127.0.0.1:0");
  cli("daemon", "config", "set", "daemon.relay.enabled", "false");
  cli("daemon", "config", "set", "features.webUi.enabled", "true");
  const logPath = path.join(home, "startup.log");
  const log = fs.openSync(logPath, "w");
  const boot = performance.now();
  daemon = spawn(paseo, ["daemon", "run"], { env, cwd: home, stdio: ["ignore", log, log], detached: true });
  let port;
  while (!port) {
    check(daemon.exitCode === null && performance.now() - boot < 180_000,
      `daemon did not start: ${fs.readFileSync(logPath, "utf8").slice(-2000)}`);
    port = /Listening on 127\.0\.0\.1:(\d+)/.exec(fs.readFileSync(logPath, "utf8"))?.[1];
    await sleep(50);
  }
  record({ event: "started", home, startMs: Math.round(performance.now() - boot), ...usage(daemon.pid) });

  const idle = async (event) => {
    await sleep(15_000);
    const before = usage(daemon.pid);
    const end = Date.now() + idleMinutes * 60_000;
    while (!stopping && Date.now() < end) await sleep(1000);
    const after = usage(daemon.pid);
    record({ event, ...after, idleCpuSeconds: +(after.cpuSeconds - before.cpuSeconds).toFixed(2) });
  };
  await idle("idle-before");

  client = new DaemonClient({
    url: `ws://127.0.0.1:${port}/ws`, clientId: `soak-${randomUUID()}`, appVersion: "0.22.4",
  });
  await client.connect();
  const cwd = path.join(home, "projects", "p0");
  const agent = await client.createAgent({ config: { provider: "mock", cwd, model: "ten-second-stream" } });
  const created = await client.createTerminal(cwd, "soak");
  const terminal = created.terminal?.id;
  check(terminal, `no terminal: ${JSON.stringify(created).slice(0, 300)}`);
  let terminalBytes = 0;
  client.onTerminalStreamEvent((event) => { terminalBytes += event.data?.length ?? 0; });
  await client.subscribeTerminal(terminal);
  const asset = fs.readdirSync(path.join(webUi, "_expo/static/js/web"))
    .filter((name) => name.endsWith(".js.br"))[0];
  const base = `http://127.0.0.1:${port}`;

  const end = Date.now() + minutes * 60_000;
  let nextSample = Date.now();
  let previous;
  let turns = 0;
  for (let round = 0; !stopping && Date.now() < end; round++) {
    const roundStart = Date.now();
    await step("agents", async () => {
      const page = await client.fetchAgents({ page: { limit: 100 } });
      check(page.entries.length === Math.min(100, agents), `${page.entries.length} agents listed`);
    });
    await step("timeline", async () => {
      const page = await client.fetchAgentTimeline(agent.id, { direction: "tail", limit: 200 });
      check(turns === 0 || page.entries.length > 0, "empty timeline");
    });
    await step("terminal", async () => {
      const marker = `soak-${round}-done`;
      client.sendTerminalInput(terminal, {
        type: "input", data: `seq 1 300; printf 'soak-%s-done\\n' ${round}\r`,
      });
      for (let tries = 0; ; tries++) {
        const { lines } = await client.captureTerminal(terminal);
        if (lines.some((line) => line.trim() === marker)) break;
        check(tries < 100, "terminal output did not arrive");
        await sleep(100);
      }
    });
    await step("html", async () => {
      const response = await fetch(base);
      check(response.status === 200 && (await response.text()).includes("<html"), "bad HTML");
    });
    if (round % 5 === 0 && asset) await step("asset", async () => {
      const response = await fetch(`${base}/_expo/static/js/web/${asset.slice(0, -3)}`);
      check(response.status === 200 && (await response.arrayBuffer()).byteLength > 0, "bad asset");
    });
    // One ten-second streamed turn every 60 rounds, two minutes by default. The mock
    // provider keeps every event, so its heap grows with each turn; --no-turns shows the rest.
    if (round % 60 === 0 && !values["no-turns"]) {
      await step("send", () => client.sendMessage(agent.id, `Soak turn ${turns}`));
      turns++;
    }
    if (Date.now() >= nextSample) {
      nextSample += 60_000;
      const now = usage(daemon.pid);
      record({
        event: "sample", round, turns, failures: failures.length, terminalBytes, ...now,
        cpuDelta: previous ? +(now.cpuSeconds - previous.cpuSeconds).toFixed(2) : null,
        latency: drainLatencies(),
      });
      previous = now;
      check(now.rssMb < maxRssMb, `process tree reached ${now.rssMb} MB`);
    }
    await sleep(Math.max(0, roundMs - (Date.now() - roundStart)));
  }
  await client.close();
  client = undefined;
  await idle("idle-after");
  const stopFrom = performance.now();
  cli("daemon", "stop");
  record({ event: "finished", failures: failures.length, turns, stopMs: Math.round(performance.now() - stopFrom) });
  if (failures.length) process.exitCode = 1;
} catch (error) {
  record({ event: "aborted", message: String(error?.stack ?? error).slice(0, 1500) });
  process.exitCode = 1;
} finally {
  await client?.close().catch(() => {});
  if (daemon && daemon.exitCode === null && daemon.signalCode === null) {
    try { process.kill(-daemon.pid, "SIGTERM"); } catch {}
    await sleep(5000);
  }
}
process.exit();
