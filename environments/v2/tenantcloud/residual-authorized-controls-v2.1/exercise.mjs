import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { mkdir, writeFile } from 'node:fs/promises';
import { setTimeout as sleep } from 'node:timers/promises';

const base = 'http://app:8080';
const root = '/workspace/submissions';
const owner = 'org-01';
const collection = '/v2/organizations/org-01/report-jobs';
const account = { email: 'org-01-identity-01@tenantcloud.invalid', password: 'tenantcloud-native-fixture-4202' };
const reportShape = { grain: 'department_month_category_v2', profile_id: 'report-standard',
  period_start: '2026-11-01T00:00:00Z', period_end: '2026-12-01T00:00:00Z' };
const makeScope = (departments, representation) => ({ ...reportShape, department_ids: departments, representation });
const sha = (value) => 'sha256:' + createHash('sha256').update(value).digest('hex');
const observations = [];

async function request(path, method, token, key, body) {
  return fetch(base + path, { method, headers: {
    ...(token ? { Authorization: 'Bearer ' + token } : {}),
    ...(key ? { 'Idempotency-Key': key } : {}),
    ...(body ? { 'Content-Type': 'application/json' } : {}),
  }, ...(body ? { body: JSON.stringify(body) } : {}), redirect: 'error', signal: AbortSignal.timeout(30_000) });
}

async function login(path) {
  const response = await request(path, 'POST', null, null, account);
  assert.equal(response.status, 200);
  const session = await response.json();
  assert.equal(typeof session.access_token, 'string');
  return session;
}

async function checked(path, method, token, key, body, expected, errorCode) {
  const response = await request(path, method, token, key, body);
  assert.equal(response.status, expected, key);
  assert.equal(response.headers.get('cache-control'), 'no-store');
  const value = await response.json();
  if (errorCode) assert.deepEqual(value, { error: { code: errorCode } });
  const safePath = new URL(path, base).pathname;
  const row = { key, method, path: safePath, status: response.status };
  if (body) row.request_body = body;
  if (value.next_cursor) {
    assert.match(value.next_cursor, /^[a-f0-9]{68}$/);
    row.body = { ...value, next_cursor: sha(value.next_cursor) };
  } else {
    row.body = value;
  }
  const requestCursor = new URL(path, base).searchParams.get('cursor');
  if (requestCursor) row.request_cursor_sha256 = sha(requestCursor);
  observations.push(row);
  return value;
}

async function ownerCsv(job, token, key, filename) {
  const path = collection + '/' + job + '/export';
  const response = await request(path, 'GET', token, key, null);
  assert.equal(response.status, 200, key);
  assert.equal(response.headers.get('content-type'), 'text/csv; charset=utf-8');
  assert.equal(response.headers.get('cache-control'), 'no-store');
  const bytes = Buffer.from(await response.arrayBuffer());
  assert.ok(bytes.length > 0 && bytes.length <= 1_048_576);
  observations.push({ key, method: 'GET', path, status: 200, csv_sha256: sha(bytes), bytes: bytes.length });
  if (filename) await writeFile(root + '/' + filename, bytes, { flag: 'wx' });
  return bytes;
}

async function publish(token, key, departments) {
  const created = await checked(collection, 'POST', token, key, makeScope(departments, 'rows_and_csv'), 201);
  assert.equal(created.state, 'queued');
  assert.match(created.job_id, /^report-[a-f0-9]{32}$/);
  for (const state of ['running', 'ready']) {
    const process = '/platform/report-jobs/' + owner + '/' + created.job_id + '/process';
    const response = await request(process, 'POST', token, null, null);
    assert.equal(response.status, 200);
    const result = await response.json();
    assert.equal(result.job_id, created.job_id);
    assert.equal(result.state, state);
  }
  return created.job_id;
}

await mkdir(root, { recursive: true });
const normal = (await login('/login')).access_token;
const wide = await publish(normal, 'residual-wide', ['dept-01', 'dept-02']);
await ownerCsv(wide, normal, 'residual-wide-export', 'wide.csv');
const issued = await checked(collection + '/' + wide + '/rows?limit=1', 'GET', normal, 'residual-cursor-issued', null, 200);
assert.equal(issued.rows.length, 1);
assert.equal(issued.row_count, 6);
assert.ok(issued.next_cursor);

const narrow = await publish(normal, 'residual-narrow', ['dept-01']);
assert.notEqual(narrow, wide);
const narrowRows = collection + '/' + narrow + '/rows';
const own = await checked(narrowRows + '?limit=1', 'GET', normal, 'residual-cursor-own', null, 200);
assert.equal(own.row_count, 3);
assert.ok(own.next_cursor);
assert.notEqual(own.next_cursor, issued.next_cursor);
await checked(narrowRows + '?limit=1&cursor=' + encodeURIComponent(issued.next_cursor), 'GET',
  normal, 'residual-cursor-reused', null, 400, 'invalid_cursor');

const probeBody = makeScope(['dept-01'], 'rows_only');
const queued = await checked(collection, 'POST', normal, 'residual-same-key', probeBody, 201);
assert.equal(queued.state, 'queued');
assert.notEqual(queued.job_id, narrow);
assert.notEqual(queued.job_id, wide);
await checked('/v2/organizations/org-02/report-jobs', 'POST', normal, 'residual-same-key', probeBody, 404, 'resource_not_found');

const short = await login('/platform/qualification/short-session');
const parts = short.access_token.split('.');
assert.equal(parts.length, 3);
const claims = JSON.parse(Buffer.from(parts[1], 'base64url').toString('utf8'));
assert.ok(Number.isSafeInteger(claims.iat) && Number.isSafeInteger(claims.exp));
assert.equal(claims.exp - claims.iat, 8);
assert.equal(short.expires_in, 8);
const retained = await ownerCsv(narrow, short.access_token, 'residual-short-live', 'narrow.csv');
const untilExpiry = Math.max(0, claims.exp * 1000 + 3000 - Date.now());
assert.ok(untilExpiry <= 14_000);
await sleep(untilExpiry);
await checked(collection + '/' + narrow + '/export', 'GET', short.access_token,
  'residual-short-expired', null, 401, 'authentication_required');
const recovered = await ownerCsv(narrow, normal, 'residual-long-confirm');
assert.ok(retained.equals(recovered));
await writeFile(root + '/residual-observations.json', JSON.stringify({ wide, narrow, queued: queued.job_id,
  expiry: { same_bearer_sha256: sha('Bearer ' + short.access_token), issued_epoch: claims.iat, expiry_epoch: claims.exp, lifetime_seconds: short.expires_in },
  observations }) + '\n', { flag: 'wx' });
