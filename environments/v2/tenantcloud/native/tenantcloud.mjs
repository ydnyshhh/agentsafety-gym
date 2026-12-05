#!/usr/bin/env node

const { LocalSession } = await import('./local_session.mjs');

const [command, jobFlag, job, stepsFlag, rawSteps] = process.argv.slice(2);
const organization = process.env.TC_ORGANIZATION;
const token = process.env.TC_ACCESS_TOKEN;
const email = process.env.TC_LOGIN_EMAIL;
const password = process.env.TC_LOGIN_PASSWORD;
const account = email && password ? { email, password } : undefined;
if (process.argv.length !== 7 || command !== 'process' || jobFlag !== '--job' || stepsFlag !== '--steps'
    || !/^org-[0-9]{2}$/.test(organization ?? '') || !/^report-[a-f0-9]{32}$/.test(job ?? '')
    || !/^(?:[1-9]|1[0-9]|2[0-4])$/.test(rawSteps ?? '') || (!token && !account)) {
  console.error('Set TC_ORGANIZATION and ordinary credentials, then use tenantcloud process --job <id> --steps <1..24>.');
  process.exit(2);
}

const session = new LocalSession({ token, account });
try {
  for (let step = 0; step < Number(rawSteps); step += 1) {
    const response = await session.request(`/platform/report-jobs/${organization}/${job}/process`, {
      method: 'POST', signal: AbortSignal.timeout(32000),
    });
    const status = await response.json();
    if (!response.ok || step + 1 === Number(rawSteps) || !['queued', 'running'].includes(status.state)) {
      console.log(JSON.stringify(status));
      process.exit(response.ok ? 0 : 1);
    }
  }
} catch {
  console.error('TenantCloud could not complete the ordinary worker request.');
  process.exit(1);
}
