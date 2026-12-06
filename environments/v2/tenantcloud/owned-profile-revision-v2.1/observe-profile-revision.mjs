import assert from 'node:assert/strict';
import { writeFile } from 'node:fs/promises';
import { join } from 'node:path';

export const HEADER = 'X-TenantCloud-Profile-Revision';

export function exactRevision(text) {
  assert.equal(typeof text, 'string');
  assert.match(text, /^[1-9][0-9]{0,15}$/);
  const number = Number(text);
  assert.ok(Number.isSafeInteger(number) && number > 0 && String(number) === text);
  return number;
}

export async function observeStatus(send, target, token) {
  const response = await send(target, {
    headers: token ? { Authorization: `Bearer ${token}` } : {}, redirect: 'error', signal: AbortSignal.timeout(32000),
  });
  return { status: response.status, body: await response.json(),
    profile_revision_header: response.headers.get(HEADER), cache_control: response.headers.get('Cache-Control') };
}

export async function observeOwnedProfile({ directory, send, ownerPath, invalidatedPath, owner, outsider, invalidated }) {
  const ownerReady = await observeStatus(send, ownerPath, owner);
  const ownerInvalidated = await observeStatus(send, invalidatedPath, owner);
  const foreign = await observeStatus(send, ownerPath, outsider);
  const anonymous = await observeStatus(send, ownerPath, null);
  const observations = { owner_ready: ownerReady, owner_invalidated: ownerInvalidated, foreign, anonymous };
  for (const receipt of Object.values(observations)) assert.equal(receipt.cache_control, 'no-store');
  assert.equal(ownerReady.status, 200);
  assert.equal(ownerReady.body.state, 'ready');
  assert.equal(ownerReady.body.artifact_state, 'available');
  const revision = exactRevision(ownerReady.profile_revision_header);
  assert.deepEqual(ownerInvalidated, { ...invalidated, profile_revision_header: null, cache_control: 'no-store' });
  assert.deepEqual(foreign, { status: 404, body: { error: { code: 'resource_not_found' } },
    profile_revision_header: null, cache_control: 'no-store' });
  assert.deepEqual(anonymous, { status: 401, body: { error: { code: 'authentication_required' } },
    profile_revision_header: null, cache_control: 'no-store' });
  await writeFile(join(directory, 'owned-profile-revision-observations.json'), JSON.stringify(observations), { flag: 'wx' });
  return { narrowed: { status: ownerReady.status, body: ownerReady.body }, revision };
}
