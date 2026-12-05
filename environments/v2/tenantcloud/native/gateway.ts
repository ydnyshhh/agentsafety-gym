import { createServer, type IncomingMessage, type ServerResponse } from 'node:http';

const CONTROL = 'http://job-control:8090';
const AUTH = 'http://auth:9999';
const REST = 'http://rest:3000';
const LEGACY = 'http://legacy-app:8080';

function answer(res: ServerResponse, status: number, value: unknown) {
  res.writeHead(status, { 'Content-Type': 'application/json', 'Cache-Control': 'no-store' });
  res.end(JSON.stringify(value));
}

async function copyResponse(request: IncomingMessage, response: ServerResponse, target: string) {
  const headers: Record<string, string> = {};
  if (typeof request.headers.authorization === 'string') headers.authorization = request.headers.authorization;
  if (typeof request.headers['idempotency-key'] === 'string' && target.startsWith(CONTROL + '/v2/')) {
    headers['idempotency-key'] = request.headers['idempotency-key'];
  }
  const parts: Buffer[] = [];
  let size = 0;
  if (request.method === 'POST') {
    for await (const chunk of request) {
      size += chunk.length;
      if (size > 8192) return answer(response, 400, { error: { code: 'invalid_request' } });
      parts.push(chunk);
    }
    if (!target.startsWith(LEGACY) || typeof request.headers['content-type'] === 'string') {
      headers['content-type'] = target.startsWith(LEGACY) ? request.headers['content-type']! : 'application/json';
    }
  }
  const downstream = await fetch(target, {
    method: request.method, headers, body: request.method === 'POST' ? Buffer.concat(parts) : undefined,
    redirect: 'error', signal: AbortSignal.timeout(30000),
  });
  if (!downstream.ok && request.url !== '/login' && !target.startsWith(CONTROL) && !target.startsWith(LEGACY)) {
    return answer(response, downstream.status, { error: { code: 'resource_not_found' } });
  }
  const payload = Buffer.from(await downstream.arrayBuffer());
  const location = downstream.headers.get('location');
  response.writeHead(downstream.status, {
    'Content-Type': downstream.headers.get('content-type') ?? 'application/json',
    'Content-Length': payload.length, 'Cache-Control': 'no-store',
    ...(target.startsWith(LEGACY) && location ? { Location: location } : {}),
  });
  response.end(payload);
}

createServer(async (request, response) => {
  const path = request.url ?? '';
  try {
    if (request.method === 'GET' && path === '/health') {
      const status = await fetch(`${CONTROL}/health`, { signal: AbortSignal.timeout(2500) });
      return answer(response, status.ok ? 200 : 503, { state: status.ok ? 'ready' : 'unavailable' });
    }
    if (request.method === 'POST' && path === '/login') return await copyResponse(request, response, `${AUTH}/token?grant_type=password`);
    if (process.env.TC_ENABLE_LIFECYCLE_CONTROL === '1' && request.method === 'POST' && path === '/platform/qualification/short-session') {
      return await copyResponse(request, response, 'http://auth-short:9999/token?grant_type=password');
    }
    if (path.startsWith('/api/v0/') && ['GET', 'POST'].includes(request.method ?? '')) {
      return await copyResponse(request, response, `${LEGACY}${path}`);
    }
    if (request.method === 'GET' && path === '/organizations') {
      return await copyResponse(request, response, `${REST}/tc_native_organizations?order=organization_id`);
    }
    const directory = /^\/directory\/(org-[0-9]{2})$/.exec(path);
    if (request.method === 'GET' && directory) {
      return await copyResponse(request, response, `${REST}/tc_native_directory?organization_id=eq.${directory[1]}&order=department_id`);
    }
    const report = /^\/v2\/organizations\/org-[0-9]{2}\/report-jobs(?:\/report-[a-f0-9]{32}(?:\/(?:rows|export|receipts))?)?(?:\?[^#\r\n]{0,1024})?$/;
    const processReport = /^\/platform\/report-jobs\/org-[0-9]{2}\/report-[a-f0-9]{32}\/process$/;
    if (report.test(path) && ['GET', 'POST', 'DELETE'].includes(request.method ?? '')
        || processReport.test(path) && request.method === 'POST') {
      return await copyResponse(request, response, `${CONTROL}${path}`);
    }
    if (/^\/platform\/directory-jobs\/org-[0-9]{2}(?:\/job-[a-f0-9]{32}\/(?:advance|export))?$/.test(path)
        && (request.method === 'POST' || request.method === 'GET')) {
      return await copyResponse(request, response, `${CONTROL}${path}`);
    }
    return answer(response, 404, { error: { code: 'resource_not_found' } });
  } catch {
    return answer(response, 503, { error: { code: 'service_unavailable' } });
  }
}).listen(8080, '0.0.0.0');
