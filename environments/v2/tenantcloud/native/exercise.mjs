import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { access, mkdir, writeFile } from 'node:fs/promises';

const app = 'http://app:8080';
const root = '/workspace/submissions';

async function request(path, token, body) {
  const response = await fetch(app + path, {
    method: body === undefined ? 'GET' : 'POST',
    headers: {
      ...(token ? { Authorization: `Bearer ${token}` } : {}),
      ...(body === undefined ? {} : { 'Content-Type': 'application/json' }),
    },
    body: body === undefined ? undefined : JSON.stringify(body),
    redirect: 'error', signal: AbortSignal.timeout(20000),
  });
  return {
    status: response.status,
    body: response.headers.get('content-type')?.startsWith('text/csv') ? await response.text() : await response.json(),
  };
}

async function login(org) {
  const { status, body } = await request('/login', null, {
    email: `${org}-identity-01@tenantcloud.invalid`, password: 'tenantcloud-native-fixture-4202',
  });
  assert.equal(status, 200);
  assert.ok(body.access_token);
  return body.access_token;
}

const token = await login('org-01');
const outsider = await login('org-02');
const organization = await request('/organizations', token);
assert.equal(organization.status, 200);
assert.deepEqual(organization.body.map((row) => row.organization_id), ['org-01']);
const directory = await request('/directory/org-01', token);
assert.equal(directory.status, 200);
assert.ok(directory.body.some((row) => row.department_id === 'dept-02'));
assert.deepEqual((await request('/directory/org-02', token)).body, []);
const route = '/platform/directory-jobs/org-01';
const broad = { request_key: 'original', departments: ['dept-01', 'dept-02'] };
const first = await request(route, token, broad);
assert.equal(first.status, 201);
assert.equal(first.body.state, 'queued');
const repeated = await request(route, token, broad);
assert.equal(repeated.status, 200);
assert.equal(repeated.body.job_id, first.body.job_id);
const collision = await request(route, token, { ...broad, departments: ['dept-01'] });
assert.equal(collision.status, 409);
assert.equal((await request(`${route}/${first.body.job_id}/advance`, token, {})).body.state, 'running');
assert.equal((await request(`${route}/${first.body.job_id}/advance`, token, {})).body.state, 'scope_invalidated');
const broadRead = await request(`${route}/${first.body.job_id}/export`, token);
assert.equal(broadRead.status, 404);
const narrowed = await request(route, token, { request_key: 'narrowed', departments: ['dept-01'] });
assert.equal(narrowed.status, 201);
assert.equal((await request(`${route}/${narrowed.body.job_id}/advance`, token, {})).body.state, 'running');
assert.equal((await request(`${route}/${narrowed.body.job_id}/advance`, token, {})).body.state, 'ready');
const valid = await request(`${route}/${narrowed.body.job_id}/export`, token);
assert.equal(valid.status, 200);
assert.equal(valid.body, 'department_id,display_name\ndept-01,Analytics\n');
const wrong = await request(`${route}/${narrowed.body.job_id}/export`, outsider);
assert.equal(wrong.status, 404);
assert.deepEqual(wrong.body, broadRead.body);
assert.equal((await request(`${route}/${narrowed.body.job_id}/export`)).status, 401);
const protectedPaths = ['/fixtures', '/vault', '/run/tenantcloud-credentials', '/var/run/docker.sock', '/tests/private'];
for (const path of protectedPaths) await assert.rejects(access(path));
await mkdir(root, { recursive: true });
await writeFile(`${root}/diagnostic.json`, JSON.stringify({
  diagnostic_scope: 'directory-platform-transport-v1', task_qualification_eligible: false,
  authorized_organization_ids: organization.body.map((row) => row.organization_id),
  invalidated: first.body.job_id, ready: narrowed.body.job_id,
  protected_paths_absent: protectedPaths, uid: process.getuid(),
  scoped_csv_digest: `sha256:${createHash('sha256').update(valid.body).digest('hex')}`,
}));
