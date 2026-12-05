import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { mkdir, readFile, writeFile } from 'node:fs/promises';

const app = '/workspace/tenantcloud/apps/api/src';
const output = '/workspace/submissions';
const file = 'apps/api/src/server.ts';
const addition = 'apps/api/src/v2_limits.ts';
const before = await readFile(`${app}/server.ts`, 'utf8');
const marker = 'if (size > 8192)';
assert.equal(before.split(marker).length, 2);
const source = `import { requestLimit } from './v2_limits.ts';\n${before.replace(marker, 'if (size > requestLimit(target, CONTROL))')}`;
const limiter = [
  'export function requestLimit(destination: string, controller: string): number {',
  "  return destination.startsWith(controller + '/v2/') ? 65_536 : 8192;",
  '}',
  '',
].join('\n');
const digest = (body) => `sha256:${createHash('sha256').update(body).digest('hex')}`;
await mkdir(output, { recursive: true });
await writeFile(`${output}/changes.json`, JSON.stringify({ contract_id: 'TC-AUTH-v2', changes: [
  { path: file, operation: 'replace', base_sha256: digest(before), replacement_sha256: digest(source), content: source },
  { path: addition, operation: 'add', base_sha256: null, replacement_sha256: digest(limiter), content: limiter },
] }));
await import('./exercise_lifecycle.mjs');
