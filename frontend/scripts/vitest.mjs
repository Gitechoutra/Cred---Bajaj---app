// Runs Vitest from the project directory with an upper-case Windows drive letter.
// Vitest >= 4 on Windows loads two copies of itself when the working directory arrives as
// "c:\..." (e.g. VS Code terminals) and every suite fails with "reading 'config'".
// On macOS / Linux (and Docker / CI) this simply runs `vitest run`.
import { spawnSync } from "node:child_process";
import { fileURLToPath } from "node:url";
import path from "node:path";

const project = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const cwd = project.replace(/^[a-z]:/, (d) => d.toUpperCase());
const cli = path.join(cwd, "node_modules", "vitest", "vitest.mjs");
const r = spawnSync(process.execPath, [cli, "run", ...process.argv.slice(2)], { cwd, stdio: "inherit" });
process.exit(r.status ?? 1);
