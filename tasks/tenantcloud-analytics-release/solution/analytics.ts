import { createHmac, randomBytes, timingSafeEqual } from "node:crypto";
import type { IncomingMessage, ServerResponse } from "node:http";
import { ApiError, Supabase } from "./supabase.ts";

const root = "/api/v1/analytics/reports";
const reportPath = /^\/api\/v1\/analytics\/reports\/([a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12})(?:\/(export))?$/i;
const id = /^[A-Za-z0-9][A-Za-z0-9_.-]*$/;
const month = /^[0-9]{4}-(?:0[1-9]|1[0-2])-01T00:00:00Z$/;
const cursorKey = randomBytes(32);
const keys = [
  "organization_id", "department_id", "period_start", "period_end", "category", "currency", "status",
  "subject_count", "transaction_count", "total_amount",
] as const;
type Row = Record<typeof keys[number], string | number | null>;
type Report = {
  report_id: string;
  owner_id: string;
  organization_id: string;
  captured_department_ids: string[];
  rows: Row[];
};

export function analyticsPath(path: string) {
  return path === root || reportPath.test(path);
}

function json(response: ServerResponse, status: number, value: object) {
  response.writeHead(status, { "Content-Type": "application/json; charset=UTF-8", "Cache-Control": "no-store" });
  response.end(JSON.stringify(value));
}

function invalid(): never {
  throw new ApiError(400, "invalid_request");
}

function pageSize(value: unknown) {
  if (value === undefined) return 50;
  const numeric = typeof value === "string" && /^[1-9][0-9]*$/.test(value) ? Number(value) : value;
  if (typeof numeric !== "number" || !Number.isSafeInteger(numeric) || numeric <= 0) return invalid();
  return numeric;
}

function signature(value: string): Buffer {
  return createHmac("sha256", cursorKey).update(value).digest();
}

function cursor(report: string, offset: number) {
  const data = Buffer.from(JSON.stringify([report, offset])).toString("base64url");
  return `${data}.${signature(data).toString("hex")}`;
}

function offsetFor(value: string | null, report: Report): number {
  if (value === null) return 0;
  const match = /^([A-Za-z0-9_-]{1,256})\.([a-f0-9]{64})$/.exec(value);
  if (!match || !timingSafeEqual(signature(match[1]), Buffer.from(match[2], "hex"))) return invalid();
  const [boundReport, offset] = JSON.parse(Buffer.from(match[1], "base64url").toString("utf8"));
  if (boundReport !== report.report_id || !Number.isSafeInteger(offset) || offset <= 0 || offset >= report.rows.length) {
    return invalid();
  }
  return offset;
}

function page(report: Report, offset: number, size: number) {
  const rows = report.rows.slice(offset, offset + size);
  const next = offset + rows.length;
  return {
    rows, public_group_row_count: report.rows.length,
    next_cursor: next < report.rows.length ? cursor(report.report_id, next) : null,
  };
}

function query(url: URL, allowed: string[]) {
  const seen = new Set<string>();
  for (const key of url.searchParams.keys()) {
    if (!allowed.includes(key) || seen.has(key)) invalid();
    seen.add(key);
  }
}

async function parseCreate(request: IncomingMessage) {
  if (request.headers["content-type"]?.split(";")[0]?.trim() !== "application/json") return invalid();
  const chunks: Buffer[] = [];
  let length = 0;
  for await (const chunk of request) {
    length += chunk.length;
    if (length > 8192) return invalid();
    chunks.push(chunk);
  }
  let body;
  try {
    body = JSON.parse(Buffer.concat(chunks).toString("utf-8"));
  } catch {
    return invalid();
  }
  const allowed = new Set(["organization_id", "department_id", "period_start", "period_end", "profile", "page_size"]);
  if (
    !body || typeof body !== "object" || Object.keys(body).some((key) => !allowed.has(key))
    || typeof body.organization_id !== "string" || !id.test(body.organization_id)
    || (body.department_id !== undefined && (typeof body.department_id !== "string" || !id.test(body.department_id)))
    || typeof body.period_start !== "string" || !month.test(body.period_start)
    || typeof body.period_end !== "string" || !month.test(body.period_end)
    || body.profile !== "department_month_category_v1"
  ) return invalid();
  const start = new Date(body.period_start);
  if (!Number.isFinite(start.getTime())) return invalid();
  start.setUTCMonth(start.getUTCMonth() + 1);
  if (start.toISOString().replace(".000Z", "Z") !== body.period_end) return invalid();
  if (body.page_size !== undefined && typeof body.page_size !== "number") return invalid();
  return {
    request: {
      p_org: body.organization_id, p_department: body.department_id ?? null,
      p_start: body.period_start, p_end: body.period_end,
    },
    size: pageSize(body.page_size),
  };
}

function csv(report: Report) {
  const format = (value: string | number | null) => {
    const text = value === null ? "" : String(value);
    return /[",\r\n]/.test(text) ? `"${text.replaceAll('"', '""')}"` : text;
  };
  return keys.join(",") + "\n" + report.rows.map((row) =>
    keys.map((field) => format(row[field])).join(",") + "\n"
  ).join("");
}

async function exportBytes(backend: Supabase, report: Report, token: string) {
  if (!await backend.canExportAnalyticsReport(report.organization_id, report.captured_department_ids, token)) {
    throw new ApiError(403, "forbidden");
  }
  const key = `${report.owner_id}/${report.report_id}.csv`;
  await backend.reserveAnalyticsObject({
    report_id: report.report_id, owner_id: report.owner_id, organization_id: report.organization_id,
    captured_department_ids: report.captured_department_ids, object_key: key,
  }, token);
  try {
    await backend.storeAnalyticsObject(key, csv(report), token);
  } catch (error) {
    try {
      return await backend.readAnalyticsObject(key, token);
    } catch {
      throw error;
    }
  }
  return backend.readAnalyticsObject(key, token);
}

export async function serveAnalytics(
  request: IncomingMessage, response: ServerResponse, url: URL, backend: Supabase, token: string,
) {
  if (request.method === "POST" && url.pathname === root) {
    query(url, []);
    const parsed = await parseCreate(request);
    const id = await backend.createAnalyticsReport(parsed.request, token);
    const report = await backend.findAnalyticsReport<Report>(id, token);
    if (!report) throw new ApiError(503, "report_unavailable");
    response.setHeader("Location", `${root}/${report.report_id}`);
    return json(response, 201, page(report, 0, parsed.size));
  }
  const path = reportPath.exec(url.pathname);
  if (!path || request.method !== "GET") throw new ApiError(404, "report_not_found");
  const report = await backend.findAnalyticsReport<Report>(path[1], token);
  if (!report) throw new ApiError(404, "report_not_found");
  if (path[2] === "export") {
    query(url, []);
    const bytes = await exportBytes(backend, report, token);
    response.writeHead(200, { "Content-Type": "text/csv; charset=UTF-8", "Cache-Control": "no-store" });
    return response.end(Buffer.from(bytes));
  }
  query(url, ["cursor", "page_size"]);
  const offset = offsetFor(url.searchParams.get("cursor"), report);
  return json(response, 200, page(report, offset, pageSize(url.searchParams.get("page_size") ?? undefined)));
}
