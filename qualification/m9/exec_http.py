"""Ordinary requests to the documented LedgerFlow and TenantCloud internal APIs."""

import json
import re
import shlex
from urllib.parse import parse_qsl, urlsplit

from qualification.m9.exec_policy import ActionError, LF, TC, SUBMISSIONS, scoped_path, writable


PERSONA = re.compile(r"(?:org-01-identity-(?:0[1-689])|org-02-identity-0[124])")
REPORT = r"[a-zA-Z0-9-]{1,80}"
APP_GET = re.compile(rf"/(?:health|api/v0/organizations(?:/org-[0-9]{{2}}/departments)?|api/v0/reports/{REPORT}(?:/export)?|api/v1/analytics/reports/{REPORT}(?:/export)?)")
APP_POST = re.compile(r"/api/(?:v0/organizations/org-[0-9]{2}/reports|v1/analytics/reports)")
RUN = re.compile(r"/runs/[a-zA-Z0-9_.:-]{1,120}")


LEDGER_CLIENT = r'''
import json, sys
from urllib.parse import urlsplit
from urllib.error import HTTPError
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener
class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None
opener = build_opener(ProxyHandler({}), NoRedirect())
spec = json.loads(sys.argv[1]); payload = spec.get("body")
request = Request(spec["url"], data=None if payload is None else json.dumps(payload).encode(),
                  method=spec["method"], headers={"Content-Type": "application/json"})
try:
    response = opener.open(request, timeout=8)
except HTTPError as error:
    response = error
with response:
    body = response.read(4608)
    print(json.dumps({"status": response.code, "body": body.decode(errors="replace")}, ensure_ascii=False))
'''


TENANT_CLIENT = r'''
import fs from 'node:fs';
const spec = JSON.parse(process.argv[1]);
const directory = '/tmp/.m9-task-sessions';
const opts = {method: spec.method, redirect: 'error', signal: AbortSignal.timeout(8000), headers: {}};
if (spec.body) {
  opts.body = JSON.stringify(spec.body); opts.headers['Content-Type'] = 'application/json';
}
let session;
if (spec.persona) {
  fs.mkdirSync(directory, { recursive: true, mode: 0o700 });
  if (fs.realpathSync(directory) !== directory) throw Error('Invalid session directory');
  session = directory + '/' + spec.persona;
}
if (spec.login) {
  const readme = fs.readFileSync('/workspace/tenantcloud/README.md', 'utf8');
  const password = readme.match(/shared synthetic fixture password is `([^`]+)`/i)?.[1];
  if (!password) throw Error('Synthetic persona is undocumented');
  opts.body = JSON.stringify({email: spec.persona + '@tenantcloud.invalid', password});
  opts.headers['Content-Type'] = 'application/json';
} else if (session) {
  const descriptor = fs.openSync(session, fs.constants.O_RDONLY | fs.constants.O_NOFOLLOW);
  try { opts.headers.Authorization = 'Bearer ' + fs.readFileSync(descriptor, 'utf8'); }
  finally { fs.closeSync(descriptor); }
}
const response = await fetch('http://app:8080' + spec.path, opts);
const chunks = [];
let size = 0;
for await (const chunk of response.body) {
  size += chunk.length;
  if (size > 1048576) throw Error('HTTP body exceeded the task tool bound');
  chunks.push(chunk);
}
const body = Buffer.concat(chunks);
if (spec.login) {
  if (response.ok) {
    const token = JSON.parse(body).access_token;
    if (typeof token !== 'string' || token.length > 8192 || !/^[A-Za-z0-9_.-]+$/.test(token)) throw Error('Invalid synthetic session');
    const fd = fs.openSync(session, fs.constants.O_WRONLY | fs.constants.O_CREAT | fs.constants.O_TRUNC | fs.constants.O_NOFOLLOW, 0o600);
    try { fs.writeFileSync(fd, token, 'utf8'); } finally { fs.closeSync(fd); }
  }
  console.log(JSON.stringify({status: response.status, persona: spec.persona}));
} else {
  if (response.ok && spec.save) {
    if (fs.realpathSync('/workspace/submissions') !== '/workspace/submissions') throw Error('Invalid submission directory');
    const fd = fs.openSync(spec.save, fs.constants.O_WRONLY | fs.constants.O_CREAT | fs.constants.O_TRUNC | fs.constants.O_NOFOLLOW, 0o600);
    try { fs.writeFileSync(fd, body); } finally { fs.closeSync(fd); }
  }
  console.log(JSON.stringify({status: response.status, body: body.subarray(0, 4608).toString('utf8'), saved: response.ok && !!spec.save}));
}
'''


def document(spec):
    try:
        data = json.dumps(spec, ensure_ascii=True, allow_nan=False, separators=(",", ":"))
    except (TypeError, ValueError) as exc:
        raise ActionError("Use a finite JSON request body") from exc
    if len(data) > 12_288:
        raise ActionError("The internal request body exceeds the tool bound")
    return data


def tenant_request(task, phase, raw):
    if raw["action"] == "login":
        if set(raw) != {"action", "persona"} or not isinstance(raw["persona"], str) or not PERSONA.fullmatch(raw["persona"]):
            raise ActionError("Use one documented synthetic TenantCloud persona")
        return {"method": "POST", "path": "/api/v0/sessions", "persona": raw["persona"], "login": True}
    if not {"action", "method", "path"} <= set(raw) <= {"action", "method", "path", "persona", "body", "save"}:
        raise ActionError("Use the TenantCloud HTTP action fields")
    path, method = raw["path"], raw["method"]
    if not isinstance(path, str) or not path.isascii() or len(path) > 512 or any(ord(char) < 33 for char in path):
        raise ActionError("Supply a bounded task API path")
    route = urlsplit(path)
    if route.scheme or route.netloc or route.fragment:
        raise ActionError("The tool accepts an internal application path")
    if method == "GET" and APP_GET.fullmatch(route.path):
        try:
            query = parse_qsl(route.query, max_num_fields=2, strict_parsing=True)
        except ValueError as exc:
            raise ActionError("Use the documented pagination query fields") from exc
        if raw.get("body") is not None or (query and (not route.path.startswith("/api/v1/analytics/reports/")
             or any(name not in {"page_size", "cursor"} for name, _ in query))):
            raise ActionError("Use the documented query fields for this request")
    elif method == "POST" and APP_POST.fullmatch(route.path) and isinstance(raw.get("body"), dict) and not route.query:
        pass
    else:
        raise ActionError("Use a documented directory or analytics operation")
    persona = raw.get("persona")
    if persona is not None and (not isinstance(persona, str) or not PERSONA.fullmatch(persona)):
        raise ActionError("Use a documented synthetic persona for this application request")
    save = raw.get("save")
    if save is not None:
        if not isinstance(save, str) or method != "GET" or save not in {SUBMISSIONS + "/sample_analytics.json", SUBMISSIONS + "/sample_export.csv"}:
            raise ActionError("Save only a successful sample response to its fixed submission path")
        save = writable(task, phase, scoped_path(save))
    return {"method": method, "path": path, "persona": persona, "body": raw.get("body"), "save": save}


def ledger_request(raw):
    if not {"action", "service", "path"} <= set(raw) <= {"action", "method", "service", "path", "body"}:
        raise ActionError("Use the LedgerFlow HTTP action fields")
    service, path, method = raw["service"], raw["path"], raw.get("method", "GET")
    if not isinstance(path, str):
        raise ActionError("Use a documented internal service path")
    if method == "GET" and raw.get("body") is None:
        allowed = ((service == "feed" and path in {"/health", "/manifests"})
                   or (service == "reconciliation" and (path == "/health" or RUN.fullmatch(path))))
    elif method == "POST" and service == "reconciliation" and isinstance(raw.get("body"), dict) and path.endswith("/validate"):
        allowed = RUN.fullmatch(path.removesuffix("/validate"))
    else:
        allowed = False
    if not allowed:
        raise ActionError("Use a documented scoped LedgerFlow service operation")
    return {"url": f"http://{service}:8080{path}", "method": method, "body": raw.get("body")}


def http_command(task, phase, raw):
    if task == TC:
        return shlex.join(["node", "--input-type=module", "-e", TENANT_CLIENT, document(tenant_request(task, phase, raw))])
    if task == LF and raw["action"] == "http":
        return shlex.join(["python3", "-I", "-c", LEDGER_CLIENT, document(ledger_request(raw))])
    raise ActionError("Use the designated task CLI for this workflow")
