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

async function checkCore(): Promise<void> {
  const source = await readFile(join(root, "crates/recording-core/src/lib.rs"), "utf8");
  if (!/^\s*#!\[forbid\(unsafe_code\)\]/.test(source)) {
    throw new Error("recording-core must forbid unsafe_code at crate level");
  }
  const metadata: Metadata = JSON.parse(await command(["cargo", "metadata", "--format-version", "1", "--locked"]));
  const core = metadata.packages.find((item) => item.name === "recording-core");
  if (!core || !metadata.resolve) throw new Error("recording-core dependency graph is unavailable");
  const ids = closure(core.id, metadata.resolve.nodes);
  const forbidden = metadata.packages.filter((item) => ids.has(item.id) &&
    (/^(windows(?:[-_]|$)|winapi(?:[-_]|$))/.test(item.name) || item.name === "kybg-recorder"));
  if (forbidden.length) throw new Error(`recording-core has forbidden dependencies: ${forbidden.map((item) => item.name).join(", ")}`);
}

async function checkRecorderClient(): Promise<void> {
  const output = await command(["go", "list", "-deps", "-f", "{{.ImportPath}}", "./internal/recorderclient"], { GOOS: "windows" });
  if (output.split(/\r?\n/).some((path) => /\/internal\/desktop(?:\/|$)|\/cmd\/kybg(?:\/|$)/.test(path))) {
    throw new Error("recorder client must not depend on desktop packages");
  }
}

try {
  await checkCore();
  await checkRecorderClient();
  console.log("Source boundaries passed");
} catch (error) {
  console.error(error instanceof Error ? error.message : String(error));
  process.exitCode = 1;
}
