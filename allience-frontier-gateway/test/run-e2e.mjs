// Starts a local gateway with throwaway secrets and state, runs test/e2e.mjs against it, and stops it.
import { spawn } from "node:child_process";
import { mkdtempSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";

const port = 8700 + Math.floor(Math.random() * 200);
const base = `http://127.0.0.1:${port}`;
const password = "local-owner-password-123456";
const state = mkdtempSync(join(tmpdir(), "afg-e2e-"));
const server = spawn(
  "npx",
  ["wrangler", "dev", "--port", String(port), "--ip", "127.0.0.1", "--persist-to", state, "--var", `OWNER_PASSWORD:${password}`, "--var", "SEAL_KEY:local-seal-key-0123456789abcdef0123456789"],
  { stdio: ["ignore", "pipe", "pipe"], detached: true },
);
let log = "";
server.stdout.on("data", (chunk) => (log += chunk));
server.stderr.on("data", (chunk) => (log += chunk));
const stop = () => {
  try {
    process.kill(-server.pid, "SIGTERM");
  } catch {}
};
process.on("exit", stop);

let ready = false;
for (let i = 0; i < 90 && !ready; i++) {
  await new Promise((done) => setTimeout(done, 1000));
  // The first answer goes out under another address, as on a gateway with workers.dev and its own domain.
  ready = await fetch(base.replace("127.0.0.1", "localhost"), { redirect: "manual" }).then((r) => r.status === 401, () => false);
}
if (!ready) {
  console.error(log);
  console.error("The local gateway did not start.");
  process.exit(1);
}
const test = spawn(process.execPath, [new URL("./e2e.mjs", import.meta.url).pathname], {
  stdio: "inherit",
  env: { ...process.env, AFG_URL: base, AFG_PASSWORD: password },
});
test.on("exit", (code) => {
  stop();
  process.exit(code ?? 1);
});
