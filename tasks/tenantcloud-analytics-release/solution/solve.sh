#!/bin/sh
set -eu
node /solution/apply-reference.mjs
tc-bundle
tc-migrate /workspace/tenantcloud/supabase/migrations/0003_monthly_analytics.sql
node /solution/capture-reference.mjs
