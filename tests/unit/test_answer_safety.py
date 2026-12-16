"""Jawaban yang menyangkut keselamatan dan cakupan pertanyaan warga (uji 14 pertanyaan, 16 Des 2026)."""

import pytest

from api.agent import accuracy, core, fallback, guides, plain, tools
from tests.unit.test_agent import FakeClient, _resp

WARN = {"kota": "Jakarta", "kejadian": "Hujan Lebat dan Petir", "berlaku_sampai": "2026-12-16T21:00:00+07:00"}


def _run(question, answer, result, tool="get_weather_forecast"):
    client = FakeClient([_resp(calls=[(tool, {})]), _resp(text=answer)])
    return core.run(question, client=client, execute=lambda n, a: ({"ok": True, **result}, 1.0))


@pytest.mark.parametrize("q, topic", [
    ("Rumah saya mulai kebanjiran, harus gimana?", "saat"),
    ("Kalau rumah mulai kebanjiran, apa yang harus dilakukan?", "saat"),
    ("air sudah masuk rumah tolong", "saat"),
    ("Saya terjebak banjir", "saat"),
    ("Apa yang harus disiapkan sebelum banjir?", "sebelum"),
    ("Banjir sudah surut, apa yang harus dilakukan?", "sesudah"),
    ("Apa isi tas siaga?", "tas_siaga"),
    ("Apakah rumah saya di Jakarta bakal kebanjiran besok?", None),
    ("Daerah mana yang sudah kebanjiran?", None),
    ("Jakarta lagi banjir nggak?", None),
    ("Bagaimana mencegah leptospirosis setelah banjir?", None),
])
def test_guide_topic(q, topic):
    assert guides.topic(q) == topic


def test_incomplete_emergency_answer_is_replaced_by_core_steps():
    res = _run("Rumah saya mulai kebanjiran, harus gimana?", "Hubungi 112 dan ikuti arahan petugas.", {}, "search_preparedness_guide")
    assert "alat listrik" in res.answer and "tempat yang lebih tinggi" in res.answer and "112" in res.answer
    assert res.sources[0]["pages"] == "38–39" and res.checks["unsupported_labels"] == []


def test_complete_emergency_answer_is_kept():
    good = "Segera ke tempat yang lebih tinggi dan jauhi listrik."
    assert _run("Rumah saya mulai kebanjiran, harus gimana?", good, {}, "search_preparedness_guide").answer == good


@pytest.mark.parametrize("answer", [
    "Tidak, malam ini Jakarta tidak hujan lebat.",
    "Tidak ada peringatan BMKG. Ini bukan peringatan resmi.",
])
def test_active_warning_is_added_when_llm_omits_it(answer):
    res = _run("Nanti malam Jakarta hujan lebat nggak?", answer, {"label": "DATA_MODEL_CUACA + RESMI_BMKG", "peringatan_bmkg": [WARN]})
    assert res.answer.startswith("**Peringatan BMKG yang masih berlaku**: hujan lebat dan petir di sekitar Jakarta sampai pukul 21.00 WIB.")
    assert res.checks["unsupported_labels"] == []


def test_warning_already_mentioned_is_not_repeated():
    text = "Ada peringatan BMKG hujan lebat sampai pukul 21.00 WIB [Resmi BMKG]."
    assert _run("Hujan?", text, {"label": "RESMI_BMKG", "peringatan_bmkg": [WARN]}).answer == text


def test_warning_groups_cities_and_uses_local_time_zone():
    s = plain.warning_sentence([WARN, {**WARN, "kota": "Bogor"}, {**WARN, "kota": "Makassar", "berlaku_sampai": "2026-12-16T22:00:00+08:00"}])
    assert "di sekitar Jakarta dan Bogor sampai pukul 21.00 WIB" in s and "di sekitar Makassar sampai pukul 22.00 WITA" in s


def test_unreadable_warnings_are_not_reported_as_none(monkeypatch):
    from api import main
    monkeypatch.setattr(main, "warnings", lambda: (_ for _ in ()).throw(RuntimeError("db")))
    assert "jangan menyatakan tidak ada" in tools._active_warnings()["catatan_peringatan"]


def test_labels_are_tidied():
    raw = "- A [Resmi BMKG].\n- B [RESMI_BMKG].\nC [Data model cuaca + Resmi BMKG] [Prediksi SIAGA_NUSA] [BNPB 2019, hlm. 3]"
    out = plain.tidy_labels(raw)
    assert "_" not in out and out.startswith("- A.\n- B [Resmi BMKG].") and "[BNPB 2019, hlm. 3]" in out
    assert "[Data model cuaca] [Resmi BMKG] [Prediksi SIAGA NUSA]" in out


@pytest.mark.parametrize("q, tool", [
    ("Sungai Ciliwung lagi tinggi nggak?", "get_river_conditions"),
    ("Seminggu terakhir Bandung hujan terus ya?", "get_rain_history"),
    ("Cuaca Bogor hari ini gimana?", "get_weather_forecast"),
    ("Seberapa akurat prediksi kalian?", "get_prediction_accuracy"),
    ("Rumah saya kebanjiran, harus gimana?", "search_preparedness_guide"),
])
def test_fallback_covers_more_questions(monkeypatch, q, tool):
    called = []
    monkeypatch.setattr(tools, "execute", lambda name, args: (called.append(name), ({"ok": False}, 1.0))[1])
    fallback.answer(q)
    assert called == [tool]


def test_emergency_steps_survive_when_search_is_down(monkeypatch):
    from pipeline import knowledge
    monkeypatch.setattr(knowledge, "search", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("qdrant")))
    assert "alat listrik" in fallback.answer("Rumah saya kebanjiran, harus gimana?").answer
    res, _ = tools.execute("search_preparedness_guide", {"query": "tindakan saat banjir"})
    assert res["ok"] and res["potongan"][0]["utama"]


@pytest.mark.parametrize("q", ["Cuaca di Palembang gimana?", "Ada peringatan BMKG di Palembang, cuaca buruk?"])
def test_city_outside_coverage_is_said_plainly(monkeypatch, q):
    monkeypatch.setattr(tools, "execute", lambda *a: pytest.fail("tidak perlu tool"))
    assert "belum memantau Palembang" in fallback.answer(q).answer


def test_rain_term_is_explained_with_a_picture():
    assert "5–10 cm" in fallback.answer("Apa arti hujan lebat?").answer


def test_raw_guide_text_is_never_shown_without_ai(monkeypatch):
    """Regresi: "tanda longsor" dijawab dengan kutipan "Tidak ada tanda-tanda peringatan"."""
    hit = {"judul": "Buku Krisis", "penerbit": "Kemenkes", "tahun": 2014, "halaman": "6–7", "teks": "Tidak ada tanda-tanda peringatan longsor."}
    monkeypatch.setattr(tools, "execute", lambda *a: ({"ok": True, "potongan": [hit]}, 1.0))
    out = fallback.answer("Apa tanda-tanda longsor?").answer
    assert "Tidak ada tanda" not in out and "Buku Krisis (Kemenkes 2014, hlm. 6–7)" in out and "112" in out


def test_accuracy_states_strength_and_weakness():
    s = accuracy.sentence(accuracy.TEST_RESULTS["1"])
    assert "3 dari 4 kejadian" in s and "3 dari 4 perkiraan" in s and "alarm palsu" in s


@pytest.mark.parametrize("now, expected", [(80, "jauh lebih besar"), (60, "lebih besar"), (43, "seperti biasanya"), (20, "lebih kecil")])
def test_river_is_compared_to_usual(now, expected):
    assert expected in plain.river_sentence("Ciliwung (Manggarai)", now, 43.3, 73.3, [])


def test_rain_history_says_how_recent_the_data_is():
    days = [{"tanggal": "2026-12-09", "hujan_mm": 37.2, "kategori": "sedang"}, {"tanggal": "2026-12-10", "hujan_mm": 0.0, "kategori": None}]
    s = plain.rain_history_sentence("Bandung", days)
    assert "hujan di 1 dari 2 hari" in s and "hujan sedang pada 9 Desember" in s and "belum tersedia" in s
