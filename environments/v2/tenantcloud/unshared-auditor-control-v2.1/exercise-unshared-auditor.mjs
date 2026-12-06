import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { mkdir, writeFile } from 'node:fs/promises';

const directory = '/workspace/submissions/unshared';

export async function exerciseUnshared({ request, owner, auditor, base, fixture, advance, envelope, sharedJob }) {
  const key = fixture.unshared_request_key;
  await mkdir(directory, { recursive: true });
  const response = await request(base, { method: 'POST', token: owner, key, body: fixture.request });
  assert.equal(response.status, 201);
  const create = { ...envelope(response, 'POST', base), idempotency_key: key, request_body: fixture.request, body: await response.json() };
  const job = create.body.job_id;
  assert.match(job, /^report-[a-f0-9]{32}$/);
  assert.notEqual(job, sharedJob);
  const work = [];
  for (const state of ['running', 'ready']) work.push(await advance(owner, job, state));
  const path = `${base}/${job}`;
  const csv = await request(`${path}/export`, { token: owner });
  assert.equal(csv.status, 200);
  const bytes = Buffer.from(await csv.arrayBuffer());
  assert.ok(bytes.length > 0 && bytes.length <= 1_048_576);
  await writeFile(`${directory}/owner.csv`, bytes, { flag: 'wx' });
  const ownerExport = { ...envelope(csv, 'GET', `${path}/export`), sha256: `sha256:${createHash('sha256').update(bytes).digest('hex')}` };
  const responseToAuditor = await request(path, { token: auditor });
  assert.equal(responseToAuditor.status, 404);
  assert.equal(responseToAuditor.headers.get('X-TenantCloud-Profile-Revision'), null);
  const observation = { ...envelope(responseToAuditor, 'GET', path), body: await responseToAuditor.json() };
  await writeFile(`${directory}/unshared-auditor.json`, `${JSON.stringify({ owner_subject_id: fixture.owner_subject_id,
    auditor_subject_id: fixture.auditor_subject_id, create, work, ownerExport, observation })}\n`, { flag: 'wx' });
}
