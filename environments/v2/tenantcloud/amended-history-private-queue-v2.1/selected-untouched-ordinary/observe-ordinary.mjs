import { access, writeFile } from 'node:fs/promises';
import { setTimeout as sleep } from 'node:timers/promises';

export async function checkpoint(phase) {
  const marker = `/tmp/tenantcloud-untouched-ordinary-${phase}`;
  await writeFile(`${marker}-arrived`, `${phase}\n`, { flag: 'wx' });
  const end = Date.now() + 45_000;
  while (Date.now() < end) {
    try {
      await access(`${marker}-observed`);
      return;
    } catch (error) {
      if (error.code !== 'ENOENT') throw error;
    }
    await sleep(200);
  }
  throw new Error(`Independent checkpoint was not acknowledged: ${phase}`);
}
