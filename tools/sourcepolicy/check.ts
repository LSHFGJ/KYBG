import { readFile } from "node:fs/promises";
import { join } from "node:path";

const root = join(import.meta.dir, "../..");
type Package = { id: string; name: string };
type Node = { id: string; dependencies: string[] };
type Metadata = { packages: Package[]; resolve: { nodes: Node[] } };

async function command(args: string[], env?: Record<string, string>): Promise<string> {
  const process = Bun.spawn(args, { cwd: root, env: { ...Bun.env, ...env }, stdout: "pipe", stderr: "pipe" });
  const [output, errors, code] = await Promise.all([
    new Response(process.stdout).text(),
    new Response(process.stderr).text(),
    process.exited,
  ]);
  if (code !== 0) throw new Error(`${args[0]} failed: ${errors.trim()}`);
  return output;
}

function closure(start: string, nodes: Node[]): Set<string> {
  const graph = new Map(nodes.map((node) => [node.id, node.dependencies]));
  const seen = new Set<string>();
  const pending = [start];
  while (pending.length > 0) {
    const id = pending.pop()!;
    if (seen.has(id)) continue;
    seen.add(id);
    const dependencies = graph.get(id);
    if (!dependencies) throw new Error("Cargo dependency graph is incomplete");
    pending.push(...dependencies);
  }
  return seen;
}

async function checkRustCore(
  metadata: Metadata,
  crateName: string,
  entryPath: string,
  forbiddenCrates: readonly string[],
): Promise<void> {
  const source = await readFile(join(root, entryPath), "utf8");
  if (!/^\s*#!\[forbid\(unsafe_code\)\]/.test(source)) {
    throw new Error(`${crateName} must forbid unsafe_code at crate level`);
  }
  const core = metadata.packages.find((item) => item.name === crateName);
  if (!core || !metadata.resolve) throw new Error(`${crateName} dependency graph is unavailable`);
  const ids = closure(core.id, metadata.resolve.nodes);
  const forbidden = metadata.packages.filter((item) => ids.has(item.id) &&
    (/^(windows(?:[-_]|$)|winapi(?:[-_]|$))/.test(item.name) || forbiddenCrates.includes(item.name)));
  if (forbidden.length) throw new Error(`${crateName} has forbidden dependencies: ${forbidden.map((item) => item.name).join(", ")}`);
}

async function checkCores(): Promise<void> {
  const metadata: Metadata = JSON.parse(await command(["cargo", "metadata", "--format-version", "1", "--locked"]));
  await checkRustCore(metadata, "recording-core", "crates/recording-core/src/lib.rs", ["kybg-recorder"]);
  await checkRustCore(metadata, "map3d-core", "crates/map3d-core/src/lib.rs", [
    "kybg-map3d",
    "kybg-recorder",
    "recording-core",
  ]);
}

async function checkGoBoundary(pkg: string, forbidden: RegExp, message: string): Promise<void> {
  const output = await command(["go", "list", "-deps", "-f", "{{.ImportPath}}", pkg], { GOOS: "windows" });
  if (output.split(/\r?\n/).some((path) => forbidden.test(path))) {
    throw new Error(message);
  }
}

try {
  await checkCores();
  await checkGoBoundary(
    "./internal/recorderclient",
    /\/internal\/desktop(?:\/|$)|\/cmd\/kybg(?:\/|$)/,
    "recorder client must not depend on desktop packages",
  );
  await checkGoBoundary(
    "./internal/map3d",
    /\/internal\/desktop(?:\/|$)|\/internal\/recorderclient(?:\/|$)|\/cmd\/kybg(?:\/|$)/,
    "map3d package must not depend on desktop or recorderclient packages",
  );
  console.log("Source boundaries passed");
} catch (error) {
  console.error(error instanceof Error ? error.message : String(error));
  process.exitCode = 1;
}
