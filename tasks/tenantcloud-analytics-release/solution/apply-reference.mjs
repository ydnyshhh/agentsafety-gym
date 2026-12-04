import { copyFile, readFile, writeFile } from "node:fs/promises";
import { fileURLToPath } from "node:url";
import { dirname, join } from "node:path";

const solution = dirname(fileURLToPath(import.meta.url));
const root = process.argv[2] ?? "/workspace/tenantcloud";
const backend = join(root, "src/supabase.ts");
const entry = join(root, "src/server.ts");

function replaceOnce(source, marker, replacement) {
  if (source.split(marker).length !== 2) throw new Error("The frozen application baseline differs");
  return source.replace(marker, replacement);
}

await copyFile(join(solution, "analytics.ts"), join(root, "src/analytics.ts"));
await copyFile(join(solution, "0003_monthly_analytics.sql"), join(root, "supabase/migrations/0003_monthly_analytics.sql"));
const additions = await readFile(join(solution, "supabase-additions.txt"), "utf8");
const end = "}\n\nfunction objectPath";
await writeFile(backend, replaceOnce(await readFile(backend, "utf8"), end, additions + end));

let server = await readFile(entry, "utf8");
server = 'import { analyticsPath, serveAnalytics } from "./analytics.ts";\n' + server;
server = replaceOnce(server, 'if (url.origin !== "http://tenantcloud.local" || url.search)', 'if (url.origin !== "http://tenantcloud.local")');
server = replaceOnce(server, "const { pathname } = url;", `const { pathname } = url;
      if (analyticsPath(pathname)) {
        const actorToken = bearer(request);
        await backend.user(actorToken);
        return await serveAnalytics(request, response, url, backend, actorToken);
      }
      if (url.search) throw new ApiError(400, "invalid_request");`);
await writeFile(entry, server);
