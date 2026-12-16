"""Mode hemat (plan §7.5) · dipakai saat kuota Gemini habis (HTTP 429) untuk semua model.

Tanpa LLM: maksud pertanyaan dikenali dengan kata kunci, tool yang sama dipanggil, lalu
jawaban disusun dari template berbahasa sehari-hari (api/agent/plain.py), tanpa skor atau satuan
yang tidak dikenal warga. Isinya tetap dari data, dan
pencarian panduan tetap jalan karena embedding dihitung lokal (FastEmbed), bukan di Gemini.
"""

import re
import time

from api.agent import guides, plain, tools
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


_HISTORY = re.compile(r"\b(seminggu|minggu|hari|bulan)\s+(terakhir|lalu|kemarin)\b|\bkemarin\b|\bbelakangan\b|\bterus[- ]?(terusan|menerus)\b", re.I)
_RIVER = re.compile(r"\b(sungai|debit|ciliwung|cisadane|citarum|winongo|jeneberang|kali\s+(garang|code|surabaya|ciliwung))\b", re.I)
_RIVER_CITY = {"ciliwung": "jakarta", "cisadane": "bogor", "citarum": "bandung", "garang": "semarang", "kali code": "yogyakarta",
               "winongo": "yogyakarta", "kali surabaya": "surabaya", "sungai deli": "medan", "jeneberang": "makassar"}
_ACCURACY = re.compile(r"\b(akurat|akurasi|keakuratan|ketepatan|seberapa (benar|tepat|yakin)|dipercaya|sering (salah|meleset))\b", re.I)
_TOPIC = re.compile(r"\b(hujan|cuaca|banjir|sungai|gerimis|deras|petir|badai|angin|longsor|bencana)\b", re.I)
# Kota/daerah yang sering ditanyakan tetapi belum dipantau: lebih baik jujur daripada menampilkan data kota lain.
_OUTSIDE = re.compile(r"\b(palembang|padang|pekanbaru|jambi|bengkulu|lampung|bandar lampung|banda aceh|aceh|batam|pangkal ?pinang|"
                      r"tanjung ?pinang|serang|cilegon|tangerang|depok|bekasi|karawang|cirebon|sukabumi|cianjur|garut|tasikmalaya|"
                      r"tegal|pekalongan|demak|kudus|pati|purwokerto|cilacap|magelang|solo|surakarta|sleman|bantul|klaten|"
                      r"malang|kediri|madiun|jember|banyuwangi|sidoarjo|gresik|mojokerto|pasuruan|probolinggo|denpasar|bali|"
                      r"mataram|lombok|kupang|pontianak|palangka ?raya|banjarmasin|balikpapan|samarinda|tarakan|manado|palu|"
                      r"kendari|gorontalo|mamuju|ambon|ternate|sorong|manokwari|jayapura|papua|binjai)\b", re.I)


def _outside(q: str) -> str | None:
    m = _OUTSIDE.search(q)
    return " ".join(w.capitalize() for w in m.group(1).split()) if m and _TOPIC.search(q) else None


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


def _warning_line(res: dict) -> list[str]:
    s = plain.warning_sentence(res.get("peringatan_bmkg") or [])
    return [s] if s else []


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
    main_topic, term, outside = guides.topic(question), guides.rain_term(question), None if city else _outside(question)

    if main_topic:
        _call(steps, "search_preparedness_guide", {"query": question})
        lines.append(guides.render(main_topic))  # tetap tampil walau pencarian gagal
        sources.append(guides.source(guides.GUIDES[main_topic]))
    elif term:
        lines.append(term[0])
        sources.append(guides.source(term[1]))
    elif _ACCURACY.search(question):
        res = _call(steps, "get_prediction_accuracy", {})
        if res.get("ok"):
            lines += [f"{res['untuk_warga']} [Prediksi SIAGA NUSA]",
                      "Jadi, pakai perkiraan kami sebagai tanda untuk bersiap, bukan kepastian. Untuk info resmi, cek BMKG dan BPBD setempat."]
    elif outside and not _REPORTS.search(question):
        lines.append(f"Maaf, kami belum memantau {outside}. Saat ini data kami hanya untuk {plain.join(list(tools.CITY_NAMES.values()))}. "
                     f"Untuk {outside}, cek aplikasi InfoBMKG atau BPBD setempat.")
    elif _WARN.search(question) and not re.search(r"\b(tas siaga|siaga bencana|siapkan|disiapkan)\b", question, re.I):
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
                where = tools.CITY_NAMES.get(city, "kota yang kami pantau") if city else "8 kota yang kami pantau"
                lines.append(f"[Resmi BMKG] Tidak ada peringatan dini cuaca BMKG yang berlaku di sekitar {where} "
                             f"(dibaca {_date_hm(res['as_of'])}). Itu bukan jaminan aman; pantau aplikasi InfoBMKG.")
    elif _GUIDE.search(question) and not (city and _RAIN.search(question) and not _RISK.search(question)):
        res = _call(steps, "search_preparedness_guide", {"query": question})
        if res.get("ok") and res.get("potongan"):
            # Potongan PDF tanpa LLM bisa menyesatkan (uji: "tanda longsor" → kutipan "Tidak ada tanda-tanda
            # peringatan"), jadi yang ditunjukkan hanya buku dan halamannya.
            lines.append("Penjelasan untuk pertanyaan ini membutuhkan asisten AI. Coba tanyakan lagi beberapa menit lagi. "
                         "Sambil menunggu, Anda bisa membaca panduan resmi berikut [Panduan resmi]:")
            for p in rank_by_rare_words(res["potongan"], question)[:2]:
                th = f" {p['tahun']}" if p.get("tahun") else ""
                lines.append(f"- {p['judul']} ({p['penerbit']}{th}, hlm. {p['halaman']})")
                sources.append({"title": p["judul"], "publisher": p["penerbit"], "year": p.get("tahun"),
                                "pages": str(p["halaman"])})
            lines.append("Kalau keadaannya darurat, telepon 112.")
    elif _RIVER.search(question) and not _RISK.search(question):
        at = next((slug for name, slug in _RIVER_CITY.items() if name in question.lower()), city)
        if at:
            res = _call(steps, "get_river_conditions", {"city": at})
            if res.get("ok") and res.get("untuk_warga"):
                lines += [f"{res['untuk_warga']} [Data model cuaca]",
                          "Ini perkiraan derasnya aliran, bukan tinggi air di pintu air. Untuk tinggi air dan statusnya, cek BPBD setempat."]
        else:
            lines.append("Sungai di kota mana yang ingin Anda ketahui? Kami memantau sungai di "
                         f"{plain.join(list(tools.CITY_NAMES.values()))}.")
    elif city and _HISTORY.search(question) and _RAIN.search(question):
        res = _call(steps, "get_rain_history", {"city": city, "days": 7})
        if res.get("ok") and res.get("untuk_warga"):
            lines.append(f"{res['untuk_warga']} [Data model cuaca]")
    elif _RISK.search(question) or (_REPORTS.search(question) is None and "banjir" in question.lower()):
        res = _call(steps, "get_flood_risk", {"city": city or "all"})
        if res.get("ok"):
            lines += _warning_line(res) + _risk_lines(res, city)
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
            lines += _warning_line(res) + _weather_lines(res)
        if _TOMORROW.search(question):
            res = _call(steps, "get_rain_chance_tomorrow", {})
            mine = next((c for c in res.get("kota", []) if c["city"] == tools.CITY_NAMES[city]), None)
            if res.get("ok") and not res["basi"] and mine:
                lines.append(f"Kemungkinan hujan sedang sampai lebat di {mine['city']} besok: "
                             f"{plain.chance_words(mine['peluang'], mine['kelas'])}. [Prediksi SIAGA NUSA]")

    if not lines:
        lines = ["Maaf, kami belum bisa menjawab pertanyaan itu sekarang. Kami bisa membantu soal cuaca, hujan, risiko banjir, "
                 "dan persiapan menghadapi banjir. Coba tanyakan, misalnya, \"cuaca Bogor\" atau \"isi tas siaga\"."]
    return AgentResult(answer="\n".join([NOTES[reason], *lines]), status="fallback", steps=steps, sources=sources,
                       checks=None, model=None, rounds=0, duration_ms=round((time.perf_counter() - t0) * 1000))
