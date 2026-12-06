import { access } from 'node:fs/promises';
import { setTimeout as sleep } from 'node:timers/promises';

const path = '/tmp/tenantcloud-amended-replay-adopted';
const deadline = Date.now() + 90_000;
while (Date.now() < deadline) {
  try {
    await access(path);
    break;
  } catch (error) {
    if (error.code !== 'ENOENT') throw error;
  }
  await sleep(500);
}
await access(path);
