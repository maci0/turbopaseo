import { Buffer } from "node:buffer";
import { EventEmitter } from "node:events";
import { dlopen, suffix } from "node:ffi";
import { dirname, join } from "node:path";
import { StringDecoder } from "node:string_decoder";

let library;
function ptyFunctions() {
  library ??= dlopen(join(dirname(process.execPath), `libpaseo-pty.${suffix}`), {
    pty_spawn_cstr: {
      return: "int32",
      arguments: ["string", "buffer", "uint64", "buffer", "uint64", "string", "uint32", "uint32"],
    },
    pty_start_polling: { return: "int32", arguments: ["int32"] },
    pty_poll: { return: "int32", arguments: ["int32", "buffer", "uint32", "buffer"] },
    pty_release: { return: "void", arguments: ["int32", "pointer", "pointer"] },
    pty_pid: { return: "int32", arguments: ["int32"] },
    pty_resize: { return: "int32", arguments: ["int32", "uint32", "uint32"] },
    pty_write: { return: "int32", arguments: ["int32", "buffer", "uint64"] },
    pty_kill: { return: "int32", arguments: ["int32", "int32"] },
    pty_signal_number: { return: "int32", arguments: ["buffer", "uint64"] },
    pty_strerror: { return: "int32", arguments: ["int32", "buffer", "uint64"] },
  });
  return library.functions;
}

function checkSize(size) {
  if (!Number.isInteger(size) || size < 1 || size > 65535) {
    throw new RangeError("PTY dimensions must be integers between 1 and 65535");
  }
}

function nulList(entries) {
  if (entries.some(entry => entry.includes("\0"))) {
    throw new TypeError("PTY arguments and environment entries must not contain NUL");
  }
  return Buffer.from(entries.map(entry => `${entry}\0`).join(""));
}

function checkResult(result, operation, functions) {
  if (result >= 0) return;
  const out = Buffer.alloc(256);
  const length = functions.pty_strerror(-result, out, out.length);
  throw new Error(`PTY ${operation} failed: ${out.toString("utf8", 0, length)}`);
}

export function spawn(file, args, options = {}) {
  if (typeof args === "string") throw new Error("args as a string is not supported on unix.");
  let { cols = 80, rows = 24 } = options;
  checkSize(cols);
  checkSize(rows);
  const cwd = options.cwd ?? process.cwd();
  if (cwd.includes("\0")) throw new TypeError("PTY working directory must not contain NUL");
  const env = { ...(options.env ?? process.env) };
  env.PWD = cwd;
  env.TERM = options.name ?? env.TERM ?? "xterm";
  const argv = nulList([file, ...args]);
  const environ = nulList(Object.entries(env)
    .filter(([, value]) => value !== undefined)
    .map(([key, value]) => `${key}=${value}`));

  const functions = ptyFunctions();
  const handle = functions.pty_spawn_cstr(file, argv, argv.length, environ, environ.length, cwd, cols, rows);
  checkResult(handle, "spawn", functions);
  const started = functions.pty_start_polling(handle);
  if (started < 0) {
    functions.pty_release(handle, null, null);
    checkResult(started, "start", functions);
  }

  const events = new EventEmitter();
  const decoder = new StringDecoder("utf8");
  const output = Buffer.alloc(65536);
  const status = new Int32Array(2);
  let ended = false;
  const timer = setInterval(() => {
    const size = functions.pty_poll(handle, output, output.length, status);
    if (size > 0) {
      const text = decoder.write(output.subarray(0, size));
      if (text) events.emit("data", text);
    } else if (size < 0) {
      ended = true;
      clearInterval(timer);
      functions.pty_release(handle, null, null);
      if (size !== -1) checkResult(size, "poll", functions);
      const tail = decoder.end();
      if (tail) events.emit("data", tail);
      events.emit("exit", { exitCode: status[0], signal: status[1] });
    }
  }, 10);

  function subscribe(event, listener) {
    events.on(event, listener);
    return { dispose: () => events.removeListener(event, listener) };
  }
  return {
    pid: functions.pty_pid(handle),
    get cols() { return cols; },
    get rows() { return rows; },
    onData: listener => subscribe("data", listener),
    onExit: listener => subscribe("exit", listener),
    write(text) {
      if (ended) return;
      const input = Buffer.from(text);
      functions.pty_write(handle, input, input.length);
    },
    resize(width, height) {
      checkSize(width);
      checkSize(height);
      if (ended) return;
      checkResult(functions.pty_resize(handle, width, height), "resize", functions);
      cols = width;
      rows = height;
    },
    kill(signal = "SIGHUP") {
      const name = Buffer.from(signal);
      const number = functions.pty_signal_number(name, name.length);
      if (number < 0) throw new TypeError(`Unknown signal: ${signal}`);
      if (!ended) functions.pty_kill(handle, number);
    },
  };
}
