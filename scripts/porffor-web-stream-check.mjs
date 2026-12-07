import assert from 'node:assert/strict';
import { spawn } from 'node:child_process';
import { Readable, Writable } from 'node:stream';
const child = spawn('/bin/cat', [], { stdio: ['pipe', 'pipe', 'inherit'] });
const reader = Readable.toWeb(child.stdout).getReader();
const writer = Writable.toWeb(child.stdin).getWriter();
try {
  await writer.write(new Uint8Array([111, 107]));
  await writer.close();
  const received = await reader.read();
  assert.equal(new TextDecoder().decode(received.value), 'ok');
  assert.equal((await reader.read()).done, true);
  console.log('Native web streams passed a child process round trip');
} finally {
  child.kill();
}
