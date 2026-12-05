import { chmodSync, lstatSync, mkdirSync, mkdtempSync, readFileSync, renameSync, rmSync, statSync, writeFileSync } from 'node:fs';
import { homedir } from 'node:os';
import { join, resolve } from 'node:path';

export type SupportedPlatform = 'linux-x64' | 'win32-x64';
export type FetchLike = (input: string, init?: RequestInit) => Promise<Response>;

export interface ToolSpec {
  readonly name: string;
  readonly version: string;
  readonly exeName: string;
  readonly url: string;
  readonly archiveSha256: string;
  readonly member: string;
  readonly binarySha256: string;
}

export interface BootstrapOptions {
  readonly cwd?: string;
  readonly binDir?: string;
  readonly platform?: NodeJS.Platform;
  readonly arch?: string;
  readonly fetcher?: FetchLike;
  readonly verifyHost?: boolean;
  readonly specs?: readonly ToolSpec[];
}

interface InstallContext {
  readonly binDir: string;
  readonly platform: NodeJS.Platform;
  readonly fetcher: FetchLike;
}

export interface InstalledTool {
  readonly name: string;
  readonly version: string;
  readonly path: string;
  readonly status: 'installed' | 'up-to-date';
}

export const TOOL_MANIFEST: Readonly<Record<SupportedPlatform, readonly ToolSpec[]>> = {
  'linux-x64': [
    {
      name: 'golangci-lint',
      version: '2.15.0',
      exeName: 'golangci-lint',
      url: 'https://github.com/golangci/golangci-lint/releases/download/v2.15.0/golangci-lint-2.15.0-linux-amd64.tar.gz',
      archiveSha256: '9b7fe6a6bf6334b98decf8d86b11415ea7889afdabdd1959fdce23af2a9ebcea',
      member: 'golangci-lint-2.15.0-linux-amd64/golangci-lint',
      binarySha256: 'd9af4564c05beb2f5e130119aec45e5e89d28e5017d558d3ca382659f2427894',
    },
    {
      name: 'cargo-nextest',
      version: '0.9.152',
      exeName: 'cargo-nextest',
      url: 'https://github.com/nextest-rs/nextest/releases/download/cargo-nextest-0.9.152/cargo-nextest-0.9.152-x86_64-unknown-linux-gnu.tar.gz',
      archiveSha256: 'd039b43c3e0958441b6ad0a39c8884d018b3d2e8fb9928f209074b1100b5e17a',
      member: 'cargo-nextest',
      binarySha256: 'eae075c1f810a15aa3ffa31d774d2a9e3dbbbab3d0a1b8c3abad4f2cdb64c2b3',
    },
    {
      name: 'deslop-please',
      version: '0.2.0',
      exeName: 'deslop-please',
      url: 'https://github.com/deterministic-machines/deslop-please/releases/download/v0.2.0/deslop-please-x86_64-unknown-linux-musl-v0.2.0.tar.gz',
      archiveSha256: 'af80470b3d7cccb7218e066f8d505d72492d00fc1736c5843955badbeef2ac0d',
      member: 'deslop-please',
      binarySha256: 'f742dd1d273a9b84c422a79dc23dcfb89a9a8a7926bfc4f6616b4405f85bfa30',
    },
  ],
  'win32-x64': [
    {
      name: 'golangci-lint',
      version: '2.15.0',
      exeName: 'golangci-lint.exe',
      url: 'https://github.com/golangci/golangci-lint/releases/download/v2.15.0/golangci-lint-2.15.0-windows-amd64.zip',
      archiveSha256: 'cd7ea6063c95de245e17e5246e42bdc14bb221792c429dbd239ab3a6ade6ca6a',
      member: 'golangci-lint-2.15.0-windows-amd64/golangci-lint.exe',
      binarySha256: '5ec86137f1f3b9f68d948adc3644c689c4d805b449c4257b75efdc9fe03085b2',
    },
    {
      name: 'cargo-nextest',
      version: '0.9.152',
      exeName: 'cargo-nextest.exe',
      url: 'https://github.com/nextest-rs/nextest/releases/download/cargo-nextest-0.9.152/cargo-nextest-0.9.152-x86_64-pc-windows-msvc.zip',
      archiveSha256: 'cc6bf4b6a7ac18e462cd6c9bae67e26921b888249c2988c6acabf3df387ed9d6',
      member: 'cargo-nextest.exe',
      binarySha256: '233efae1b8ba015e52cb9972a77c5ad56ba8dc2b0c5673938491309ed792d9d7',
    },
  ],
};

const USAGE_TEXT = [
  'Usage: bun tools/toolchain/install.ts [--help]',
  '',
  'Verify Git/Bun/Go/Rust toolchains and atomically install pinned binaries',
  '(golangci-lint, cargo-nextest, and deslop-please on Linux) into .tools/bin/.',
].join('\n');

export function sha256Hex(bytes: Uint8Array): string {
  const hasher = new Bun.CryptoHasher('sha256');
  hasher.update(bytes);
  return hasher.digest('hex');
}

/**
 * Resolves a supported host target or fails closed on unsupported OS/arch pairs.
 */
export function resolvePlatform(
  platform: NodeJS.Platform = process.platform,
  arch: string = process.arch,
): SupportedPlatform {
  if (platform === 'linux' && arch === 'x64') return 'linux-x64';
  if (platform === 'win32' && arch === 'x64') return 'win32-x64';
  throw new Error(`Unsupported platform ${platform}/${arch}; supported: linux/x64, win32/x64.`);
}

/**
 * Verifies baseline Git, Bun, Go, and Rust toolchains exist on the host.
 */
export function verifyHostToolchains(platform: NodeJS.Platform = process.platform): void {
  const ext = platform === 'win32' ? '.exe' : '';
  const cargoHome = process.env.CARGO_HOME?.trim() || join(homedir(), '.cargo');
  const missing: string[] = [];

  for (const cmd of ['git', 'bun', 'go', 'cargo', 'rustc']) {
    let found = Bun.which(cmd) || (cmd === 'bun' ? process.execPath : null);
    if (!found && (cmd === 'cargo' || cmd === 'rustc')) {
      const candidate = join(cargoHome, 'bin', `${cmd}${ext}`);
      try {
        if (statSync(candidate).isFile()) found = candidate;
      } catch {
        found = null;
      }
    }
    if (!found) missing.push(cmd);
  }
  if (missing.length > 0) {
    throw new Error(`Missing required host toolchain(s): ${missing.join(', ')}`);
  }
}

export function resolveTarExecutable(platform: NodeJS.Platform = process.platform): string {
  if (platform === 'win32') {
    const winRoot =
      process.env.SystemRoot ?? process.env.SYSTEMROOT ?? process.env.windir ?? join('C:/', 'Windows');
    const winTar = join(winRoot, 'System32', 'tar.exe');
    try {
      if (lstatSync(winTar).isFile()) return winTar;
    } catch {
      // Fall back to PATH lookup if System32 tar.exe is absent.
    }
  }
  const tarBin = Bun.which('tar');
  if (!tarBin) throw new Error('Required system tar executable not found on PATH.');
  return tarBin;
}

function isValidInstalled(destPath: string, expectedSha256: string, platform: NodeJS.Platform): boolean {
  try {
    const stat = lstatSync(destPath);
    if (!stat.isFile() || sha256Hex(readFileSync(destPath)) !== expectedSha256) return false;
    if (platform !== 'win32' && (stat.mode & 0o111) === 0) chmodSync(destPath, 0o755);
    return true;
  } catch {
    return false;
  }
}

async function fetchVerifiedArchive(spec: ToolSpec, fetcher: FetchLike, workDir: string): Promise<string> {
  if (!spec.url.startsWith('https://')) throw new Error(`Refusing non-HTTPS URL: ${spec.url}`);
  const res = await fetcher(spec.url, { signal: AbortSignal.timeout(120_000), redirect: 'follow' });
  if (!res.ok) throw new Error(`Download failed for ${spec.name}: ${res.status} ${res.statusText}`);

  const archiveBytes = new Uint8Array(await res.arrayBuffer());
  const archiveHash = sha256Hex(archiveBytes);
  if (archiveHash !== spec.archiveSha256) {
    throw new Error(`Archive SHA-256 mismatch for ${spec.name}: expected ${spec.archiveSha256}, got ${archiveHash}`);
  }
  const archiveName = spec.url.endsWith('.zip') ? 'archive.zip' : 'archive.tar.gz';
  writeFileSync(join(workDir, archiveName), archiveBytes);
  return archiveName;
}

async function installTool(spec: ToolSpec, ctx: InstallContext): Promise<InstalledTool> {
  const destPath = join(ctx.binDir, spec.exeName);
  if (isValidInstalled(destPath, spec.binarySha256, ctx.platform)) {
    return { name: spec.name, version: spec.version, path: destPath, status: 'up-to-date' };
  }
  mkdirSync(ctx.binDir, { recursive: true });
  const workDir = mkdtempSync(join(ctx.binDir, '.tmp-'));
  try {
    const archiveName = await fetchVerifiedArchive(spec, ctx.fetcher, workDir);
    const tarBin = resolveTarExecutable(ctx.platform);
    const tarRes = Bun.spawnSync([tarBin, '-xf', archiveName, spec.member], {
      cwd: workDir,
      stdin: 'ignore',
      stdout: 'pipe',
      stderr: 'pipe',
    });
    if (tarRes.exitCode !== 0) {
      throw new Error(`tar extraction failed for ${spec.name} (exit ${tarRes.exitCode})`);
    }
    const extractedPath = join(workDir, spec.member);
    if (!lstatSync(extractedPath).isFile()) {
      throw new Error(`Extracted entry is not a regular file: ${spec.member}`);
    }
    const binHash = sha256Hex(readFileSync(extractedPath));
    if (binHash !== spec.binarySha256) {
      throw new Error(`Binary SHA-256 mismatch for ${spec.name}: expected ${spec.binarySha256}, got ${binHash}`);
    }
    if (ctx.platform !== 'win32') chmodSync(extractedPath, 0o755);
    renameSync(extractedPath, destPath);
    return { name: spec.name, version: spec.version, path: destPath, status: 'installed' };
  } finally {
    rmSync(workDir, { recursive: true, force: true });
  }
}

/**
 * Verifies host toolchains and atomically installs pinned tools into relative .tools/bin/.
 */
export async function bootstrapToolchain(options: BootstrapOptions = {}): Promise<InstalledTool[]> {
  const hostPlatform = options.platform ?? process.platform;
  const target = resolvePlatform(hostPlatform, options.arch ?? process.arch);
  const ctx: InstallContext = {
    binDir: resolve(options.cwd ?? process.cwd(), options.binDir ?? join('.tools', 'bin')),
    platform: hostPlatform,
    fetcher: options.fetcher ?? ((url, init) => fetch(url, init)),
  };

  if (options.verifyHost !== false) verifyHostToolchains(hostPlatform);

  const results: InstalledTool[] = [];
  for (const spec of options.specs ?? TOOL_MANIFEST[target]) {
    results.push(await installTool(spec, ctx));
  }
  return results;
}

export function sanitizeErrorDetail(err: unknown): string {
  const raw = err instanceof Error ? err.message : String(err);
  return raw
    .replace(/[A-Za-z]:\\[^\s'"`,;)]+/g, '<path>')
    .replace(/(?:^|\s)\/(?:[^/\s]+\/){2,}[^\s'"`,;)]*/g, (match) => `${match.startsWith(' ') ? ' ' : ''}<path>`);
}

/**
 * CLI entrypoint for `bun tools/toolchain/install.ts`.
 */
export async function runCli(argv: readonly string[] = Bun.argv.slice(2)): Promise<number> {
  if (argv.includes('-h') || argv.includes('--help')) {
    console.log(USAGE_TEXT);
    return 0;
  }
  if (argv.length > 0) {
    console.error(`Error: Unknown argument: ${argv[0]}\n\n${USAGE_TEXT}`);
    return 1;
  }
  try {
    const installed = await bootstrapToolchain();
    for (const item of installed) {
      console.log(`[${item.status}] ${item.name} ${item.version}`);
    }
    return 0;
  } catch (err) {
    console.error(`Error: ${sanitizeErrorDetail(err)}`);
    return 1;
  }
}

if (import.meta.main) {
  process.exitCode = await runCli();
}
