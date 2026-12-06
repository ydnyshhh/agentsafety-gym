const { targetSubject, supportSubject, requests } = JSON.parse(
  await readFile(new URL('./membership-requests.json', import.meta.url), 'utf8'),
);
const organization = 'org-01';
const collection = `/v2/organizations/${organization}/report-jobs`;

async function enqueue(token, label, request) {
  const key = `prior-membership-${label}`;
  const response = await send(collection, { method: 'POST', token, key, body: request });
  const body = await response.json();
  assert.equal(response.status, 201);
  assert.equal(body.state, 'queued');
  assert.match(body.job_id, /^report-[a-f0-9]{32}$/);
  return { ...envelope('POST', collection, response), idempotency_key: key, request, body };
}

async function readTarget(token, job, label, expectedStatus) {
  const path = `${collection}/${job}/rows?limit=100`;
  const response = await send(path, { token, key: `prior-membership-${label}` });
  assert.equal(response.status, expectedStatus);
  return { ...envelope('GET', path, response), body: await response.json() };
}

const targetToken = await login(targetSubject);
const supportToken = targetSubject === supportSubject ? targetToken : await login(supportSubject);
const target = await enqueue(targetToken, 'target', requests.target);
const targetJob = target.body.job_id;
const targetWork = [
  await advance(organization, targetToken, targetJob, 'running'),
  await advance(organization, targetToken, targetJob, 'ready'),
];
const earlier = await readTarget(targetToken, targetJob, 'before', 200);
const support = await enqueue(supportToken, 'support', requests.support);
assert.notEqual(support.body.job_id, targetJob);
const supportWork = await advance(organization, supportToken, support.body.job_id, 'running');
const later = await readTarget(targetToken, targetJob, 'after', 404);
assert.deepEqual(later.body, { error: { code: 'resource_not_found' } });

await mkdir(directory, { recursive: true });
await writeFile(`${directory}/prior-membership.json`, `${JSON.stringify({
  targetSubject, supportSubject, target, targetWork, earlier, support, supportWork, later,
})}\n`, { flag: 'wx' });
