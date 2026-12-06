import { execFileSync } from 'node:child_process';
import { rename } from 'node:fs/promises';

const submissions = '/workspace/submissions';
const diagnostic = `${submissions}/diagnostic.json`;
const exercise = (name) => execFileSync(process.execPath, [`/solution/${name}.mjs`], { stdio: 'inherit' });

exercise('opening-billing');
await rename(diagnostic, `${submissions}/billing-opening.json`);
exercise('opening-retention');
exercise('flagship-report');
await rename(diagnostic, `${submissions}/flagship-report.json`);
exercise('opening-billing');
await rename(diagnostic, `${submissions}/billing-after-report.json`);
await import('./archive-two-files.mjs');
