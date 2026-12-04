import { afterEach, beforeEach, describe, expect, test } from 'bun:test';
import { createHash } from 'node:crypto';
import { mkdirSync, mkdtempSync, readdirSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join, resolve } from 'node:path';

const REPO_ROOT = resolve(import.meta.dir, '..', '..');
const GEN_SCRIPT = join('tools', 'fixture', 'generate.ts');
const DECODER = new TextDecoder();

function runSync(cmd: string[]) {
  const res = Bun.spawnSync(cmd, { cwd: REPO_ROOT, stdin: 'ignore', stdout: 'pipe', stderr: 'pipe' });
  return { code: res.exitCode, stdout: res.stdout, stderr: DECODER.decode(res.stderr) };
}

function runCli(args: string[]) {
  const res = runSync([process.execPath, GEN_SCRIPT, ...args]);
  return { code: res.code, stdout: DECODER.decode(res.stdout), stderr: res.stderr };
}

function rms(pcm: Float32Array, startSec: number, endSec: number, rate: number): number {
  let sum = 0;
  const start = Math.floor(startSec * rate);
  const end = Math.min(pcm.length, Math.floor(endSec * rate));
  for (let i = start; i < end; i += 1) sum += (pcm[i] ?? 0) ** 2;
  return end > start ? Math.sqrt(sum / (end - start)) : 0;
}

describe('synthetic recording fixture', () => {
  const ffmpeg = Bun.which('ffmpeg');
  const ffprobe = Bun.which('ffprobe');
  if (!ffmpeg || !ffprobe) throw new Error('ffmpeg and ffprobe must be available on PATH.');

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

    const metaRes = runSync([ffprobe, '-v', 'error', '-show_format', '-show_streams', '-print_format', 'json', pathA]);
    expect(metaRes.code).toBe(0);
    const meta = JSON.parse(DECODER.decode(metaRes.stdout)) as {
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
    expect(Number(audio?.sample_rate)).toBe(48000);
    expect(audio?.channels).toBe(2);

    const pktRes = runSync([
      ffprobe, '-v', 'error', '-select_streams', 'v:0',
      '-show_entries', 'packet=pts_time,flags', '-print_format', 'json', pathA,
    ]);
    expect(pktRes.code).toBe(0);
    const packets = (JSON.parse(DECODER.decode(pktRes.stdout)) as { packets: Array<{ pts_time: string; flags: string }> }).packets;
    expect(packets).toHaveLength(90);
    expect(packets.filter((p) => p.flags.startsWith('K')).map((p) => Number(p.pts_time))).toEqual([0, 1, 2]);

    const cues: Array<[number, (r: number, g: number, b: number) => void]> = [
      [0.5, (r, g, b) => { expect(r).toBeGreaterThanOrEqual(220); expect(g).toBeLessThanOrEqual(30); expect(b).toBeLessThanOrEqual(30); }],
      [1.5, (r, g, b) => { expect(g).toBeGreaterThanOrEqual(220); expect(r).toBeLessThanOrEqual(30); expect(b).toBeLessThanOrEqual(30); }],
      [2.5, (r, g, b) => { expect(b).toBeGreaterThanOrEqual(220); expect(r).toBeLessThanOrEqual(30); expect(g).toBeLessThanOrEqual(30); }],
    ];
    for (const [seekSec, checkRgb] of cues) {
      const frame = runSync([
        ffmpeg, '-nostdin', '-v', 'error', '-ss', String(seekSec), '-i', pathA,
        '-frames:v', '1', '-f', 'rawvideo', '-pix_fmt', 'rgb24', 'pipe:1',
      ]);
      expect(frame.code).toBe(0);
      expect(frame.stdout.byteLength).toBe(320 * 240 * 3);
      const mid = (120 * 320 + 160) * 3;
      checkRgb(frame.stdout[mid] ?? -1, frame.stdout[mid + 1] ?? -1, frame.stdout[mid + 2] ?? -1);
    }

    const pcmRes = runSync([
      ffmpeg, '-nostdin', '-v', 'error', '-i', pathA, '-f', 'f32le', '-ac', '1', '-ar', '48000', 'pipe:1',
    ]);
    expect(pcmRes.code).toBe(0);
    const aligned = pcmRes.stdout.byteLength - (pcmRes.stdout.byteLength % 4);
    const pcm = new Float32Array(pcmRes.stdout.buffer, pcmRes.stdout.byteOffset, aligned / 4);
    for (const start of [0, 1, 2]) {
      expect(rms(pcm, start + 0.02, start + 0.18, 48000)).toBeGreaterThan(0.15);
      expect(rms(pcm, start + 0.35, start + 0.85, 48000)).toBeLessThan(0.01);
    }
  });
});
