import { afterEach, beforeEach, expect, test } from 'bun:test';
import { createHash } from 'node:crypto';
import { mkdirSync, mkdtempSync, readdirSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join, resolve } from 'node:path';

const REPO_ROOT = resolve(import.meta.dir, '..', '..');
const GEN_SCRIPT = join('tools', 'fixture', 'generate.ts');
const DECODER = new TextDecoder();
const SAMPLE_RATE = 48000;

type CueWindow = readonly [startSec: number, endSec: number];

function runSync(cmd: string[]) {
  const res = Bun.spawnSync(cmd, { cwd: REPO_ROOT, stdin: 'ignore', stdout: 'pipe', stderr: 'pipe' });
  return { code: res.exitCode, stdout: res.stdout, stderr: DECODER.decode(res.stderr) };
}

function runCli(args: string[]) {
  const res = runSync([process.execPath, GEN_SCRIPT, ...args]);
  return { code: res.code, stdout: DECODER.decode(res.stdout), stderr: res.stderr };
}

function rms(pcm: Float32Array, [startSec, endSec]: CueWindow): number {
  let sum = 0;
  const start = Math.floor(startSec * SAMPLE_RATE);
  const end = Math.min(pcm.length, Math.floor(endSec * SAMPLE_RATE));
  for (let i = start; i < end; i += 1) sum += (pcm[i] ?? 0) ** 2;
  return end > start ? Math.sqrt(sum / (end - start)) : 0;
}

function verifyProbeStreams(ffprobe: string, mediaPath: string): void {
  const res = runSync([ffprobe, '-v', 'error', '-show_format', '-show_streams', '-print_format', 'json', mediaPath]);
  expect(res.code).toBe(0);
  const meta = JSON.parse(DECODER.decode(res.stdout)) as {
    format: { format_name: string; nb_streams: number; duration: string };
    streams: Array<Record<string, unknown>>;
  };
  expect(meta.format.format_name).toContain('mp4');
  expect(meta.format.nb_streams).toBe(2);
  expect(Number(meta.format.duration)).toBeGreaterThanOrEqual(2.95);
  expect(Number(meta.format.duration)).toBeLessThanOrEqual(3.05);

  const video = meta.streams.find((s) => s.codec_type === 'video');
  const audio = meta.streams.find((s) => s.codec_type === 'audio');
  expect(video?.codec_name).toBe('h264');
  expect(video?.pix_fmt).toBe('yuv420p');
  expect(video?.width).toBe(320);
  expect(video?.height).toBe(240);
  expect(video?.r_frame_rate).toBe('30/1');
  expect(Number(video?.nb_frames)).toBe(90);
  expect(audio?.codec_name).toBe('aac');
  expect(Number(audio?.sample_rate)).toBe(SAMPLE_RATE);
  expect(audio?.channels).toBe(2);
}

function verifyKeyframes(ffprobe: string, mediaPath: string): void {
  const res = runSync([
    ffprobe, '-v', 'error', '-select_streams', 'v:0',
    '-show_entries', 'packet=pts_time,flags', '-print_format', 'json', mediaPath,
  ]);
  expect(res.code).toBe(0);
  const { packets } = JSON.parse(DECODER.decode(res.stdout)) as {
    packets: Array<{ pts_time: string; flags: string }>;
  };
  expect(packets).toHaveLength(90);
  expect(packets.filter((p) => p.flags.startsWith('K')).map((p) => Number(p.pts_time))).toEqual([0, 1, 2]);
}

function verifyCueColors(ffmpeg: string, mediaPath: string): void {
  const cues: ReadonlyArray<readonly [seekSec: number, dominantChannel: 0 | 1 | 2]> = [
    [0.5, 0],
    [1.5, 1],
    [2.5, 2],
  ];
  for (const [seekSec, dominant] of cues) {
    const frame = runSync([
      ffmpeg, '-nostdin', '-v', 'error', '-ss', String(seekSec), '-i', mediaPath,
      '-frames:v', '1', '-f', 'rawvideo', '-pix_fmt', 'rgb24', 'pipe:1',
    ]);
    expect(frame.code).toBe(0);
    expect(frame.stdout.byteLength).toBe(320 * 240 * 3);
    const mid = (120 * 320 + 160) * 3;
    for (const ch of [0, 1, 2] as const) {
      const value = frame.stdout[mid + ch] ?? -1;
      if (ch === dominant) expect(value).toBeGreaterThanOrEqual(220);
      else expect(value).toBeLessThanOrEqual(30);
    }
  }
}

function verifyCueAudio(ffmpeg: string, mediaPath: string): void {
  const pcmRes = runSync([
    ffmpeg, '-nostdin', '-v', 'error', '-i', mediaPath, '-f', 'f32le', '-ac', '1', '-ar', String(SAMPLE_RATE), 'pipe:1',
  ]);
  expect(pcmRes.code).toBe(0);
  const aligned = pcmRes.stdout.byteLength - (pcmRes.stdout.byteLength % 4);
  const pcm = new Float32Array(pcmRes.stdout.buffer, pcmRes.stdout.byteOffset, aligned / 4);
  for (const start of [0, 1, 2]) {
    expect(rms(pcm, [start + 0.02, start + 0.18])).toBeGreaterThan(0.15);
    expect(rms(pcm, [start + 0.35, start + 0.85])).toBeLessThan(0.01);
  }
}

const ffmpegBin = Bun.which('ffmpeg');
const ffprobeBin = Bun.which('ffprobe');
if (!ffmpegBin || !ffprobeBin) throw new Error('ffmpeg and ffprobe must be available on PATH.');
const ffmpeg: string = ffmpegBin;
const ffprobe: string = ffprobeBin;

let workDir = '';

beforeEach(() => {
  workDir = mkdtempSync(join(tmpdir(), 'kybg-fixture-test-'));
});

afterEach(() => {
  if (workDir) rmSync(workDir, { recursive: true, force: true });
});

test('validates CLI arguments, refuses overwrite, and leaves no partial temp files', () => {
  const help = runCli(['--help']);
  expect(help.code).toBe(0);
  expect(help.stdout).toContain('Usage: bun tools/fixture/generate.ts OUTPUT.mp4');
  expect(runCli([]).code).not.toBe(0);
  expect(runCli(['--unknown']).code).not.toBe(0);

  const existing = join(workDir, 'existing.mp4');
  const sentinel = new Uint8Array([1, 2, 3, 4]);
  writeFileSync(existing, sentinel);
  const overwrite = runCli([existing]);
  expect(overwrite.code).not.toBe(0);
  expect(overwrite.stderr).toContain('Refusing to overwrite');
  expect(new Uint8Array(readFileSync(existing))).toEqual(sentinel);

  const subdir = join(workDir, 'dir');
  mkdirSync(subdir);
  expect(runCli([subdir]).code).not.toBe(0);
  expect(runCli([join(workDir, 'missing', 'out.mp4')]).code).not.toBe(0);
  expect(readdirSync(workDir).sort()).toEqual(['dir', 'existing.mp4']);
});

test('generates deterministic H.264/yuv420p MP4 verified by ffprobe and ffmpeg seek', () => {
  const pathA = join(workDir, 'a.mp4');
  const pathB = join(workDir, 'b.mp4');
  expect(runCli([pathA]).code).toBe(0);
  expect(runCli([pathB]).code).toBe(0);
  expect(readdirSync(workDir).sort()).toEqual(['a.mp4', 'b.mp4']);

  const shaA = createHash('sha256').update(readFileSync(pathA)).digest('hex');
  const shaB = createHash('sha256').update(readFileSync(pathB)).digest('hex');
  expect(shaA).toBe(shaB);

  verifyProbeStreams(ffprobe, pathA);
  verifyKeyframes(ffprobe, pathA);
  verifyCueColors(ffmpeg, pathA);
  verifyCueAudio(ffmpeg, pathA);
});
