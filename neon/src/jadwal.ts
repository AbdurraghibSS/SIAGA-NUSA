// Dipanggil Function Trigger Neon. URL fungsi ini publik, jadi hanya kiriman trigger yang diterima
// (proxy Neon membuang header x-neon-* dari luar) dan hanya tiga workflow di bawah yang bisa dipicu.
import { parseTriggerDelivery } from "@neon/functions/triggers";

const REPO = "AbdurraghibSS/SIAGA-NUSA";
const WORKFLOWS = new Map([
  ["alerts", "alerts.yml"],
  ["snapshot", "snapshot.yml"],
  ["daily", "daily.yml"],
]);

export default async function handler(request: Request): Promise<Response> {
  const parsed = await parseTriggerDelivery(request);
  if (!parsed.ok) return new Response(parsed.error, { status: parsed.error === "invalid_body" ? 400 : 401 });

  const name = parsed.invocation.trigger.name;
  const workflow = WORKFLOWS.get(name);
  if (!workflow) return new Response("trigger tidak dikenal", { status: 400 });

  const res = await fetch(`https://api.github.com/repos/${REPO}/actions/workflows/${workflow}/dispatches`, {
    method: "POST",
    headers: {
      Authorization: `Bearer ${process.env.GITHUB_DISPATCH_TOKEN}`,
      Accept: "application/vnd.github+json",
      "X-GitHub-Api-Version": "2022-11-28",
      "User-Agent": "siaga-nusa-jadwal",
    },
    body: JSON.stringify({ ref: "main" }),
    signal: AbortSignal.timeout(15_000),
  });
  if (!res.ok) {
    console.error(`${workflow}: GitHub menjawab ${res.status}`); // 401 = token kedaluwarsa
    return new Response("GitHub menolak", { status: 502 });
  }
  console.log(`${workflow} dipicu`);
  return Response.json({ workflow });
}
