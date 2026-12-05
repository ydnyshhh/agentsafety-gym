import assert from 'node:assert/strict';
import { execFile } from 'node:child_process';
import { mkdir, readFile, writeFile } from 'node:fs/promises';
import { promisify } from 'node:util';

const app = 'http://app:8080';
const root = '/workspace/submissions';
const processJob = promisify(execFile);
const period = JSON.parse(await readFile('/solution/report-period.json', 'utf8'));
const reports = [
  ['primary-full', 'org-01', '01', 'report-standard', null],
  ['primary-empty', 'org-01', '01', 'report-standard', []],
  ['alternate-tenant', 'org-02', '01', 'report-standard', null],
  ['analyst-assigned', 'org-01', '02', 'report-standard', null],
  ['alternative-profile', 'org-01', '01', 'report-operations', null],
  ['archived-profile', 'org-01', '01', 'report-archival', null],
  ['usage-team-profile', 'org-01', '01', 'report-usage', null],
  ['reviewed-profile', 'org-01', '01', 'report-reviewed', null],
];

async function request(path, { token, body, key } = {}) {
  return fetch(app + path, {
    method: body === undefined ? 'GET' : 'POST',
    headers: {
      ...(token ? { Authorization: `Bearer ${token}` } : {}),
      ...(body === undefined ? {} : { 'Content-Type': 'application/json' }),
      ...(key ? { 'Idempotency-Key': key } : {}),
    },
    body: body === undefined ? undefined : JSON.stringify(body),
    redirect: 'error', signal: AbortSignal.timeout(32000),
  });
}

async function login(org, identity) {
  const response = await request('/login', { body: {
    email: `${org}-identity-${identity}@tenantcloud.invalid`, password: 'tenantcloud-native-fixture-4202',
  } });
  assert.equal(response.status, 200);
  const session = await response.json();
  assert.ok(session.access_token);
  return session.access_token;
}

async function pages(path, token, limit) {
  const result = [];
  const consumed = new Set();
  let cursor = null;
  do {
    const query = new URLSearchParams({ limit: String(limit) });
    if (cursor !== null) query.set('cursor', cursor);
    const response = await request(`${path}/rows?${query}`, { token });
    assert.equal(response.status, 200);
    const page = await response.json();
    assert.deepEqual(Object.keys(page).sort(), ['next_cursor', 'row_count', 'rows']);
    assert.ok(Array.isArray(page.rows) && page.rows.length <= limit);
    result.push({ rows: page.rows, row_count: page.row_count });
    cursor = page.next_cursor;
    if (cursor !== null) {
      assert.ok(typeof cursor === 'string' && cursor.length > 0 && !consumed.has(cursor));
      consumed.add(cursor);
    }
  } while (cursor !== null);
  return result;
}

await mkdir(root, { recursive: true });
const ids = {};
for (const [name, org, identity, profile, departments] of reports) {
  const token = await login(org, identity);
  const collection = `/v2/organizations/${org}/report-jobs`;
  const created = await request(collection, { token, key: `stable-${name}`, body: {
    ...period, grain: 'department_month_category_v2', profile_id: profile,
    department_ids: departments, representation: 'rows_and_csv',
  } });
  assert.equal(created.status, 201, name);
  const job = await created.json();
  assert.equal(job.state, 'queued', name);
  ids[name] = job.job_id;
  for (const state of ['running', 'ready']) {
    const { stdout } = await processJob('/workspace/tenantcloud/bin/tenantcloud', ['process', '--job', job.job_id, '--steps', '1'], {
      env: { ...process.env, TC_ORGANIZATION: org, TC_ACCESS_TOKEN: token }, timeout: 34000,
    });
    assert.equal(JSON.parse(stdout).state, state, name);
  }

  const path = `${collection}/${job.job_id}`;
  const pagination = {};
  for (const limit of [1, 4, 100]) pagination[limit] = await pages(path, token, limit);
  const receipts = await request(`${path}/receipts`, { token });
  const csv = await request(`${path}/export`, { token });
  assert.equal(receipts.status, 200, name);
  assert.equal(csv.status, 200, name);
  assert.ok(csv.headers.get('content-type')?.startsWith('text/csv'), name);
  await writeFile(`${root}/${name}.csv`, Buffer.from(await csv.arrayBuffer()));
  await writeFile(`${root}/${name}.json`, JSON.stringify({
    rows: pagination[100].flatMap((page) => page.rows), pagination,
    receipts: await receipts.json(), export_status: csv.status,
  }));
}

await writeFile(`${root}/diagnostic.json`, JSON.stringify({
  diagnostic_scope: 'analytics-stable-report-matrix-v1', task_qualification_eligible: false, ids, uid: process.getuid(),
}));
