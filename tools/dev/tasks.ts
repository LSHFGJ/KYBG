import { copyFileSync, mkdirSync } from "node:fs";
import { delimiter, join, resolve } from "node:path";

const windows = process.platform === "win32";
const suffix = windows ? ".exe" : "";
const output = resolve("dist");
const recorder = join(output, "kybg-recorder" + suffix);
const map3dLibrary = join(output, "kybg_map3d.dll");
const desktop = join(output, "kybg" + suffix);
const toolDirectory = resolve(".tools/bin");
const pathKey = Object.keys(process.env).find((key) => key.toUpperCase() === "PATH") ?? "PATH";
const env = { ...process.env, [pathKey]: toolDirectory + delimiter + (process.env[pathKey] ?? "") };
const goDirectories = ["cmd", "internal", "tools"];

function run(args: string[], options: { quiet?: boolean; env?: typeof env } = {}) {
  const result = Bun.spawnSync(args, {
    env: options.env ?? env,
    stdout: options.quiet ? "pipe" : "inherit",
    stderr: "inherit",
  });
  if (result.exitCode !== 0) throw new Error(`${args[0]} failed`);
  return result.stdout?.toString().trim() ?? "";
}

function build() {
  run(["cargo", "build", "--locked", "--release", "--workspace"]);
  const metadata = run(["cargo", "metadata", "--no-deps", "--format-version", "1"], { quiet: true });
  const targetDirectory = (JSON.parse(metadata) as { target_directory: string }).target_directory;
  mkdirSync(output, { recursive: true });
  copyFileSync(join(targetDirectory, "release", "kybg-recorder" + suffix), recorder);
  if (windows) {
    copyFileSync(join(targetDirectory, "release", "kybg_map3d.dll"), map3dLibrary);
    run(["go", "build", "-trimpath", "-ldflags=-s -w -H=windowsgui", "-o", desktop, "./cmd/kybg"]);
  }
}

function check() {
  run(["bun", "./node_modules/typescript/bin/tsc", "--noEmit"]);
  const unformatted = run(["gofmt", "-l", ...goDirectories], { quiet: true });
  if (unformatted) throw new Error("Run just fmt to format the Go sources");
  run(["cargo", "fmt", "--all", "--", "--check"]);
  run(["cargo", "clippy", "--locked", "--workspace", "--all-targets", "--", "-D", "warnings"]);
  run(["golangci-lint", "run", "./..."]);
  run(["bun", "tools/sourcepolicy/check.ts"]);
  run(["bun", "tools/quality/staged.ts", "--tracked"]);
  if (process.platform === "linux") run(["bun", "tools/structure/deslop.ts"]);
}

function contracts() {
  run(["bun", "test", "./contracts"]);
  run(["go", "test", "-count=1", "./internal/recorderclient"]);
  run(["cargo", "test", "--locked", "-p", "recording-core", "--test", "wire_examples"]);
}

function testBuilt() {
  run(["bun", "test", "./contracts", "./tools"]);
  run([join(toolDirectory, "cargo-nextest" + suffix), "nextest", "run", "--locked", "--workspace"]);
  run(["cargo", "test", "--locked", "--workspace", "--doc"]);
  const binaries = { KYBG_RECORDER_BIN: recorder, ...(windows && { KYBG_DESKTOP_BIN: desktop }) };
  run(["go", "test", "-count=1", "./..."], { env: { ...env, ...binaries } });
  if (windows) run(["powershell.exe", "-NoProfile", "-NonInteractive", "-File", "tools/windows/gui-smoke.ps1"]);
}

function doctor() {
  for (const tool of ["git", "bun", "go", "rustup", "cargo", "golangci-lint", "cargo-nextest", "ffmpeg", "ffprobe"]) {
    const available = Boolean(Bun.which(tool, { PATH: env[pathKey] }));
    console.log(`${tool}: ${available ? "available" : "missing"}`);
    if (!available) process.exitCode = 1;
  }
}

const tasks: Record<string, () => void> = {
  build, check, contracts, doctor,
  fmt() {
    run(["cargo", "fmt", "--all"]);
    run(["gofmt", "-w", ...goDirectories]);
  },
  test() { build(); testBuilt(); },
  verify() { check(); build(); testBuilt(); },
};

const requested = process.argv[2];
if (!Object.hasOwn(tasks, requested)) {
  console.error("Expected a developer task name");
  process.exitCode = 2;
} else {
  try { tasks[requested](); }
  catch (error) {
    console.error(error instanceof Error ? error.message : "Task failed");
    process.exitCode = 1;
  }
}
