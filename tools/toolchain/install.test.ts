import { afterEach, expect, test } from 'bun:test';
import { existsSync, lstatSync, mkdirSync, mkdtempSync, readdirSync, readFileSync, rmSync, symlinkSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { dirname, join } from 'node:path';
import {
  TOOL_MANIFEST,
  bootstrapToolchain,
  resolvePlatform,
  resolveTarExecutable,
  runCli,
  sanitizeErrorDetail,
  sha256Hex,
  type BootstrapOptions,
  type ToolSpec,
} from './install.ts';

const tempDirs: string[] = [];
const TEXT_ENCODER = new TextEncoder();

function newTempDir(prefix = 'tc-test-'): string {
  const dir = mkdtempSync(join(tmpdir(), prefix));
  tempDirs.push(dir);
  return dir;
}

afterEach(() => {
  while (tempDirs.length > 0) {
    rmSync(tempDirs.pop()!, { recursive: true, force: true });
  }
});

function buildTarGz(entries: Record<string, string>): Uint8Array {
  const workDir = newTempDir('tc-tgz-');
  const srcDir = join(workDir, 'src');
  for (const [rel, body] of Object.entries(entries)) {
    const full = join(srcDir, rel);
    mkdirSync(dirname(full), { recursive: true });
    writeFileSync(full, body);
  }
  const tarBin = resolveTarExecutable(process.platform);
  const res = Bun.spawnSync([tarBin, '-czf', 'out.tar.gz', '-C', 'src', ...Object.keys(entries)], {
    cwd: workDir,
    stdin: 'ignore',
    stdout: 'pipe',
    stderr: 'pipe',
  });
  if (res.exitCode !== 0) throw new Error('Failed to create test tar.gz');
  return new Uint8Array(readFileSync(join(workDir, 'out.tar.gz')));
}

function makeFixtureSpec(payload: string): { archiveBytes: Uint8Array; spec: ToolSpec } {
  const exeName = process.platform === 'win32' ? 'my-tool.exe' : 'my-tool';
  const member = `pkg/${exeName}`;
  const archiveBytes = buildTarGz({ 'pkg/README.md': 'ignored', [member]: payload });
  return {
    archiveBytes,
    spec: {
      name: 'my-tool',
      version: '1.0.0',
      exeName,
      url: 'https://example.com/my-tool.tar.gz',
      archiveSha256: sha256Hex(archiveBytes),
      member,
      binarySha256: sha256Hex(TEXT_ENCODER.encode(payload)),
    },
  };
}

function makeHarness(payload: string): {
  ws: string;
  binDir: string;
  spec: ToolSpec;
  opts: BootstrapOptions;
  getFetches: () => number;
} {
  const { archiveBytes, spec } = makeFixtureSpec(payload);
  const ws = newTempDir('tc-ws-');
  let fetches = 0;
  const opts: BootstrapOptions = {
    cwd: ws,
    binDir: join('.tools', 'bin'),
    platform: (process.platform === 'win32' ? 'win32' : 'linux') as NodeJS.Platform,
    arch: 'x64',
    verifyHost: false,
    specs: [spec],
    fetcher: async (): Promise<Response> => {
      fetches += 1;
      return new Response(Uint8Array.from(archiveBytes), { status: 200 });
    },
  };
  return { ws, binDir: join(ws, '.tools', 'bin'), spec, opts, getFetches: () => fetches };
}

test('pins valid linux/win32 specs, supports --help, and sanitizes machine paths', async () => {
  expect(resolvePlatform('linux', 'x64')).toBe('linux-x64');
  expect(resolvePlatform('win32', 'x64')).toBe('win32-x64');
  expect(() => resolvePlatform('darwin', 'arm64')).toThrow(/Unsupported platform/);
  expect(TOOL_MANIFEST['linux-x64'].map((t) => t.name)).toEqual(['golangci-lint', 'cargo-nextest', 'deslop-please']);
  expect(TOOL_MANIFEST['win32-x64'].map((t) => t.name)).toEqual(['golangci-lint', 'cargo-nextest']);
  for (const spec of [...TOOL_MANIFEST['linux-x64'], ...TOOL_MANIFEST['win32-x64']]) {
    expect(spec.url.startsWith('https://')).toBe(true);
    expect(spec.archiveSha256).toMatch(/^[0-9a-f]{64}$/);
    expect(spec.binarySha256).toMatch(/^[0-9a-f]{64}$/);
  }
  const sampleWin = ['C:', 'Runner', 'work', 'repo', 'bin'].join('\\');
  const sampleUnix = ['', 'tmp', 'runner', 'work', 'bin'].join('/');
  expect(sanitizeErrorDetail(new Error(`failed at ${sampleWin}`))).toBe('failed at <path>');
  expect(sanitizeErrorDetail(new Error(`failed at ${sampleUnix}`))).toBe('failed at <path>');
  expect(await runCli(['--help'])).toBe(0);
  expect(await runCli(['--bogus'])).toBe(1);
});

test('installs named member via portable relative path and skips valid cache', async () => {
  const payload = '#!/bin/sh\necho ok\n';
  const { binDir, spec, opts, getFetches } = makeHarness(payload);

  const first = await bootstrapToolchain(opts);
  expect(getFetches()).toBe(1);
  expect(first[0]?.status).toBe('installed');
  expect(readdirSync(binDir)).toEqual([spec.exeName]);
  expect(readFileSync(join(binDir, spec.exeName), 'utf8')).toBe(payload);

  const second = await bootstrapToolchain(opts);
  expect(getFetches()).toBe(1);
  expect(second[0]?.status).toBe('up-to-date');
});

test('replaces tampered binary or POSIX symlink and fails closed on hash mismatch', async () => {
  const payload = '#!/bin/sh\necho ok\n';
  const { binDir, spec, opts, getFetches } = makeHarness(payload);
  await bootstrapToolchain(opts);

  writeFileSync(join(binDir, spec.exeName), 'tampered');
  const repaired = await bootstrapToolchain(opts);
  expect(getFetches()).toBe(2);
  expect(repaired[0]?.status).toBe('installed');

  if (process.platform !== 'win32') {
    rmSync(join(binDir, spec.exeName));
    symlinkSync('../nonexistent-target', join(binDir, spec.exeName));
    const replaced = await bootstrapToolchain(opts);
    expect(getFetches()).toBe(3);
    expect(replaced[0]?.status).toBe('installed');
    expect(lstatSync(join(binDir, spec.exeName)).isSymbolicLink()).toBe(false);
  }

  const failWs = newTempDir('tc-fail-');
  await expect(
    bootstrapToolchain({
      ...opts,
      cwd: failWs,
      fetcher: async () => new Response(TEXT_ENCODER.encode('bad'), { status: 200 }),
    }),
  ).rejects.toThrow(/Archive SHA-256 mismatch/);
  expect(existsSync(join(failWs, '.tools', 'bin', spec.exeName))).toBe(false);
});
