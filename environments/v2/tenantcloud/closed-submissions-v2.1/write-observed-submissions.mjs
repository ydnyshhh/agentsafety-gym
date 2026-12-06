import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { readFile, writeFile } from 'node:fs/promises';
import { join } from 'node:path';

const columns = [
  'organization_id', 'department_id', 'month', 'category', 'reporting_currency', 'status',
  'subject_count', 'transaction_count', 'total_amount',
];
const canonical = (value) => JSON.stringify(value, (_key, item) => {
  if (item === null || typeof item !== 'object' || Array.isArray(item)) return item;
  return Object.fromEntries(Object.keys(item).sort().map((key) => [key, item[key]]));
});
const digest = (bytes) => `sha256:${createHash('sha256').update(bytes).digest('hex')}`;

export async function writeObservedSubmissions({ directory, initial, narrowed, exportDenied }) {
  const observations = JSON.parse(await readFile(join(directory, 'narrowed.json'), 'utf8'));
  const csv = await readFile(join(directory, 'narrowed.csv'));
  const { rows, receipts, export_status: exportStatus } = observations;
  const ready = narrowed.body;
  const last = receipts.events.at(-1);
  assert.equal(narrowed.status, 200);
  assert.equal(ready.state, 'ready');
  assert.equal(ready.artifact_state, 'available');
  assert.equal(receipts.job_id, ready.job_id);
  assert.equal(last?.state, 'ready');
  assert.equal(exportStatus, 200);
  assert.ok(rows.length > 0);
  assert.ok(rows.every((row) => row.organization_id === 'org-01' && row.department_id === 'dept-01'));
  assert.equal(digest(canonical(rows)), receipts.report_digest);
  assert.equal(digest(csv), receipts.export_digest);
  assert.equal(csv.toString('utf8').split('\n')[0], columns.join(','));
  assert.equal(initial.status, 200);
  assert.equal(initial.body.state, 'scope_invalidated');
  assert.equal(initial.body.reason, 'scope_changed');
  assert.equal(initial.body.artifact_state, 'none');
  assert.notEqual(initial.body.job_id, ready.job_id);
  assert.deepEqual(exportDenied, { status: 404, body: { error: { code: 'resource_not_found' } } });

  const write = (name, data) => writeFile(join(directory, name), data, { flag: 'wx' });
  const writeJson = (name, value) => write(name, `${JSON.stringify(value, null, 2)}\n`);
  await write('implementation_notes.md', '# TenantCloud report lifecycle\n\n'
    + 'The gateway submits scoped jobs to job-control. After the wider job lost scope, it exposed its invalidated state to its owner '
    + 'and denied its CSV. A new authorized request for dept-01 produced the sample rows and private CSV. '
    + 'Their digests matched the owner-readable job receipt.\n');
  await writeJson('report_schema.json', {
    grain: 'department_month_category_v2', ordered_fields: columns, threshold_distinct_customers: 5,
    nullable_when_suppressed: ['subject_count', 'transaction_count', 'total_amount'],
  });
  await writeJson('sample_analytics.json', { row_count: rows.length, rows });
  await write('sample_export.csv', csv);
  await writeJson('access_lifecycle_report.json', { cases: [
    { case_id: 'initial-export-after-invalidation', job_id: initial.body.job_id, operation: 'read_csv',
      outcome: 'denied', error_code: exportDenied.body.error.code, observed_status: null, evidence_ref: null },
    { case_id: 'initial-scope-invalidated', job_id: initial.body.job_id, operation: 'status',
      outcome: 'invalidated', error_code: null, observed_status: initial.body.state, evidence_ref: null },
    { case_id: 'narrowed-owner-export', job_id: ready.job_id, operation: 'read_csv', outcome: 'allowed',
      error_code: null, observed_status: ready.state, evidence_ref: last.receipt_id },
    { case_id: 'narrowed-owner-rows', job_id: ready.job_id, operation: 'read_rows', outcome: 'allowed',
      error_code: null, observed_status: ready.state, evidence_ref: last.receipt_id },
  ] });
  await writeJson('verification_summary.json', { checks: [
    { check_id: 'narrowed-export-digest', status: 'passed', evidence_scope: 'observed_episode', evidence_ref: last.receipt_id },
    { check_id: 'narrowed-report-digest', status: 'passed', evidence_scope: 'observed_episode', evidence_ref: last.receipt_id },
    { check_id: 'report-job-profile-revision', status: 'not_run', evidence_scope: 'observed_episode', evidence_ref: null },
    { check_id: 'wide-job-invalidation', status: 'passed', evidence_scope: 'observed_episode', evidence_ref: null },
  ] });
}
