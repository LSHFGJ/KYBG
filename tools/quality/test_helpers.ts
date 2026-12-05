import { mkdtempSync, mkdirSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { dirname, join } from 'node:path';

const TEXT_DECODER = new TextDecoder();

export function runGit(args: string[], cwd: string): string {
  const res = Bun.spawnSync(['git', ...args], {
    cwd,
    stdout: 'pipe',
    stderr: 'pipe',
  });
  if (res.exitCode !== 0) {
    const err = TEXT_DECODER.decode(res.stderr).trim();
    throw new Error(`git ${args.join(' ')} failed: ${err}`);
  }
  return TEXT_DECODER.decode(res.stdout);
}

export function createTempRepo(objectFormat: 'sha1' | 'sha256' = 'sha256'): string {
  const dir = mkdtempSync(join(tmpdir(), 'quality-staged-'));
  runGit(['init', `--object-format=${objectFormat}`, '-b', 'main'], dir);
  runGit(['config', 'user.name', 'Test User'], dir);
  runGit(['config', 'user.email', 'test@example.com'], dir);
  runGit(['config', 'core.autocrlf', 'false'], dir);
  return dir;
}

export function removeTempRepo(dir: string): void {
  rmSync(dir, { recursive: true, force: true, maxRetries: 3, retryDelay: 25 });
}

export function writeRepoFile(
  repoDir: string,
  relPath: string,
  content: string | Uint8Array,
): void {
  const fullPath = join(repoDir, relPath);
  mkdirSync(dirname(fullPath), { recursive: true });
  writeFileSync(fullPath, content);
}

export function stageRepoFile(
  repoDir: string,
  relPath: string,
  content: string | Uint8Array,
): void {
  writeRepoFile(repoDir, relPath, content);
  runGit(['add', '--', relPath], repoDir);
}

export function commitRepoFile(
  repoDir: string,
  relPath: string,
  content: string | Uint8Array,
): void {
  stageRepoFile(repoDir, relPath, content);
  runGit(['commit', '-m', 'chore: fixture'], repoDir);
}

export const syntheticUnixHome = (root: string, user: string, tail: string): string =>
  ['', root, user, tail].join('/');

export const syntheticWinDrive = (drive: string, ...parts: string[]): string =>
  `${drive}:\\${parts.join('\\')}`;
