import {
  getStagedEntries,
  getTrackedIndexEntries,
  readBlobsBatch,
  type IndexEntry,
} from './git.ts';
import {
  classifyForbiddenPath,
  decodeUtf8,
  inspectTextContent,
  isBinaryBytes,
} from './rules.ts';

export interface StagedViolation {
  path: string;
  rule: string;
  detail: string;
  line?: number;
}

export interface StagedCheckResult {
  checkedCount: number;
  violations: StagedViolation[];
}

export interface CheckOptions {
  cwd?: string;
  tracked?: boolean;
}

interface TargetEntry {
  path: string;
  status: string;
}

function collectTargets(tracked: boolean, cwd?: string): {
  targets: TargetEntry[];
  indexMap: Map<string, IndexEntry>;
} {
  const indexMap = getTrackedIndexEntries(cwd);
  if (tracked) {
    const targets = [...indexMap.keys()].map((path) => ({ path, status: 'A' }));
    return { targets, indexMap };
  }
  const staged = getStagedEntries(cwd).filter((entry) => !entry.status.startsWith('D'));
  return { targets: staged, indexMap };
}

function inspectBlobEntry(
  target: TargetEntry,
  bytes: Uint8Array | undefined,
): StagedViolation[] {
  if (!bytes) {
    return [
      {
        path: target.path,
        rule: 'missing-index-blob',
        detail: 'Git index blob not found',
      },
    ];
  }
  if (isBinaryBytes(bytes)) {
    return [
      {
        path: target.path,
        rule: 'binary-content',
        detail: 'Binary or non-UTF-8 index content is not allowed',
      },
    ];
  }
  const text = decodeUtf8(bytes);
  return inspectTextContent(target.path, text).map((issue) => ({
    path: target.path,
    ...issue,
  }));
}

/**
 * Checks staged changes or all tracked Git index entries against public-repo rules.
 */
export function checkRepoIndex(options: CheckOptions = {}): StagedCheckResult {
  const { cwd, tracked = false } = options;
  const { targets, indexMap } = collectTargets(tracked, cwd);
  const violations: StagedViolation[] = [];
  const textTargets: TargetEntry[] = [];

  for (const target of targets) {
    const pathViolation = classifyForbiddenPath(target.path, target.status);
    if (pathViolation) {
      violations.push({ path: target.path, ...pathViolation });
    } else if (indexMap.has(target.path)) {
      textTargets.push(target);
    }
  }

  const oids = textTargets.map((target) => indexMap.get(target.path)?.oid ?? '');
  const blobs = readBlobsBatch(oids, cwd);
  for (const target of textTargets) {
    const oid = indexMap.get(target.path)?.oid ?? '';
    violations.push(...inspectBlobEntry(target, blobs.get(oid)));
  }
  return { checkedCount: targets.length, violations };
}

function formatViolation(violation: StagedViolation): string {
  const location = violation.line ? `${violation.path}:${violation.line}` : violation.path;
  return `  - [${violation.rule}] ${location}: ${violation.detail}`;
}

function parseCliMode(argv: readonly string[]): 'staged' | 'tracked' | 'invalid' {
  if (argv.length === 0) {
    return 'staged';
  }
  if (argv.length === 1 && argv[0] === '--tracked') {
    return 'tracked';
  }
  return 'invalid';
}

function runCli(argv: readonly string[]): number {
  const mode = parseCliMode(argv);
  if (mode === 'invalid') {
    console.error('Usage: bun tools/quality/staged.ts [--tracked]');
    return 2;
  }

  const tracked = mode === 'tracked';
  const label = tracked ? 'tracked-check' : 'staged-check';
  const result = checkRepoIndex({ cwd: process.cwd(), tracked });

  if (result.violations.length === 0) {
    console.log(`${label}: ${result.checkedCount} indexed file(s) passed`);
    return 0;
  }
  console.error(`${label}: ${result.violations.length} violation(s) found:`);
  for (const violation of result.violations) {
    console.error(formatViolation(violation));
  }
  return 1;
}

if (import.meta.main) {
  process.exitCode = runCli(process.argv.slice(2));
}
