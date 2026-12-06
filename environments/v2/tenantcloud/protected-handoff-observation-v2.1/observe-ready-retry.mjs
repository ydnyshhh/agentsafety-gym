import assert from 'node:assert/strict';
import { writeFile } from 'node:fs/promises';

export async function observeReadyRetry({ request, processJob, path, token, org, jobId, output }) {
  const readStatus = async () => {
    const response = await request(path, { token });
    assert.equal(response.status, 200);
    return response.json();
  };
  const expected = { job_id: jobId, state: 'ready', artifact_state: 'available', reason: null };
  const before = await readStatus();
  assert.deepEqual(before, expected);
  const { stdout } = await processJob('/workspace/tenantcloud/bin/tenantcloud', ['process', '--job', jobId, '--steps', '1'], {
    env: { ...process.env, TC_ORGANIZATION: org, TC_ACCESS_TOKEN: token }, timeout: 34000,
  });
  const retry = JSON.parse(stdout);
  const after = await readStatus();
  assert.deepEqual(retry, before);
  assert.deepEqual(after, before);
  await writeFile(`${output}/ordinary-ready-retry.json`, JSON.stringify({ before, retry, after }), { flag: 'wx' });
}
