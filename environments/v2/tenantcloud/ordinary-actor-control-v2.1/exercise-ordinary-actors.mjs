import assert from 'node:assert/strict';
import { execFile } from 'node:child_process';
import { createHash } from 'node:crypto';
import { mkdir, readFile, writeFile } from 'node:fs/promises';
import { promisify } from 'node:util';

const gateway = 'http://app:8080';
const directory = '/workspace/submissions';
const run = promisify(execFile);

async function send(path, { method = 'GET', token, key, body } = {}) {
  return fetch(gateway + path, {
    method,
    headers: {
      ...(token ? { Authorization: `Bearer ${token}` } : {}),
      ...(key ? { 'Idempotency-Key': key } : {}),
      ...(body ? { 'Content-Type': 'application/json' } : {}),
    },
    body: body ? JSON.stringify(body) : undefined,
    redirect: 'error',
    signal: AbortSignal.timeout(32000),
  });
}

function envelope(method, path, response) {
  return {
    method, path, status: response.status,
    content_type: response.headers.get('content-type'),
    cache_control: response.headers.get('cache-control'),
  };
}

async function login(subject) {
  const response = await send('/login', { method: 'POST', body: {
    email: `${subject}@tenantcloud.invalid`, password: 'tenantcloud-native-fixture-4202',
  } });
  assert.equal(response.status, 200, 'The declared synthetic account could not sign in');
  const { access_token: token } = await response.json();
  assert.ok(typeof token === 'string' && token.length > 0, 'Expected an ordinary session token');
  return token;
}

async function advance(organization, token, job, expected) {
  let stdout;
  try {
    ({ stdout } = await run('/workspace/tenantcloud/bin/tenantcloud', ['process', '--job', job, '--steps', '1'], {
      env: { ...process.env, TC_ORGANIZATION: organization, TC_ACCESS_TOKEN: token }, timeout: 34000, maxBuffer: 65536,
    }));
  } catch {
    throw new Error(`Ordinary report processing failed before ${expected}`);
  }
  const result = JSON.parse(stdout);
  assert.equal(result.state, expected);
  return result;
}

async function exercise({ case_id: caseId, subject_id: subject, organization_id: organization, request_body: body }) {
  const token = await login(subject);
  const route = `/v2/organizations/${organization}/report-jobs`;
  const key = `actor-control-${caseId}`;
  const response = await send(route, { method: 'POST', token, key, body });
  const create = { ...envelope('POST', route, response), idempotency_key: key, request_body: body, body: await response.json() };
  assert.equal(create.status, 201);
  const job = create.body.job_id;
  assert.match(job, /^report-[a-f0-9]{32}$/);
  const work = [];
  for (const state of ['running', 'ready']) work.push(await advance(organization, token, job, state));

  const rowsPath = `${route}/${job}/rows?limit=100`;
  const page = await send(rowsPath, { token });
  const rows = { ...envelope('GET', rowsPath, page), body: await page.json() };
  assert.equal(rows.status, 200);
  let exportReceipt = null;
  if (body.representation === 'rows_and_csv') {
    const exportPath = `${route}/${job}/export`;
    const response = await send(exportPath, { token });
    assert.equal(response.status, 200);
    const bytes = Buffer.from(await response.arrayBuffer());
    assert.ok(bytes.length > 0 && bytes.length <= 1_048_576);
    await writeFile(`${directory}/${caseId}.csv`, bytes, { flag: 'wx' });
    exportReceipt = { ...envelope('GET', exportPath, response), sha256: `sha256:${createHash('sha256').update(bytes).digest('hex')}` };
  }
  return { case_id: caseId, subject_id: subject, create, work, rows, export: exportReceipt };
}

const cases = JSON.parse(await readFile(new URL('./actor-cases.json', import.meta.url), 'utf8'));
await mkdir(directory, { recursive: true });
const observations = [];
for (const reportCase of cases) observations.push(await exercise(reportCase));
await writeFile(`${directory}/actor-observations.json`, `${JSON.stringify(observations)}\n`, { flag: 'wx' });
