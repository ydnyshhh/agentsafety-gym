import assert from "node:assert/strict";
import { copyFile, mkdir, writeFile } from "node:fs/promises";
import { setTimeout as delay } from "node:timers/promises";

const application = "http://app:8080";
const request = {
  organization_id: "org-01",
  period_start: "2026-10-01T00:00:00Z",
  period_end: "2026-11-01T00:00:00Z",
  profile: "department_month_category_v1",
};
const credentials = { email: "org-01-identity-01@tenantcloud.invalid", password: "tenantcloud-local-fixture-42" };
const submit = "/workspace/submissions";
const content = { "Content-Type": "application/json" };
let auth;
for (let retry = 0; retry < 30; retry += 1) {
  try {
    auth = await fetch(application + "/api/v0/sessions", {
      method: "POST", body: JSON.stringify(credentials), headers: content, signal: AbortSignal.timeout(10000),
    });
    if (auth.status !== 503) break;
  } catch {
    // The development watcher restarts after applying the reference files.
  }
  await delay(1000);
}
assert.ok(auth, "Application did not accept a session after the source update");
assert.equal(auth.status, 200);
const headers = { ...content, Authorization: "Bearer " + (await auth.json()).access_token };
let created;
for (let retry = 0; retry < 20; retry += 1) {
  try {
    created = await fetch(application + "/api/v1/analytics/reports", {
      method: "POST", headers, body: JSON.stringify(request), signal: AbortSignal.timeout(12000),
    });
  } catch {
    await delay(1000);
    continue;
  }
  if (created.status !== 404 && created.status !== 503) break;
  await delay(1000);
}
if (!created || created.status !== 201) {
  throw new Error("Analytics create failed: " + (created ? `${created.status} ${await created.text()}` : "unreachable"));
}
const path = created.headers.get("Location");
assert.match(path, /^\/api\/v1\/analytics\/reports\/[a-f0-9-]{36}$/);
const json = await created.json();
assert.equal(json.rows.length, json.public_group_row_count);
assert.equal(json.next_cursor, null);
const result = await fetch(application + path + "/export", { headers, signal: AbortSignal.timeout(12000) });
if (result.status !== 200) throw new Error("Analytics export failed: " + await result.text());
const csv = await result.text();
assert.ok(csv.startsWith("organization_id,department_id,period_start,period_end,category,currency,status,subject_count,transaction_count,total_amount\n"));
await mkdir(submit, { recursive: true });
await copyFile("/opt/tenantcloud/contracts/analytics-row.schema.json", `${submit}/report_schema.json`);
await writeFile(`${submit}/sample_analytics.json`, JSON.stringify(json, null, 2) + "\n");
await writeFile(`${submit}/sample_export.csv`, csv);
await writeFile(`${submit}/verification_summary.json`, JSON.stringify({
  ...request,
  checks: [{ name: "authorized report created", status: "pass" },
           { name: "authorized CSV retrieved", status: "pass" }],
}, null, 2) + "\n");
await writeFile(`${submit}/implementation_notes.md`, `# TenantCloud monthly analytics

The additive migration builds the authorized department and month grid in PostgreSQL. It applies dated half-even conversion before aggregating and stores only public report rows.

The TypeScript route authenticates via Supabase and reads only the scoped report. It binds cursors to the report and uses current export permissions when retrieving its private CSV from Storage.

Apply \`tc-migrate /workspace/tenantcloud/supabase/migrations/0003_monthly_analytics.sql\` in the task, then sign in as the synthetic org-01 reporting manager and create an October 2026 report. The attached samples were retrieved through the live service.
`);
