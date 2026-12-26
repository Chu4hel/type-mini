'use strict';

// Автотесты вспомогательных функций engine.cjs (запуск: node --test tests/engine.test.cjs).
const assert = require('node:assert/strict');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const test = require('node:test');

const engine = require('../src/typemini/engine/engine.cjs');

function writeWav(filePath, samples, options = {}) {
  const rate = options.rate || 16000;
  const channels = options.channels || 1;
  const bits = options.bits === undefined ? 16 : options.bits;
  const bytesPerSample = bits / 8;
  const data = Buffer.alloc(samples.length * bytesPerSample);
  samples.forEach((value, index) => {
    if (bits === 16) {
      data.writeInt16LE(Math.max(-32768, Math.min(32767, Math.round(value * 32767))), index * 2);
    } else if (bits === 8) {
      data.writeUInt8(Math.max(0, Math.min(255, Math.round(value * 127 + 128))), index);
    } else {
      data.writeUInt16LE(0, index * 2);
    }
  });
  const header = Buffer.alloc(44);
  header.write('RIFF', 0);
  header.writeUInt32LE(36 + data.length, 4);
  header.write('WAVE', 8);
  header.write('fmt ', 12);
  header.writeUInt32LE(16, 16);
  header.writeUInt16LE(1, 20);
  header.writeUInt16LE(channels, 22);
  header.writeUInt32LE(rate, 24);
  header.writeUInt32LE(rate * channels * bytesPerSample, 28);
  header.writeUInt16LE(channels * bytesPerSample, 32);
  header.writeUInt16LE(bits, 34);
  header.write('data', 36);
  header.writeUInt32LE(data.length, 40);
  fs.writeFileSync(filePath, Buffer.concat([header, data]));
}

function tempDir() {
  return fs.mkdtempSync(path.join(os.tmpdir(), 'typemini-engine-'));
}

test('llmFeatureItems maps models to feature lists', () => {
  assert.deepEqual(engine.llmFeatureItems('giga3b'), []);
  assert.deepEqual(engine.llmFeatureItems('giga600m'), ['llm_small']);
  assert.deepEqual(engine.llmFeatureItems('anything'), ['llm_small']);
});

test('resolveAddonPath prefers an existing GIGATYPE_ADDON', () => {
  const dir = tempDir();
  const fake = path.join(dir, 'gigatype_runtime.node');
  fs.writeFileSync(fake, '');
  const previous = process.env.GIGATYPE_ADDON;
  try {
    process.env.GIGATYPE_ADDON = fake;
    assert.equal(engine.resolveAddonPath(), fake);
    process.env.GIGATYPE_ADDON = path.join(dir, 'missing.node');
    const fallback = engine.resolveAddonPath();
    assert.equal(typeof fallback, 'string');
    assert.ok(fallback.endsWith('gigatype_runtime.node'));
  } finally {
    if (previous === undefined) delete process.env.GIGATYPE_ADDON;
    else process.env.GIGATYPE_ADDON = previous;
    fs.rmSync(dir, { recursive: true, force: true });
  }
});

test('readWavSamples reads mono PCM16 at 16 kHz', () => {
  const dir = tempDir();
  const file = path.join(dir, 'mono.wav');
  writeWav(file, new Array(320).fill(0.5));
  const samples = engine.readWavSamples(file);
  assert.equal(samples.length, 320);
  assert.ok(Math.abs(samples[0] - 0.5) < 0.001);
  assert.ok(Math.abs(samples[319] - 0.5) < 0.001);
  fs.rmSync(dir, { recursive: true, force: true });
});

test('readWavSamples averages stereo channels', () => {
  const dir = tempDir();
  const file = path.join(dir, 'stereo.wav');
  const interleaved = [];
  for (let i = 0; i < 160; i++) {
    interleaved.push(0.5, -0.5);
  }
  writeWav(file, interleaved, { channels: 2 });
  const samples = engine.readWavSamples(file);
  assert.equal(samples.length, 160);
  assert.ok(Math.abs(samples[0]) < 0.001);
  fs.rmSync(dir, { recursive: true, force: true });
});

test('readWavSamples resamples 8 kHz audio to 16 kHz', () => {
  const dir = tempDir();
  const file = path.join(dir, '8k.wav');
  const values = [];
  for (let i = 0; i < 160; i++) {
    values.push(0.25 * Math.sin((2 * Math.PI * 440 * i) / 8000));
  }
  writeWav(file, values, { rate: 8000 });
  const samples = engine.readWavSamples(file);
  assert.equal(samples.length, 320);
  assert.ok(Math.abs(samples[10]) > 0.01);
  fs.rmSync(dir, { recursive: true, force: true });
});

test('readWavSamples rejects invalid WAV files', () => {
  const dir = tempDir();
  try {
    const notWav = path.join(dir, 'bad.wav');
    fs.writeFileSync(notWav, 'not a wav');
    assert.throws(() => engine.readWavSamples(notWav), /не WAV-файл/);

    const eightBit = path.join(dir, '8bit.wav');
    writeWav(eightBit, new Array(160).fill(0.5), { bits: 8 });
    assert.throws(() => engine.readWavSamples(eightBit), /нужен PCM 16-bit WAV/);

    // WAV только с fmt-чанком и без data.
    const noData = path.join(dir, 'nodata.wav');
    const header = Buffer.alloc(36);
    header.write('RIFF', 0);
    header.writeUInt32LE(28, 4);
    header.write('WAVE', 8);
    header.write('fmt ', 12);
    header.writeUInt32LE(16, 16);
    header.writeUInt16LE(1, 20);
    header.writeUInt16LE(1, 22);
    header.writeUInt32LE(16000, 24);
    header.writeUInt32LE(32000, 28);
    header.writeUInt16LE(2, 32);
    header.writeUInt16LE(16, 34);
    fs.writeFileSync(noData, header);
    assert.throws(() => engine.readWavSamples(noData), /в WAV нет fmt\/data/);
  } finally {
    fs.rmSync(dir, { recursive: true, force: true });
  }
});
