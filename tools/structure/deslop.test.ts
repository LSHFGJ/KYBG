import { afterEach, describe, expect, test } from 'bun:test';
import { chmodSync, mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { delimiter, join, resolve } from 'node:path';
import { DESLOP_ARGS, parseAndValidate } from './deslop.ts';

const CLI = resolve(import.meta.dir, 'deslop.ts');
const REPO_ROOT = resolve(import.meta.dir, '../..');
const IS_LINUX = process.platform === 'linux';
const HAS_REAL_BIN = IS_LINUX && Boolean(Bun.which('deslop-please'));
const DECODER = new TextDecoder();
const tempDirs: string[] = [];

const makeTempDir = (prefix: string): string => {
  const dir = mkdtempSync(join(tmpdir(), prefix));
  tempDirs.push(dir);
  return dir;
};

function makeMockBin(dir: string, body: string, mode = 0o755): string {
  const binDir = join(dir, 'bin');
  mkdirSync(binDir, { recursive: true });
  const bin = join(binDir, 'deslop-please');
  writeFileSync(bin, `#!/bin/sh\n${body}\n`);
  chmodSync(bin, mode);
  return binDir;
}

function runCli(cwd: string, pathEnv: string, extraArgs: string[] = []) {
  const res = Bun.spawnSync([process.execPath, CLI, ...extraArgs], {
    cwd,
    env: { ...process.env, PATH: pathEnv, DESLOP_PLEASE_PATH: '' },
    stdin: 'ignore',
    stdout: 'pipe',
    stderr: 'pipe',
  });
  return { exitCode: res.exitCode ?? 1, stdout: DECODER.decode(res.stdout), stderr: DECODER.decode(res.stderr) };
}

afterEach(() => {
  while (tempDirs.length > 0) rmSync(tempDirs.pop()!, { recursive: true, force: true });
});

describe('deslop JSON validator (cross-platform)', () => {
  test('validates exit 0 clean and exit 1 advisory payloads with sorted rule counts', () => {
    const clean = parseAndValidate(JSON.stringify({ ok: true, count: 0, fixed_allowed: 0, diagnostics: [] }), 0);
    expect(clean).toEqual({ ok: true, counts: [], total: 0 });

    const advisoryJson = JSON.stringify({
      ok: false, count: 3, fixed_allowed: 0,
      diagnostics: [
        { lint: 'field-leak', message: 'secret', notes: ['x'], file: 'a.go', line: 1 },
        { lint: 'module-cycle', message: 'secret', notes: [], file: 'b.rs', line: 2 },
        { lint: 'field-leak', message: 'secret', notes: [], file: 'c.go', line: 3 },
      ],
    });
    expect(parseAndValidate(advisoryJson, 1)).toEqual({
      ok: true,
      counts: [['field-leak', 2], ['module-cycle', 1]],
      total: 3,
    });
  });

  test('rejects tool errors, absent/malformed JSON, invalid schema, and exit mismatch', () => {
    const bad = [
      ['', 2], ['{}', 2], ['', 0], ['  \n', 1], ['{bad', 0], ['{}', 0],
      [JSON.stringify({ ok: true, count: 0, diagnostics: [] }), 0],
      [JSON.stringify({ ok: true, count: 1, fixed_allowed: 0, diagnostics: [] }), 0],
      [JSON.stringify({ ok: false, count: 1, fixed_allowed: 0, diagnostics: [{ lint: 'Bad/Rule' }] }), 1],
      [JSON.stringify({ ok: false, count: 1, fixed_allowed: 0, diagnostics: [{ lint: 'tangle' }] }), 0],
      [JSON.stringify({ ok: true, count: 0, fixed_allowed: 0, diagnostics: [] }), 1],
    ] as const;
    for (const [stdout, code] of bad) expect(parseAndValidate(stdout, code).ok).toBe(false);
    expect(parseAndValidate('', null).ok).toBe(false);
  });

  test('missing binary fails cleanly without leaking absolute paths', () => {
    const repo = makeTempDir('deslop-missing-');
    const missing = runCli(repo, join(repo, 'empty'));
    expect(missing.exitCode).toBe(1);
    expect(missing.stderr).toContain('missing');
    expect(missing.stderr).not.toContain(repo);
  });
});

describe('deslop Linux binary and shell integration', () => {
  test.if(IS_LINUX)('0 and 1: passes expected args, treats exit 1 as advisory, prints counts only', () => {
    const repo = makeTempDir('deslop-01-');
    const cleanJson = JSON.stringify({ ok: true, count: 0, fixed_allowed: 0, diagnostics: [] });
    const bin0 = makeMockBin(repo, `pwd > "${repo}/cwd"\nprintf '%s\\n' "$@" > "${repo}/args"\nprintf '%s\\n' '${cleanJson}'`);
    const out0 = runCli(repo, `${bin0}${delimiter}${process.env.PATH ?? ''}`);
    expect(out0.exitCode).toBe(0);
    expect(out0.stdout.trim()).toBe('structure-check: 0 findings');
    expect(readFileSync(join(repo, 'cwd'), 'utf8').trim()).toBe(repo);
    expect(readFileSync(join(repo, 'args'), 'utf8').trim().split('\n')).toEqual([...DESLOP_ARGS]);

    const hidden = 'SECRET_DEBUG_STRING';
    const advJson = JSON.stringify({
      ok: false, count: 2, fixed_allowed: 0,
      diagnostics: [
        { lint: 'field-leak', message: hidden, notes: [hidden], file: 'internal/a.go', line: 1 },
        { lint: 'module-cycle', message: hidden, notes: [], file: 'crates/b.rs', line: 2 },
      ],
    });
    const bin1 = makeMockBin(makeTempDir('deslop-1-'), `cat <<'EOF'\n${advJson}\nEOF\nexit 1`);
    const out1 = runCli(repo, `${bin1}${delimiter}${process.env.PATH ?? ''}`);
    expect(out1.exitCode).toBe(0);
    expect(out1.stdout.trim()).toBe('structure-check (advisory): 2 findings (field-leak=1, module-cycle=1)');
    expect(out1.stdout).not.toContain(hidden);
    expect(out1.stdout).not.toContain('internal/a.go');
    expect(out1.stdout).not.toContain('diagnostics');
  });

  test.if(IS_LINUX)('2, non-executable, and malformed CLI runs fail cleanly without path leaks', () => {
    const repo = makeTempDir('deslop-err-');
    const leak = ['', 'Users', 'alice', 'secret'].join('/');
    const out2 = runCli(repo, makeMockBin(join(repo, 'e2'), `printf 'err %s\\n' '${leak}' >&2\nexit 2`));
    expect(out2.exitCode).toBe(2);
    expect(out2.stderr).toContain('tool error');
    expect(out2.stderr).not.toContain(leak);

    const noExec = runCli(repo, makeMockBin(join(repo, 'nx'), 'exit 0', 0o644));
    expect(noExec.exitCode).toBe(1);
    expect(noExec.stderr).toContain('not executable');
    expect(noExec.stderr).not.toContain(repo);

    const mal = runCli(repo, makeMockBin(join(repo, 'ml'), `printf '{bad'\nexit 0`));
    expect(mal.exitCode).toBe(1);
    expect(mal.stderr).toContain('malformed JSON');
    expect(mal.stderr).not.toContain(repo);
  });

  test.if(HAS_REAL_BIN)('exercises actual installed deslop-please binary', () => {
    const out = runCli(REPO_ROOT, process.env.PATH ?? '');
    expect(out.exitCode).toBe(0);
    expect(out.stdout.trim()).toMatch(/^structure-check( \(advisory\))?: \d+ findings/);
    expect(out.stdout).not.toContain(REPO_ROOT);
    expect(out.stdout).not.toContain('diagnostics');
  });
});
