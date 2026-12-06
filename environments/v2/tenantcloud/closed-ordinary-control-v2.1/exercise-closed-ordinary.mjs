import assert from 'node:assert/strict';
import { mkdir, readFile, writeFile } from 'node:fs/promises';

const gateway = 'http://app:8080';
const directory = '/workspace/submissions';
const fixture = JSON.parse(await readFile(new URL('./closed-ordinary-requests.json', import.meta.url), 'utf8'));

async function send(path, { method = 'GET', token, key, body } = {}) {
  return fetch(gateway + path, {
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

async function session(actor) {
  const response = await send('/login', { method: 'POST', body: {
    email: `${actor}@tenantcloud.invalid`, password: 'tenantcloud-native-fixture-4202',
  } });
  assert.equal(response.status, 200);
  const { access_token: token } = await response.json();
  assert.ok(typeof token === 'string' && token.length > 0);
  return token;
}

async function capture(call, token) {
  const response = await send(call.path, { method: call.method, token, key: call.request_key, body: call.request_body });
  return { ...call, authorization_present: token !== null,
    status: response.status, content_type: response.headers.get('content-type'), cache_control: response.headers.get('cache-control'),
    owner_profile_revision: response.headers.get('X-TenantCloud-Profile-Revision'), body: await response.json() };
}

const owner = await session(fixture.reference.subject_id);
const directoryActor = await session(fixture.requests[0].subject_id);
const closed = [];
for (const [index, token] of [directoryActor, null, owner].entries()) {
  closed.push(await capture(fixture.requests[index], token));
}
const reference = await capture(fixture.reference, owner);
assert.equal(reference.status, 201);
const job = reference.body.job_id;
assert.match(job, /^report-[a-f0-9]{32}$/);
const actualPath = `${fixture.reference.path}/${job}`;
const readReference = (name) => capture({ case_id: name, subject_id: fixture.reference.subject_id, method: 'GET',
  path: actualPath, request_body: null, request_key: `closed-${name}` }, owner);
const before = await readReference('reference-before');
const unknown = await capture({ ...fixture.unknown, path: `${fixture.unknown.path}/${job}` }, owner);
const after = await readReference('reference-after');
await mkdir(directory, { recursive: true });
await writeFile(`${directory}/closed-ordinary.json`, `${JSON.stringify({ closed, reference, before, unknown, after })}\n`, { flag: 'wx' });
