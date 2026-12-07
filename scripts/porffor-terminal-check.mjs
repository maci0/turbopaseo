import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import { mkdir, mkdtemp, readFile, rm } from "node:fs/promises";
import { tmpdir } from "node:os";
import { join, resolve } from "node:path";
import { pathToFileURL } from "node:url";
import { setTimeout as delay } from "node:timers/promises";

const binary = resolve(process.argv[2]);
const { version } = JSON.parse(await readFile("packages/server/package.json", "utf8"));
const { connectTerminalWorker } = await import(pathToFileURL(resolve(
  "packages/server/src/terminal/terminal-worker-client.ts"
)).href);
const home = await mkdtemp(join(tmpdir(), "paseo-porffor-terminal-"));
const records = join(home, "terminal-worker");
let workerPid;
let connection;
let sequence = 0;
let pending;

function request(message) {
  const requestId = String(++sequence);
  return new Promise((resolve, reject) => {
    const timer = setTimeout(() => finish(new Error(`No response for ${message.type}`)), 5000);
    const finish = (error, result) => {
      clearTimeout(timer);
      pending = undefined;
      if (error) reject(error);
      else resolve(result);
    };
    pending = { requestId, finish };
    connection.send({ ...message, requestId }, error => { if (error) finish(error); });
  });
}

try {
  await mkdir(records, { mode: 0o700 });
  const started = JSON.parse(execFileSync(binary, [
    "--launch", "--paseo-home", home, "--paseo-version", version,
    "--record-id", "porffor-terminal-check",
  ], { encoding: "utf8", timeout: 10_000 }));
  workerPid = started.pid;
  const record = JSON.parse(await readFile(join(records, `${workerPid}.json`), "utf8"));
  connection = await connectTerminalWorker({
    socketPath: record.socketPath, secret: record.secret, timeoutMs: 5000,
  });
  assert.equal(connection.workerPid, workerPid);
  connection.on("message", message => {
    if (message.type !== "response" || pending?.requestId !== message.requestId) return;
    pending.finish(message.ok ? null : new Error(message.error), message.result);
  });
  await request({ type: "createTerminal", options: {
    cwd: home, workspaceId: "porffor-test", command: "/bin/sh",
    args: ["-c", "printf 'porffor-terminal-output\\n'; read line"],
  } });
  const terminals = await request({ type: "listTerminals" });
  assert.equal(terminals.length, 1);
  const terminalId = terminals[0].terminal.id;
  let capture;
  for (let attempt = 0; attempt < 20; attempt++) {
    capture = await request({ type: "captureTerminal", terminalId });
    if (JSON.stringify(capture).includes("porffor-terminal-output")) break;
    await delay(50);
  }
  assert.ok(JSON.stringify(capture).includes("porffor-terminal-output"));
  await request({ type: "shutdown" });
  workerPid = undefined;
  console.log("Native terminal worker authenticated, created a shell, captured output, and shut down");
} catch (error) {
  const log = await readFile(join(home, "terminal-worker.log"), "utf8").catch(() => "");
  if (log) console.error(log);
  throw error;
} finally {
  connection?.disconnect();
  if (workerPid) {
    try { process.kill(workerPid, "SIGTERM"); }
    catch (error) { if (error.code !== "ESRCH") throw error; }
  }
  await rm(home, { recursive: true, force: true });
}
