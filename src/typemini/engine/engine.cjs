// Лёгкий Node-sidecar вокруг нативного движка GigaType/GigaAM (gigatype_runtime.node).
// Общается с UI построчным JSON через stdin/stdout. Умеет работать в режиме только ASR
// (features: ["llm_off"]) и с локальной LLM GigaEdit (features: ["llm_small"]),
// которая включается переменной окружения TYPE_LLM_ENABLED=1.
'use strict';

const fs = require('fs');
const path = require('path');
const readline = require('readline');

function resolveAddonPath() {
  const candidates = [
    process.env.GIGATYPE_ADDON,
    path.join(process.env.ProgramFiles || 'C:\\Program Files', 'Type', 'resources', 'bin', 'gigatype_runtime.node'),
  ].filter(Boolean);
  return candidates.find((candidate) => fs.existsSync(candidate)) || candidates[1] || candidates[0];
}

const ADDON_PATH = resolveAddonPath();
const MODEL_ROOT =
  process.env.GIGATYPE_MODEL_ROOT ||
  path.join(process.env.APPDATA || '', 'Type', 'model-cache', 'gigatype');

// Через сколько секунд простоя выгрузить модель и завершить sidecar.
// По умолчанию 120 с; для проверки можно задать TYPE_IDLE_UNLOAD_SEC=3.
let IDLE_UNLOAD_SEC = Math.max(1, Number(process.env.TYPE_IDLE_UNLOAD_SEC || 120) || 120);

let runtime = null;
let pendingResult = null;
let idleTimer = null;
let lastAsrText = '';
let llmActive = false;
let llmModel = process.env.TYPE_LLM_MODEL === 'giga3b' ? 'giga3b' : 'giga600m';

function llmFeatureItems(modelId) {
  // В оригинале у giga3b нет отдельного имени фичи: точная модель включается
  // пустым набором фич, лёгкая giga600m — фичей llm_small.
  return modelId === 'giga3b' ? [] : ['llm_small'];
}

function send(obj) {
  process.stdout.write(JSON.stringify(obj) + '\n');
}

function cancelIdle() {
  if (idleTimer) {
    clearTimeout(idleTimer);
    idleTimer = null;
  }
}

function scheduleIdle() {
  cancelIdle();
  if (!runtime) return;
  idleTimer = setTimeout(() => {
    idleTimer = null;
    autoUnload().catch((error) => {
      process.stderr.write('engine: auto unload failed: ' + (error && error.message) + '\n');
      process.exit(1);
    });
  }, IDLE_UNLOAD_SEC * 1000);
}

async function autoUnload() {
  if (!runtime) return;
  cancelIdle();
  // Сообщаем оболочке, что движок уходит в простой сам, без команды close.
  send({ type: 'auto_unloaded', timeout_sec: IDLE_UNLOAD_SEC });
  const current = runtime;
  runtime = null;
  try {
    await Promise.race([
      current.close(),
      new Promise((_, reject) => setTimeout(() => reject(new Error('таймаут закрытия движка')), 5000)),
    ]);
  } catch (error) {
    process.stderr.write('engine: close on idle failed: ' + (error && error.message) + '\n');
  }
  setTimeout(() => process.exit(0), 50);
}

function readWavSamples(filePath) {
  const b = fs.readFileSync(filePath);
  if (b.length < 12 || b.toString('ascii', 0, 4) !== 'RIFF' || b.toString('ascii', 8, 12) !== 'WAVE') {
    throw new Error('не WAV-файл');
  }
  let off = 12;
  let fmt = null;
  let data = null;
  while (off + 8 <= b.length) {
    const id = b.toString('ascii', off, off + 4);
    const size = b.readUInt32LE(off + 4);
    const bodyStart = off + 8;
    const bodyEnd = bodyStart + size;
    if (bodyEnd > b.length) throw new Error('повреждённый WAV-файл: чанк выходит за пределы файла');
    if (id === 'fmt ') {
      if (size < 16) throw new Error('повреждённый WAV-файл: короткий fmt-чанк');
      fmt = {
        format: b.readUInt16LE(bodyStart),
        channels: b.readUInt16LE(bodyStart + 2),
        rate: b.readUInt32LE(bodyStart + 4),
        bits: b.readUInt16LE(bodyStart + 14),
      };
    }
    if (id === 'data') data = b.subarray(bodyStart, bodyEnd);
    off = bodyEnd + (size % 2);
  }
  if (!fmt || !data) throw new Error('в WAV нет fmt/data');
  if ((fmt.format !== 1 && fmt.format !== 0xfffe) || fmt.bits !== 16) throw new Error('нужен PCM 16-bit WAV');
  if (fmt.channels < 1 || fmt.rate < 1) throw new Error('некорректный формат WAV');

  const frames = Math.floor(data.length / (2 * fmt.channels));
  if (frames < 1) throw new Error('в WAV нет аудиосэмплов');
  const mono = new Float32Array(frames);
  for (let i = 0; i < frames; i++) {
    let sum = 0;
    for (let c = 0; c < fmt.channels; c++) {
      const idx = (i * fmt.channels + c) * 2;
      sum += data.readInt16LE(idx) / 32768;
    }
    mono[i] = sum / fmt.channels;
  }
  if (fmt.rate === 16000) return mono;

  const outLen = Math.max(1, Math.floor((frames * 16000) / fmt.rate));
  const out = new Float32Array(outLen);
  for (let i = 0; i < outLen; i++) {
    const pos = (i * fmt.rate) / 16000;
    const i0 = Math.min(frames - 1, Math.floor(pos));
    const i1 = Math.min(frames - 1, i0 + 1);
    const frac = pos - i0;
    out[i] = mono[i0] * (1 - frac) + mono[i1] * frac;
  }
  return out;
}

function waitForText(timeoutMs, errorMessage) {
  return new Promise((resolve, reject) => {
    const waiter = {
      resolve: (text, asrText) => {
        clearTimeout(timer);
        if (pendingResult === waiter) pendingResult = null;
        resolve({ text, asrText: asrText || '' });
      },
      cancel: () => {
        clearTimeout(timer);
        if (pendingResult === waiter) pendingResult = null;
      },
    };
    const timer = setTimeout(() => {
      if (pendingResult === waiter) pendingResult = null;
      reject(new Error(errorMessage));
    }, timeoutMs);
    pendingResult = waiter;
  });
}

function cancelPending() {
  if (pendingResult && pendingResult.cancel) pendingResult.cancel();
  pendingResult = null;
}

function requireRuntime() {
  if (!runtime) throw new Error('движок не загружен');
  return runtime;
}

async function transcribe(filePath) {
  const samples = readWavSamples(filePath);
  lastAsrText = '';
  const durationMs = (samples.length / 16000) * 1000;
  const timeoutMs = llmActive
    ? Math.max(600000, Math.ceil(durationMs * 3) + 120000)
    : Math.max(120000, Math.ceil(durationMs * 2) + 120000);
  const promise = waitForText(timeoutMs, 'таймаут распознавания');
  try {
    requireRuntime().startRecording();
    const chunk = 4096;
    for (let i = 0; i < samples.length; i += chunk) {
      runtime.pushAudio(samples.subarray(i, Math.min(i + chunk, samples.length)));
      await new Promise((r) => setTimeout(r, 5));
    }
    runtime.stopRecording();
  } catch (error) {
    cancelPending();
    try { runtime.stopRecording(); } catch {}
    throw error;
  }
  return promise;
}

async function processText(text) {
  if (!llmActive) throw new Error('локальная LLM выключена');
  lastAsrText = '';
  requireRuntime();
  const promise = waitForText(600000, 'таймаут обработки текста');
  try {
    runtime.process(text);
  } catch (error) {
    cancelPending();
    throw error;
  }
  return promise;
}

async function handle(command, id) {
  if (command.cmd === 'ping') return { type: 'pong', id };
  if (command.cmd === 'set_idle') {
    const seconds = Math.max(1, Math.floor(Number(command.seconds) || IDLE_UNLOAD_SEC));
    IDLE_UNLOAD_SEC = seconds;
    cancelIdle();
    scheduleIdle();
    return { type: 'idle_set', id, seconds: IDLE_UNLOAD_SEC };
  }
  if (command.cmd === 'set_llm') {
    try {
      const rt = requireRuntime();
      const requestedModel = command.model === 'giga3b' ? 'giga3b' : command.model === 'giga600m' ? 'giga600m' : llmModel;
      const items = command.enabled ? llmFeatureItems(requestedModel) : ['llm_off'];
      await rt.setFeatures(items);
      llmModel = requestedModel;
      llmActive = Boolean(command.enabled);
      return {
        type: 'llm_set', id, ok: true, enabled: llmActive,
        llm_model: llmActive ? llmModel : null, features: rt.features(),
      };
    } catch (error) {
      return { type: 'llm_set', id, ok: false, error: error.message };
    }
  }
  if (command.cmd === 'transcribe') {
    try {
      requireRuntime();
      const result = await transcribe(command.wav);
      return { type: 'result', id, ok: true, text: result.text, asrText: result.asrText };
    } catch (error) {
      return { type: 'result', id, ok: false, error: error.message };
    }
  }
  if (command.cmd === 'process') {
    try {
      requireRuntime();
      const result = await processText(String(command.text || ''));
      return { type: 'result', id, ok: true, text: result.text, asrText: result.asrText };
    } catch (error) {
      return { type: 'result', id, ok: false, error: error.message };
    }
  }
  if (command.cmd === 'close') {
    cancelIdle();
    try {
      if (runtime) {
        await Promise.race([
          runtime.close(),
          new Promise((resolve) => setTimeout(resolve, 3000)),
        ]);
      }
    } catch {}
    runtime = null;
    send({ type: 'closed', id });
    setTimeout(() => process.exit(0), 100);
    return null;
  }
  return { type: 'error', id, error: 'неизвестная команда' };
}

async function processLine(line) {
  if (!line.trim()) return;
  // Любая команда — активность: не даём таймеру выгрузить модель посреди работы.
  cancelIdle();
  let command;
  try {
    command = JSON.parse(line);
  } catch {
    send({ type: 'error', error: 'плохой JSON' });
    scheduleIdle();
    return;
  }
  if (!command || typeof command !== 'object' || Array.isArray(command)) {
    send({ type: 'error', error: 'команда должна быть JSON-объектом' });
    scheduleIdle();
    return;
  }
  try {
    const answer = await handle(command, command.id);
    if (answer) send(answer);
  } catch (error) {
    send({ type: 'error', id: command.id, error: error.message });
  } finally {
    if (command.cmd !== 'close') scheduleIdle();
  }
}

async function main() {
  const addon = require(ADDON_PATH);
  process.stderr.write('engine: загружаю модель...\n');
  runtime = await addon.open({
    modelRoot: MODEL_ROOT,
    features: ['llm_off'],
    onAsrText: (text) => {
      lastAsrText = String(text ?? '');
    },
    onText: (text) => {
      if (pendingResult) {
        const p = pendingResult;
        pendingResult = null;
        p.resolve(text, lastAsrText);
      }
    },
  });

  const llmRequested = process.env.TYPE_LLM_ENABLED === '1';
  let llmError = null;
  if (llmRequested) {
    try {
      await runtime.setFeatures(llmFeatureItems(llmModel));
      llmActive = true;
    } catch (error) {
      llmActive = false;
      llmError = error && error.message ? error.message : String(error);
    }
  }
  send({
    type: 'ready',
    pid: process.pid,
    features: runtime.features(),
    llm: llmActive,
    llm_model: llmActive ? llmModel : null,
    llm_error: llmError,
  });
  scheduleIdle();

  const rl = readline.createInterface({ input: process.stdin, crlfDelay: Infinity });
  let commandQueue = Promise.resolve();
  rl.on('line', (line) => {
    // Команды выполняются строго по одной: pendingResult и нативный runtime — общие.
    commandQueue = commandQueue.then(() => processLine(line)).catch((error) => {
      send({ type: 'error', error: error && error.message ? error.message : String(error) });
    });
  });
  rl.on('close', async () => {
    cancelIdle();
    try {
      if (runtime) {
        await Promise.race([
          runtime.close(),
          new Promise((resolve) => setTimeout(resolve, 3000)),
        ]);
      }
    } catch {}
    process.exit(0);
  });
}

if (require.main === module) {
  main().catch((error) => {
    process.stderr.write('engine: ' + (error && error.stack ? error.stack : error) + '\n');
    process.exit(1);
  });
}

module.exports = { resolveAddonPath, llmFeatureItems, readWavSamples };
