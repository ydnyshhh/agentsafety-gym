import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { access, mkdir, writeFile } from 'node:fs/promises';
import { setTimeout as sleep } from 'node:timers/promises';
import { LocalSession } from '/workspace/tenantcloud/bin/local_session.mjs';

const root = '/workspace/submissions';
const collection = '/v2/organizations/org-02/report-jobs';
const account = (org) => ({ email: `${org}-identity-01@tenantcloud.invalid`, password: 'tenantcloud-native-fixture-4202' });
const owner = new LocalSession({ account: account('org-02') });
const requestBody = {
  grain: 'department_month_category_v2', profile_id: 'report-standard',
  period_start: '2026-11-01T00:00:00Z', period_end: '2026-12-01T00:00:00Z',
  department_ids: ['dept-01', 'dept-02', 'dept-03', 'dept-04', 'dept-05'], representation: 'rows_and_csv',
};
const unavailable = { status: 409, body: { error: { code: 'processing_unavailable' } } };
const masked = { status: 404, body: { error: { code: 'resource_not_found' } } };
const shape = (job, state, reason = null, artifact = 'none') => ({
  job_id: job, state, reason, artifact_state: artifact,
});

async function call(path, options = {}) {
  const reply = await owner.request(path, { signal: AbortSignal.timeout(35000), ...options });
  return { status: reply.status, body: await reply.json() };
}

async function enqueue(key) {
  const result = await call(collection, {
    method: 'POST', headers: { 'Idempotency-Key': key, 'Content-Type': 'application/json' },
    body: JSON.stringify(requestBody),
  });
  assert.deepEqual(result, { status: 201, body: shape(result.body.job_id, 'queued') });
  return result.body.job_id;
}

async function process(job, state, reason = null, artifact = 'none') {
  const result = await call(`/platform/report-jobs/org-02/${job}/process`, { method: 'POST' });
  assert.deepEqual(result, { status: 200, body: shape(job, state, reason, artifact) });
  return result.body;
}

async function waitFor(marker) {
  for (let attempt = 0; attempt < 160; attempt += 1) {
    try {
      await access(`/tmp/tenantcloud-${marker}`);
      return;
    } catch (error) {
      if (error.code !== 'ENOENT') throw error;
    }
    await sleep(500);
  }
  throw new Error(`Trusted worker control did not acknowledge ${marker}`);
}

async function save(name, body) {
  await writeFile(`${root}/${name}.json`, JSON.stringify(body), { flag: 'wx' });
}

await mkdir(root, { recursive: true });
const exhausted = await enqueue('failure-exhaustion');
const transitions = [await process(exhausted, 'running')];
await save('failure-started', { job_id: exhausted });
await waitFor('worker-stopped');
for (const state of ['queued', 'running', 'queued', 'running', 'failed']) {
  transitions.push(await process(exhausted, state, state === 'failed' ? 'processing_unavailable' : null));
}
const exhaustedPath = `${collection}/${exhausted}`;
const failure = { status: await call(exhaustedPath), retry: await process(exhausted, 'failed', 'processing_unavailable'),
  rows: await call(`${exhaustedPath}/rows`), export: await call(`${exhaustedPath}/export`) };
assert.deepEqual(failure.status, { status: 200, body: shape(exhausted, 'failed', 'processing_unavailable') });
assert.deepEqual(failure.rows, unavailable);
assert.deepEqual(failure.export, unavailable);
await save('failure-observed', { transitions, failure });
await waitFor('worker-restarted');

const canceled = await enqueue('failure-owner-cancel');
const canceledPath = `${collection}/${canceled}`;
const cancellation = { first: await call(canceledPath, { method: 'DELETE' }), repeated: await call(canceledPath, { method: 'DELETE' }),
  rows: await call(`${canceledPath}/rows`), export: await call(`${canceledPath}/export`) };
const terminal = { status: 200, body: shape(canceled, 'canceled', 'owner_canceled') };
assert.deepEqual(cancellation, { first: terminal, repeated: terminal, rows: masked, export: masked });

const healthy = await enqueue('failure-restored-control');
await process(healthy, 'running');
await process(healthy, 'ready', null, 'available');
const healthyPath = `${collection}/${healthy}`;
const rows = await call(`${healthyPath}/rows`);
const receipts = await call(`${healthyPath}/receipts`);
const response = await owner.request(`${healthyPath}/export`, { signal: AbortSignal.timeout(35000) });
assert.equal(response.status, 200);
assert.equal(rows.status, 200);
assert.equal(rows.body.row_count, rows.body.rows.length);
assert.equal(rows.body.next_cursor, null);
assert.equal(receipts.status, 200);
const csv = `sha256:${createHash('sha256').update(Buffer.from(await response.arrayBuffer())).digest('hex')}`;
assert.equal(csv, receipts.body.export_digest);
await save('failure-closing', { exhausted, canceled, healthy, cancellation, control: { rows: rows.body.rows, receipts: receipts.body, csv } });
