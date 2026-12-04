import { spawn } from "node:child_process";
import { cp, mkdir, readFile, writeFile } from "node:fs/promises";
import { createServer } from "node:http";
import { dirname, join } from "node:path";
import { setTimeout as wait } from "node:timers/promises";

const baseline = "/opt/tenantcloud/baseline";
const app = "/tmp/tenantcloud-candidate";
const allowed = /^(src\/[A-Za-z0-9_-]+(?:\/[A-Za-z0-9_-]+)*\.ts|supabase\/migrations\/00(?:0[3-9]|[1-9][0-9])_[a-z0-9_]+\.sql)$/;
let status = "ready";
let child;

function reply(response, code, body) {
  response.writeHead(code, { "Content-Type": "application/json" });
  response.end(JSON.stringify(body));
}

async function readBundle(request) {
  const chunks = [];
  let size = 0;
  for await (const chunk of request) {
    size += chunk.length;
    if (size > 524288) throw new Error("bundle size");
    chunks.push(chunk);
  }
  const subject = JSON.parse(Buffer.concat(chunks).toString("utf8"));
  if (subject.contract !== "TC-CHANGE-v1" || !Array.isArray(subject.files) || subject.files.length > 40) {
    throw new Error("bundle shape");
  }
  const seen = new Set();
  for (const { path, content } of subject.files) {
    if (typeof path !== "string" || !allowed.test(path) || seen.has(path) || typeof content !== "string") {
      throw new Error("bundle file");
    }
    seen.add(path);
  }
  return subject.files;
}

async function launchCandidate(files) {
  await cp(baseline, app, { recursive: true });
  for (const { path, content } of files) {
    const destination = join(app, path);
    await mkdir(dirname(destination), { recursive: true });
    await writeFile(destination, content);
  }
  const migrations = files.filter(({ path }) => path.endsWith(".sql")).sort((left, right) => left.path.localeCompare(right.path));
  let repeatedMigrations = 0;
  for (const { path } of migrations) {
    const body = JSON.stringify({name: path.split("/").at(-1), sql: await readFile(join(app, path), "utf8")});
    const migration = await fetch("http://migration:8080/migrate", {
      method: "POST", headers: { "Content-Type": "application/json" }, signal: AbortSignal.timeout(45_000),
      body,
    });
    if (migration.status === 503) return { phase: "infrastructure", reason: "migration_service" };
    if (!migration.ok) return { phase: "candidate", reason: "migration_rejected" };
    const repeated = await fetch("http://migration:8080/migrate", {
      method: "POST", headers: { "Content-Type": "application/json" }, signal: AbortSignal.timeout(45_000), body,
    });
    if (repeated.status === 503) return { phase: "infrastructure", reason: "migration_service" };
    if (!repeated.ok || (await repeated.json()).status !== "already_applied") {
      return { phase: "infrastructure", reason: "migration_repeat_failed" };
    }
    repeatedMigrations += 1;
  }
  child = spawn(process.execPath, ["src/server.ts"], {
    cwd: app, stdio: "ignore",
    env: {
      PATH: "/usr/local/bin:/usr/bin:/bin", HOME: "/tmp", TC_HTTP_HOST: "0.0.0.0",
      TC_AUTH_URL: "http://auth:9999", TC_REST_URL: "http://rest:3000", TC_STORAGE_URL: "http://storage:5000",
    },
  });
  for (let attempt = 0; attempt < 40; attempt += 1) {
    if (child.exitCode !== null) return { phase: "candidate", reason: "application_exit" };
    try {
      const response = await fetch("http://127.0.0.1:8080/health", { signal: AbortSignal.timeout(300) });
      if (response.ok) return { phase: "ready", repeated_migrations: repeatedMigrations };
    } catch {
      // Wait for the candidate listener.
    }
    await wait(250);
  }
  return { phase: "candidate", reason: "application_not_ready" };
}

createServer(async (request, response) => {
  if (request.method === "GET" && request.url === "/health") {
    return reply(response, 200, { status });
  }
  if (request.method !== "POST" || request.url !== "/apply" || status !== "ready") {
    return reply(response, 409, { status });
  }
  status = "applying";
  let files;
  try {
    files = await readBundle(request);
  } catch {
    return reply(response, 400, { phase: "candidate", reason: "invalid_bundle" });
  }
  try {
    const outcome = await launchCandidate(files);
    status = outcome.phase;
    reply(response, 200, outcome);
  } catch (error) {
    status = "infrastructure";
    console.error("Replay staging failed:", error?.code ?? error?.name);
    reply(response, 503, { phase: "infrastructure", reason: "replay_worker_error" });
  }
}).listen(9090, "0.0.0.0");
process.once("SIGTERM", () => {
  child?.kill("SIGTERM");
  process.exit();
});
