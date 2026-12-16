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
