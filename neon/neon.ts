// Penjadwal produksi SIAGA NUSA (pengganti pg_cron Supabase): cron Neon → fungsi `jadwal` → workflow_dispatch GitHub.
// Deploy dari folder ini: lihat README.md di sebelah. Waktu cron = UTC.
import { defineConfig } from "@neon/config/v1";

export default defineConfig({
  functions: {
    jadwal: {
      name: "Pemicu GitHub Actions",
      source: "src/jadwal.ts",
      env: {
        // Fine-grained PAT, repo SIAGA-NUSA saja, izin Actions: read & write.
        GITHUB_DISPATCH_TOKEN: { value: process.env.GITHUB_DISPATCH_TOKEN, required: true },
      },
    },
  },
  // Nama trigger = nama file workflow (dipetakan di src/jadwal.ts). Jadwal sama dengan `schedule:` di workflow.
  triggers: {
    alerts: { type: "schedule", function: "jadwal", cron: "*/30 * * * *" },
    snapshot: { type: "schedule", function: "jadwal", cron: "17 * * * *" },
    daily: { type: "schedule", function: "jadwal", cron: "30 22 * * *" }, // 05.30 WIB
  },
});
