import { spawn } from "node:child_process";
import { once } from "node:events";
import { join } from "node:path";
import { mkdtemp, rm } from "node:fs/promises";
import { tmpdir } from "node:os";

const [workerPath, modelsDir] = process.argv.slice(2);
if (!workerPath) throw new Error("Pass the path to the native Paseo speech worker");

const work = await mkdtemp(join(tmpdir(), "paseo-porffor-speech-"));
const worker = spawn(workerPath, [], {
  stdio: ["ignore", "ignore", "inherit", "ipc"],
  serialization: "advanced",
});
const closed = once(worker, "close");
const sessionId = "parity-vad";

async function request(type, payload = {}) {
  return new Promise((resolve, reject) => {
    const timeout = setTimeout(
      () => finish(new Error(`Speech worker timed out on ${type}`)),
      10000,
    );
    function finish(error, result) {
      clearTimeout(timeout);
      worker.removeListener("message", onMessage);
      worker.removeListener("error", finish);
      if (error) reject(error);
      else resolve(result);
    }
    function onMessage(message) {
      if (message.type !== "response" || message.requestId !== type) return;
      finish(message.ok ? null : new Error(message.error), message.result);
    }
    worker.on("message", onMessage);
    worker.once("error", finish);
    worker.send({ type, requestId: type, sessionId, ...payload }, (error) => {
      if (error) finish(error);
    });
  });
}

try {
  const created = await request("session.create", { kind: "vad", config: { modelsDir: work } });
  if (created.requiredSampleRate !== 16000) throw new Error("Unexpected Silero sample rate");
  await request("session.append", { audio: new ArrayBuffer(1024) });
  await request("session.close");
  if (modelsDir) {
    const config = {
      modelsDir,
      voiceTtsModel: "piper-en-gb-alba",
      voiceSttModel: "whisper-tiny-en",
    };
    const spoken = await request("tts.synthesize", {
      config,
      text: "The quick brown fox jumps over the lazy dog.",
    });
    if (!spoken.audio?.byteLength || !spoken.format.startsWith("pcm;rate=")) {
      throw new Error("Speech synthesis did not produce PCM");
    }
    const transcript = await request("stt.transcribe", {
      config,
      model: "voice",
      audio: spoken.audio,
      format: `audio/${spoken.format}`,
    });
    if (!/quick brown fox/i.test(transcript.text)) {
      throw new Error(`Unexpected transcription: ${transcript.text}`);
    }
    console.log("Native Paseo synthesized PCM and transcribed it with Whisper");
  }
  worker.disconnect();
  const [code] = await closed;
  if (code !== 0) throw new Error(`Speech worker exited with ${code}`);
  console.log("Native Paseo speech worker passed the Silero VAD lifecycle");
} finally {
  if (worker.exitCode === null && worker.signalCode === null) worker.kill();
  await closed.catch(() => {});
  await rm(work, { recursive: true, force: true });
}
