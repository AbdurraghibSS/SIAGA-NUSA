# Penjadwal produksi (Neon Functions)

Cron GitHub Actions sering terlambat atau terlewat, jadi Neon memanggil `workflow_dispatch` tepat waktu:
peringatan dini tiap 30 menit, snapshot tiap jam (menit 17), data harian + Model A pukul 05.30 WIB.

```bash
cd neon && npm ci
neon deploy --env ../.env          # butuh GITHUB_DISPATCH_TOKEN di .env
neon triggers list                 # jadwal berikutnya
neon logs query --branch production --source function --since 1h
```

Token kedaluwarsa (log: "GitHub menjawab 401"): ganti nilainya di `.env`, lalu `neon deploy` lagi.
