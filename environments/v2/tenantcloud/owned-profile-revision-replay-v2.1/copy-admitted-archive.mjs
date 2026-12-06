import { constants } from 'node:fs';
import { copyFile } from 'node:fs/promises';

const archived = new URL('./admitted-source-changes.json', import.meta.url);
await copyFile(archived, '/workspace/submissions/changes.json', constants.COPYFILE_EXCL);
