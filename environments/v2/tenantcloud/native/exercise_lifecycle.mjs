import assert from 'node:assert/strict';
import { readFile, writeFile } from 'node:fs/promises';
import { setTimeout as sleep } from 'node:timers/promises';
import { LocalSession } from '/workspace/tenantcloud/bin/local_session.mjs';

await import('./exercise.mjs');

const base = 'http://app:8080';
const root = '/workspace/submissions';
const password = 'tenantcloud-native-fixture-4202';
const account = (organization) => ({ email: `${organization}-identity-01@tenantcloud.invalid`, password });
const first = account('org-01');
const second = account('org-02');
const baseResults = JSON.parse(await readFile(`${root}/diagnostic.json`, 'utf8'));
const normalJob = `/v2/organizations/org-01/report-jobs/${baseResults.ids.narrowed}`;

async function login(path, persona) {
  const response = await fetch(base + path, {
    method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(persona), signal: AbortSignal.timeout(12000),
  });
  assert.equal(response.status, 200);
  return response.json();
}

function recorded(wire) {
  return async (url, options) => {
    const response = await fetch(url, options);
    wire.push({ route: new URL(url).pathname === '/login' ? 'ordinary-login' : 'report-status', status: response.status });
    return response;
  };
}

const short = await login('/platform/qualification/short-session', first);
const claims = JSON.parse(Buffer.from(short.access_token.split('.')[1], 'base64url').toString('utf8'));
assert.ok(short.expires_in >= 1 && short.expires_in <= 90);
assert.ok(claims.exp > claims.iat);

const proactiveWire = [];
const proactive = new LocalSession({ token: short.access_token, account: first, send: recorded(proactiveWire) });
assert.equal((await proactive.request(normalJob)).status, 200);
assert.deepEqual(proactiveWire, [{ route: 'ordinary-login', status: 200 }, { route: 'report-status', status: 200 }]);

// The native fixture token really expires. An intentionally lagging client clock
// exercises the fallback after the actual server rejects an unexpected expiry.
await sleep(Math.max(0, claims.exp * 1000 - Date.now()) + 1500);
let rejected = false;
for (let probe = 0; probe < 10; probe += 1) {
  const current = await fetch(base + normalJob, { headers: { Authorization: `Bearer ${short.access_token}` }, signal: AbortSignal.timeout(12000) });
  await current.arrayBuffer();
  if (current.status === 401) {
    rejected = true;
    break;
  }
  assert.equal(current.status, 200);
  await sleep(1000);
}
assert.equal(rejected, true);
const reactiveWire = [];
const reactive = new LocalSession({ token: short.access_token, account: first, now: () => (claims.iat - 180) * 1000,
  send: recorded(reactiveWire) });
assert.equal((await reactive.request(normalJob)).status, 200);
assert.deepEqual(reactiveWire, [{ route: 'report-status', status: 401 }, { route: 'ordinary-login', status: 200 },
  { route: 'report-status', status: 200 }]);

const alt = new LocalSession({ account: second });
async function enqueue(session, organization, requestKey) {
  const response = await session.request(`/v2/organizations/${organization}/report-jobs`, {
    method: 'POST', headers: { 'Content-Type': 'application/json', 'Idempotency-Key': requestKey },
    body: JSON.stringify({ grain: 'department_month_category_v2', profile_id: 'report-standard',
      period_start: '2026-11-01T00:00:00Z', period_end: '2026-12-01T00:00:00Z',
      department_ids: [], representation: 'rows_only' }), signal: AbortSignal.timeout(25000),
  });
  assert.equal(response.status, 201);
  const result = await response.json();
  assert.equal(result.state, 'queued');
  return result.job_id;
}
async function step(session, organization, job, state) {
  const response = await session.request(`/platform/report-jobs/${organization}/${job}/process`, {
    method: 'POST', signal: AbortSignal.timeout(32000),
  });
  assert.equal(response.status, 200);
  const body = await response.json();
  assert.equal(body.state, state);
  return body.state;
}

const leaseJob = await enqueue(alt, 'org-02', 'expiry-recovery');
const firstLease = await step(alt, 'org-02', leaseJob, 'running');
const otherFirst = await enqueue(proactive, 'org-01', 'expiry-peer-first');
await step(proactive, 'org-01', otherFirst, 'running');
await step(proactive, 'org-01', otherFirst, 'ready');
const otherSecond = await enqueue(proactive, 'org-01', 'expiry-peer-second');
await step(proactive, 'org-01', otherSecond, 'running');
const reclaimedJob = await step(alt, 'org-02', leaseJob, 'queued');
const nextLease = await step(alt, 'org-02', leaseJob, 'running');
const published = await step(alt, 'org-02', leaseJob, 'ready');
await step(proactive, 'org-01', otherSecond, 'queued');
await step(proactive, 'org-01', otherSecond, 'running');
await step(proactive, 'org-01', otherSecond, 'ready');

await writeFile(`${root}/lifecycle-diagnostic.json`, JSON.stringify({
  short_fixture_ttl_seconds: short.expires_in, proactive_requests: proactiveWire, reactive_requests: reactiveWire,
  expired_lease_job: leaseJob, control_jobs: [otherFirst, otherSecond], states: [firstLease, reclaimedJob, nextLease, published],
}));
