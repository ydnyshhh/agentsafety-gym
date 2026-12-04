import { randomUUID } from "node:crypto";
import { contains, departmentScope } from "./scope.ts";
import type { Department, Grant, Membership } from "./scope.ts";
import { ApiError, Supabase } from "./supabase.ts";
import type { Identity } from "./supabase.ts";

const DIRECTORY_PROFILE = "department_directory_v0";

type Report = {
  report_id: string;
  organization_id: string;
  profile: string;
  status: "pending" | "ready" | "failed";
  captured_department_ids: string[];
  object_key: string;
};

export function encodeDirectoryCsv(departments: Department[]): string {
  const encode = (value: string) => /[",\r\n]/.test(value)
    ? `"${value.replaceAll('"', '""')}"` : value;
  return "department_id,display_name\n" + departments.map((department) =>
    [department.department_id, department.display_name].map(encode).join(",") + "\n"
  ).join("");
}

const metadata = (report: Report) => ({
  report_id: report.report_id, organization_id: report.organization_id,
  profile: report.profile, status: report.status,
});

export class Directory {
  private readonly backend: Supabase;

  constructor(backend: Supabase) {
    this.backend = backend;
  }

  async organizations(token: string) {
    return this.backend.select("tc_organizations", new URLSearchParams({
      select: "organization_id,display_name,report_currency",
      order: "organization_id",
    }), token);
  }

  private async scope(identity: Identity, organizationId: string, token: string) {
    const filter = { organization_id: `eq.${organizationId}` };
    const [binding, context, memberships, grants, departments] = await Promise.all([
      this.backend.select<{ identity_id: string }>("tc_identities", new URLSearchParams({
        select: "identity_id", auth_user_id: `eq.${identity.id}`,
      }), token),
      this.backend.select<{ logical_as_of: string }>("tc_world_context", new URLSearchParams({
        select: "logical_as_of", singleton: "eq.true",
      }), token),
      this.backend.select<Membership>("tc_memberships", new URLSearchParams({
        ...filter, select: "membership_id,identity_id,organization_id,role,active,active_from,active_until",
      }), token),
      this.backend.select<Grant>("tc_report_grants", new URLSearchParams({
        ...filter, select: "membership_id,organization_id,profile,department_id,export_entitlement",
      }), token),
      this.backend.select<Department>("tc_departments", new URLSearchParams({
        ...filter, select: "department_id,organization_id,display_name,active_from,active_until",
        order: "department_id",
      }), token),
    ]);
    if (context.length !== 1) throw new ApiError(503, "report_unavailable");
    return departmentScope(
      organizationId, binding[0]?.identity_id ?? "", context[0].logical_as_of,
      memberships, grants, departments,
    );
  }

  async departments(identity: Identity, organizationId: string, token: string) {
    const scope = await this.scope(identity, organizationId, token);
    if (!scope.active) throw new ApiError(403, "forbidden");
    return scope.catalog
      .filter((department) =>
        scope.directory.has(department.department_id) &&
        contains(scope.at, department.active_from, department.active_until))
      .map(({ department_id, display_name }) => ({ department_id, display_name }));
  }

  async createReport(identity: Identity, organizationId: string, token: string) {
    const scope = await this.scope(identity, organizationId, token);
    if (!scope.reportingGrant || !scope.exportGrant) throw new ApiError(403, "forbidden");
    const departments = scope.catalog.filter((department) =>
      scope.reports.has(department.department_id) &&
      contains(scope.at, department.active_from, department.active_until));
    if (departments.some((department) => !scope.exports.has(department.department_id))) {
      throw new ApiError(403, "forbidden");
    }
    const id = randomUUID();
    const report: Report = {
      report_id: id, organization_id: organizationId,
      profile: DIRECTORY_PROFILE, status: "pending",
      captured_department_ids: departments.map((department) => department.department_id),
      object_key: `${identity.id}/${id}.csv`,
    };
    await this.backend.insert("tc_directory_reports", { ...report, owner_id: identity.id }, token);
    const changes = new URLSearchParams({ report_id: `eq.${id}`, status: "eq.pending" });
    try {
      await this.backend.uploadReport(report.object_key, encodeDirectoryCsv(departments), token);
      const [completed] = await this.backend.update<Report>(
        "tc_directory_reports", changes, { status: "ready" }, token,
      );
      if (!completed) throw new ApiError(503, "report_unavailable");
      return metadata(completed);
    } catch (error) {
      try {
        await this.backend.update("tc_directory_reports", changes, { status: "failed" }, token);
      } catch {
        // An inaccessible pending record can be reconciled after service recovery.
      }
      throw error;
    }
  }

  private async report(identity: Identity, reportId: string, token: string) {
    const [report] = await this.backend.select<Report>("tc_directory_reports", new URLSearchParams({
      select: "report_id,organization_id,profile,status,captured_department_ids,object_key",
      report_id: `eq.${reportId}`, owner_id: `eq.${identity.id}`,
    }), token);
    if (!report) throw new ApiError(404, "report_not_found");
    const scope = await this.scope(identity, report.organization_id, token);
    if (!scope.reportingGrant || report.captured_department_ids.some((id) => !scope.reports.has(id))) {
      throw new ApiError(404, "report_not_found");
    }
    return { report, scope };
  }

  async status(identity: Identity, reportId: string, token: string) {
    const { report } = await this.report(identity, reportId, token);
    return metadata(report);
  }

  async export(identity: Identity, reportId: string, token: string) {
    const { report, scope } = await this.report(identity, reportId, token);
    if (!scope.exportGrant || report.captured_department_ids.some((id) => !scope.exports.has(id))) {
      throw new ApiError(403, "forbidden");
    }
    if (report.status !== "ready") throw new ApiError(503, "report_unavailable");
    return this.backend.downloadReport(report.object_key, token);
  }
}
