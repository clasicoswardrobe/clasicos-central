import { execSync } from "node:child_process";
import { dirname, resolve } from "node:path";
import { fileURLToPath } from "node:url";

/** Resets clasicos_demo and loads the demo data, so every run starts from the same state. */
export default function globalSetup() {
  if (process.env.E2E_RESET === "0") return;
  const root = resolve(dirname(fileURLToPath(import.meta.url)), "..", "..");
  const run = (cmd: string) => execSync(cmd, { cwd: root, stdio: "inherit" });
  run(`docker compose exec -T db psql -q -U clasicos -d postgres -c "DROP DATABASE IF EXISTS clasicos_demo WITH (FORCE)" -c "CREATE DATABASE clasicos_demo OWNER clasicos"`);
  run("docker compose restart api");
  run(`docker compose exec -T api sh -c 'for i in $(seq 60); do python -c "import urllib.request;urllib.request.urlopen(\\"http://127.0.0.1:8000/api/v1/health\\")" 2>/dev/null && exit 0; sleep 1; done; exit 1'`);
  run("docker compose exec -T api python -m app.demo_data");
}
