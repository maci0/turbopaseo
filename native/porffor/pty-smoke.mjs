import assert from "node:assert/strict";
import { spawn } from "./pty.mjs";

const pty = spawn("/bin/sh", ["-c", "stty -echo; echo ready; read line; stty size; printf 'received: %s\\n' \"$line\""]);
let output = "";
let sent = false;
const limit = setTimeout(() => {
  pty.kill("SIGKILL");
  throw new Error("PTY timed out");
}, 5000);
pty.onData(data => {
  output += data;
  if (!sent && output.includes("ready")) {
    sent = true;
    pty.resize(100, 40);
    pty.write("porffor\n");
  }
});
pty.onExit(({ exitCode }) => {
  clearTimeout(limit);
  assert.equal(exitCode, 0);
  assert.ok(output.includes("40 100"));
  assert.ok(output.includes("received: porffor"));
  console.log("PTY spawn, I/O, resize, and exit passed");
});
