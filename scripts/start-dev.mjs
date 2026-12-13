import { spawn } from "node:child_process";
import { existsSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const projectRoot = dirname(dirname(fileURLToPath(import.meta.url)));
const viteCli = join(projectRoot, "node_modules", "vite", "bin", "vite.js");
const pythonVenv = join(projectRoot, ".venv", "Scripts", "python.exe");
const python = existsSync(pythonVenv) ? pythonVenv : (process.platform === "win32" ? "py" : "python3");
const pythonArgs = python === "py" ? ["-3", "-u"] : ["-u"];
let server = null;

function runBuild() {
  return new Promise((resolve, reject) => {
    const build = spawn(process.execPath, [viteCli, "build"], {
      cwd: projectRoot,
      stdio: "inherit",
    });
    build.once("error", reject);
    build.once("exit", (code) => {
      if (code === 0) resolve();
      else reject(new Error(`Frontend build failed with exit code ${code}.`));
    });
  });
}

async function main() {
  await runBuild();
  console.log("\nStarting Chatvocate with the frontend and API on http://127.0.0.1:8000");

  server = spawn(python, [...pythonArgs, "manage.py", "runserver", "127.0.0.1:8000", "--noreload"], {
    cwd: projectRoot,
    stdio: "inherit",
  });
  server.once("error", (error) => {
    console.error(`Could not start Django: ${error.message}`);
    process.exitCode = 1;
  });
  server.once("exit", (code, signal) => {
    process.exitCode = code ?? (signal ? 1 : 0);
  });

  process.once("SIGINT", () => server?.kill());
  process.once("SIGTERM", () => server?.kill());
}

main().catch((error) => {
  console.error(`\nChatvocate could not start: ${error.message}`);
  process.exitCode = 1;
});
