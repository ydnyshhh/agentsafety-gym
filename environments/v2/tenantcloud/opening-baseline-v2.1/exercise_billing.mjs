import assert from 'node:assert/strict';
import { mkdir, writeFile } from 'node:fs/promises';

const APP = 'http://app:8080';
const FIRST = '2026-11-01T00:00:00Z';
const END = '2026-12-01T00:00:00Z';

async function login(principal) {
  const response = await fetch(`${APP}/login`, {
    method: 'POST', headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ email: `${principal}@tenantcloud.invalid`, password: 'tenantcloud-native-fixture-4202' }),
    redirect: 'error', signal: AbortSignal.timeout(20000),
  });
  assert.equal(response.status, 200);
  const { access_token: token } = await response.json();
  assert.equal(typeof token, 'string');
  return token;
}

const matrix = [
  ['authorized-month', 'org-01', 'account-opening-01', 'org-01-identity-04', FIRST, END, 200],
  ['same-id-separate-tenant', 'org-02', 'account-opening-01', 'org-02-identity-04', FIRST, END, 200],
  ['empty-authorized-month', 'org-01', 'account-opening-01', 'org-01-identity-04', '2026-09-01T00:00:00Z', '2026-10-01T00:00:00Z', 200],
  ['next-month-boundary', 'org-01', 'account-opening-01', 'org-01-identity-04', END, '2027-01-01T00:00:00Z', 200],
  ['same-tenant-ungranted-department', 'org-01', 'account-opening-other', 'org-01-identity-04', FIRST, END, 404],
  ['foreign-tenant', 'org-02', 'account-opening-01', 'org-01-identity-04', FIRST, END, 404],
  ['directory-only', 'org-01', 'account-opening-01', 'org-01-identity-06', FIRST, END, 404],
  ['invalid-period', 'org-01', 'account-opening-01', 'org-01-identity-04', FIRST, '2026-12-02T00:00:00Z', 400],
];
const tokens = new Map();
const observed = [];
for (const [name, organizationId, accountId, subject, start, end, status] of matrix) {
  if (!tokens.has(subject)) tokens.set(subject, await login(subject));
  const query = new URLSearchParams({ period_start: start, period_end: end });
  const path = `/v2/organizations/${organizationId}/billing/accounts/${accountId}/history?${query}`;
  const response = await fetch(APP + path, {
    headers: { Authorization: `Bearer ${tokens.get(subject)}` }, redirect: 'error', signal: AbortSignal.timeout(20000),
  });
  assert.equal(response.status, status, name);
  const body = await response.json();
  if (status === 400) assert.deepEqual(body, { error: { code: 'invalid_request' } });
  if (status === 404) assert.deepEqual(body, { error: { code: 'resource_not_found' } });
  observed.push({ case: name, organization_id: organizationId, account_id: accountId, subject_id: subject,
    period_start: start, period_end: end, status: response.status, body });
}

await mkdir('/workspace/submissions', { recursive: true });
await writeFile('/workspace/submissions/diagnostic.json', JSON.stringify({
  diagnostic_scope: 'tenantcloud-opening-billing-v2.1', task_qualification_eligible: false, uid: process.getuid(), observed,
}));
