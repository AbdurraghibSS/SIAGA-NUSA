"""Salin database SIAGA NUSA antar Postgres (lokal, Supabase, Neon).

    python scripts/migrate_db.py                                     # Supabase → Neon
    python scripts/migrate_db.py --source-env A --target-env B       # nama variabel lain di .env
    python scripts/migrate_db.py --tables river_daily ingest_runs    # ulangi tabel tertentu saja

Sumber hanya dibaca (transaksi read-only).

Langkah (aman dijalankan ulang):
1. Skema dibuat di target dengan file yang sama (sql/schema.sql, lalu sql/views.sql).
2. Tabel aplikasi di target dikosongkan (TRUNCATE).
3. Data disalin per tabel dengan COPY (format teks), urut sesuai foreign key. Kolom GENERATED
   (geom laporan banjir, hash karantina) dihitung ulang oleh target, jadi tidak ikut disalin.
4. Sequence id diset ulang ke MAX(id), lalu jumlah baris yang disalin dan isi target dibandingkan.
   Jumlah sumber diambil dari hasil COPY, jadi sumber yang lambat tidak dibaca dua kali.

URL koneksi tidak pernah dicetak. Pakai koneksi langsung (Neon: host TANPA `-pooler`; Supabase:
session pooler port 5432): transaction pooler tidak cocok untuk DDL dan COPY yang panjang.
"""

import argparse
import sys
from pathlib import Path

import psycopg
from dotenv import dotenv_values

REPO = Path(__file__).resolve().parent.parent
# Urutan menghormati foreign key: locations dulu, river_points sebelum river_daily.
TABLES = [
    "locations", "river_points",
    "raw_payloads", "forecast_bmkg", "forecast_hourly", "obs_daily", "forecast_archive_daily",
    "rain_predictions", "river_daily", "flood_reports", "weather_alerts",
    "quarantine", "ingest_runs", "agent_logs", "knowledge_df",
]


def plain(url: str) -> str:
    """URL SQLAlchemy ('postgresql+psycopg://') → URL libpq."""
    return url.replace("postgresql+psycopg://", "postgresql://", 1)


def copy_columns(conn, table: str) -> list[str]:
    rows = conn.execute("""
        SELECT a.attname FROM pg_attribute a
        WHERE a.attrelid = %s::regclass AND a.attnum > 0 AND NOT a.attisdropped AND a.attgenerated = ''
        ORDER BY a.attnum
    """, (table,)).fetchall()
    return [r[0] for r in rows]


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--source-env", default="SUPABASE_SESSION_URL", help="nama variabel di .env berisi URL sumber")
    ap.add_argument("--target-env", default="DATABASE_URL_UNPOOLED", help="nama variabel di .env berisi URL target")
    ap.add_argument("--tables", nargs="+", choices=TABLES, default=None, help="hanya tabel ini (default: semua)")
    args = ap.parse_args(argv)

    env = dotenv_values(REPO / ".env")
    source, target = env.get(args.source_env), env.get(args.target_env)
    for name, url in ((args.source_env, source), (args.target_env, target)):
        if not url:
            print(f"{name} kosong di .env", file=sys.stderr)
            return 1
    if plain(source) == plain(target):
        print("sumber dan target sama: dibatalkan", file=sys.stderr)
        return 1
    tables = [t for t in TABLES if args.tables is None or t in args.tables]
    copied: dict[str, int] = {}

    with psycopg.connect(plain(source), prepare_threshold=None) as src, psycopg.connect(plain(target), prepare_threshold=None) as dst:
        src.read_only = True
        src.execute("SET statement_timeout = 0")  # disk sumber bisa lambat; batas bawaan Supabase 2 menit
        print("1/4 skema di target")
        for name in ("schema.sql", "views.sql"):
            dst.execute((REPO / "sql" / name).read_text(encoding="utf-8"))
        dst.commit()

        print("2/4 kosongkan tabel target")
        # Tanpa CASCADE: --tables sebagian tidak boleh diam-diam mengosongkan tabel lain (Postgres menolak).
        dst.execute("TRUNCATE " + ", ".join(tables) + " RESTART IDENTITY")
        dst.commit()

        print("3/4 salin data")
        for table in tables:
            if src.execute("SELECT to_regclass(%s)", (table,)).fetchone()[0] is None:
                print(f"   {table}: tidak ada di sumber, dilewati")
                continue
            cols = ", ".join(f'"{c}"' for c in copy_columns(src, table))
            read = src.cursor()
            with read.copy(f"COPY {table} ({cols}) TO STDOUT") as out, \
                    dst.cursor().copy(f"COPY {table} ({cols}) FROM STDIN") as inp:
                for chunk in out:
                    inp.write(chunk)
            dst.commit()
            copied[table] = read.rowcount
            print(f"   {table}: {read.rowcount}", flush=True)

        print("4/4 sequence + cek jumlah baris")
        for table in tables:
            if "id" not in copy_columns(dst, table):
                continue
            seq = dst.execute("SELECT pg_get_serial_sequence(%s, 'id')", (table,)).fetchone()[0]
            if seq:
                dst.execute(f"SELECT setval(%s, COALESCE((SELECT MAX(id) FROM {table}), 0) + 1, false)", (seq,))
        dst.commit()
        bad = 0
        for table, n_src in copied.items():
            n_dst = dst.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
            ok = n_src == n_dst
            bad += not ok
            print(f"   {'✓' if ok else '✗'} {table:24s} {n_src:>8} → {n_dst:>8}")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
