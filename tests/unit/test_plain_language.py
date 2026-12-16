"""Jawaban untuk masyarakat umum: tanpa skor, persentil, satuan teknis, atau nama model."""

import re

import pytest

from api.agent import core, fallback, plain, tools

JARGON = re.compile(r"indeks|skor|persentil|Model A|≥|m³|\bmm\b|\brun\b|\d+\s*%|\d+ \((Rendah|Sedang|Tinggi)\)", re.I)


def _comp(name, score, detail=""):
    return {"nama": name, "skor_0_1": score, "rincian": detail, "tersedia": score is not None}


def _city(city, score, level, comps):
    return {"city": city, "skor": score, "level": level, "alasan": plain.risk_reasons(comps)}


JAKARTA = _city("Jakarta", 55, "Sedang", [
    _comp("Hujan 72 jam terakhir", 0.415), _comp("Prakiraan 24 jam", 0.0, "19,8 mm, kategori ringan (skala harian BMKG)"),
    _comp("Debit Ciliwung (Manggarai)", 0.902), _comp("Riwayat laporan banjir", 1.0)])
BANDUNG = _city("Bandung", 46, "Sedang", [
    _comp("Hujan 72 jam terakhir", 0.965), _comp("Prakiraan 24 jam", 0.3, "38,3 mm, kategori sedang (skala harian BMKG)"),
    _comp("Debit Citarum (Dayeuhkolot)", 0.0), _comp("Riwayat laporan banjir", None)])
SEMARANG = _city("Semarang", 0, "Rendah", [_comp("Hujan 72 jam terakhir", 0.0)])


def _ask(monkeypatch, question, result):
    monkeypatch.setattr(tools, "execute", lambda name, args: ({"ok": True, **result}, 1.0))
    return fallback.answer(question).answer


def _risk(*cities):
    return {"as_of": "2026-12-16T20:09:00+07:00", "kota": list(cities)}


def test_risk_answer_names_city_first_and_explains_why_without_score(monkeypatch):
    out = _ask(monkeypatch, "Daerah mana yang paling rawan banjir?", _risk(SEMARANG, BANDUNG, JAKARTA))
    assert out.split("\n")[1].startswith("Dari 3 kota yang kami pantau, **Jakarta**")
    assert "aliran Ciliwung lebih besar dari biasanya" in out and "hujan sedang diperkirakan turun" in out
    assert "Semarang saat ini rendah" in out and "bukan peringatan resmi" in out
    assert not JARGON.search(out) and "55" not in out and "46" not in out
    assert out.count("[Prediksi SIAGA NUSA]") == 1  # label sekali saja, bukan di setiap poin


def test_risk_answer_for_one_low_city_does_not_promise_safety(monkeypatch):
    out = _ask(monkeypatch, "Apakah Semarang rawan banjir?", _risk(SEMARANG))
    assert "Risiko banjir di Semarang saat ini rendah." in out and "bukan berarti pasti aman" in out


def test_risk_answer_when_every_city_is_low(monkeypatch):
    assert "risiko banjir di 1 kota yang kami pantau rendah" in _ask(monkeypatch, "Mana yang paling rawan?", _risk(SEMARANG))


def test_risk_answer_without_any_data(monkeypatch):
    assert "belum cukup" in _ask(monkeypatch, "Mana yang paling rawan?", _risk(_city("Bogor", None, None, [])))


def _chance(basi=False, **probs):
    level = lambda p: "Tinggi" if p >= .35 else "Sedang" if p >= .13 else "Rendah"  # noqa: E731
    return {"basi": basi, "target_tanggal": "2026-12-17",
            "kota": [{"city": c, "peluang": p, "kelas": level(p)} for c, p in probs.items()]}


def test_rain_chance_uses_out_of_ten_instead_of_percent(monkeypatch):
    out = _ask(monkeypatch, "Besok hujan deras di mana?", _chance(Bogor=0.42, Medan=0.2, Surabaya=0.03))
    assert "Besok (17 Des)" in out and "**Bogor**: cukup mungkin, kira-kira 4 dari 10." in out
    assert "**Surabaya**" not in out and not JARGON.search(out)


def test_stale_rain_chance_is_not_presented_as_tomorrow(monkeypatch):
    out = _ask(monkeypatch, "Besok hujan deras di mana?", _chance(basi=True, Bogor=0.42))
    assert "belum tersedia" in out and "dari 10" not in out


@pytest.mark.parametrize("category, peak, expected", [
    ("sedang", "2026-12-17T15:00:00+08:00", "Makassar diperkirakan hujan sedang dalam 24 jam ke depan, paling deras sekitar pukul 15.00 WITA."),
    ("tidak hujan", None, "Makassar diperkirakan tidak hujan dalam 24 jam ke depan."),
])
def test_city_weather_is_a_plain_sentence(monkeypatch, category, peak, expected):
    out = _ask(monkeypatch, "Cuaca Makassar", {"city": "Makassar", "zona": "WITA", "open_meteo_24_jam": {
        "total_mm": 1.0, "kategori_bmkg_harian": category, "puncak_jam": peak, "as_of": "2026-12-16T20:00:00+08:00"}})
    assert expected in out and not JARGON.search(out)


def test_low_risk_with_a_reason_reads_as_although():
    s = plain.risk_sentence("Bogor", "Rendah", plain.risk_reasons([_comp("Debit Cisadane (Bogor)", 0.8)]))
    assert s == "Risiko banjir di Bogor saat ini rendah, walaupun aliran Cisadane lebih besar dari biasanya."


def test_gemini_prompt_formats_and_asks_for_lay_language():
    prompt = core.SYSTEM_PROMPT.format(today="x", cities="y")
    assert "MASYARAKAT UMUM" in prompt and "untuk_warga" in prompt


def test_risk_for_all_cities_fits_in_one_tool_result(monkeypatch):
    """Regresi: field `untuk_warga` membuat hasil 8 kota > MAX_RESULT_CHARS, lalu terpotong dan `kota` hilang."""
    from api import main
    from api.schemas import CityRisk, RiskComponent, RiskOverview
    from pipeline.locations import PILOT_LOCATIONS

    def comp(key, label, score):
        return RiskComponent(key=key, label=label, source="DATA MODEL CUACA", available=True, score=score, weight=0.333,
                             value=110.4, unit="mm", percentile=0.983,
                             detail="110,4 mm hari ini–besok (estimasi model), persentil 98 untuk 3 hari di bulan Des")
    comps = [comp("rain_72h", "Hujan 72 jam terakhir", 0.9653979238754324), comp("forecast", "Prakiraan 24 jam", 0.3),
             comp("river", "Debit Kali Surabaya (Wonokromo)", 0.9021526418786692),
             comp("flood_freq", "Riwayat laporan banjir", 1.0)]
    monkeypatch.setattr(main, "risk", lambda: RiskOverview(computed_at="2026-12-16T20:09:00+07:00", month=12, cities=[
        CityRisk(slug=l.slug, city=l.city, score=80, level="Tinggi", method_version="risk-v1", components=comps)
        for l in PILOT_LOCATIONS]))
    res, _ = tools.execute("get_flood_risk", {"city": "all"})
    assert "terpotong" not in res and len(res["kota"]) == 8
    one, _ = tools.execute("get_flood_risk", {"city": "jakarta"})
    assert one["kota"][0]["komponen"][0]["bobot"] == 0.333  # rincian penuh kalau satu kota


def test_same_bmkg_warning_for_two_cities_is_shown_once(monkeypatch):
    w = {"kejadian": "Hujan Lebat dan Petir", "berlaku_mulai": "2026-12-16T18:10:00+07:00",
         "berlaku_sampai": "2026-12-16T21:00:00+07:00", "kecamatan_disebut": ["Cibinong"], "total_kecamatan": 1}
    out = _ask(monkeypatch, "Ada peringatan dini BMKG?", {"as_of": "2026-12-16T20:30:00+07:00", "kota": [
        {"city": "Jakarta", "peringatan": [w, w]}, {"city": "Bogor", "peringatan": [w]}]})
    assert out.count("hujan lebat dan petir, pukul 18.10–21.00") == 1 and "Sekitar Jakarta dan Bogor" in out
