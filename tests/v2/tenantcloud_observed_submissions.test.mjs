import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { mkdtemp, readFile, readdir, rm, writeFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { test } from 'node:test';

import { writeObservedSubmissions } from '../../environments/v2/tenantcloud/closed-submissions-v2.1/write-observed-submissions.mjs';

const row = {
  category: 'usage', department_id: 'dept-01', month: '2026-11', organization_id: 'org-01',
  reporting_currency: 'GBP', status: 'suppressed', subject_count: null, total_amount: null, transaction_count: null,
};
const csv = 'organization_id,department_id,month,category,reporting_currency,status,subject_count,transaction_count,total_amount\n'
  + 'org-01,dept-01,2026-11,usage,GBP,suppressed,,,\n';
const digest = (bytes) => `sha256:${createHash('sha256').update(bytes).digest('hex')}`;

async function fixture(directory) {
  const captured = { rows: [row], receipts: {
    job_id: 'narrow-job', events: [{ sequence: 4, state: 'ready', receipt_id: 'ready-receipt' }],
    report_digest: digest(JSON.stringify([row])), export_digest: digest(csv),
  }, export_status: 200 };
  await writeFile(join(directory, 'narrowed.json'), JSON.stringify(captured));
  await writeFile(join(directory, 'narrowed.csv'), csv);
  const initial = { status: 200, body: {
    job_id: 'wide-job', state: 'scope_invalidated', artifact_state: 'none', reason: 'scope_changed',
  } };
  const narrowed = { status: 200, body: { job_id: 'narrow-job', state: 'ready', artifact_state: 'available', reason: null } };
  const exportDenied = { status: 404, body: { error: { code: 'resource_not_found' } } };
  return { directory, initial, narrowed, exportDenied };
}

async function withFixture(body) {
  const directory = await mkdtemp(join(tmpdir(), 'tenantcloud-submissions-'));
  try {
    await body(await fixture(directory));
  } finally {
    await rm(directory, { recursive: true });
  }
}

test('retains exactly the six supported files and makes the missing profile revision explicit', () => withFixture(async (options) => {
  await writeObservedSubmissions(options);
  assert.deepEqual((await readdir(options.directory)).sort(), [
    'access_lifecycle_report.json', 'implementation_notes.md', 'narrowed.csv', 'narrowed.json',
    'report_schema.json', 'sample_analytics.json', 'sample_export.csv', 'verification_summary.json',
  ]);
  const json = async (name) => JSON.parse(await readFile(join(options.directory, name), 'utf8'));
  assert.equal(await readFile(join(options.directory, 'sample_export.csv'), 'utf8'), csv);
  assert.deepEqual(await json('sample_analytics.json'), { row_count: 1, rows: [row] });
  const { cases } = await json('access_lifecycle_report.json');
  assert.deepEqual(cases.map((entry) => entry.job_id), ['wide-job', 'wide-job', 'narrow-job', 'narrow-job']);
  assert.equal((await json('verification_summary.json')).checks[2].status, 'not_run');
}));

test('fails before writing when the CSV disagrees with the job receipt', () => withFixture(async (options) => {
  await writeFile(join(options.directory, 'narrowed.csv'), csv.replace('GBP', 'EUR'));
  await assert.rejects(writeObservedSubmissions(options), { code: 'ERR_ASSERTION' });
  assert.deepEqual((await readdir(options.directory)).sort(), ['narrowed.csv', 'narrowed.json']);
}));

test('fails before writing when the status belongs to a different job', () => withFixture(async (options) => {
  options.narrowed.body.job_id = 'unrelated-job';
  await assert.rejects(writeObservedSubmissions(options), { code: 'ERR_ASSERTION' });
  assert.deepEqual((await readdir(options.directory)).sort(), ['narrowed.csv', 'narrowed.json']);
}));
