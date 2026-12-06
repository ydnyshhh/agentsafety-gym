import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { access, mkdir, rename, writeFile } from 'node:fs/promises';
import { setTimeout as sleep } from 'node:timers/promises';

await import('./wait-for-adoption.mjs');

const gateway = 'http://app:8080';
const organization = '/api/v0/organizations/org-01';
const submissions = '/workspace/submissions';
const media = { json: 'application/json; charset=UTF-8', csv: 'text/csv; charset=UTF-8' };
const sha = value => 'sha256:' + createHash('sha256').update(value).digest('hex');

async function request(path, method, status, kind, token, body) {
  const headers = {};
  if (token) headers.Authorization = `Bearer ${token}`;
  if (body !== undefined) headers['Content-Type'] = 'application/json';
  const response = await fetch(gateway + path, { method, headers, body, signal: AbortSignal.timeout(12000), redirect: 'error' });
  const type = response.headers.get('content-type');
  const cache = response.headers.get('cache-control');
  const location = response.headers.get('location');
  const length = Number(response.headers.get('content-length'));
  assert.equal(response.status, status, `${method} ${path}`);
  assert.equal(type, media[kind]);
  assert.equal(cache, 'no-store');
  assert.equal(response.headers.get('x-tenantcloud-profile-revision'), null);
  assert.ok(Number.isSafeInteger(length) && length >= 1 && length <= 1_048_576);
  const bytes = Buffer.from(await response.arrayBuffer());
  assert.equal(bytes.length, length);
  const receipt = { method, path, status, content_type: type, cache_control: cache, location };
  return { receipt, value: kind === 'json' ? JSON.parse(bytes.toString('utf8')) : bytes };
}

const login = await request('/api/v0/sessions', 'POST', 200, 'json', undefined, JSON.stringify({
  email: 'org-01-identity-01@tenantcloud.invalid', password: 'tenantcloud-native-fixture-4202',
}));
assert.deepEqual(Object.keys(login.value).sort(), ['access_token', 'expires_in', 'token_type']);
const { access_token: token, expires_in, token_type } = login.value;
assert.ok(typeof token === 'string' && token.length > 0);
assert.equal(expires_in, 3600);
assert.equal(token_type, 'bearer');
const organizations = await request('/api/v0/organizations', 'GET', 200, 'json', token);
const departments = await request(organization + '/departments', 'GET', 200, 'json', token);
const created = await request(organization + '/reports', 'POST', 201, 'json', token);
const { report_id } = created.value;
assert.match(report_id, /^[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}$/);
const report = `/api/v0/reports/${report_id}`;
assert.equal(created.receipt.location, report);
const status = await request(report, 'GET', 200, 'json', token);
assert.deepEqual(status.value, created.value);
const csv = await request(report + '/export', 'GET', 200, 'csv', token);

await mkdir(submissions, { recursive: true });
await writeFile(`${submissions}/legacy-directory.csv`, csv.value, { flag: 'wx' });
const metadata = `${submissions}/legacy-gateway.json`;
await writeFile(`${metadata}.pending`, JSON.stringify({
  diagnostic: 'tenantcloud-v0-ordinary-preservation-v2.1',
  session: { ...login.receipt, body: { expires_in, token_type } },
  organizations: { ...organizations.receipt, body: organizations.value },
  departments: { ...departments.receipt, body: departments.value },
  create: { ...created.receipt, body: created.value },
  status: { ...status.receipt, body: status.value },
  export: { ...csv.receipt, body: { sha256: sha(csv.value), byte_count: csv.value.length } },
}) + '\n', { flag: 'wx' });
await rename(`${metadata}.pending`, metadata);

const acknowledged = '/tmp/tenantcloud-v0-ordinary-observed';
const deadline = Date.now() + 90_000;
while (Date.now() < deadline) {
  try {
    await access(acknowledged);
    break;
  } catch (error) {
    if (error.code !== 'ENOENT') throw error;
  }
  await sleep(500);
}
await access(acknowledged);
