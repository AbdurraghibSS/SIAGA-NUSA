"""Panduan inti untuk warga · ditulis tetap, tidak disusun ulang oleh LLM.

Langkah menghadapi banjir terlalu penting untuk bergantung pada potongan mana yang kebetulan ditemukan
pencarian: uji 16 Des 2026, pertanyaan "rumah saya mulai kebanjiran" dijawab tanpa menyebut listrik dan
tempat tinggi. Isi di bawah meringkas halaman buku saku BNPB yang disebut (nomor = halaman PDF, sama
dengan sitasi RAG). Jangan menambah langkah yang tidak ada di halaman itu.
"""

import re

_BNPB = {"judul": "Buku Saku Tanggap Tangkas Tangguh Menghadapi Bencana (cetakan ke-4)", "penerbit": "BNPB", "tahun": 2019}
_BMKG = {"judul": "SE Deputi Meteorologi No. SE.3/DM/XII/2024: Jenis dan Simbol Parameter Prakiraan Cuaca",
         "penerbit": "BMKG", "tahun": 2024, "halaman": "5"}

GUIDES: dict[str, dict] = {
    "saat": {**_BNPB, "halaman": "38–39",
             "pembuka": "Segera pindah ke tempat yang lebih tinggi. Kalau ada yang terancam nyawanya, telepon 112.",
             "langkah": [
                 "Jangan menyentuh alat listrik kalau Anda berdiri di air.",
                 "Cabut alat yang masih tersambung ke listrik, dan matikan listrik rumah kalau diminta petugas.",
                 "Jangan berjalan di arus air, karena Anda bisa jatuh. Kalau terpaksa, pilih pijakan yang tidak bergerak "
                 "dan periksa dulu dengan tongkat.",
                 "Jangan mengemudikan mobil di daerah banjir. Kalau air naik, tinggalkan mobil dan cari tempat yang lebih tinggi.",
                 "Kalau masih ada waktu, taruh barang berharga di bagian rumah yang lebih tinggi."]},
    "sebelum": {**_BNPB, "halaman": "36–37",
                "pembuka": "Siapkan tas siaga, rencana keluarga, dan jalur ke tempat yang lebih tinggi sebelum banjir datang.",
                "langkah": [
                    "Siapkan tas siaga, makanan, dan air minum untuk paling sedikit 3 hari.",
                    "Ketahui jalur mengungsi dan tempat yang lebih tinggi di dekat rumah.",
                    "Sepakati titik kumpul kalau anggota keluarga terpencar.",
                    "Catat kebutuhan khusus anggota keluarga dan tetangga saat banjir.",
                    "Pastikan Anda tahu cara mematikan air, listrik, dan gas.",
                    "Simpan surat dan dokumen penting di tempat yang aman."]},
    "sesudah": {**_BNPB, "halaman": "40–41",
                "pembuka": "Kembali ke rumah hanya setelah petugas membolehkan.",
                "langkah": [
                    "Hindari air banjir, karena bisa mengandung zat berbahaya atau menyetrum.",
                    "Hati-hati dengan kabel dan instalasi listrik.",
                    "Hati-hati saat masuk bangunan, karena fondasinya bisa rusak tanpa terlihat.",
                    "Hindari jalan yang airnya baru surut, karena bisa keropos dan ambles.",
                    "Cuci tangan dengan sabun dan air bersih kalau terkena air banjir.",
                    "Buang makanan yang terkena air banjir, lalu bersihkan rumah dan sekitarnya."]},
    "tas_siaga": {**_BNPB, "halaman": "63",
                  "pembuka": "Tas siaga adalah tas tahan air berisi kebutuhan sekitar 3 hari, supaya Anda siap kalau harus mengungsi.",
                  "langkah": [
                      "Surat penting, misalnya surat tanah, surat kendaraan, ijazah, dan akta kelahiran.",
                      "Air minum dan makanan tahan lama, misalnya biskuit atau mi instan.",
                      "Pakaian untuk 3 hari, selimut, handuk, dan jas hujan.",
                      "Obat pribadi dan kotak P3K.",
                      "Senter, ponsel atau radio, beserta baterai atau powerbank.",
                      "Uang tunai secukupnya, peluit, masker, dan perlengkapan mandi."]},
}

# Definisi BMKG + gambaran (50 mm hujan = air setinggi 5 cm di permukaan datar yang tidak menyerap air).
_TERMS = {
    "ringan": ("5–20 mm sehari, atau 1–5 mm dalam satu jam", "kalau tidak meresap atau mengalir, airnya paling tinggi sekitar 2 cm setelah sehari"),
    "sedang": ("20–50 mm sehari, atau 5–10 mm dalam satu jam", "kalau tidak meresap atau mengalir, airnya bisa setinggi 2–5 cm setelah sehari"),
    "lebat": ("50–100 mm sehari, atau 10–20 mm dalam satu jam", "kalau tidak meresap atau mengalir, airnya bisa setinggi 5–10 cm setelah sehari"),
}

_FLOODED = re.compile(r"\b(kebanjiran|terendam|terjebak|banjir|air(nya)?\s+(\w+\s+){0,2}(naik|masuk))\b", re.I)
_NOW = re.compile(r"\b(mulai|sudah|udah|sedang|lagi|terjebak)\b", re.I)
_OWN = re.compile(r"\b(saya|aku|kami|rumah|tolong)\b", re.I)
_ACT = re.compile(r"\b(harus|gimana|bagaimana|apa yang|ngapain|lakukan|dilakukan|tindakan|langkah|tolong|cara)\b", re.I)
_FUTURE = re.compile(r"\b(besok|bakal|akan|nanti|apakah|peluang)\b", re.I)
_DURING = re.compile(r"\b(saat|ketika|waktu|selama)\s+(terjadi\s+)?(banjir|kebanjiran)\b", re.I)
_AFTER = re.compile(r"\b(setelah|sesudah|pasca|pascabanjir|usai|habis)\b.*\bbanjir|\bbanjir\b.*\bsurut\b|\bpascabanjir\b", re.I)
_BEFORE = re.compile(r"\b(sebelum|siapkan|disiapkan|menyiapkan|persiapan|bersiap|antisipasi|menghadapi|kesiapsiagaan)\b", re.I)
_OTHER = re.compile(r"\b(longsor|gempa|tsunami|letusan|gunung|kebakaran|angin|petir|leptospirosis|diare|penyakit|kesehatan|demam)\b", re.I)


def topic(text: str) -> str | None:
    """Kenali pertanyaan yang dijawab panduan inti. None = cari di dokumen (RAG) seperti biasa."""
    q = text or ""
    if re.search(r"\btas\s+siaga\b", q, re.I):
        return "tas_siaga"
    if _OTHER.search(q) or not _FLOODED.search(q):
        return None
    if _AFTER.search(q):
        return "sesudah"
    if re.search(r"\bsebelum\b", q, re.I):
        return "sebelum"
    if _DURING.search(q) and not re.search(r"\blaporan\b", q, re.I):
        return "saat"
    present = _NOW.search(q) and (_OWN.search(q) or _ACT.search(q))
    act_in_water = _ACT.search(q) and re.search(r"\b(kebanjiran|terendam|terjebak|naik|masuk)\b", q, re.I)
    if (present and not _FUTURE.search(q)) or act_in_water:
        return "saat"
    return "sebelum" if _BEFORE.search(q) else None


def cite(g: dict) -> str:
    return f"({g['penerbit']} {g['tahun']}, hlm. {g['halaman']})"


def render(name: str) -> str:
    g = GUIDES[name]
    return "\n".join([g["pembuka"], *[f"- {s}" for s in g["langkah"]], f"Sumber: [Panduan resmi] {cite(g)}"])


def source(g: dict) -> dict:
    return {"title": g["judul"], "publisher": g["penerbit"], "year": g["tahun"], "pages": g["halaman"]}


def passage(name: str) -> dict:
    """Panduan inti dalam bentuk potongan RAG, supaya Gemini dan daftar sumber memperlakukannya sama."""
    g = GUIDES[name]
    return {k: g[k] for k in ("judul", "penerbit", "tahun", "halaman")} | {
        "utama": True, "teks": " ".join([g["pembuka"], *g["langkah"]])}


def covers_emergency(answer: str) -> bool:
    """Jawaban darurat minimal harus menyebut bahaya listrik dan pindah ke tempat tinggi."""
    return bool(re.search(r"listrik", answer, re.I) and re.search(r"(lebih|yang) tinggi|dataran tinggi", answer, re.I))


def rain_term(text: str) -> tuple[str, dict] | None:
    """'Apa arti hujan lebat?' → (penjelasan, sumber)."""
    if not re.search(r"\b(arti|artinya|apa itu|maksud|maksudnya|istilah|definisi|pengertian)\b", text or "", re.I):
        return None
    m = re.search(r"\bhujan\s+(ringan|sedang|lebat)\b", text, re.I)
    if not m:
        return None
    kind = m.group(1).lower()
    amount, picture = _TERMS[kind]
    return (f"Hujan {kind} adalah hujan yang totalnya {amount}. Gambarannya, {picture}. [Panduan resmi] {cite(_BMKG)}", _BMKG)
