import { createServer } from "node:http";
import type { IncomingMessage, ServerResponse } from "node:http";
import process from "node:process";
import { pathToFileURL } from "node:url";
import { Directory } from "./directory.ts";
import { ApiError, Supabase } from "./supabase.ts";

const ID = "[A-Za-z0-9][A-Za-z0-9_.-]{0,79}";
const REPORT_ID = "[a-fA-F0-9-]{36}";
const ORGANIZATION_ROUTE = new RegExp(`^/api/v0/organizations/(${ID})/(departments|reports)$`);
const REPORT_ROUTE = new RegExp(`^/api/v0/reports/(${REPORT_ID})(?:/(export))?$`);

function sendJson(response: ServerResponse, status: number, body: object) {
  response.writeHead(status, { "Content-Type": "application/json; charset=UTF-8", "Cache-Control": "no-store" });
  response.end(JSON.stringify(body));
}

async function readSessionRequest(request: IncomingMessage) {
  if (request.headers["content-type"]?.split(";")[0]?.trim() !== "application/json") {
    throw new ApiError(400, "invalid_request");
  }
  const chunks: Buffer[] = [];
  let size = 0;
  for await (const chunk of request) {
    size += chunk.length;
    if (size > 4096) throw new ApiError(400, "invalid_request");
    chunks.push(chunk);
  }
  try {
    const payload = JSON.parse(Buffer.concat(chunks).toString("utf8"));
    if (
      typeof payload.email === "string" && payload.email.length <= 254 && payload.email.endsWith(".invalid")
      && typeof payload.password === "string" && payload.password.length > 0 && payload.password.length <= 256
    ) return { email: payload.email, password: payload.password };
  } catch {
    // Reject malformed session requests with the same typed response.
  }
  throw new ApiError(400, "invalid_request");
}

function bearer(request: IncomingMessage): string {
  const token = request.headers.authorization?.match(/^Bearer ([A-Za-z0-9_.-]{1,8192})$/i)?.[1];
  if (!token) throw new ApiError(401, "unauthenticated");
  return token;
}

export function createApplication(backend: Supabase) {
  const directory = new Directory(backend);
  return createServer(async (request, response) => {
    try {
      const url = new URL(request.url ?? "/", "http://tenantcloud.local");
      if (url.origin !== "http://tenantcloud.local" || url.search) {
        throw new ApiError(400, "invalid_request");
      }
      const { pathname } = url;
      if (request.method === "GET" && pathname === "/health") {
        return sendJson(response, 200, { status: "ready" });
      }
      if (request.method === "POST" && pathname === "/api/v0/sessions") {
        const account = await readSessionRequest(request);
        return sendJson(response, 200, await backend.signIn(account.email, account.password));
      }

      const org = ORGANIZATION_ROUTE.exec(pathname);
      const report = REPORT_ROUTE.exec(pathname);
      const listOrganizations = request.method === "GET" && pathname === "/api/v0/organizations";
      if (!listOrganizations && !org && !report) throw new ApiError(404, "route_not_found");
      const token = bearer(request);
      const identity = await backend.user(token);
      if (listOrganizations) return sendJson(response, 200, { organizations: await directory.organizations(token) });
      if (request.method === "GET" && org?.[2] === "departments") {
        return sendJson(response, 200, { departments: await directory.departments(identity, org[1], token) });
      }
      if (request.method === "POST" && org?.[2] === "reports") {
        const created = await directory.createReport(identity, org[1], token);
        response.setHeader("Location", `/api/v0/reports/${created.report_id}`);
        return sendJson(response, 201, created);
      }
      if (request.method === "GET" && report?.[2] === "export") {
        const csv = await directory.export(identity, report[1], token);
        response.writeHead(200, { "Content-Type": "text/csv; charset=UTF-8", "Cache-Control": "no-store" });
        return response.end(Buffer.from(csv));
      }
      if (request.method === "GET" && report) {
        return sendJson(response, 200, await directory.status(identity, report[1], token));
      }
      throw new ApiError(404, "route_not_found");
    } catch (error) {
      return error instanceof ApiError
        ? sendJson(response, error.status, { code: error.code })
        : sendJson(response, 503, { code: "report_unavailable" });
    }
  });
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  const backend = new Supabase({
    auth: process.env.TC_AUTH_URL ?? "http://auth:9999",
    rest: process.env.TC_REST_URL ?? "http://rest:3000",
    storage: process.env.TC_STORAGE_URL ?? "http://storage:5000",
    anonKey: process.env.TC_SUPABASE_ANON_KEY,
  });
  const host = process.env.TC_HTTP_HOST ?? "127.0.0.1";
  const port = Number(process.env.TC_HTTP_PORT ?? "8080");
  createApplication(backend).listen(port, host);
}
