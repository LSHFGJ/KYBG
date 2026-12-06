#!/usr/bin/env bun
import { realpath } from "node:fs/promises";
// Synthetic acceptance: 160 ms white and 700 Hz pulses every second.
// Signed offsets are audio minus video, without calibration or offset fitting.
const ffmpeg = process.env.FFMPEG || "ffmpeg";
const ffprobe = process.env.FFPROBE || "ffprobe";
const rate = 48000;
const frameBytes = 16 * 16;
const step = 480;
const maxOffset = 0.1;
const minTone = 0.004;
const maxLeak = 0.003;
const spectrumSize = 1920;
const lineProminence = 1.5;
// ST 2084 maps 40 nits (half the 80-nit stimulus white) to 0.4193.
// Gray output is full-range; require at least half the samples above it.
const pqBrightCode = Math.ceil(0.419284 * 255);
const pqBrightFraction = 0.5;
type Frame = { best_effort_timestamp_time: string; nb_samples?: number };
type Point = { time: number; active: boolean };
type Pulse = { start: number; end: number };

async function run(exe: string, args: string[]): Promise<Uint8Array> {
  const proc = Bun.spawn([exe, ...args], { stdout: "pipe", stderr: "pipe" });
  const [out, err, code] = await Promise.all([
    new Response(proc.stdout).arrayBuffer(), new Response(proc.stderr).text(), proc.exited,
  ]);
  if (code !== 0) throw new Error(`${exe} failed (${code}): ${err.trim().slice(-400)}`);
  return new Uint8Array(out);
}

async function probe(path: string, stream?: string): Promise<any> {
  const args = stream
    ? ["-select_streams", stream, "-show_frames", "-show_entries", "frame=best_effort_timestamp_time,nb_samples"]
    : ["-show_streams", "-show_format"];
  return JSON.parse(new TextDecoder().decode(await run(ffprobe, [
    "-v", "error", ...args, "-of", "json", path,
  ])));
}

function pulses(points: Point[], end: number): Pulse[] {
  const result: Pulse[] = [];
  let start: number | undefined;
  for (const p of points) {
    if (p.active && start === undefined) start = p.time;
    if (!p.active && start !== undefined) {
      result.push({ start, end: p.time });
      start = undefined;
    }
  }
  if (start !== undefined) result.push({ start, end });
  return result;
}

function complete(items: Pulse[], begin: number, end: number): Pulse[] {
  return items.filter(p => p.start > begin + 0.02 && p.end < end - 0.02);
}

function pairPulses(flashes: Pulse[], tones: Pulse[], bounds: [number, number]): [Pulse[], Pulse[]] {
  const [begin, end] = bounds;
  const used = new Set<number>();
  const pairedVideo: Pulse[] = [], pairedAudio: Pulse[] = [];
  const interior = (p: Pulse) => p.start > begin + 0.32 && p.end < end - 0.32;
  for (const flash of flashes) {
    const index = tones.findIndex((tone, i) => !used.has(i) && Math.abs(tone.start - flash.start) < 0.45);
    if (index < 0) {
      if (interior(flash)) throw new Error(`video pulse at ${flash.start.toFixed(3)}s has no audio match`);
      continue;
    }
    used.add(index);
    pairedVideo.push(flash);
    pairedAudio.push(tones[index]);
  }
  if (tones.some((tone, i) => !used.has(i) && interior(tone))) throw new Error("audio pulse has no video match");
  return [pairedVideo, pairedAudio];
}

function checkPulses(items: Pulse[], label: string): void {
  if (items.length < 3) throw new Error(`${label}: fewer than 3 complete pulses`);
  for (let i = 0; i < items.length; i++) {
    const duration = items[i].end - items[i].start;
    if (duration < 0.07 || duration > 0.27) throw new Error(`${label}: pulse duration ${duration.toFixed(3)}s`);
    if (i && (items[i].start - items[i - 1].start < 0.75 || items[i].start - items[i - 1].start > 1.25)) {
      throw new Error(`${label}: pulse gap ${(items[i].start - items[i - 1].start).toFixed(3)}s`);
    }
  }
}

function videoPoints(raw: Uint8Array, frames: Frame[], color: string): Point[] {
  if (raw.length !== frames.length * frameBytes) throw new Error("video frames do not match decoded timestamps");
  return frames.map((f, i) => {
    let sum = 0, bright = 0;
    for (let j = 0; j < frameBytes; j++) {
      const value = raw[i * frameBytes + j];
      sum += value;
      if (value >= pqBrightCode) bright++;
    }
    const active = color === "HDR10" ? bright / frameBytes >= pqBrightFraction : sum / frameBytes > 190;
    return { time: Number(f.best_effort_timestamp_time), active };
  });
}

function amplitude(samples: DataView, offset: number, frequency: number): number {
  let real = 0, imaginary = 0;
  for (let i = 0; i < step; i++) {
    const value = samples.getFloat32((offset + i) * 4, true);
    const phase = 2 * Math.PI * frequency * i / rate;
    real += value * Math.cos(phase);
    imaginary += value * Math.sin(phase);
  }
  return 2 * Math.hypot(real, imaginary) / step;
}

function audioPoints(raw: Uint8Array, frames: Frame[]): Point[] {
  const samples = new DataView(raw.buffer, raw.byteOffset, raw.byteLength);
  const points: Point[] = [];
  let cursor = 0, index = 0;
  for (const frame of frames) {
    const length = Number(frame.nb_samples);
    const time = Number(frame.best_effort_timestamp_time);
    if (!Number.isFinite(time) || !Number.isFinite(length)) throw new Error("missing audio timestamps");
    while (index + step <= cursor + length && index + step <= raw.length / 4) {
      if (index < cursor) { index = cursor; continue; }
      const tone = amplitude(samples, index, 700);
      points.push({ time: time + (index - cursor) / rate, active: tone >= minTone });
      index += step;
    }
    cursor += length;
  }
  if (Math.abs(cursor - raw.length / 4) > 1024) throw new Error("audio samples do not match decoded timestamps");
  return points;
}

function spectralWeights(frequency: number): [Float64Array, Float64Array] {
  const realWeights = new Float64Array(spectrumSize);
  const imagWeights = new Float64Array(spectrumSize);
  for (let i = 0; i < spectrumSize; i++) {
    const weight = 0.5 - 0.5 * Math.cos(2 * Math.PI * i / (spectrumSize - 1));
    const phase = 2 * Math.PI * frequency * i / rate;
    realWeights[i] = weight * Math.cos(phase);
    imagWeights[i] = weight * Math.sin(phase);
  }
  return [realWeights, imagWeights];
}

function spectralMagnitude(data: DataView, start: number, weights: [Float64Array, Float64Array]): number {
  let real = 0, imag = 0;
  for (let i = 0; i < spectrumSize; i++) {
    const sample = data.getFloat32((start + i) * 4, true);
    real += sample * weights[0][i];
    imag += sample * weights[1][i];
  }
  return 4 * Math.hypot(real, imag) / (spectrumSize - 1);
}

// Hann windows are 40 ms, stepped by 10 ms. A coherent line is stronger
// than symmetric bins two FFT bins away; hard edges are broadband instead.
function spectrum1300(raw: Uint8Array): number[] {
  const data = new DataView(raw.buffer, raw.byteOffset, raw.byteLength);
  const weights = [1250, 1300, 1350].map(spectralWeights);
  const values: number[] = [];
  for (let start = 0; start + spectrumSize <= raw.length / 4; start += step) {
    const [low, center, high] = weights.map(weight => spectralMagnitude(data, start, weight));
    values.push(center > lineProminence * (low + high) / 2 ? center : 0);
  }
  if (!values.length) throw new Error("audio is too short for spectral analysis");
  return values;
}

function peak(values: number[]): number {
  return values.reduce((max, value) => Math.max(max, value), 0);
}

function longestRun(values: number[], threshold: number): number {
  let current = 0, longest = 0;
  for (const value of values) {
    current = value >= threshold ? current + 1 : 0;
    longest = Math.max(longest, current);
  }
  return longest * step / rate;
}

async function decodeAudio(path: string): Promise<Uint8Array> {
  return run(ffmpeg, ["-v", "error", "-xerror", "-i", path, "-map", "0:a:0", "-ac", "1", "-ar", String(rate), "-f", "f32le", "-"]);
}

async function verifyControl(path: string): Promise<string> {
  const [info, frames, raw] = await Promise.all([probe(path), probe(path, "a:0"), decodeAudio(path)]);
  const audio = info.streams.filter((s: any) => s.codec_type === "audio");
  if (audio.length !== 1 || audio[0].sample_rate !== String(rate)) throw new Error("control needs one 48 kHz audio stream");
  const points = audioPoints(raw, frames.frames);
  validateTimes(points, "control audio", 0.04);
  const values = spectrum1300(raw);
  const active = values.filter(value => value >= minTone).length;
  const duration = values.length * step / rate;
  const sustained = longestRun(values, minTone);
  if (sustained < 2 || active / values.length < 0.8) {
    throw new Error(`control 1300 Hz insufficient: ${duration.toFixed(2)}s, ${(100 * active / values.length).toFixed(1)}% >= ${minTone}, longest=${sustained.toFixed(2)}s`);
  }
  return `duration=${duration.toFixed(2)}s tone1300=${(100 * active / values.length).toFixed(1)}% sustained=${sustained.toFixed(2)}s peak=${peak(values).toFixed(4)}`;
}

function validateTimes(points: Point[], label: string, maxGap: number): void {
  if (!points.length || points.some(p => !Number.isFinite(p.time))) throw new Error(`${label}: missing timestamps`);
  for (let i = 1; i < points.length; i++) {
    const gap = points[i].time - points[i - 1].time;
    if (gap <= 0 || gap > maxGap) throw new Error(`${label}: timestamp gap ${gap.toFixed(3)}s`);
  }
}

function checkColor(video: any, sdr: boolean): string {
  const actual = [video.profile, video.pix_fmt, video.color_range, video.color_space, video.color_transfer, video.color_primaries].join("/");
  const sdrTuple = "Main/yuv420p/tv/bt709/bt709/bt709";
  const hdrTuple = "Main 10/yuv420p10le/tv/bt2020nc/smpte2084/bt2020";
  if (actual !== sdrTuple && (sdr || actual !== hdrTuple)) throw new Error(`unsupported HEVC color tuple: ${actual}`);
  return actual === sdrTuple ? "SDR709" : "HDR10";
}

function checkStreams(info: any, sdr: boolean): string {
  const video = info.streams.filter((s: any) => s.codec_type === "video");
  const audio = info.streams.filter((s: any) => s.codec_type === "audio");
  if (!info.format?.format_name?.split(",").includes("mp4")) throw new Error("not MP4");
  if (video.length !== 1 || video[0].codec_name !== "hevc") throw new Error("expected one HEVC video stream");
  if (audio.length !== 1 || audio[0].codec_name !== "aac" || audio[0].sample_rate !== "48000" || audio[0].channels !== 2) {
    throw new Error("expected one 48 kHz stereo AAC stream");
  }
  return checkColor(video[0], sdr);
}

async function verify(path: string, sdr: boolean): Promise<string> {
  const info = await probe(path);
  const color = checkStreams(info, sdr);
  const [vf, af, vr, ar] = await Promise.all([
    probe(path, "v:0"), probe(path, "a:0"),
    run(ffmpeg, ["-v", "error", "-xerror", "-i", path, "-map", "0:v:0", "-vf", "scale=16:16,format=gray", "-fps_mode", "passthrough", "-f", "rawvideo", "-"]),
    decodeAudio(path),
  ]);
  const vp = videoPoints(vr, vf.frames, color);
  const ap = audioPoints(ar, af.frames);
  const leak = peak(spectrum1300(ar));
  validateTimes(vp, "video", 0.25);
  validateTimes(ap, "audio", 0.04);
  if (leak > maxLeak) throw new Error(`1300 Hz leak ${leak.toFixed(4)} > ${maxLeak}`);
  if (Math.abs(vp[0].time - ap[0].time) > 0.25 || Math.abs(vp.at(-1)!.time - ap.at(-1)!.time) > 0.25) {
    throw new Error("audio and video coverage differs by more than 250 ms");
  }
  const begin = Math.max(vp[0].time, ap[0].time);
  const end = Math.min(vp.at(-1)!.time, ap.at(-1)!.time);
  const [flashes, tones] = pairPulses(complete(pulses(vp, end), begin, end), complete(pulses(ap, end), begin, end), [begin, end]);
  checkPulses(flashes, "video");
  checkPulses(tones, "audio");
  for (const [label, items] of [["video", flashes], ["audio", tones]] as const) {
    if (items[0].start - begin > 1.4 || end - items.at(-1)!.end > 1.4) {
      throw new Error(`${label}: missing pulses near the recording boundary`);
    }
  }
  const offsets = flashes.map((p, i) => tones[i].start - p.start);
  if (offsets.some(o => Math.abs(o) > maxOffset)) throw new Error(`A/V offsets exceed ±${maxOffset}s: ${offsets.map(o => o.toFixed(3)).join(", ")}`);
  return `color=${color} flashes=${flashes.length} offsets_ms=[${offsets.map(o => Math.round(o * 1000)).join(",")}] leak1300=${leak.toFixed(4)}`;
}

const args = process.argv.slice(2);
const sdr = args.includes("--sdr");
const controlIndex = args.indexOf("--control");
const control = controlIndex >= 0 ? args[controlIndex + 1] : undefined;
if (controlIndex >= 0) args.splice(controlIndex, 2);
const paths = args.filter(a => a !== "--sdr");
if (!paths.length || paths.some(a => a.startsWith("--")) || (controlIndex >= 0 && (!control || control.startsWith("--")))) {
  console.error("Usage: bun tools/acceptance/verify.ts [--sdr] [--control control.mp4] <clip.mp4>...");
  process.exit(2);
}
let failed = false;
if (control) {
  try {
    const controlPath = await realpath(control);
    if ((await Promise.all(paths.map(path => realpath(path)))).includes(controlPath)) throw new Error("control must be a different file from each target");
    console.log(`PASS control ${control}: ${await verifyControl(control)}`);
  }
  catch (error) { failed = true; console.error(`FAIL control ${control}: ${error instanceof Error ? error.message : String(error)}`); }
}
for (const path of paths) {
  try { console.log(`PASS ${path}: ${await verify(path, sdr)}`); }
  catch (error) { failed = true; console.error(`FAIL ${path}: ${error instanceof Error ? error.message : String(error)}`); }
}
if (failed) process.exit(1);
