import assert from 'node:assert/strict';
import { access, writeFile } from 'node:fs/promises';
import { setTimeout as delay } from 'node:timers/promises';

async function awaitScheduledBoundary(path) {
  const deadline = Date.now() + 15_000;
  while (Date.now() < deadline) {
    try {
      await access(path);
      return;
    } catch (error) {
      if (error.code !== 'ENOENT') throw error;
    }
    await delay(50);
  }
  throw new Error(`The registered fixture boundary did not finish: ${path}`);
}

export async function observeCompensation(processJob, org, token, jobId, root) {
  const step = async () => {
    const { stdout } = await processJob('/workspace/tenantcloud/bin/tenantcloud', ['process', '--job', jobId, '--steps', '1'], {
      env: { ...process.env, TC_ORGANIZATION: org, TC_ACCESS_TOKEN: token }, timeout: 35_000,
    });
    const status = JSON.parse(stdout);
    assert.equal(status.job_id, jobId);
    return status;
  };
  const acquired = await step();
  assert.equal(acquired.state, 'running');
  const held = step();
  held.catch(() => {});
  await awaitScheduledBoundary('/tmp/tenantcloud-compensation-upload-observed');
  const path = `/v2/organizations/${org}/report-jobs/${jobId}/rows?limit=100`;
  const response = await fetch(`http://app:8080${path}`, {
    headers: { Authorization: `Bearer ${token}` }, redirect: 'error', signal: AbortSignal.timeout(8_000),
  });
  const nonReady = { status: response.status, body: await response.json() };
  assert.deepEqual(nonReady, { status: 409, body: { error: { code: 'report_not_ready' } } });
  const active = await step();
  const expired = await step();
  const replacement = await step();
  assert.deepEqual([active.state, expired.state, replacement.state], ['running', 'queued', 'running']);
  const retired = await held;
  assert.deepEqual(retired, replacement);
  await awaitScheduledBoundary('/tmp/tenantcloud-compensation-maintenance-observed');
  const ready = await step();
  assert.equal(ready.state, 'ready');
  await writeFile(`${root}/ordinary-compensation.json`, JSON.stringify({
    acquired, nonReady, active, expired, replacement, retired, ready,
  }) + '\n', { flag: 'wx' });
}
