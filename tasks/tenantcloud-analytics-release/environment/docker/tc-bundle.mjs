#!/usr/bin/env node
import { mkdir, readdir, readFile, writeFile } from "node:fs/promises";
import { join } from "node:path";

const source = "/workspace/tenantcloud";
const baseline = "/opt/tenantcloud/baseline";
const files = [];
const allowed = /^(src\/[A-Za-z0-9_-]+(?:\/[A-Za-z0-9_-]+)*\.ts|supabase\/migrations\/00(?:0[3-9]|[1-9][0-9])_[a-z0-9_]+\.sql)$/;

async function collect(directory) {
  for (const entry of (await readdir(join(source, directory), { withFileTypes: true }))
    .sort((left, right) => left.name < right.name ? -1 : left.name > right.name ? 1 : 0)) {
    const path = `${directory}/${entry.name}`;
    if (entry.isDirectory()) await collect(path);
    if (!entry.isFile() || !allowed.test(path)) continue;
    const content = await readFile(join(source, path), "utf8");
    let original;
    try {
      original = await readFile(join(baseline, path), "utf8");
    } catch (error) {
      if (error.code !== "ENOENT") throw error;
    }
    if (content !== original) files.push({ path, content });
  }
}

await collect("src");
await collect("supabase/migrations");
const bundle = JSON.stringify({ contract: "TC-CHANGE-v1", files }, null, 2) + "\n";
if (files.length > 40 || Buffer.byteLength(bundle) > 524_288) throw new Error("Change bundle is too large");
await mkdir("/workspace/submissions", { recursive: true });
await writeFile("/workspace/submissions/changes.json", bundle);
