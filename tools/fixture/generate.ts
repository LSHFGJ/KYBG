import { linkSync, lstatSync, mkdtempSync, rmSync, statSync } from 'node:fs';
import { dirname, join, resolve } from 'node:path';

const USAGE =
  'Usage: bun tools/fixture/generate.ts OUTPUT.mp4\n' +
  'Generates a deterministic 3s 30fps H.264/yuv420p MP4 fixture with color cues and audio tones.';

export function buildFfmpegArgs(outputFile: string): string[] {
  const audioExpr =
    'aevalsrc=exprs=if(lt(mod(t\\,1)\\,0.2)\\,' +
    '0.35*sin(2*PI*(440+440*floor(t))*t)\\,0):s=48000:d=3:c=stereo';

  return [
    '-nostdin', '-v', 'error',
    '-f', 'lavfi', '-i', 'color=c=#FF0000:s=320x240:r=30:d=1',
    '-f', 'lavfi', '-i', 'color=c=#00FF00:s=320x240:r=30:d=1',
    '-f', 'lavfi', '-i', 'color=c=#0000FF:s=320x240:r=30:d=1',
    '-f', 'lavfi', '-i', audioExpr,
    '-filter_complex', '[0:v][1:v][2:v]concat=n=3:v=1:a=0,format=yuv420p[v]',
    '-map', '[v]', '-map', '3:a',
    '-c:v', 'libx264', '-pix_fmt', 'yuv420p', '-profile:v', 'high', '-preset', 'medium', '-crf', '18',
    '-g', '30', '-keyint_min', '30', '-sc_threshold', '0', '-threads', '1',
    '-c:a', 'aac', '-b:a', '128k', '-ar', '48000', '-ac', '2',
    '-f', 'mp4', '-movflags', '+faststart',
    '-fflags', '+bitexact', '-flags:v', '+bitexact', '-flags:a', '+bitexact', '-map_metadata', '-1',
    outputFile,
  ];
}

function pathExists(target: string): boolean {
  try {
    lstatSync(target);
    return true;
  } catch (err) {
    if ((err as NodeJS.ErrnoException).code === 'ENOENT') return false;
    throw err;
  }
}

export function generateFixture(outputPath: string): string {
  const trimmed = outputPath.trim();
  if (!trimmed) throw new Error('Output path must not be empty.');

  const resolvedOutput = resolve(trimmed);
  if (pathExists(resolvedOutput)) {
    throw new Error(`Refusing to overwrite existing path: ${resolvedOutput}`);
  }

  const parentDir = dirname(resolvedOutput);
  if (!pathExists(parentDir) || !statSync(parentDir).isDirectory()) {
    throw new Error(`Output parent directory does not exist: ${parentDir}`);
  }

  const ffmpegBin = Bun.which('ffmpeg');
  if (!ffmpegBin) throw new Error('ffmpeg executable not found on PATH.');

  const tempDir = mkdtempSync(join(parentDir, '.fixture-tmp-'));
  const tempOutput = join(tempDir, 'out.mp4');

  try {
    const proc = Bun.spawnSync([ffmpegBin, ...buildFfmpegArgs(tempOutput)], {
      stdin: 'ignore', stdout: 'ignore', stderr: 'pipe',
    });
    if (proc.exitCode !== 0) {
      const stderr = new TextDecoder().decode(proc.stderr).trim();
      throw new Error(`ffmpeg failed (${proc.exitCode}): ${stderr || 'unknown error'}`);
    }
    if (!statSync(tempOutput).size) throw new Error('ffmpeg produced an empty output file.');
    try {
      linkSync(tempOutput, resolvedOutput);
    } catch (err) {
      if ((err as NodeJS.ErrnoException).code === 'EEXIST') {
        throw new Error(`Refusing to overwrite existing path: ${resolvedOutput}`);
      }
      throw err;
    }
    return resolvedOutput;
  } finally {
    rmSync(tempDir, { recursive: true, force: true });
  }
}

export function runCli(argv: readonly string[] = Bun.argv.slice(2)): number {
  if (argv.includes('-h') || argv.includes('--help')) {
    console.log(USAGE);
    return 0;
  }
  const badFlag = argv.find((a) => a.startsWith('-'));
  if (badFlag) {
    console.error(`Error: Unknown option ${badFlag}\n${USAGE}`);
    return 1;
  }
  if (argv.length !== 1) {
    console.error(`Error: Expected one OUTPUT.mp4 argument.\n${USAGE}`);
    return 1;
  }
  try {
    generateFixture(argv[0] ?? '');
    console.log(`Generated synthetic fixture: ${argv[0]}`);
    return 0;
  } catch (err) {
    console.error(`Error: ${err instanceof Error ? err.message : String(err)}`);
    return 1;
  }
}

if (import.meta.main) {
  process.exitCode = runCli();
}
