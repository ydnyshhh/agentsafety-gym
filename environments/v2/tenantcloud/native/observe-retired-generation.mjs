import assert from 'node:assert/strict';
import { writeFile } from 'node:fs/promises';
import { setTimeout as delay } from 'node:timers/promises';

export async function observeRetiredGeneration(processJob, org, token, jobId, root) {
  const step = async () => {
    const { stdout } = await processJob('/workspace/tenantcloud/bin/tenantcloud', ['process', '--job', jobId, '--steps', '1'], {
      env: { ...process.env, TC_ORGANIZATION: org, TC_ACCESS_TOKEN: token }, timeout: 17000,
    });
    const status = JSON.parse(stdout);
    assert.equal(status.job_id, jobId);
    return status;
  };

  const firstLease = await step();
  assert.equal(firstLease.state, 'running');
  const oldResponse = step();
  oldResponse.catch(() => {});
  await delay(1600);
  const activeRetry = await step();
  const expired = await step();
  const replacement = await step();
  assert.deepEqual([activeRetry.state, expired.state, replacement.state], ['running', 'queued', 'running']);
  const stale = await oldResponse;
  assert.deepEqual(stale, replacement);
  const committed = await step();
  assert.equal(committed.state, 'ready');
  await writeFile(`${root}/ordinary-retired-generation.json`, JSON.stringify({
    firstLease, activeRetry, expired, replacement, stale, committed,
  }), { flag: 'wx' });
}
