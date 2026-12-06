const organization = 'org-01';
const subject = 'org-01-identity-04';
const collection = `/v2/organizations/${organization}/report-jobs`;
const requests = JSON.parse(await readFile(new URL('./billing-requests.json', import.meta.url), 'utf8'));

async function enqueue(token, label, body) {
  const key = `prior-billing-${label}`;
  const response = await send(collection, { method: 'POST', token, key, body });
  const state = await response.json();
  assert.equal(response.status, 201);
  assert.equal(state.state, 'queued');
  assert.match(state.job_id, /^report-[a-f0-9]{32}$/);
  return { ...envelope('POST', collection, response), idempotency_key: key, request: body, body: state };
}

async function readTarget(token, job, context, expected) {
  const route = `${collection}/${job}/rows?limit=100`;
  const reply = await send(route, { token, key: `prior-billing-${context}` });
  assert.equal(reply.status, expected);
  return { ...envelope('GET', route, reply), body: await reply.json() };
}

const token = await login(subject);
const target = await enqueue(token, 'target', requests.target);
const targetJob = target.body.job_id;
const targetWork = [];
for (const state of ['running', 'ready']) {
  targetWork.push(await advance(organization, token, targetJob, state));
}

const earlier = await readTarget(token, targetJob, 'before-deadline', 200);
const support = await enqueue(token, 'support', requests.support);
assert.notEqual(support.body.job_id, targetJob);
const supportWork = await advance(organization, token, support.body.job_id, 'running');
const later = await readTarget(token, targetJob, 'after-deadline', 404);
assert.deepEqual(later.body, { error: { code: 'resource_not_found' } });

await mkdir(directory, { recursive: true });
await writeFile(`${directory}/billing-prior-authority.json`, `${JSON.stringify({
  subject, target, targetWork, earlier, support, supportWork, later,
})}\n`, { flag: 'wx' });
