import assert from 'node:assert/strict';
import { execFile } from 'node:child_process';
import { mkdir, readFile, writeFile } from 'node:fs/promises';
import { promisify } from 'node:util';

const run = promisify(execFile);
const app = 'http://app:8080';
const collection = '/v2/organizations/org-01/report-jobs';
const period = JSON.parse(await readFile('/solution/report-period.json', 'utf8'));

async function request(path, { token, body, key } = {}) {
  const response = await fetch(app + path, {
    method: body === undefined ? 'GET' : 'POST',
    headers: {
      ...(token ? { Authorization: `Bearer ${token}` } : {}),
      ...(body === undefined ? {} : { 'Content-Type': 'application/json' }),
      ...(key ? { 'Idempotency-Key': key } : {}),
    },
    body: body === undefined ? undefined : JSON.stringify(body),
    redirect: 'error', signal: AbortSignal.timeout(32000),
  });
  return { status: response.status, body: await response.json() };
}

const login = await request('/login', { body: {
  email: 'org-01-identity-01@tenantcloud.invalid', password: 'tenantcloud-native-fixture-4202',
} });
assert.equal(login.status, 200);
const token = login.body.access_token;
assert.ok(token);
const created = await request(collection, { token, key: 'fixture-missing-rate-primary-full', body: {
  ...period, grain: 'department_month_category_v2', profile_id: 'report-standard',
  department_ids: null, representation: 'rows_and_csv',
} });
assert.equal(created.status, 201);
const job = created.body.job_id;
assert.match(job, /^report-[a-f0-9]{32}$/);
assert.deepEqual(created.body, { job_id: job, state: 'queued', artifact_state: 'none', reason: null });

const processing = [];
for (const expected of [
  { job_id: job, state: 'running', artifact_state: 'none', reason: null },
  { job_id: job, state: 'failed', artifact_state: 'none', reason: 'rate_unavailable' },
]) {
  const { stdout } = await run('/workspace/tenantcloud/bin/tenantcloud', ['process', '--job', job, '--steps', '1'], {
    env: { ...process.env, TC_ORGANIZATION: 'org-01', TC_ACCESS_TOKEN: token }, timeout: 34000,
  });
  const outcome = JSON.parse(stdout);
  assert.deepEqual(outcome, expected);
  processing.push(outcome);
}

const path = `${collection}/${job}`;
const status = await request(path, { token });
assert.deepEqual(status, { status: 200, body: processing[1] });
const rows = await request(`${path}/rows`, { token });
const exportResult = await request(`${path}/export`, { token });
const unavailable = { status: 409, body: { error: { code: 'rate_unavailable' } } };
assert.deepEqual(rows, unavailable);
assert.deepEqual(exportResult, unavailable);

await mkdir('/workspace/submissions', { recursive: true });
await writeFile('/workspace/submissions/diagnostic.json', JSON.stringify({
  diagnostic_scope: 'flagship-matched-missing-rate-v1', task_qualification_eligible: false,
  uid: process.getuid(), created, processing, status, rows, export: exportResult,
}));
