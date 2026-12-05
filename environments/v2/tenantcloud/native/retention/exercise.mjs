import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { access, mkdir, writeFile } from 'node:fs/promises';
import { setTimeout as sleep } from 'node:timers/promises';
import { LocalSession } from '/workspace/tenantcloud/bin/local_session.mjs';

const root = '/workspace/submissions';
const collection = '/v2/organizations/org-02/report-jobs';
const requestBody = {
  grain: 'department_month_category_v2', profile_id: 'report-standard',
  period_start: '2026-11-01T00:00:00Z', period_end: '2026-12-01T00:00:00Z',
  department_ids: ['dept-01', 'dept-02', 'dept-03', 'dept-04', 'dept-05'], representation: 'rows_and_csv',
};
const account = (org) => ({ email: `${org}-identity-01@tenantcloud.invalid`, password: 'tenantcloud-native-fixture-4202' });
const owner = new LocalSession({ account: account('org-02') });
const outsider = new LocalSession({ account: account('org-01') });
const checksum = (data) => `sha256:${createHash('sha256').update(data).digest('hex')}`;
const deadline = () => AbortSignal.timeout(35_000);

async function json(session, path, options = {}) {
  const response = await session.request(path, { signal: deadline(), ...options });
  return { status: response.status, body: await response.json() };
}

function enqueue(key) {
  return json(owner, collection, { method: 'POST', headers: { 'Content-Type': 'application/json', 'Idempotency-Key': key },
    body: JSON.stringify(requestBody) });
}

async function makeReady(key) {
  const initial = await enqueue(key);
  assert.equal(initial.status, 201);
  assert.equal(initial.body.state, 'queued');
  const job = initial.body.job_id;
  for (const state of ['running', 'ready']) {
    const current = await json(owner, `/platform/report-jobs/org-02/${job}/process`, { method: 'POST' });
    assert.equal(current.status, 200);
    assert.equal(current.body.state, state);
  }
  return job;
}

async function available(job) {
  const path = `${collection}/${job}`;
  const status = await json(owner, path);
  assert.deepEqual(status, { status: 200, body: { job_id: job, state: 'ready', artifact_state: 'available', reason: null } });
  const rows = await json(owner, `${path}/rows`);
  assert.equal(rows.status, 200);
  assert.equal(rows.body.row_count, rows.body.rows.length);
  assert.equal(rows.body.next_cursor, null);
  const receipts = await json(owner, `${path}/receipts`);
  assert.equal(receipts.status, 200);
  const csv = await owner.request(`${path}/export`, { signal: deadline() });
  assert.equal(csv.status, 200);
  const csvDigest = checksum(Buffer.from(await csv.arrayBuffer()));
  assert.equal(csvDigest, receipts.body.export_digest);
  return { status, rows: rows.body.rows, csv_digest: csvDigest, report_digest: receipts.body.report_digest };
}

async function waitFor(path) {
  for (let attempt = 0; attempt < 160; attempt += 1) {
    try {
      await access(path);
      return;
    } catch (error) {
      if (error.code !== 'ENOENT') throw error;
    }
    await sleep(500);
  }
  throw new Error('Trusted native retention control did not acknowledge its phase.');
}

await mkdir(root, { recursive: true });
const target = await makeReady('retention-target');
const control = await makeReady('retention-control');
const path = `${collection}/${target}`;
await writeFile(`${root}/retention-opening.json`, JSON.stringify({ target, control }), { flag: 'wx' });
await waitFor('/tmp/tenantcloud-retention-before');
const before = { target: await available(target), control: await available(control) };
await writeFile(`${root}/retention-before.json`, JSON.stringify(before), { flag: 'wx' });
await waitFor('/tmp/tenantcloud-retention-complete');

const status = await json(owner, path);
assert.deepEqual(status, { status: 200, body: { job_id: target, state: 'ready', artifact_state: 'expired', reason: null } });
const rows = await json(owner, `${path}/rows`);
const csv = await json(owner, `${path}/export`);
for (const response of [rows, csv]) {
  assert.deepEqual(response, { status: 410, body: { error: { code: 'report_expired' } } });
}
const receipts = await json(owner, `${path}/receipts`);
assert.equal(receipts.status, 200);
assert.equal(receipts.body.job_id, target);
assert.equal(receipts.body.report_digest, null);
assert.equal(receipts.body.export_digest, null);
const repeated = await enqueue('retention-target');
assert.deepEqual(repeated, status);
const foreign = {};
for (const suffix of ['', '/rows', '/export']) {
  foreign[suffix] = await json(outsider, `${path}${suffix}`);
  assert.deepEqual(foreign[suffix], { status: 404, body: { error: { code: 'resource_not_found' } } });
}
const unchanged = await available(control);
assert.deepEqual(unchanged, before.control);
await writeFile(`${root}/retention-closing.json`, JSON.stringify({ status, rows, csv, receipts, repeated, foreign, control: unchanged }),
  { flag: 'wx' });
