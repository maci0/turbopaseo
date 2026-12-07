// Sherpa's Node addon surface used by Paseo, backed by the C API on Porffor.
import { dlopen, suffix } from "node:ffi";
import { dirname, join } from "node:path";

let library;
function binding() {
  library ??= dlopen(join(dirname(process.execPath), `libpaseo-sherpa.${suffix}`), SYMBOLS);
  return library.functions;
}
const SYMBOLS = {
  sx_last_error: { return: "int32", arguments: ["buffer", "uint64"] },
  sx_config_new: { return: "pointer", arguments: ["int32"] },
  sx_config_free: { return: "void", arguments: ["pointer"] },
  sx_config_set_string: {
    return: "int32",
    arguments: ["pointer", "buffer", "uint64", "buffer", "uint64"],
  },
  sx_config_set_number: { return: "int32", arguments: ["pointer", "buffer", "uint64", "double"] },
  sx_vad_create: { return: "pointer", arguments: ["pointer", "double"] },
  sx_vad_destroy: { return: "void", arguments: ["pointer"] },
  sx_vad_accept_waveform: { return: "int32", arguments: ["pointer", "buffer", "uint64"] },
  sx_vad_is_detected: { return: "int32", arguments: ["pointer"] },
  sx_vad_is_empty: { return: "int32", arguments: ["pointer"] },
  sx_vad_flush: { return: "int32", arguments: ["pointer"] },
  sx_vad_reset: { return: "int32", arguments: ["pointer"] },
  sx_cb_create: { return: "pointer", arguments: ["int32"] },
  sx_cb_destroy: { return: "void", arguments: ["pointer"] },
  sx_cb_push: { return: "int32", arguments: ["pointer", "buffer", "uint64"] },
  sx_cb_get: { return: "int32", arguments: ["pointer", "int32", "int32", "buffer", "uint64"] },
  sx_cb_pop: { return: "int32", arguments: ["pointer", "int32"] },
  sx_cb_size: { return: "int32", arguments: ["pointer"] },
  sx_cb_head: { return: "int32", arguments: ["pointer"] },
  sx_cb_reset: { return: "int32", arguments: ["pointer"] },
  sx_asr_create: { return: "pointer", arguments: ["pointer"] },
  sx_asr_destroy: { return: "void", arguments: ["pointer"] },
  sx_asr_stream_create: { return: "pointer", arguments: ["pointer"] },
  sx_asr_stream_destroy: { return: "void", arguments: ["pointer"] },
  sx_asr_accept_waveform: { return: "int32", arguments: ["pointer", "int32", "buffer", "uint64"] },
  sx_asr_decode: { return: "int32", arguments: ["pointer", "pointer"] },
  sx_asr_result_json: { return: "int32", arguments: ["pointer", "buffer", "uint64"] },
  sx_tts_create: { return: "pointer", arguments: ["pointer"] },
  sx_tts_destroy: { return: "void", arguments: ["pointer"] },
  sx_tts_sample_rate: { return: "int32", arguments: ["pointer"] },
  sx_tts_num_speakers: { return: "int32", arguments: ["pointer"] },
  sx_tts_job_length: { return: "int32", arguments: ["int32"] },
  sx_tts_job_sample_rate: { return: "int32", arguments: ["int32"] },
  sx_tts_job_copy: { return: "int32", arguments: ["int32", "buffer", "uint64"] },
  sx_tts_job_error: { return: "int32", arguments: ["int32", "buffer", "uint64"] },
  sx_tts_job_release: { return: "void", arguments: ["int32"] },
  sx_tts_generate_start: {
    return: "int32",
    arguments: ["pointer", "buffer", "uint64", "int32", "double", "pointer", "pointer"],
  },
  sx_tts_job_status: { return: "int32", arguments: ["int32"] },
};
function sxLastError(output) {
  return binding().sx_last_error(output, output.byteLength);
}
function sxConfigNew(kind) {
  return binding().sx_config_new(kind);
}
function sxConfigFree(config) {
  return binding().sx_config_free(config);
}
function sxConfigSetString(config, key, value) {
  const keyBytes = Buffer.from(key, "utf8");
  const valueBytes = Buffer.from(value, "utf8");
  return binding().sx_config_set_string(
    config,
    keyBytes,
    keyBytes.byteLength,
    valueBytes,
    valueBytes.byteLength,
  );
}
function sxConfigSetNumber(config, key, value) {
  const keyBytes = Buffer.from(key, "utf8");
  return binding().sx_config_set_number(config, keyBytes, keyBytes.byteLength, value);
}
function sxVadCreate(config, bufferDuration) {
  return binding().sx_vad_create(config, bufferDuration);
}
function sxVadDestroy(vad) {
  return binding().sx_vad_destroy(vad);
}
function sxVadAcceptWaveform(vad, samples) {
  return binding().sx_vad_accept_waveform(vad, samples, samples.byteLength);
}
function sxVadIsDetected(vad) {
  return binding().sx_vad_is_detected(vad);
}
function sxVadIsEmpty(vad) {
  return binding().sx_vad_is_empty(vad);
}
function sxVadFlush(vad) {
  return binding().sx_vad_flush(vad);
}
function sxVadReset(vad) {
  return binding().sx_vad_reset(vad);
}
function sxCbCreate(capacity) {
  return binding().sx_cb_create(capacity);
}
function sxCbDestroy(buffer) {
  return binding().sx_cb_destroy(buffer);
}
function sxCbPush(buffer, samples) {
  return binding().sx_cb_push(buffer, samples, samples.byteLength);
}
function sxCbGet(buffer, startIndex, count, output) {
  return binding().sx_cb_get(buffer, startIndex, count, output, output.byteLength);
}
function sxCbPop(buffer, count) {
  return binding().sx_cb_pop(buffer, count);
}
function sxCbSize(buffer) {
  return binding().sx_cb_size(buffer);
}
function sxCbHead(buffer) {
  return binding().sx_cb_head(buffer);
}
function sxCbReset(buffer) {
  return binding().sx_cb_reset(buffer);
}
function sxAsrCreate(config) {
  return binding().sx_asr_create(config);
}
function sxAsrDestroy(recognizer) {
  return binding().sx_asr_destroy(recognizer);
}
function sxAsrStreamCreate(recognizer) {
  return binding().sx_asr_stream_create(recognizer);
}
function sxAsrStreamDestroy(stream) {
  return binding().sx_asr_stream_destroy(stream);
}
function sxAsrAcceptWaveform(stream, sampleRate, samples) {
  return binding().sx_asr_accept_waveform(stream, sampleRate, samples, samples.byteLength);
}
function sxAsrDecode(recognizer, stream) {
  return binding().sx_asr_decode(recognizer, stream);
}
function sxAsrResultJson(stream, output) {
  return binding().sx_asr_result_json(stream, output, output.byteLength);
}
function sxTtsCreate(config) {
  return binding().sx_tts_create(config);
}
function sxTtsDestroy(synthesizer) {
  return binding().sx_tts_destroy(synthesizer);
}
function sxTtsSampleRate(synthesizer) {
  return binding().sx_tts_sample_rate(synthesizer);
}
function sxTtsNumSpeakers(synthesizer) {
  return binding().sx_tts_num_speakers(synthesizer);
}
function sxTtsJobLength(job) {
  return binding().sx_tts_job_length(job);
}
function sxTtsJobSampleRate(job) {
  return binding().sx_tts_job_sample_rate(job);
}
function sxTtsJobCopy(job, output) {
  return binding().sx_tts_job_copy(job, output, output.byteLength);
}
function sxTtsJobError(job, output) {
  return binding().sx_tts_job_error(job, output, output.byteLength);
}
function sxTtsJobRelease(job) {
  return binding().sx_tts_job_release(job);
}
function sxTtsGenerateStart(handle, text, sid, speed) {
  const bytes = Buffer.from(text, "utf8");
  return binding().sx_tts_generate_start(handle, bytes, bytes.byteLength, sid, speed, null, null);
}
function sxTtsJobStatus(job) {
  return binding().sx_tts_job_status(job);
}
// sx_config_new kinds, sx_config_set_* results and TTS job statuses (sherpa_shim.cc).
const CONFIG_KIND_VAD = 1;
const CONFIG_KIND_OFFLINE_RECOGNIZER = 2;
const CONFIG_KIND_OFFLINE_TTS = 3;
const SET_OK = 0;
const SET_UNKNOWN_KEY = 1;
const SET_WRONG_TYPE = 2;
const TTS_DONE = 0;
const TTS_NO_AUDIO = 1;

const NULL_HANDLE = 0n;
const BYTES_PER_SAMPLE = 4;
// First-try buffer for error messages and recognizer result JSON; longer ones
// are fetched again with a buffer of the reported length.
const TEXT_BUFFER_BYTES = 4096;

function copiedText(fetch: (out: Uint8Array) => number): string {
  let out = new Uint8Array(TEXT_BUFFER_BYTES);
  let length = fetch(out);
  if (length > out.byteLength) {
    out = new Uint8Array(length);
    length = fetch(out);
  }
  return Buffer.from(
    out.buffer,
    out.byteOffset,
    Math.max(0, Math.min(length, out.byteLength)),
  ).toString("utf8");
}

function lastError(): string {
  return copiedText((out) => sxLastError(out));
}

function failure(what: string): Error {
  return new Error(`sherpa-onnx ${what}: ${lastError()}`);
}

function checkStatus(status: number, what: string): void {
  if (status < 0) throw failure(what);
}

function sampleBytes(samples: Float32Array): Uint8Array {
  return new Uint8Array(samples.buffer, samples.byteOffset, samples.byteLength);
}

function setConfigValue(cfg: bigint, className: string, key: string, value: unknown): void {
  if (value === undefined) {
    return;
  }
  let status: number;
  if (typeof value === "string") {
    status = sxConfigSetString(cfg, key, value);
  } else if (typeof value === "number") {
    status = sxConfigSetNumber(cfg, key, value);
  } else if (value !== null && typeof value === "object" && !Array.isArray(value)) {
    const entries = Object.entries(value as Record<string, unknown>);
    if (entries.length === 0) {
      throw new TypeError(`${className} config: empty object at '${key}'`);
    }
    for (const [name, inner] of entries) {
      setConfigValue(cfg, className, key === "" ? name : `${key}.${name}`, inner);
    }
    return;
  } else {
    throw new TypeError(
      `${className} config: unsupported ${value === null ? "null" : typeof value} value at '${key}'`,
    );
  }
  if (status === SET_UNKNOWN_KEY) {
    throw new TypeError(`${className} config: unknown key '${key}'`);
  }
  if (status === SET_WRONG_TYPE) {
    throw new TypeError(`${className} config: wrong value type ${typeof value} at '${key}'`);
  }
  if (status !== SET_OK) {
    throw failure(`${className} config '${key}'`);
  }
}

// Builds the native config, passes it to create, and frees it: sherpa copies
// what it needs during the create call.
function createFromConfig(
  kind: number,
  className: string,
  config: unknown,
  create: (cfg: bigint) => bigint,
): bigint {
  if (config === null || typeof config !== "object" || Array.isArray(config)) {
    throw new TypeError(`${className}: config must be an object`);
  }
  const cfg = sxConfigNew(kind);
  if (cfg === NULL_HANDLE) {
    throw failure(`${className} config`);
  }
  let handle = NULL_HANDLE;
  try {
    setConfigValue(cfg, className, "", config);
    handle = create(cfg);
  } finally {
    sxConfigFree(cfg);
  }
  if (handle === NULL_HANDLE) {
    throw failure(`${className}: please check your config`);
  }
  return handle;
}

function usedAfterFree(className: string): Error {
  return new Error(`sherpa-onnx ${className} used after free()`);
}

export class CircularBuffer {
  private handle: bigint;

  constructor(capacity: number) {
    this.handle = sxCbCreate(capacity);
    if (this.handle === NULL_HANDLE) {
      throw failure("CircularBuffer");
    }
  }

  push(samples: Float32Array): void {
    checkStatus(sxCbPush(this.live(), sampleBytes(samples)), "CircularBuffer.push");
  }

  // Always a copy; the addon's external-buffer view has no FFI equivalent.
  get(startIndex: number, n: number, _enableExternalBuffer?: boolean): Float32Array {
    const out = new Float32Array(n);
    checkStatus(sxCbGet(this.live(), startIndex, n, sampleBytes(out)), "CircularBuffer.get");
    return out;
  }

  pop(n: number): void {
    checkStatus(sxCbPop(this.live(), n), "CircularBuffer.pop");
  }

  size(): number {
    const size = sxCbSize(this.live());
    checkStatus(size, "CircularBuffer.size");
    return size;
  }

  head(): number {
    const head = sxCbHead(this.live());
    checkStatus(head, "CircularBuffer.head");
    return head;
  }

  reset(): void {
    checkStatus(sxCbReset(this.live()), "CircularBuffer.reset");
  }

  free(): void {
    if (this.handle !== NULL_HANDLE) {
      sxCbDestroy(this.handle);
      this.handle = NULL_HANDLE;
    }
  }

  private live(): bigint {
    if (this.handle === NULL_HANDLE) throw usedAfterFree("CircularBuffer");
    return this.handle;
  }
}

export class Vad {
  readonly config: unknown;
  private handle: bigint;

  constructor(config: unknown, bufferSizeInSeconds: number) {
    this.config = config;
    this.handle = createFromConfig(CONFIG_KIND_VAD, "Vad", config, (cfg) =>
      sxVadCreate(cfg, bufferSizeInSeconds),
    );
  }

  acceptWaveform(samples: Float32Array): void {
    checkStatus(sxVadAcceptWaveform(this.live(), sampleBytes(samples)), "Vad.acceptWaveform");
  }

  isDetected(): boolean {
    const detected = sxVadIsDetected(this.live());
    checkStatus(detected, "Vad.isDetected");
    return detected === 1;
  }

  isEmpty(): boolean {
    const empty = sxVadIsEmpty(this.live());
    checkStatus(empty, "Vad.isEmpty");
    return empty === 1;
  }

  flush(): void {
    checkStatus(sxVadFlush(this.live()), "Vad.flush");
  }

  reset(): void {
    checkStatus(sxVadReset(this.live()), "Vad.reset");
  }

  free(): void {
    if (this.handle !== NULL_HANDLE) {
      sxVadDestroy(this.handle);
      this.handle = NULL_HANDLE;
    }
  }

  private live(): bigint {
    if (this.handle === NULL_HANDLE) throw usedAfterFree("Vad");
    return this.handle;
  }
}

export interface Waveform {
  samples: Float32Array;
  sampleRate: number;
}

export interface OfflineRecognizerResult {
  text: string;
}

export class OfflineStream {
  private handle: bigint;

  constructor(handle: bigint) {
    this.handle = handle;
  }

  acceptWaveform(obj: Waveform): void {
    checkStatus(
      sxAsrAcceptWaveform(this.nativeHandle(), obj.sampleRate, sampleBytes(obj.samples)),
      "OfflineStream.acceptWaveform",
    );
  }

  free(): void {
    if (this.handle !== NULL_HANDLE) {
      sxAsrStreamDestroy(this.handle);
      this.handle = NULL_HANDLE;
    }
  }

  nativeHandle(): bigint {
    if (this.handle === NULL_HANDLE) throw usedAfterFree("OfflineStream");
    return this.handle;
  }
}

export class OfflineRecognizer {
  readonly config: unknown;
  private handle: bigint;

  constructor(config: unknown) {
    this.config = config;
    this.handle = createFromConfig(
      CONFIG_KIND_OFFLINE_RECOGNIZER,
      "OfflineRecognizer",
      config,
      (cfg) => sxAsrCreate(cfg),
    );
  }

  createStream(): OfflineStream {
    const stream = sxAsrStreamCreate(this.live());
    if (stream === NULL_HANDLE) {
      throw failure("OfflineRecognizer.createStream");
    }
    return new OfflineStream(stream);
  }

  decode(stream: OfflineStream): void {
    checkStatus(sxAsrDecode(this.live(), stream.nativeHandle()), "OfflineRecognizer.decode");
  }

  getResult(stream: OfflineStream): OfflineRecognizerResult {
    const handle = stream.nativeHandle();
    let failed = false;
    const json = copiedText((out) => {
      const length = sxAsrResultJson(handle, out);
      failed = length < 0;
      return length;
    });
    if (failed) {
      throw failure("OfflineRecognizer.getResult");
    }
    const parsed: unknown = JSON.parse(json);
    const text =
      parsed !== null && typeof parsed === "object"
        ? (parsed as { text?: unknown }).text
        : undefined;
    if (typeof text !== "string") {
      throw new Error(`sherpa-onnx OfflineRecognizer.getResult: result has no text: ${json}`);
    }
    return { text };
  }

  free(): void {
    if (this.handle !== NULL_HANDLE) {
      sxAsrDestroy(this.handle);
      this.handle = NULL_HANDLE;
    }
  }

  private live(): bigint {
    if (this.handle === NULL_HANDLE) throw usedAfterFree("OfflineRecognizer");
    return this.handle;
  }
}

export interface TtsRequest {
  text: string;
  sid: number;
  speed: number;
  enableExternalBuffer?: boolean;
}

export interface GeneratedAudio {
  samples: Float32Array;
  sampleRate: number;
}

function takeJobAudio(job: number, status: number): GeneratedAudio {
  if (status === TTS_NO_AUDIO) {
    throw new Error("sherpa-onnx OfflineTts.generateAsync: no audio generated");
  }
  if (status !== TTS_DONE) {
    throw new Error(
      `sherpa-onnx OfflineTts.generateAsync: ${copiedText((out) => sxTtsJobError(job, out))}`,
    );
  }
  const length = sxTtsJobLength(job);
  const sampleRate = sxTtsJobSampleRate(job);
  if (length < 0 || sampleRate <= 0) {
    throw new Error(`sherpa-onnx OfflineTts.generateAsync: job ${job} has no audio`);
  }
  const samples = new Float32Array(length);
  if (
    length > 0 &&
    sxTtsJobCopy(job, new Uint8Array(samples.buffer, 0, length * BYTES_PER_SAMPLE)) !== length
  ) {
    throw new Error(`sherpa-onnx OfflineTts.generateAsync: short copy for job ${job}`);
  }
  return { samples, sampleRate };
}

export class OfflineTts {
  readonly config: unknown;
  readonly numSpeakers: number;
  readonly sampleRate: number;
  private handle: bigint;
  private running = 0;
  private freeRequested = false;

  constructor(config: unknown) {
    this.config = config;
    this.handle = createFromConfig(CONFIG_KIND_OFFLINE_TTS, "OfflineTts", config, (cfg) =>
      sxTtsCreate(cfg),
    );
    this.numSpeakers = sxTtsNumSpeakers(this.handle);
    this.sampleRate = sxTtsSampleRate(this.handle);
  }

  // Synthesizes on a native thread; the event loop keeps running meanwhile.
  // Generations on one object run one after another, in call order.
  generateAsync(request: TtsRequest): Promise<GeneratedAudio> {
    if (typeof request.text !== "string") {
      return Promise.reject(new TypeError("The object['text'] should be a string"));
    }
    if (typeof request.sid !== "number") {
      return Promise.reject(new TypeError("The object['sid'] should be a number"));
    }
    if (typeof request.speed !== "number") {
      return Promise.reject(new TypeError("The object['speed'] should be a number"));
    }
    if (this.handle === NULL_HANDLE || this.freeRequested) {
      return Promise.reject(usedAfterFree("OfflineTts"));
    }
    const handle = this.handle;
    return new Promise<GeneratedAudio>((resolve, reject) => {
      this.running += 1;
      const job = sxTtsGenerateStart(handle, request.text, request.sid, request.speed);
      if (job < 0) {
        this.running -= 1;
        reject(failure("OfflineTts.generateAsync"));
        this.destroyIfIdle();
        return;
      }
      const timer = setInterval(() => {
        const status = sxTtsJobStatus(job);
        if (status === -1) return;
        clearInterval(timer);
        this.running -= 1;
        try {
          resolve(takeJobAudio(job, status));
        } catch (error) {
          reject(error instanceof Error ? error : new Error(String(error)));
        } finally {
          sxTtsJobRelease(job);
          this.destroyIfIdle();
        }
      }, 10);
    });
  }

  // Waits for running generations before releasing the native object.
  free(): void {
    this.freeRequested = true;
    this.destroyIfIdle();
  }

  private destroyIfIdle(): void {
    if (this.freeRequested && this.running === 0 && this.handle !== NULL_HANDLE) {
      sxTtsDestroy(this.handle);
      this.handle = NULL_HANDLE;
    }
  }
}

export function loadSherpaOnnxNode() {
  return { Vad, CircularBuffer, OfflineRecognizer, OfflineTts };
}
