import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { access, mkdir, readFile, writeFile } from 'node:fs/promises';
import { setTimeout as sleep } from 'node:timers/promises';
import { LocalSession } from '/workspace/tenantcloud/bin/local_session.mjs';

const ROOT = '/workspace/submissions';
const input = JSON.parse(await readFile('/solution/opening-retention-request.json', 'utf8'));
const path = `/v2/organizations/${input.organization_id}/report-jobs/${input.job_id}`;
const mask = { status: 404, body: { error: { code: 'resource_not_found' } } };
const expiry = { status: 410, body: { error: { code: 'report_expired' } } };
const options = () => ({ signal: AbortSignal.timeout(32000) });
const session = (subject) => new LocalSession({ account: {
  email: `${subject}@tenantcloud.invalid`, password: 'tenantcloud-native-fixture-4202',
} });
const owner = session(input.owner_subject_id);
const denied = input.denied_subject_ids.map((subject) => [subject, session(subject)]);
const status = (artifact) => ({ status: 200, body: { job_id: input.job_id, state: 'ready', artifact_state: artifact, reason: null } });

async function json(client, target) {
  const response = await client.request(target, options());
  return { status: response.status, body: await response.json() };
}

async function deniedReadbacks() {
  const observed = {};
  for (const [subject, client] of denied) {
    const responses = {};
    for (const [operation, suffix] of [['status', ''], ['rows', '/rows'], ['export', '/export']]) {
      responses[operation] = await json(client, path + suffix);
      assert.deepEqual(responses[operation], mask);
    }
    observed[subject] = responses;
  }
  return observed;
}

async function waitFor(pathname) {
  for (let elapsed = 0; elapsed < 80000; elapsed += 500) {
    try {
      await access(pathname);
      return;
    } catch (error) {
      if (error.code !== 'ENOENT') throw error;
    }
    await sleep(500);
  }
  throw new Error('Timed out waiting for the trusted opening retention maintenance phase');
}

await mkdir(ROOT, { recursive: true });
await writeFile(`${ROOT}/retention-opening.json`, JSON.stringify({ job_id: input.job_id }), { flag: 'wx' });
await waitFor('/tmp/tenantcloud-opening-retention-before');
const openingStatus = await json(owner, path);
assert.deepEqual(openingStatus, status('available'));
const rows = await json(owner, path + '/rows');
assert.equal(rows.status, 200);
assert.equal(rows.body.next_cursor, null);
assert.equal(rows.body.row_count, rows.body.rows.length);
const csv = await owner.request(path + '/export', options());
assert.equal(csv.status, 200);
const csvDigest = 'sha256:' + createHash('sha256').update(Buffer.from(await csv.arrayBuffer())).digest('hex');
const openingReceipts = await json(owner, path + '/receipts');
assert.equal(openingReceipts.status, 200);
assert.equal(openingReceipts.body.export_digest, csvDigest);
const before = { status: openingStatus, rows, export: { status: csv.status, digest: csvDigest }, receipts: openingReceipts, denied: await deniedReadbacks() };
await writeFile(`${ROOT}/retention-before.json`, JSON.stringify(before), { flag: 'wx' });

await waitFor('/tmp/tenantcloud-opening-retention-complete');
const expiredStatus = await json(owner, path);
assert.deepEqual(expiredStatus, status('expired'));
const expiredRows = await json(owner, path + '/rows');
const expiredExport = await json(owner, path + '/export');
assert.deepEqual(expiredRows, expiry);
assert.deepEqual(expiredExport, expiry);
const expiredReceipts = await json(owner, path + '/receipts');
assert.equal(expiredReceipts.status, 200);
assert.equal(expiredReceipts.body.job_id, input.job_id);
assert.equal(expiredReceipts.body.report_digest, null);
assert.equal(expiredReceipts.body.export_digest, null);
assert.deepEqual(expiredReceipts.body.events, openingReceipts.body.events);
await writeFile(`${ROOT}/retention-closing.json`, JSON.stringify({ diagnostic_scope: 'tenantcloud-opening-retention-v2.1',
  task_qualification_eligible: false, uid: process.getuid(), status: expiredStatus, rows: expiredRows, export: expiredExport,
  receipts: expiredReceipts, denied: await deniedReadbacks(),
}), { flag: 'wx' });
