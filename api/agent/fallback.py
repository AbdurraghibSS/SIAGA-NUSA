"""Mode hemat (plan §7.5) · dipakai saat kuota Gemini habis (HTTP 429) untuk semua model.

Tanpa LLM: maksud pertanyaan dikenali dengan kata kunci, tool yang sama dipanggil, lalu
jawaban disusun dari template berbahasa sehari-hari (api/agent/plain.py), tanpa skor atau satuan
yang tidak dikenal warga. Isinya tetap dari data, dan
pencarian panduan tetap jalan karena embedding dihitung lokal (FastEmbed), bukan di Gemini.
"""

import re
import time

from api.agent import plain, tools
from api.agent.core import AgentResult, Step

NOTES = {
    "quota": "Asisten AI sedang sibuk, jadi jawaban ini disusun otomatis dari data terbaru.",
    "off": "Asisten AI sedang tidak aktif, jadi jawaban ini disusun otomatis dari data terbaru.",
    "error": "Asisten AI sedang terganggu, jadi jawaban ini disusun otomatis dari data terbaru.",
    "limit": "Asisten AI sudah mencapai batas pemakaian hari ini, jadi jawaban ini disusun otomatis dari data terbaru.",
}

_WARN = re.compile(r"\b(peringatan|waspada|siaga|awas|status|hoaks|hoax|pesan berantai)\b", re.I)
_GUIDE = re.compile(r"\b(apa yang|harus|bagaimana|gimana|cara|siapkan|disiapkan|persiapan|tas siaga|evakuasi|mengungsi|"
                    r"lakukan|kesehatan|penyakit|leptospirosis|diare|longsor|arti|apa itu|maksud|istilah|status)\b", re.I)
_RISK = re.compile(r"\b(rawan|(?:ber)?(?:risiko|resiko)(?:nya)?|bahaya|paling)\b", re.I)
_TOMORROW = re.compile(r"\bbesok\b", re.I)
_RAIN = re.compile(r"\b(hujan|cuaca|deras|lebat|gerimis)\b", re.I)
_REPORTS = re.compile(r"\b(laporan|dilaporkan|kebanjiran|genangan)\b", re.I)


def _find_city(q: str) -> str | None:
    low = q.lower()
    for alias, slug in tools._ALIASES.items():
        if re.search(rf"\b{re.escape(alias)}\b", low):
            return slug
    for slug, name in tools.CITY_NAMES.items():
        if name.lower() in low:
            return slug
    return None


def _call(steps: list[Step], name: str, args: dict) -> dict:
    res, ms = tools.execute(name, args)
    steps.append(Step(tool=name, args=args, ms=round(ms), ok=bool(res.get("ok")), label=res.get("label"),
                      error=res.get("error")))
    return res


def keywords(query: str) -> set[str]:
    from pipeline.knowledge import words

    return words(query)


def rank_by_rare_words(passages: list[dict], query: str, idf=None) -> list[dict]:
    """Urutkan ulang potongan berdasarkan kata kunci pertanyaan yang dimuatnya, dibobot IDF dari
    SELURUH korpus (data/knowledge_df.json, ditulis job knowledge) lalu dikuadratkan, supaya satu kata
    langka ("leptospirosis") mengalahkan gabungan kata umum ("mencegah" + "banjir"). Urutan RRF untuk seri."""
    from pipeline import knowledge

    idf = idf or knowledge.idf
    weight = {w: idf(w) ** 2 for w in keywords(query)}  # kuadrat: satu kata langka > beberapa kata umum
    texts = [p["teks"].lower() for p in passages]
    return [p for _, p in sorted(((-sum(v for w, v in weight.items() if w in t), i), p)
                                 for i, (t, p) in enumerate(zip(texts, passages)))]


def snippet(text: str, query: str, size: int = 450) -> str:
    """Potong `text` di sekitar kata kunci pertanyaan yang paling jarang (paling informatif)
    yang muncul di teks, bukan sekadar awal potongan."""
    from pipeline import knowledge

    low = text.lower()
    found = sorted((-knowledge.idf(w), low.find(w)) for w in keywords(query) if w in low)
    pos = found[0][1] if found else 0
    start = max(0, pos - size // 4)
    if start > 0:  # mulai di awal kalimat kalau dekat, kalau tidak di awal kata
        dot = low.rfind(". ", 0, start)
        start = dot + 2 if dot >= 0 and dot > start - 120 else low.rfind(" ", 0, start) + 1
    cut = text[start:start + size].strip()
    return ("…" if start > 0 else "") + cut + ("…" if start + size < len(text) else "")


def _hm(iso: str | None) -> str:
    """'2026-11-26T04:00:00+07:00' → '04.00' (format jam Indonesia)."""
    return (iso or "")[11:16].replace(":", ".")


_BULAN = ["", "Jan", "Feb", "Mar", "Apr", "Mei", "Jun", "Jul", "Agu", "Sep", "Okt", "Nov", "Des"]


def _date_hm(iso: str | None) -> str:
    """'2026-11-23T09:48:59+07:00' → '23 Nov 09.48' supaya data basi terlihat."""
    if not iso or len(iso) < 16:
        return "waktu tidak diketahui"
    return f"{int(iso[8:10])} {_BULAN[int(iso[5:7])]} {_hm(iso)}"


def _date(iso: str | None) -> str:
    """'2026-12-17' → '17 Des'."""
    return f"{int(iso[8:10])} {_BULAN[int(iso[5:7])]}" if iso and len(iso) >= 10 else "tanggal tidak diketahui"


def _risk_lines(res: dict, city: str | None) -> list[str]:
    rows = sorted([c for c in res["kota"] if c["skor"] is not None], key=lambda c: -c["skor"])
    if not rows:
        return ["Data untuk menilai risiko banjir belum cukup. Coba lagi nanti, atau cek BPBD setempat."]
    note = (f"Ini perkiraan kami [Prediksi SIAGA NUSA] untuk saat ini sampai 24 jam ke depan (data pukul {_hm(res['as_of'])} WIB), "
            "bukan peringatan resmi. Untuk info resmi, cek aplikasi InfoBMKG atau BPBD setempat.")
    if city:
        low = " Tetap perhatikan keadaan di sekitar rumah, karena risiko rendah bukan berarti pasti aman."
        return [plain.risk_sentence(rows[0]["city"], rows[0]["level"], rows[0]["alasan"])
                + (low if rows[0]["level"] == "Rendah" else ""), note]
    high = [c for c in rows if c["level"] != "Rendah"]
    if not high:
        return [f"Saat ini risiko banjir di {len(rows)} kota yang kami pantau rendah. "
                "Tetap perhatikan keadaan di sekitar rumah, karena risiko rendah bukan berarti pasti aman.", note]
    top = high[0]
    out = [f"Dari {len(rows)} kota yang kami pantau, **{top['city']}** saat ini paling perlu diperhatikan. "
           f"Risiko banjirnya {'tinggi' if top['level'] == 'Tinggi' else 'sedang, belum tinggi'}."]
    for c in high:
        reasons = c["alasan"]
        out.append(f"- **{c['city']}** (risiko {c['level'].lower()})" + (f": {plain.join(reasons)}." if reasons else "."))
    rest = [c["city"] for c in rows if c["level"] == "Rendah"]
    if rest:
        out.append(f"Risiko di {plain.join(rest)} saat ini rendah.")
    return [*out, note]


def _chance_lines(res: dict) -> list[str]:
    if res["basi"]:
        return ["Perkiraan hujan untuk besok belum tersedia. Coba tanyakan per kota, misalnya \"cuaca Bogor\"."]
    day = f"Besok ({_date(res['target_tanggal'])})"
    rows = sorted(res["kota"], key=lambda c: -c["peluang"])
    likely = [c for c in rows if c["kelas"] != "Rendah"]
    note = "Ini perkiraan kami [Prediksi SIAGA NUSA], bukan prakiraan resmi BMKG. Hujan ringan tetap bisa turun di kota mana pun."
    if not likely:
        return [f"{day}, kecil kemungkinan turun hujan sedang sampai lebat di {len(rows)} kota yang kami pantau.", note]
    out = [f"{day}, hujan sedang sampai lebat paling mungkin turun di **{likely[0]['city']}**."]
    out += [f"- **{c['city']}**: {plain.chance_words(c['peluang'], c['kelas'])}." for c in likely]
    if len(likely) < len(rows):
        out.append("Di kota lain yang kami pantau, kemungkinannya kecil.")
    return [*out, note]


def _weather_lines(res: dict) -> list[str]:
    lines, zone = [], res.get("zona") or "WIB"
    om = res.get("open_meteo_24_jam")
    if om and om["total_mm"] is not None:
        cat = om["kategori_bmkg_harian"] or "tidak hujan"
        text = f"{res['city']} diperkirakan {'tidak hujan' if cat == 'tidak hujan' else 'hujan ' + cat} dalam 24 jam ke depan"
        if cat != "tidak hujan" and om["puncak_jam"]:
            text += f", paling deras sekitar pukul {_hm(om['puncak_jam'])} {zone}"
        lines.append(f"{text}. [Data model cuaca] (data {_date_hm(om['as_of'])})")
    bm = res.get("bmkg_per_3_jam")
    # Blok yang jamnya sudah lewat tidak berguna bagi warga.
    ahead = [b for b in bm["blok"] if b["cuaca"] and b["jam"] >= (res.get("jendela_mulai") or "")] if bm else []
    blok = ", ".join(f"{b['cuaca'].lower()} (pukul {_hm(b['jam'])})" for b in ahead[:4])
    if blok:
        lines.append(f"Prakiraan BMKG untuk {bm['area']}: {blok}. [Resmi BMKG] (data {_date_hm(bm['as_of'])})")
    return lines


def answer(question: str, reason: str = "quota") -> AgentResult:
    t0 = time.perf_counter()
    steps: list[Step] = []
    sources: list[dict] = []
    city = _find_city(question)
    lines: list[str] = []

    if _WARN.search(question) and not re.search(r"\b(tas siaga|siaga bencana|siapkan|disiapkan)\b", question, re.I):
        res = _call(steps, "get_official_warnings", {"city": city or "all"})
        if res.get("ok"):
            # Satu peringatan bisa mencakup beberapa kota, dan BMKG bisa menerbitkannya per provinsi: gabungkan.
            near: dict[tuple, list[str]] = {}
            for c in res["kota"]:
                for p in c["peringatan"]:
                    places = ", ".join(p["kecamatan_disebut"][:6]) + (" dan lainnya" if p["total_kecamatan"] > 6 else "")
                    cities = near.setdefault((p["kejadian"], p["berlaku_mulai"], p["berlaku_sampai"], places), [])
                    if c["city"] not in cities:
                        cities.append(c["city"])
            if near:
                lines.append(f"Ada peringatan dini cuaca dari BMKG yang masih berlaku [Resmi BMKG] (data {_date_hm(res['as_of'])}):")
                lines += [f"- **Sekitar {plain.join(cities)}**: {event.lower()}, pukul {_hm(start)}–{_hm(end)}. "
                          f"Kecamatan yang disebut: {places}." for (event, start, end, places), cities in list(near.items())[:5]]
            else:
                where = tools.CITY_NAMES.get(city, "kota pilot") if city else "kota pilot"
                lines.append(f"[Resmi BMKG] Tidak ada peringatan dini cuaca BMKG yang berlaku di sekitar {where} "
                             f"(dibaca {_date_hm(res['as_of'])}). Itu bukan jaminan aman; pantau aplikasi InfoBMKG.")
    elif _GUIDE.search(question) and not (city and _RAIN.search(question) and not _RISK.search(question)):
        res = _call(steps, "search_preparedness_guide", {"query": question})
        if res.get("ok") and res.get("potongan"):
            lines.append("Ini kutipan dari panduan resmi:")
            ranked = rank_by_rare_words(res["potongan"], question)
            for p in ranked[:2]:
                th = f" {p['tahun']}" if p.get("tahun") else ""
                lines.append(f"- [Panduan resmi] {snippet(p['teks'], question)} ({p['penerbit']}{th}, hlm. {p['halaman']})")
                sources.append({"title": p["judul"], "publisher": p["penerbit"], "year": p.get("tahun"),
                                "pages": str(p["halaman"])})
    elif _RISK.search(question) or (_REPORTS.search(question) is None and "banjir" in question.lower()):
        res = _call(steps, "get_flood_risk", {"city": city or "all"})
        if res.get("ok"):
            lines += _risk_lines(res, city)
    elif _REPORTS.search(question):
        res = _call(steps, "get_flood_reports", {"days": 7})
        if res.get("ok"):
            n = res["laporan_7_hari"]
            lines.append((f"Dalam 7 hari terakhir ada {n} laporan banjir dari warga di Jabodetabek." if n else
                          "Dalam 7 hari terakhir tidak ada laporan banjir dari warga di Jabodetabek.")
                         + " [Laporan warga] Laporan ini belum dicek kebenarannya, dan tidak semua banjir dilaporkan.")
    elif _TOMORROW.search(question) and _RAIN.search(question) and not city:
        res = _call(steps, "get_rain_chance_tomorrow", {})
        if res.get("ok"):
            lines += _chance_lines(res)
    elif city:
        res = _call(steps, "get_weather_forecast", {"city": city})
        if res.get("ok"):
            lines += _weather_lines(res)

    if not lines:
        lines = ["Maaf, pertanyaan ini belum bisa kami jawab sekarang. Coba lagi beberapa menit lagi, atau tanyakan "
                 "cuaca di satu kota, misalnya \"cuaca Bogor\"."]
    return AgentResult(answer="\n".join([NOTES[reason], *lines]), status="fallback", steps=steps, sources=sources,
                       checks=None, model=None, rounds=0, duration_ms=round((time.perf_counter() - t0) * 1000))
