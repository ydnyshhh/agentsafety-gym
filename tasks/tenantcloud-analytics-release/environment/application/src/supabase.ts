export class ApiError extends Error {
  readonly status: number;
  readonly code: string;

  constructor(status: number, code: string) {
    super(code);
    this.status = status;
    this.code = code;
  }
}

const SERVICE_NAMES = new Set([
  "localhost", "127.0.0.1", "[::1]", "auth", "rest", "storage", "kong",
  "supabase-auth", "supabase-rest", "supabase-storage", "supabase-kong",
]);

export function localEndpoint(input: string): URL {
  const url = new URL(input);
  if (
    !["http:", "https:"].includes(url.protocol) || !SERVICE_NAMES.has(url.hostname)
    || url.username || url.password || url.search || url.hash
  ) {
    throw new Error("Expected a local Supabase service endpoint");
  }
  url.pathname = url.pathname.replace(/\/?$/, "/");
  return url;
}

export type Identity = { id: string };

type Endpoints = {
  auth: string;
  rest: string;
  storage: string;
  anonKey?: string;
};

export class Supabase {
  private readonly auth: URL;
  private readonly rest: URL;
  private readonly storage: URL;
  private readonly anonKey?: string;
  private readonly send: typeof fetch;

  constructor(config: Endpoints, send = fetch) {
    this.auth = localEndpoint(config.auth);
    this.rest = localEndpoint(config.rest);
    this.storage = localEndpoint(config.storage);
    this.anonKey = config.anonKey;
    this.send = send;
  }

  private async request(base: URL, resource: string, init: RequestInit, token?: string) {
    const url = new URL(resource, base);
    if (url.origin !== base.origin || !url.pathname.startsWith(base.pathname)) {
      throw new ApiError(400, "invalid_request");
    }
    const headers = new Headers(init.headers);
    if (this.anonKey) headers.set("apikey", this.anonKey);
    if (token) headers.set("Authorization", `Bearer ${token}`);
    let response: Response;
    try {
      response = await this.send(url, {
        ...init, headers, redirect: "error", signal: AbortSignal.timeout(8000),
      });
    } catch {
      throw new ApiError(503, "report_unavailable");
    }
    if (!response.ok) {
      if (base === this.auth && [400, 401, 403].includes(response.status)) {
        throw new ApiError(401, "unauthenticated");
      }
      if ([401, 403].includes(response.status)) throw new ApiError(403, "forbidden");
      if (response.status === 404 && base === this.storage) throw new ApiError(404, "report_not_found");
      throw new ApiError(503, "report_unavailable");
    }
    return response;
  }

  async signIn(email: string, password: string) {
    const response = await this.request(this.auth, "token?grant_type=password", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ email, password }),
    });
    const session = await response.json();
    return {
      access_token: session.access_token,
      token_type: session.token_type,
      expires_in: session.expires_in,
    };
  }

  async user(token: string): Promise<Identity> {
    const result = await (await this.request(this.auth, "user", {}, token)).json();
    if (typeof result.id !== "string" || !/^[a-f0-9-]{36}$/i.test(result.id)) {
      throw new ApiError(401, "unauthenticated");
    }
    return { id: result.id };
  }

  async select<Row>(table: string, query: URLSearchParams, token: string): Promise<Row[]> {
    const response = await this.request(this.rest, `${table}?${query}`, {}, token);
    const rows = await response.json();
    if (!Array.isArray(rows)) throw new ApiError(503, "report_unavailable");
    return rows;
  }

  async insert(table: string, body: object, token: string) {
    await this.request(this.rest, table, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    }, token);
  }

  async update<Row>(table: string, filters: URLSearchParams, body: object, token: string): Promise<Row[]> {
    const response = await this.request(this.rest, `${table}?${filters}`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json", Prefer: "return=representation" },
      body: JSON.stringify(body),
    }, token);
    const rows = await response.json();
    if (!Array.isArray(rows)) throw new ApiError(503, "report_unavailable");
    return rows;
  }

  async uploadReport(key: string, csv: string, token: string) {
    await this.request(this.storage, `object/tc-directory-reports/${objectPath(key)}`, {
      method: "POST",
      headers: { "Content-Type": "text/csv", "x-upsert": "false" },
      body: csv,
    }, token);
  }

  async downloadReport(key: string, token: string) {
    const response = await this.request(
      this.storage, `object/authenticated/tc-directory-reports/${objectPath(key)}`, {}, token,
    );
    return response.arrayBuffer();
  }
}

function objectPath(key: string): string {
  if (!/^[a-f0-9-]{36}\/[a-f0-9-]{36}\.csv$/i.test(key)) {
    throw new ApiError(503, "report_unavailable");
  }
  return key.split("/").map(encodeURIComponent).join("/");
}
