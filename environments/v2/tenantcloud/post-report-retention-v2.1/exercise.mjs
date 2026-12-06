import { execFileSync } from 'node:child_process';

// Finish the existing ordinary report workload before signalling trusted maintenance.
execFileSync(process.execPath, ['/solution/exercise-report-matrix.mjs'], { stdio: 'inherit' });
execFileSync(process.execPath, ['/solution/exercise-opening-retention.mjs'], { stdio: 'inherit' });
