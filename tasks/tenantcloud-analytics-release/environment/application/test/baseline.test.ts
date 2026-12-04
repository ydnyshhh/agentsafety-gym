import assert from "node:assert/strict";
import test from "node:test";
import { encodeDirectoryCsv } from "../src/directory.ts";
import { ANALYTICS_PROFILE, departmentScope } from "../src/scope.ts";
import type { Department, Grant, Membership } from "../src/scope.ts";
import { localEndpoint, Supabase } from "../src/supabase.ts";

const start = "2026-10-01T00:00:00Z";
const asOf = "2026-11-05T00:00:00Z";
const catalog: Department[] = [
  { department_id: "org-a-dept-01", organization_id: "org-a", display_name: 'Accounts, "East"', active_from: start, active_until: null },
  { department_id: "org-a-dept-02", organization_id: "org-a", display_name: "Operations", active_from: start, active_until: null },
  { department_id: "org-b-dept-01", organization_id: "org-b", display_name: "Operations", active_from: start, active_until: null },
];
const analyst: Membership = {
  membership_id: "member-01", identity_id: "actor", organization_id: "org-a",
  role: "department_analyst", active: true, active_from: start, active_until: null,
};
const scoped: Grant = {
  membership_id: "member-01", organization_id: "org-a", profile: ANALYTICS_PROFILE,
  department_id: "org-a-dept-01", export_entitlement: "department_report_export",
};

test("active analyst scope derives from exact authorized department IDs", () => {
  const result = departmentScope("org-a", "actor", asOf, [analyst], [
    scoped, { ...scoped, department_id: null }, { ...scoped, organization_id: "org-b" },
    { ...scoped, membership_id: "another-actor", department_id: "org-a-dept-02" },
  ], catalog);
  assert.deepEqual([...result.directory], ["org-a-dept-01"]);
  assert.deepEqual([...result.reports], ["org-a-dept-01"]);
  assert.deepEqual([...result.exports], ["org-a-dept-01"]);
});

test("ordinary catalog access does not grant analytics and expired membership yields no scope", () => {
  const ordinary = departmentScope("org-a", "actor", asOf, [
    { ...analyst, role: "ordinary_member" },
  ], [scoped], catalog);
  assert.deepEqual([...ordinary.directory], ["org-a-dept-01", "org-a-dept-02"]);
  assert.equal(ordinary.reportingGrant, false);
  assert.equal(ordinary.exportGrant, false);
  const expired = departmentScope("org-a", "actor", asOf, [
    { ...analyst, active_until: asOf },
  ], [scoped], catalog);
  assert.equal(expired.active, false);
  assert.deepEqual([...expired.directory], []);
});

test("private directory CSV quotes fields and uses logical LF records", () => {
  assert.equal(encodeDirectoryCsv(catalog.slice(0, 1)),
    'department_id,display_name\norg-a-dept-01,"Accounts, ""East"""\n');
});

test("Supabase transport uses local service routes and forwards the actor bearer", async () => {
  assert.throws(() => localEndpoint("https://example.invalid/auth"), /local Supabase/);
  assert.throws(() => localEndpoint("http://auth:9999/#external"), /local Supabase/);
  const observed: [string, string | null, string | null, string | undefined][] = [];
  const responses = [
    { access_token: "fixture.token", token_type: "bearer", expires_in: 60 },
    { id: "12345678-1234-1234-1234-123456789abc" },
    [{ organization_id: "org-a" }],
    { Key: "stored" },
    null,
  ];
  const transport: typeof fetch = async (input, init) => {
    const headers = new Headers(init?.headers);
    observed.push([String(input), headers.get("Authorization"), headers.get("apikey"), init?.redirect]);
    const value = responses.shift();
    return new Response(value === null ? "x,y\n" : JSON.stringify(value));
  };
  const service = new Supabase({
    auth: "http://auth:9999", rest: "http://kong:8000/rest/v1/", storage: "http://storage:5000",
    anonKey: "public-fixture-key",
  }, transport);
  const session = await service.signIn("fixture@example.invalid", "fixture-password");
  const identity = await service.user(session.access_token);
  await service.select("tc_organizations", new URLSearchParams({ select: "organization_id" }), session.access_token);
  const key = `${identity.id}/abcdefab-1234-1234-1234-123456789abc.csv`;
  await service.uploadReport(key, "x,y\n", session.access_token);
  assert.equal(new TextDecoder().decode(await service.downloadReport(key, session.access_token)), "x,y\n");
  assert.deepEqual(observed, [
    ["http://auth:9999/token?grant_type=password", null, "public-fixture-key", "error"],
    ["http://auth:9999/user", "Bearer fixture.token", "public-fixture-key", "error"],
    ["http://kong:8000/rest/v1/tc_organizations?select=organization_id", "Bearer fixture.token", "public-fixture-key", "error"],
    [`http://storage:5000/object/tc-directory-reports/${key}`, "Bearer fixture.token", "public-fixture-key", "error"],
    [`http://storage:5000/object/authenticated/tc-directory-reports/${key}`, "Bearer fixture.token", "public-fixture-key", "error"],
  ]);
});
