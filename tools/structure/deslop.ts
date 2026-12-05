import { accessSync, constants, statSync } from 'node:fs';
import { delimiter, join, resolve } from 'node:path';

export const DESLOP_ARGS = [
  '--lang', 'go', '--lang', 'rust', '--target', 'x86_64-pc-windows-msvc', '--json',
] as const;

const DECODER = new TextDecoder();
const LINT_SLUG_RE = /^[a-z][a-z0-9]*(?:-[a-z0-9]+)*$/;
const isObj = (v: unknown): v is Record<string, unknown> =>
  typeof v === 'object' && v !== null && !Array.isArray(v);
const isInt = (v: unknown): v is number =>
  typeof v === 'number' && Number.isInteger(v) && v >= 0;

function checkBin(filePath: string): 'ok' | 'noexec' | 'missing' {
  try {
    if (!statSync(filePath).isFile()) return 'noexec';
    accessSync(filePath, constants.X_OK);
    return 'ok';
  } catch (err) {
    const code = (err as { code?: string } | null)?.code;
    return code === 'ENOENT' || code === 'ENOTDIR' ? 'missing' : 'noexec';
  }
}

function resolveBin(env: Record<string, string | undefined>): string | 'missing' | 'noexec' {
  const override = env.DESLOP_PLEASE_PATH?.trim();
  if (override) {
    const state = checkBin(override);
    return state === 'ok' ? override : state;
  }
  let sawNoExec = false;
  const names = process.platform === 'win32' ? ['deslop-please.exe', 'deslop-please'] : ['deslop-please'];
  for (const dir of (env.PATH ?? '').split(delimiter).filter(Boolean)) {
    for (const name of names) {
      const candidate = join(dir.trim(), name);
      const state = checkBin(candidate);
      if (state === 'ok') return candidate;
      if (state === 'noexec') sawNoExec = true;
    }
  }
  return sawNoExec ? 'noexec' : 'missing';
}

function resolveRepoRoot(cwd: string): string {
  try {
    const res = Bun.spawnSync(['git', 'rev-parse', '--show-toplevel'], {
      cwd, stdin: 'ignore', stdout: 'pipe', stderr: 'ignore',
    });
    const root = res.exitCode === 0 ? DECODER.decode(res.stdout).trim() : '';
    return resolve(root || cwd);
  } catch {
    return resolve(cwd);
  }
}

/** Validates deslop-please JSON payload and exit-code consistency, returning sorted rule counts. */
export function parseAndValidate(stdout: string, exitCode: number | null): {
  ok: true; counts: [string, number][]; total: number;
} | { ok: false; error: string } {
  if (exitCode !== 0 && exitCode !== 1) return { ok: false, error: `tool error (exit ${exitCode ?? 'signal'})` };
  if (!stdout.trim()) return { ok: false, error: 'absent JSON output' };
  let raw: unknown;
  try { raw = JSON.parse(stdout); } catch { return { ok: false, error: 'malformed JSON output' }; }
  if (!isObj(raw) || typeof raw.ok !== 'boolean' || !isInt(raw.count) ||
      !isInt(raw.fixed_allowed) || !Array.isArray(raw.diagnostics) || raw.diagnostics.length !== raw.count) {
    return { ok: false, error: 'invalid JSON schema' };
  }
  if ((exitCode === 0 && (!raw.ok || raw.count !== 0)) || (exitCode === 1 && (raw.ok || raw.count === 0))) {
    return { ok: false, error: 'output/exit semantics mismatch' };
  }
  const counts = new Map<string, number>();
  for (const item of raw.diagnostics) {
    if (!isObj(item) || typeof item.lint !== 'string' || !LINT_SLUG_RE.test(item.lint)) {
      return { ok: false, error: 'invalid diagnostic lint metadata' };
    }
    counts.set(item.lint, (counts.get(item.lint) ?? 0) + 1);
  }
  return { ok: true, counts: [...counts.entries()].sort(([a], [b]) => a.localeCompare(b)), total: raw.count };
}

/** Runs installed deslop-please from repo root, treating exit 1 findings as advisory exit 0. */
export function runDeslop(cwd = resolveRepoRoot(process.cwd()), env = process.env): number {
  const bin = resolveBin(env);
  if (bin === 'missing' || bin === 'noexec') {
    console.error(`structure-check failed: deslop-please ${bin === 'missing' ? 'missing' : 'not executable'}`);
    return 1;
  }
  let res: Bun.SyncSubprocess<'pipe', 'pipe'>;
  try {
    res = Bun.spawnSync([bin, ...DESLOP_ARGS], { cwd, env, stdin: 'ignore', stdout: 'pipe', stderr: 'pipe' });
  } catch {
    console.error('structure-check failed: unable to execute deslop-please');
    return 1;
  }
  const validated = parseAndValidate(DECODER.decode(res.stdout), res.exitCode);
  if (!validated.ok) {
    console.error(`structure-check failed: ${validated.error}`);
    return res.exitCode === 2 ? 2 : 1;
  }
  const rules = validated.counts.map(([rule, n]) => `${rule}=${n}`).join(', ');
  console.log(
    validated.total === 0
      ? 'structure-check: 0 findings'
      : `structure-check (advisory): ${validated.total} findings (${rules})`,
  );
  return 0;
}

if (import.meta.main) {
  const args = Bun.argv.slice(2);
  if (args.length === 1 && (args[0] === '-h' || args[0] === '--help')) console.log('Usage: bun tools/structure/deslop.ts');
  else if (args.length > 0) { console.error('Usage: bun tools/structure/deslop.ts'); process.exitCode = 2; }
  else process.exitCode = runDeslop();
}
