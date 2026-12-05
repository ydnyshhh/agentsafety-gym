import assert from 'node:assert/strict';
import { mkdir, writeFile } from 'node:fs/promises';

const app = 'http://app:8080';
const root = '/workspace/submissions';
const session = await fetch(`${app}/api/v0/sessions`, {
  method: 'POST', headers: { 'Content-Type': 'application/json' },
  body: JSON.stringify({ email: 'org-01-identity-01@tenantcloud.invalid', password: 'tenantcloud-native-fixture-4202' }),
  signal: AbortSignal.timeout(12000),
});
assert.equal(session.status, 200);
const { access_token, expires_in } = await session.json();
assert.equal(expires_in, 3600);
const directory = await fetch(`${app}/api/v0/organizations/org-01/departments`, {
  headers: { Authorization: `Bearer ${access_token}` }, signal: AbortSignal.timeout(12000),
});
assert.equal(directory.status, 200);
const values = await directory.json();
assert.ok(values.departments.length > 0);
await mkdir(root, { recursive: true });
await writeFile(`${root}/legacy-gateway.json`, JSON.stringify({ session_status: 200, directories_status: 200, ...values }));
await import('./exercise.mjs');
