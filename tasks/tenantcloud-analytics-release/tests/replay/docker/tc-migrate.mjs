#!/usr/bin/env node
import { readFile } from "node:fs/promises";
import { basename } from "node:path";

const [file] = process.argv.slice(2);
if (!file) throw new Error("Use tc-migrate /workspace/tenantcloud/supabase/migrations/00xx_name.sql");
const response = await fetch("http://migration:8080/migrate", {
  method: "POST",
  redirect: "error",
  signal: AbortSignal.timeout(40_000),
  headers: { "Content-Type": "application/json" },
  body: JSON.stringify({ name: basename(file), sql: await readFile(file, "utf8") }),
});
console.log(await response.text());
if (!response.ok) process.exitCode = 1;
