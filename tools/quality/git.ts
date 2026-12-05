export interface StagedEntry {
  status: string;
  path: string;
  oldPath?: string;
}

export interface IndexEntry {
  mode: string;
  oid: string;
  stage: string;
  path: string;
}

const TEXT_DECODER = new TextDecoder();
const TEXT_ENCODER = new TextEncoder();

function runGitBytes(args: string[], cwd?: string, stdin?: Uint8Array): Uint8Array {
  const result = Bun.spawnSync(['git', ...args], {
    cwd,
    stdin,
    stdout: 'pipe',
    stderr: 'pipe',
  });
  if (result.exitCode !== 0) {
    const stderr = TEXT_DECODER.decode(result.stderr).trim();
    throw new Error(`git ${args.join(' ')} failed (${result.exitCode}): ${stderr}`);
  }
  return result.stdout;
}

/**
 * Splits a NUL-delimited byte buffer into decoded UTF-8 tokens.
 */
export function splitNulBytes(buf: Uint8Array): string[] {
  const tokens: string[] = [];
  let start = 0;

  for (let i = 0; i < buf.length; i += 1) {
    if (buf[i] === 0) {
      tokens.push(TEXT_DECODER.decode(buf.subarray(start, i)));
      start = i + 1;
    }
  }
  if (start < buf.length) {
    tokens.push(TEXT_DECODER.decode(buf.subarray(start)));
  }
  return tokens;
}

function parseNameStatus(tokens: string[]): StagedEntry[] {
  const entries: StagedEntry[] = [];
  let idx = 0;

  while (idx < tokens.length) {
    const status = tokens[idx];
    if (!status) {
      idx += 1;
      continue;
    }
    if (status.startsWith('R') || status.startsWith('C')) {
      entries.push({ status, oldPath: tokens[idx + 1] ?? '', path: tokens[idx + 2] ?? '' });
      idx += 3;
      continue;
    }
    entries.push({ status, path: tokens[idx + 1] ?? '' });
    idx += 2;
  }
  return entries;
}

/**
 * Returns staged changes using NUL-safe parsing for both SHA-1 and SHA-256 repos.
 */
export function getStagedEntries(cwd?: string): StagedEntry[] {
  const raw = runGitBytes(['diff', '--cached', '--name-status', '-z'], cwd);
  return parseNameStatus(splitNulBytes(raw));
}

function parseIndexRecord(record: string): IndexEntry | null {
  const tabIdx = record.indexOf('\t');
  if (tabIdx <= 0) {
    return null;
  }
  const meta = record.slice(0, tabIdx).split(' ');
  const path = record.slice(tabIdx + 1);
  if (meta.length < 3 || !path) {
    return null;
  }
  return { mode: meta[0] ?? '', oid: meta[1] ?? '', stage: meta[2] ?? '', path };
}

/**
 * Lists all tracked Git index entries in NUL-safe order, keeping stage 0 when present.
 */
export function getTrackedIndexEntries(cwd?: string): Map<string, IndexEntry> {
  const raw = runGitBytes(['ls-files', '--full-name', '-s', '-z'], cwd);
  const byPath = new Map<string, IndexEntry>();

  for (const record of splitNulBytes(raw)) {
    const parsed = parseIndexRecord(record);
    if (!parsed || parsed.mode === '160000') {
      continue;
    }
    const prev = byPath.get(parsed.path);
    if (!prev || parsed.stage === '0') {
      byPath.set(parsed.path, parsed);
    }
  }
  return byPath;
}

/**
 * Reads multiple Git index blobs in a single `git cat-file --batch` invocation.
 */
export function readBlobsBatch(oids: readonly string[], cwd?: string): Map<string, Uint8Array> {
  const uniqueOids = [...new Set(oids.filter(Boolean))];
  const blobs = new Map<string, Uint8Array>();
  if (uniqueOids.length === 0) {
    return blobs;
  }

  const input = TEXT_ENCODER.encode(`${uniqueOids.join('\n')}\n`);
  const out = runGitBytes(['cat-file', '--batch'], cwd, input);
  let offset = 0;

  for (const expectedOid of uniqueOids) {
    const nl = out.indexOf(0x0a, offset);
    if (nl < 0) {
      throw new Error(`Malformed git cat-file --batch header for ${expectedOid}`);
    }
    const header = TEXT_DECODER.decode(out.subarray(offset, nl)).split(' ');
    const oid = header[0] ?? expectedOid;
    const type = header[1] ?? '';
    const size = Number(header[2]);
    if (type !== 'blob' || Number.isNaN(size)) {
      offset = nl + 1;
      continue;
    }
    const bodyStart = nl + 1;
    blobs.set(oid, out.subarray(bodyStart, bodyStart + size));
    offset = bodyStart + size + 1;
  }
  return blobs;
}
