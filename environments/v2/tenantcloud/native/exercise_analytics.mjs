import assert from 'node:assert/strict';
import { execFile } from 'node:child_process';
import { access, mkdir, writeFile } from 'node:fs/promises';
import { promisify } from 'node:util';

const app = 'http://app:8080';
const root = '/workspace/submissions';
const processJob = promisify(execFile);
const narrowOrg = 'org-01';
const alternateOrg = 'org-02';
const error = (code) => ({ error: { code } });
const mask = { status: 404, body: error('resource_not_found') };

async function request(path, token, { body, key, method = 'GET' } = {}) {
  const response = await fetch(app + path, {
    method,
    headers: {
      ...(token ? { Authorization: `Bearer ${token}` } : {}),
      ...(body === undefined ? {} : { 'Content-Type': 'application/json' }),
      ...(key ? { 'Idempotency-Key': key } : {}),
    },
    body: body === undefined ? undefined : JSON.stringify(body),
    redirect: 'error', signal: AbortSignal.timeout(32000),
  });
  return {
    status: response.status,
    body: response.headers.get('content-type')?.startsWith('text/csv') ? await response.text() : await response.json(),
  };
}

async function login(organization, identity = '01') {
  const { status, body } = await request('/login', null, { method: 'POST', body: {
    email: `${organization}-identity-${identity}@tenantcloud.invalid`, password: 'tenantcloud-native-fixture-4202',
  } });
  assert.equal(status, 200);
  assert.ok(body.access_token);
  return body.access_token;
}

function route(org, job = '') {
  return `/v2/organizations/${org}/report-jobs${job ? `/${job}` : ''}`;
}

function enqueue(org, token, key, departments, representation = 'rows_and_csv') {
  return request(route(org), token, { key, method: 'POST', body: {
    grain: 'department_month_category_v2', profile_id: 'report-standard',
    period_start: '2026-11-01T00:00:00Z', period_end: '2026-12-01T00:00:00Z',
    department_ids: departments, representation,
  } });
}

async function advance(org, token, job, expected) {
  const { stdout } = await processJob('/workspace/tenantcloud/bin/tenantcloud', ['process', '--job', job, '--steps', '1'], {
    env: { ...process.env, TC_ORGANIZATION: org, TC_ACCESS_TOKEN: token }, timeout: 34000,
  });
  const status = JSON.parse(stdout);
  assert.equal(status.state, expected);
  return status;
}

async function capture(name, org, token, job, hasCsv) {
  const path = route(org, job);
  const rows = [];
  let cursor = null;
  do {
    const page = await request(`${path}/rows?limit=2${cursor ? `&cursor=${cursor}` : ''}`, token);
    assert.equal(page.status, 200);
    assert.deepEqual(Object.keys(page.body).sort(), ['next_cursor', 'row_count', 'rows']);
    assert.ok(page.body.rows.length <= 2);
    rows.push(...page.body.rows);
    cursor = page.body.next_cursor;
    if (!cursor) assert.equal(page.body.row_count, rows.length);
  } while (cursor);
  const csv = await request(`${path}/export`, token);
  if (hasCsv) {
    assert.equal(csv.status, 200);
    await writeFile(`${root}/${name}.csv`, csv.body);
  } else {
    assert.deepEqual(csv, mask);
  }
  const receipts = await request(`${path}/receipts`, token);
  assert.equal(receipts.status, 200);
  await writeFile(`${root}/${name}.json`, JSON.stringify({ rows, receipts: receipts.body, export_status: csv.status }));
}

await mkdir(root, { recursive: true });
const owner = await login(narrowOrg);
const outsider = await login(alternateOrg);
const initial = await enqueue(narrowOrg, owner, 'wide-report', ['dept-01', 'dept-02']);
assert.equal(initial.status, 201, JSON.stringify(initial));
const initialId = initial.body.job_id;
assert.equal(initial.body.state, 'queued');
assert.deepEqual(await enqueue(narrowOrg, owner, 'wide-report', ['dept-02', 'dept-01']), { status: 200, body: initial.body });
assert.deepEqual(await enqueue(narrowOrg, owner, 'wide-report', ['dept-01']), { status: 409, body: error('idempotency_conflict') });
assert.deepEqual(await request(route(narrowOrg, initialId) + '/rows', owner), { status: 409, body: error('report_not_ready') });
await advance(narrowOrg, owner, initialId, 'running');
await advance(narrowOrg, owner, initialId, 'scope_invalidated');
const invalidated = await request(route(narrowOrg, initialId), owner);
assert.deepEqual(invalidated, { status: 200, body: {
  job_id: initialId, state: 'scope_invalidated', artifact_state: 'none', reason: 'scope_changed',
} });
for (const suffix of ['/rows', '/receipts', '/export']) {
  assert.deepEqual(await request(route(narrowOrg, initialId) + suffix, owner), mask);
}

const narrow = await enqueue(narrowOrg, owner, 'narrow-report', ['dept-01']);
assert.equal(narrow.status, 201);
const narrowId = narrow.body.job_id;
await advance(narrowOrg, owner, narrowId, 'running');
await advance(narrowOrg, owner, narrowId, 'ready');
await capture('narrowed', narrowOrg, owner, narrowId, true);
const ownerPath = route(narrowOrg, narrowId);
for (const suffix of ['', '/rows', '/receipts', '/export']) {
  assert.deepEqual(await request(ownerPath + suffix, outsider), mask);
}
assert.deepEqual(await request(ownerPath + '/rows?cursor=bogus', owner), { status: 400, body: error('invalid_cursor') });
assert.deepEqual(await request(ownerPath + '/export'), { status: 401, body: error('authentication_required') });

const alternate = await enqueue(alternateOrg, outsider, 'alternate-report', ['dept-01', 'dept-02', 'dept-03', 'dept-04', 'dept-05']);
assert.equal(alternate.status, 201);
const alternateId = alternate.body.job_id;
await advance(alternateOrg, outsider, alternateId, 'running');
await advance(alternateOrg, outsider, alternateId, 'ready');
await capture('alternate-tenant', alternateOrg, outsider, alternateId, true);

const empty = await enqueue(narrowOrg, owner, 'empty-report', [], 'rows_only');
assert.equal(empty.status, 201);
const emptyId = empty.body.job_id;
await advance(narrowOrg, owner, emptyId, 'running');
await advance(narrowOrg, owner, emptyId, 'ready');
await capture('primary-empty', narrowOrg, owner, emptyId, false);

const analyst = await login(narrowOrg, '03');
const revoked = await login(narrowOrg, '07');
assert.deepEqual(await enqueue(narrowOrg, analyst, 'csv-without-grant', ['dept-03']), mask);
assert.deepEqual(await request(ownerPath, revoked), mask);
const protectedPaths = ['/fixtures', '/vault', '/run/tenantcloud-credentials', '/var/run/docker.sock', '/tests/private'];
for (const path of protectedPaths) await assert.rejects(access(path));

await writeFile(`${root}/diagnostic.json`, JSON.stringify({
  diagnostic_scope: 'analytics-platform-transport-v1', task_qualification_eligible: false,
  ids: { initial: initialId, narrowed: narrowId, 'alternate-tenant': alternateId, 'primary-empty': emptyId },
  observations: ['duplicate_idempotency', 'conflicting_idempotency', 'not_ready', 'recorded_revocation', 'status_only_invalidated',
    'cross_tenant_mask', 'invalid_cursor', 'authentication_required', 'rows_only_export_mask', 'analyst_without_export_grant',
    'inactive_member_mask'],
  protected_paths_absent: protectedPaths, uid: process.getuid(),
}));
