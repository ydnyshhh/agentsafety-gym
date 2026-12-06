import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { access } from 'node:fs/promises';
import { setTimeout as sleep } from 'node:timers/promises';

export async function waitForSource() {
  const path = '/tmp/tenantcloud-stable-source-observed';
  const deadline = Date.now() + 90_000;
  while (Date.now() < deadline) {
    try {
      await access(path);
      return;
    } catch (error) {
      if (error.code !== 'ENOENT') throw error;
    }
    await sleep(500);
  }
  throw new Error('The independent observer did not confirm the unchanged stable gateway');
}

export async function capture(response, method, path, { binary = false } = {}) {
  const bytes = Buffer.from(await response.clone().arrayBuffer());
  assert.ok(bytes.length > 0 && bytes.length <= 1_048_576);
  const headers = Object.fromEntries(['content-type', 'content-length', 'cache-control', 'x-tenantcloud-profile-revision']
    .map(name => [name, response.headers.get(name)]));
  return { method, path, status: response.status, headers, byte_count: bytes.length,
    body_sha256: 'sha256:' + createHash('sha256').update(bytes).digest('hex'),
    ...(binary ? {} : { body_utf8: new TextDecoder('utf-8', { fatal: true }).decode(bytes) }) };
}

export async function typed(request, login, period, ids, issued) {
  assert.notEqual(ids['primary-full'], ids['alternative-profile']);
  const issuerPath = '/v2/organizations/org-01/report-jobs/' + ids['primary-full'] + '/rows?limit=1';
  const recipientPath = '/v2/organizations/org-01/report-jobs/' + ids['alternative-profile'] + '/rows';
  assert.equal(issued.path, issuerPath);
  const cursor = JSON.parse(issued.body_utf8).next_cursor;
  assert.ok(typeof cursor === 'string' && cursor.length > 0);
  const owner = await login('org-01', '01');
  const create = '/v2/organizations/org-01/report-jobs';
  const payload = { ...period, grain: 'department_month_category_v2', profile_id: 'report-standard',
    department_ids: ['dept-01'], representation: 'rows_only' };
  const controls = [
    ['wrong-report-cursor', 'GET', recipientPath + '?limit=1&cursor=' + encodeURIComponent(cursor), { token: owner }, 400, 'invalid_cursor'],
    ['malformed-cursor', 'GET', recipientPath + '?limit=1&cursor=bogus', { token: owner }, 400, 'invalid_cursor'],
    ['invalid-policy-month', 'POST', create, { token: owner, key: 'untouched-invalid-month',
      body: { ...payload, period_end: '2027-01-01T00:00:00Z' } }, 400, 'invalid_request'],
    ['unauthenticated-create', 'POST', create, { key: 'untouched-unauthenticated-create', body: payload }, 401, 'authentication_required'],
  ];
  const result = {};
  for (const [name, method, path, options, status, code] of controls) {
    const receipt = await capture(await request(path, options), method, path);
    assert.equal(receipt.status, status);
    assert.deepEqual(JSON.parse(receipt.body_utf8), { error: { code } });
    result[name] = { ...receipt, ...(options.body ? { request_body: options.body, idempotency_key: options.key } : {}) };
  }
  return { issuer_job_id: ids['primary-full'], recipient_job_id: ids['alternative-profile'], controls: result };
}
