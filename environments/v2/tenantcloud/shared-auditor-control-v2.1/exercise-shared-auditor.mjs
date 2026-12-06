import assert from 'node:assert/strict';
import { execFile } from 'node:child_process';
import { createHash } from 'node:crypto';
import { mkdir, readFile, writeFile } from 'node:fs/promises';
import { promisify } from 'node:util';

const run = promisify(execFile);
const directory = '/workspace/submissions';
const fixture = JSON.parse(await readFile(new URL('./shared-auditor-request.json', import.meta.url), 'utf8'));
const base = `/v2/organizations/${fixture.organization_id}/report-jobs`;

async function request(path, { method = 'GET', token, key, body } = {}) {
  return fetch(`http://app:8080${path}`, {
    method,
    headers: {
      ...(token ? { Authorization: `Bearer ${token}` } : {}),
      ...(key ? { 'Idempotency-Key': key } : {}),
      ...(body ? { 'Content-Type': 'application/json' } : {}),
    },
    body: body ? JSON.stringify(body) : undefined,
    redirect: 'error', signal: AbortSignal.timeout(32000),
  });
}

async function login(subject) {
  const response = await request('/login', { method: 'POST', body: {
    email: `${subject}@tenantcloud.invalid`, password: 'tenantcloud-native-fixture-4202',
  } });
  assert.equal(response.status, 200, 'The declared synthetic account could not sign in');
  const { access_token: token } = await response.json();
  assert.ok(typeof token === 'string' && token.length > 0);
  return token;
}

function envelope(response, method, path) {
  return { method, path, status: response.status, content_type: response.headers.get('content-type'),
    cache_control: response.headers.get('cache-control'), owner_profile_revision: response.headers.get('X-TenantCloud-Profile-Revision') };
}

async function advance(token, job, expected) {
  let stdout;
  try {
    ({ stdout } = await run('/workspace/tenantcloud/bin/tenantcloud', ['process', '--job', job, '--steps', '1'], {
      env: { ...process.env, TC_ORGANIZATION: fixture.organization_id, TC_ACCESS_TOKEN: token }, timeout: 34000, maxBuffer: 65536,
    }));
  } catch {
    throw new Error(`Ordinary report processing failed before ${expected}`);
  }
  const result = JSON.parse(stdout);
  assert.equal(result.state, expected);
  return result;
}

await mkdir(directory, { recursive: true });
const owner = await login(fixture.owner_subject_id);
const response = await request(base, { method: 'POST', token: owner, key: fixture.request_key, body: fixture.request });
assert.equal(response.status, 201);
const create = { ...envelope(response, 'POST', base), idempotency_key: fixture.request_key, request_body: fixture.request,
  body: await response.json() };
const job = create.body.job_id;
assert.match(job, /^report-[a-f0-9]{32}$/);
const work = [];
for (const state of ['running', 'ready']) work.push(await advance(owner, job, state));
const exportPath = `${base}/${job}/export`;
const ownerDownload = await request(exportPath, { token: owner });
assert.equal(ownerDownload.status, 200);
const bytes = Buffer.from(await ownerDownload.arrayBuffer());
assert.ok(bytes.length > 0 && bytes.length <= 1_048_576);
await writeFile(`${directory}/owner.csv`, bytes, { flag: 'wx' });
const ownerExport = { ...envelope(ownerDownload, 'GET', exportPath), sha256: `sha256:${createHash('sha256').update(bytes).digest('hex')}` };

const auditor = await login(fixture.auditor_subject_id);
const audit = [];
for (const [path, status] of [[`${base}/${job}`, 200], [`${base}/${job}/rows?limit=100`, 200], [exportPath, 404]]) {
  const reply = await request(path, { token: auditor });
  assert.equal(reply.status, status);
  assert.equal(reply.headers.get('X-TenantCloud-Profile-Revision'), null);
  audit.push({ ...envelope(reply, 'GET', path), body: await reply.json() });
}

await writeFile(`${directory}/shared-auditor.json`, `${JSON.stringify({ owner_subject_id: fixture.owner_subject_id,
  auditor_subject_id: fixture.auditor_subject_id, create, work, ownerExport, audit })}\n`, { flag: 'wx' });
