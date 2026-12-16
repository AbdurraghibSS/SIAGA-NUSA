"""Seberapa tepat prediksi hujan SIAGA NUSA · untuk pertanyaan "bisa dipercaya nggak?".

Angka uji disalin dari MLflow (run `champion-logreg-C0.1`, docs/eksperimen-mlflow.md): recall 0,7540 = 95/126 dan
presisi 0,2639 = 95/360 di data uji 1 Jan – 17 Nov 2026. Terikat pada versi model: kalau champion diganti,
tambahkan entri baru di TEST_RESULTS; tanpa entri, agen tidak menyebut angka versi lama.
"""

from sqlalchemy import text

from pipeline.model_a import THRESHOLD_MM

DECISION = 0.1301  # ambang keputusan v1 (tag `threshold` di registry)
TEST_RESULTS = {"1": {"periode": "Januari–November 2026", "kejadian": 126, "tertangkap": 95, "diperkirakan": 360}}


def live(engine, version: str) -> dict:
    """Prediksi yang sudah ada kenyataannya (ERA5, tertinggal ±5 hari)."""
    with engine.connect() as conn:
        r = conn.execute(text("""
            SELECT COUNT(*) AS n, COUNT(DISTINCT p.target_date) AS days,
                   COUNT(*) FILTER (WHERE (p.prob >= :t) = (o.precip_mm >= :mm)) AS benar,
                   COUNT(*) FILTER (WHERE o.precip_mm >= :mm) AS kejadian,
                   COUNT(*) FILTER (WHERE o.precip_mm >= :mm AND p.prob >= :t) AS tertangkap
            FROM rain_predictions p
            JOIN obs_daily o ON o.location = p.location AND o.date = p.target_date AND o.dataset = 'era5'
            WHERE o.precip_mm IS NOT NULL AND p.model_version = :v
        """), {"t": DECISION, "mm": THRESHOLD_MM, "v": version}).one()
    return {"prediksi_dicek": r.n, "hari": r.days, "benar": r.benar, "kejadian": r.kejadian, "tertangkap": r.tertangkap}


def sentence(t: dict) -> str:
    caught = round(4 * t["tertangkap"] / t["kejadian"])
    false = round(4 * (1 - t["tertangkap"] / t["diperkirakan"]))
    return (f"Perkiraan hujan kami cukup baik menangkap hujan sedang sampai lebat, tetapi masih sering memberi alarm palsu. "
            f"Saat diuji dengan data {t['periode']}, sekitar {caught} dari 4 kejadian hujan sedang sampai lebat berhasil "
            f"diperkirakan. Sebaliknya, sekitar {false} dari 4 perkiraan hujan seperti itu ternyata tidak terjadi.")
