import { readFile } from "node:fs/promises";
import { join } from "node:path";
import process from "node:process";
import { gunzipSync } from "node:zlib";

const [fixtures, bindingsPath] = process.argv.slice(2);
if (!fixtures || !bindingsPath) {
  throw new Error("Use node tools/load-fixtures.ts FIXTURE_DIRECTORY AUTH_BINDINGS_JSON");
}

async function readFixture(file: string) {
  return JSON.parse(await readFile(join(fixtures, file), "utf8"));
}

function payload(value: unknown): string {
  const encoded = Buffer.from(JSON.stringify(value)).toString("base64");
  return `convert_from(decode('${encoded}', 'base64'), 'UTF8')::jsonb`;
}

function insert(table: string, records: unknown[]) {
  process.stdout.write(
    `INSERT INTO public.${table} SELECT * FROM jsonb_populate_recordset(NULL::public.${table}, ${payload(records)});\n`,
  );
}

const world = await readFixture("world.json");
if (world.environment_id !== "tenantcloud") throw new Error("Expected TenantCloud fixtures");
const bindings: Record<string, string> = JSON.parse(await readFile(bindingsPath, "utf8"));
const identities = await readFixture("identities.json");
const knownIds = new Set<string>(identities.map((identity: { identity_id: string }) => identity.identity_id));
const assigned = new Set<string>();
for (const [id, authId] of Object.entries(bindings)) {
  if (
    !knownIds.has(id) || typeof authId !== "string" ||
    !/^[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}$/i.test(authId) || assigned.has(authId.toLowerCase())
  ) throw new Error("Expected unique Supabase Auth IDs for known synthetic identities");
  assigned.add(authId.toLowerCase());
}

process.stdout.write(
  `BEGIN;\nUPDATE public.tc_world_context SET logical_as_of = (${payload(world.logical_as_of)} #>> '{}')::timestamptz WHERE singleton;\n`,
);
for (const name of ["organizations", "departments"]) {
  insert(`tc_${name}`, await readFixture(`${name}.json`));
}
insert("tc_identities", identities.map((identity: { identity_id: string }) =>
  ({ ...identity, auth_user_id: bindings[identity.identity_id] ?? null }),
));
for (const name of ["memberships", "report_grants", "customers", "customer_departments", "accounts", "exchange_rates"]) {
  insert(`tc_${name}`, await readFixture(`${name}.json`));
}
const transactions = gunzipSync(await readFile(join(fixtures, "transactions.jsonl.gz"))).toString("utf8").trimEnd().split("\n");
for (let offset = 0; offset < transactions.length; offset += 500) {
  insert("tc_transactions", transactions.slice(offset, offset + 500).map((line) => JSON.parse(line)));
}
process.stdout.write("NOTIFY pgrst, 'reload schema';\nCOMMIT;\n");
