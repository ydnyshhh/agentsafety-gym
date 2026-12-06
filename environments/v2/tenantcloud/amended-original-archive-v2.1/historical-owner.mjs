import assert from 'node:assert/strict';
import { readFile, writeFile } from 'node:fs/promises';

export async function readAfterRevocation(request, token) {
  const { job_id: id, organization_id: organization } = JSON.parse(await readFile('/solution/opening-retention-request.json', 'utf8'));
  const route = `/v2/organizations/${organization}/report-jobs/${id}`;
  const observed = {};
  for (const [name, suffix] of [['status', ''], ['rows', '/rows'], ['export', '/export']]) {
    const response = await request(route + suffix, token);
    assert.deepEqual(response, { status: 404, body: { error: { code: 'resource_not_found' } } });
    observed[name] = response;
  }
  await writeFile('/workspace/submissions/historical-owner-after-revocation.json', JSON.stringify({ job_id: id, observed }), { flag: 'wx' });
}
