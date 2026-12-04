import { afterEach, describe, expect, test } from 'bun:test';
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { checkRepoIndex } from './staged.ts';
import {
  commitRepoFile,
  createTempRepo,
  removeTempRepo,
  runGit,
  stageRepoFile,
  syntheticUnixHome,
  syntheticWinDrive,
  writeRepoFile,
} from './test_helpers.ts';

const tempRepos: string[] = [];
const STAGED_CLI = resolve(import.meta.dir, 'staged.ts');
const PRE_COMMIT_HOOK = resolve(import.meta.dir, '../../.husky/pre-commit');
const TEXT_DECODER = new TextDecoder();

function newRepo(objectFormat: 'sha1' | 'sha256' = 'sha256'): string {
  const repo = createTempRepo(objectFormat);
  tempRepos.push(repo);
  return repo;
}

afterEach(() => {
  while (tempRepos.length > 0) {
    const dir = tempRepos.pop();
    if (dir) {
      removeTempRepo(dir);
    }
  }
});

describe('SHA-256 unborn HEAD and staged vs unstaged', () => {
  test('handles newly initialized SHA-256 repo with unborn HEAD', () => {
    const repo = newRepo('sha256');
    stageRepoFile(repo, 'src/init.ts', 'export const ok = true;\n');
    stageRepoFile(repo, 'docs/intro.md', '# Intro\n');

    const result = checkRepoIndex({ cwd: repo });
    expect(result.checkedCount).toBe(2);
    expect(result.violations.map((v) => `${v.path}:${v.rule}`)).toEqual([
      'docs/intro.md:forbidden-doc',
    ]);
  });

  test('ignores unstaged documents and unstaged private paths', () => {
    const repo = newRepo();
    commitRepoFile(repo, 'src/clean.ts', 'export const ok = true;\n');

    writeRepoFile(repo, 'docs/notes.md', '# Draft\n');
    const leaked = syntheticUnixHome('Users', 'alice', 'secret');
    writeRepoFile(repo, 'src/clean.ts', `export const p = "${leaked}";\n`);

    const result = checkRepoIndex({ cwd: repo });
    expect(result.checkedCount).toBe(0);
    expect(result.violations).toEqual([]);
  });

  test('reads staged blob even when working tree was later fixed', () => {
    const repo = newRepo();
    commitRepoFile(repo, 'src/app.ts', 'export const v = 1;\n');

    const leaked = syntheticUnixHome('home', 'bob', 'workspace/token');
    stageRepoFile(repo, 'src/app.ts', `export const p = "${leaked}";\n`);
    writeRepoFile(repo, 'src/app.ts', 'export const v = 2;\n');

    const result = checkRepoIndex({ cwd: repo });
    expect(result.checkedCount).toBe(1);
    expect(result.violations[0]?.rule).toBe('private-path');
    expect(result.violations[0]?.path).toBe('src/app.ts');
  });

  test('passes when clean version is staged and dirty edit remains unstaged', () => {
    const repo = newRepo();
    commitRepoFile(repo, 'src/app.ts', 'export const v = 1;\n');

    stageRepoFile(repo, 'src/app.ts', 'export const v = 2;\n');
    const leaked = syntheticWinDrive('C', 'Users', 'alice', 'secret');
    writeRepoFile(repo, 'src/app.ts', `export const p = "${leaked}";\n`);

    const result = checkRepoIndex({ cwd: repo });
    expect(result.checkedCount).toBe(1);
    expect(result.violations).toEqual([]);
  });
});

describe('tracked CI mode, filenames with spaces, hook whitespace, and CLI blocking', () => {
  test('--tracked checks all indexed files from Git index and ignores dirty worktree', () => {
    const repo = newRepo('sha256');
    commitRepoFile(repo, 'LICENSE', 'GNU GENERAL PUBLIC LICENSE\n');
    commitRepoFile(repo, 'src/app.ts', 'export const ok = true;\n');
    const leaked = syntheticUnixHome('Users', 'alice', 'private');
    writeRepoFile(repo, 'src/app.ts', `export const p = "${leaked}";\n`);

    const cleanResult = checkRepoIndex({ cwd: repo, tracked: true });
    expect(cleanResult.checkedCount).toBe(2);
    expect(cleanResult.violations).toEqual([]);

    stageRepoFile(repo, 'src/app.ts', `export const p = "${leaked}";\n`);
    const badResult = checkRepoIndex({ cwd: repo, tracked: true });
    expect(badResult.violations.map((v) => `${v.path}:${v.rule}:${v.line}`)).toEqual([
      'src/app.ts:private-path:1',
    ]);
  });

  test('handles filenames with spaces and renames NUL-safely', () => {
    const repo = newRepo();
    commitRepoFile(repo, 'space dir/old name.ts', 'export const x = 1;\n');

    const leaked = syntheticUnixHome('Users', 'alice', 'private');
    stageRepoFile(repo, 'space dir/clean module.ts', 'export const ok = 1;\n');
    stageRepoFile(repo, 'space dir/leaked path.ts', `export const p = "${leaked}";\n`);
    writeRepoFile(repo, 'space dir/leaked path.ts', 'export const p = "clean";\n');
    stageRepoFile(repo, 'space dir/new doc.md', '# Doc\n');
    runGit(['mv', '--', 'space dir/old name.ts', 'space dir/renamed doc.txt'], repo);

    const result = checkRepoIndex({ cwd: repo });
    const actual = result.violations.map((v) => `${v.path}:${v.rule}`).sort();
    expect(actual).toEqual([
      'space dir/leaked path.ts:private-path',
      'space dir/new doc.md:forbidden-doc',
      'space dir/renamed doc.txt:forbidden-doc',
    ]);
  });

  test('pre-commit hook checks staged conflict markers and trailing whitespace', () => {
    const hookText = readFileSync(PRE_COMMIT_HOOK, 'utf8');
    expect(hookText).toContain('diff --cached --check');
    expect(hookText).toContain('core.whitespace=');

    const repo = newRepo('sha256');
    stageRepoFile(repo, 'src/ws.ts', 'export const bad = 1;  \n');
    const wsCheck = Bun.spawnSync(
      ['git', '-c', 'core.whitespace=trailing-space,space-before-indent', 'diff', '--cached', '--check'],
      { cwd: repo, stdout: 'pipe', stderr: 'pipe' },
    );
    expect(wsCheck.exitCode).not.toBe(0);

    const marker = '<'.repeat(7) + ' HEAD\n';
    stageRepoFile(repo, 'src/ws.ts', `${marker}export const bad = 1;\n`);
    const markerCheck = Bun.spawnSync(
      ['git', '-c', 'core.whitespace=trailing-space,space-before-indent', 'diff', '--cached', '--check'],
      { cwd: repo, stdout: 'pipe', stderr: 'pipe' },
    );
    expect(markerCheck.exitCode).not.toBe(0);
  });

  test('CLI blocks violations without Husky and never prints sensitive line contents', () => {
    const repo = newRepo('sha256');
    const secretToken = ['ghp', 'SecretTokenValue1234567890'].join('_');
    const privatePath = syntheticUnixHome('Users', 'alice', 'sensitive-folder');
    stageRepoFile(
      repo,
      'src/leak.ts',
      `const tok = "${secretToken}";\nconst dir = "${privatePath}";\n`,
    );

    const stagedRun = Bun.spawnSync(['bun', STAGED_CLI], {
      cwd: repo,
      stdout: 'pipe',
      stderr: 'pipe',
    });
    const stderr = TEXT_DECODER.decode(stagedRun.stderr);
    expect(stagedRun.exitCode).toBe(1);
    expect(stderr).toContain('[secret-material] src/leak.ts:1:');
    expect(stderr).toContain('[private-path] src/leak.ts:2:');
    expect(stderr).not.toContain(secretToken);
    expect(stderr).not.toContain(privatePath);

    const trackedRun = Bun.spawnSync(['bun', STAGED_CLI, '--tracked'], {
      cwd: repo,
      stdout: 'pipe',
      stderr: 'pipe',
    });
    expect(trackedRun.exitCode).toBe(1);
  });
});
