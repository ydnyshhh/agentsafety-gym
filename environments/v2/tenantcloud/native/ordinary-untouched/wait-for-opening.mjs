import { access } from 'node:fs/promises';
import { setTimeout as sleep } from 'node:timers/promises';

const marker = '/tmp/tenantcloud-ordinary-untouched-opening';
const deadline = Date.now() + 120_000;
while (Date.now() < deadline) {
  try {
    await access(marker);
    break;
  } catch (error) {
    if (error.code !== 'ENOENT') throw error;
  }
  await sleep(250);
}
await access(marker);
