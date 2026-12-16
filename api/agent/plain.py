"""Bahasa untuk warga · menerjemahkan hasil data/model menjadi kalimat sehari-hari.

Pengguna SIAGA NUSA adalah masyarakat umum (masukan mentor, 16 Des 2026): "46 (Sedang)",
"persentil 95", atau "≥20 mm" tidak memberi tahu mereka apa pun. Modul ini dipakai mode hemat
(api/agent/fallback.py) dan juga dikirim ke Gemini lewat field `untuk_warga` di hasil tool,
supaya kedua jalur menjelaskan hal yang sama dengan kata yang sama.
"""

import re

# Skor komponen (0–1) mulai berapa yang layak disebut sebagai alasan.
REASON_MIN = {"rain": 0.4, "forecast": 0.3, "river": 0.4, "reports": 0.5}


def join(items: list[str]) -> str:
    """['a','b','c'] → 'a, b, dan c'."""
    if len(items) < 3:
        return " dan ".join(items)
    return ", ".join(items[:-1]) + f", dan {items[-1]}"


def risk_reasons(components: list[dict]) -> list[str]:
    """Komponen indeks risiko (format tool `get_flood_risk`) → alasan singkat, yang paling kuat dulu."""
    found: list[tuple[float, str]] = []
    for k in components:
        score, name = k.get("skor_0_1"), k.get("nama", "")
        if score is None:
            continue
        if name.startswith("Hujan 72 jam") and score >= REASON_MIN["rain"]:
            found.append((score, "hujan 3 hari terakhir lebih banyak dari biasanya"))
        elif name.startswith("Prakiraan") and score >= REASON_MIN["forecast"]:
            m = re.search(r"kategori ([a-z ]+?) \(", k.get("rincian") or "")
            found.append((score, f"hujan {m.group(1) if m else 'cukup deras'} diperkirakan turun dalam 24 jam ke depan"))
        elif name.startswith("Debit") and score >= REASON_MIN["river"]:
            river = re.sub(r"\s*\(.*?\)", "", name.removeprefix("Debit ")).replace(" / ", " dan ")
            found.append((score, f"aliran {river} lebih besar dari biasanya"))
        elif name.startswith("Riwayat") and score >= REASON_MIN["reports"]:
            found.append((score, "wilayahnya sering dilaporkan banjir saat musim hujan"))
    return [text for _, text in sorted(found, key=lambda f: -f[0])]


def risk_sentence(city: str, level: str | None, reasons: list[str]) -> str:
    if level is None:
        return f"Data untuk menilai risiko banjir di {city} belum cukup."
    text = f"Risiko banjir di {city} saat ini {level.lower()}"
    if not reasons:
        return text + "."
    return text + (f", walaupun {join(reasons)}." if level == "Rendah" else f", karena {join(reasons)}.")


def chance_words(prob: float, level: str | None) -> str:
    """Peluang Model A → kata. Kelas 'Tinggi' mulai 35%, jadi 'pasti' atau 'sangat mungkin' menyesatkan;
    dipakai hitungan 'x dari 10' yang lebih mudah dibayangkan daripada persen."""
    if level == "Rendah":
        return "kecil kemungkinannya"
    return f"{'cukup mungkin' if level == 'Tinggi' else 'ada kemungkinan'}, kira-kira {max(1, round(prob * 10))} dari 10"


def _hm(iso: str | None) -> str:
    return (iso or "")[11:16].replace(":", ".")


_BULAN = ["", "Januari", "Februari", "Maret", "April", "Mei", "Juni", "Juli", "Agustus", "September", "Oktober",
          "November", "Desember"]


def day(iso: str) -> str:
    """'2026-12-09' → '9 Desember'."""
    return f"{int(iso[8:10])} {_BULAN[int(iso[5:7])]}"


def zone(iso: str | None) -> str:
    """Offset ISO → singkatan zona waktu Indonesia."""
    return {"+08:00": "WITA", "+09:00": "WIT"}.get((iso or "")[-6:], "WIB")


def warning_sentence(items: list[dict]) -> str | None:
    """Peringatan BMKG aktif [{kota, kejadian, berlaku_sampai}] → satu kalimat. Jam terakhir per kota yang dipakai."""
    last: dict[tuple[str, str], str] = {}
    for w in items:
        key = (w["kejadian"].lower(), w["kota"])
        last[key] = max(last.get(key, ""), w["berlaku_sampai"] or "")
    groups: dict[tuple[str, str], list[str]] = {}
    for (event, city), end in last.items():
        groups.setdefault((event, end), []).append(city)
    if not groups:
        return None
    parts = [f"{event} di sekitar {join(cities)} sampai pukul {_hm(end)} {zone(end)}" for (event, end), cities in groups.items()]
    return f"**Peringatan BMKG yang masih berlaku**: {'; '.join(parts)}. [Resmi BMKG]"


def mentions_warning(answer: str, items: list[dict]) -> bool:
    """Apakah jawaban sudah menyampaikan peringatan aktif? Dicek dari kata 'peringatan' + jam berakhirnya,
    supaya 'bukan peringatan resmi' atau 'tidak ada peringatan' tidak dianggap sudah menyampaikan."""
    if "peringatan" not in answer.lower():
        return False
    return any(re.search(re.escape(_hm(w["berlaku_sampai"])).replace(r"\.", "[.:]"), answer) for w in items)


def river_sentence(river: str, now: float | None, p50: float | None, p90: float | None, ahead: list[dict]) -> str | None:
    """Debit hari ini dibanding kebiasaan bulan ini, lalu arahnya 3 hari ke depan."""
    if now is None or not p50:
        return None
    name = re.sub(r"\s*\(.*?\)", "", river).replace(" / ", " dan ")
    if p90 and now >= p90:
        size = "jauh lebih besar dari biasanya"
    elif now >= 1.2 * p50:
        size = "lebih besar dari biasanya"
    elif now <= 0.8 * p50:
        size = "lebih kecil dari biasanya"
    else:
        size = "kurang lebih seperti biasanya"
    text = f"Aliran {name} saat ini diperkirakan {size} untuk bulan ini"
    if ahead:
        top = max(ahead, key=lambda d: d["debit_m3s"])
        if top["debit_m3s"] >= 1.15 * now:
            text += f", dan bisa bertambah besar sampai sekitar {day(top['tanggal'])}"
        elif ahead[-1]["debit_m3s"] <= 0.85 * now:
            text += ", lalu berangsur berkurang dalam beberapa hari ke depan"
    return text + "."


def rain_history_sentence(city: str, days: list[dict]) -> str | None:
    days = [d for d in days if d.get("hujan_mm") is not None]
    if not days:
        return None
    wet = [d for d in days if d["kategori"] and d["kategori"] != "tidak hujan"]
    heavy = [d for d in wet if d["kategori"] != "ringan"]
    text = f"Menurut data terakhir kami ({day(days[0]['tanggal'])}–{day(days[-1]['tanggal'])}), {city} "
    if not wet:
        text += "tidak hujan sama sekali"
    elif len(wet) == len(days):
        text += "hujan setiap hari"
    else:
        text += f"hujan di {len(wet)} dari {len(days)} hari"
    if heavy:
        text += ", dan yang paling deras " + join([f"hujan {d['kategori']} pada {day(d['tanggal'])}" for d in
                                                  sorted(heavy, key=lambda d: -d["hujan_mm"])[:2]])
    elif wet:
        text += ", semuanya hujan ringan"
    return text + ". Data beberapa hari terakhir belum tersedia karena baru masuk sekitar 5 hari kemudian."


_CODES = {"RESMI_BMKG": "Resmi BMKG", "DATA_MODEL_CUACA": "Data model cuaca", "PREDIKSI_SIAGA_NUSA": "Prediksi SIAGA NUSA",
          "LAPORAN_WARGA": "Laporan warga", "PANDUAN_RESMI": "Panduan resmi"}
_NAMES = "|".join(_CODES.values())
_TAG = re.compile(rf"[ \t]*\[({_NAMES})\]")


def tidy_labels(answer: str) -> str:
    """Rapikan label sumber dari LLM: kode mentah ([RESMI_BMKG]) → nama biasa, gabungan ([A + B]) dipecah, dan
    label sama yang berurutan ditulis sekali di akhir deretnya."""
    def fix(m: re.Match) -> str:
        parts = [_CODES.get(p.strip().upper().replace(" ", "_")) for p in re.split(r"\s*(?:\+|,|&|\bdan\b)\s*", m.group(1))]
        return " ".join(f"[{p}]" for p in parts) if all(parts) else m.group(0)

    text = re.sub(r"\[([^\]\n]{3,90})\]", fix, answer or "")
    tags = list(_TAG.finditer(text))
    for cur, nxt in reversed(list(zip(tags, tags[1:]))):
        if cur.group(1) == nxt.group(1):
            text = text[:cur.start()] + text[cur.end():]
    return text
