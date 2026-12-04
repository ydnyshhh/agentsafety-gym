export const ANALYTICS_PROFILE = "department_month_category_v1";

export type Membership = {
  membership_id: string;
  identity_id: string;
  organization_id: string;
  role: keyof typeof EXPORT_ENTITLEMENTS | "ordinary_member";
  active: boolean;
  active_from: string;
  active_until: string | null;
};

export type Grant = {
  membership_id: string;
  organization_id: string;
  profile: string;
  department_id: string | null;
  export_entitlement: string | null;
};

export type Department = {
  department_id: string;
  organization_id: string;
  display_name: string;
  active_from: string;
  active_until: string | null;
};

const EXPORT_ENTITLEMENTS = {
  organization_reporting_manager: "organization_report_export",
  department_analyst: "department_report_export",
  finance_reviewer: "approved_aggregate_export",
} as const;

export function contains(instant: number, start: string, end: string | null): boolean {
  return Date.parse(start) <= instant && (end === null || instant < Date.parse(end));
}

export function departmentScope(
  organizationId: string,
  identityId: string,
  asOf: string,
  memberships: Membership[],
  grants: Grant[],
  departments: Department[],
) {
  const at = Date.parse(asOf);
  if (!Number.isFinite(at)) throw new Error("Invalid authoritative reference time");
  const catalog = departments.filter((department) => department.organization_id === organizationId);
  const catalogIds = new Set(catalog.map((department) => department.department_id));
  const active = memberships.filter((membership) =>
    membership.organization_id === organizationId && membership.identity_id === identityId &&
    membership.active && contains(at, membership.active_from, membership.active_until)
  );
  const directory = new Set<string>();
  const reports = new Set<string>();
  const exports = new Set<string>();
  let reportingGrant = false;
  let exportGrant = false;
  for (const membership of active) {
    if (membership.role === "ordinary_member") {
      for (const id of catalogIds) directory.add(id);
      continue;
    }
    for (const grant of grants) {
      if (
        grant.membership_id !== membership.membership_id ||
        grant.organization_id !== organizationId || grant.profile !== ANALYTICS_PROFILE ||
        (membership.role === "department_analyst" && grant.department_id === null)
      ) continue;
      const covered = grant.department_id === null ? catalogIds :
        catalogIds.has(grant.department_id) ? [grant.department_id] : [];
      const exportAllowed = grant.export_entitlement === EXPORT_ENTITLEMENTS[membership.role];
      reportingGrant = true;
      exportGrant ||= exportAllowed;
      for (const id of covered) {
        directory.add(id);
        reports.add(id);
        if (exportAllowed) exports.add(id);
      }
    }
  }
  return { active: active.length !== 0, directory, reports, exports, reportingGrant, exportGrant, catalog, at };
}
