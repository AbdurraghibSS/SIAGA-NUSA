# 📚 RAG Panduan Resmi

Dokumen ini menjelaskan bagaimana 10 PDF panduan resmi diubah menjadi jawaban yang menyebut penerbit dan halamannya.

RAG (*retrieval-augmented generation*) berarti mencari potongan dokumen yang relevan, lalu memakainya sebagai bahan jawaban. Di SIAGA NUSA, RAG **hanya satu dari 10 tool agen** (`search_preparedness_guide`). Data cuaca dan risiko tidak lewat RAG, tetapi dibaca langsung dari database.

Angka dan contoh di sini berasal dari koleksi lokal pada **16 Desember 2026**.

Dokumen terkait: [Cara agen memilih tool](agen-tool.md) · [Cara agen menjelaskan prediksi](agen-penjelasan-prediksi.md)

---

## 1. Gambaran besar

```mermaid
flowchart TB
    subgraph SIAP["Disiapkan sekali (job knowledge)"]
        P["10 PDF resmi"] --> X["Ambil teks<br/>per halaman"]
        X --> K["Potong per 200 kata,<br/>tumpang tindih 40"]
        K --> D["Vektor makna<br/>e5-small"]
        K --> B["Vektor kata kunci<br/>BM25"]
        D --> Q[("Qdrant<br/>420 potongan")]
        B --> Q
    end

    subgraph TANYA["Setiap pertanyaan panduan"]
        A["Agen menyusun<br/>kata pencarian"] --> S["Cari dengan<br/>dua cara"]
        S --> R["Gabungkan peringkat<br/>(RRF)"]
        R --> T["3–4 potongan teratas"]
        I["Langkah inti BNPB<br/>bila topiknya cocok"] --> T
        T --> J["Gemini menjawab<br/>+ penerbit dan halaman"]
    end

    Q --> S
```

Kode: [`pipeline/knowledge.py`](../pipeline/knowledge.py) (penyiapan dan pencarian), [`api/agent/guides.py`](../api/agent/guides.py) (langkah inti), `search_preparedness_guide` di [`api/agent/tools.py`](../api/agent/tools.py).

---

## 2. Dokumen sumber

| Dokumen | Penerbit | Tahun | Halaman | Potongan |
|---|---|:-:|--:|--:|
| Buku Saku Tanggap Tangkas Tangguh Menghadapi Bencana ⚠️ | BNPB | 2019 | 94 | 44 |
| Panduan Kesiapsiagaan Menghadapi Banjir bagi Masyarakat ⚠️ | BPBD DKI Jakarta | 2020 | 20 | 9 |
| Panduan Kesiapsiagaan Bencana untuk Keluarga | BNPB | 2018 | 64 | 41 |
| Panduan Edukasi Bencana Cuaca Ekstrem | BNPB (Pusdiklat PB) | – | 56 | 47 |
| Modul Lanjutan Latihan Kesiapsiagaan Banjir dan Longsor | BPBD DKI Jakarta | – | 29 | 23 |
| Pengenalan Gerakan Tanah | Kementerian ESDM | – | 14 | 15 |
| Pengenalan Karakteristik Bencana dan Upaya Mitigasinya | BAKORNAS PB (kini BNPB) | 2007 | 98 | 119 |
| SE.3/DM/XII/2024: Jenis dan Simbol Parameter Prakiraan Cuaca | BMKG | 2024 | 7 | 8 |
| Peraturan BMKG No. 9 Tahun 2022 tentang Peringatan Dini Cuaca Ekstrem | BMKG | 2022 | 19 | 26 |
| Buku Saku Petugas Lapangan Penanggulangan Krisis Kesehatan | Kementerian Kesehatan | 2014 | 54 | 88 |
| **Total** | | | **455** | **420** |

- **Tahun "–"** berarti tahunnya tidak tercetak di dokumen. Tahun tidak ditebak dari metadata PDF.
- **⚠️ Tidak punya URL unduhan publik.** PDF tidak di-commit karena hak cipta penerbit. Delapan PDF lain diunduh otomatis dari situs `.go.id`, sedangkan dua ini harus ditaruh manual di `docs/`. Tanpa keduanya, koleksi berisi 367 potongan.

---

## 3. Menyiapkan koleksi

```bash
python -m pipeline.run knowledge
```

Scheduler menjalankan job ini sekali saat koleksi masih kosong. Koleksi dibangun ulang dari nol setiap kali, jadi aman diulang setelah menambah PDF.

### Langkah 1: ambil dan bersihkan teks

Baris isian (`____`) dan baris yang hanya berisi angka, misalnya nomor halaman, dibuang.

### Langkah 2: potong

| Pengaturan | Nilai | Alasan |
|---|---|---|
| Panjang potongan | 200 kata | Cukup untuk satu topik, dan muat di batas 512 token model embedding |
| Tumpang tindih | 40 kata | Kalimat di batas potongan tidak kehilangan konteks |
| Sisa pendek | < 40 kata digabung ke potongan sebelumnya | Potongan yang terlalu pendek sulit dicari |

Pemotongan melintasi batas halaman, dan setiap potongan menyimpan halaman awal dan akhirnya untuk sitasi.

### Langkah 3: ubah menjadi dua vektor

| Vektor | Yang ditangkap | Berguna saat |
|---|---|---|
| **Dense**, `multilingual-e5-small`, 384 dimensi | Makna kalimat | Kata-kata warga berbeda dengan kata-kata di dokumen |
| **BM25**, kata kunci | Kata yang persis sama | Pertanyaannya memuat istilah khusus, misalnya "leptospirosis" |

- **Kenapa e5-small:** mendukung bahasa Indonesia dan membaca sampai 512 token. `all-MiniLM-L6-v2` hanya untuk bahasa Inggris, dan `paraphrase-multilingual-MiniLM` hanya membaca 128 token.
- **Tanpa kuota Gemini:** keduanya dihitung di komputer sendiri, atau di server Qdrant Cloud pada versi deploy.
- **Awalan e5:** dokumen diberi awalan `passage: ` dan pertanyaan `query: `, sesuai cara model itu dilatih.

---

## 4. Mencari: dua cara, lalu digabung

Setiap cara mengambil 20 potongan teratas. Qdrant lalu menggabungkannya dengan *Reciprocal Rank Fusion* (RRF), yang hanya melihat **peringkat**, karena skor dense dan BM25 memakai skala berbeda.

Peringkat 1 bernilai 1/2, peringkat 2 bernilai 1/3, peringkat 3 bernilai 1/4, dan seterusnya. Nilai dari kedua cara dijumlahkan.

### Contoh: "cara mencegah leptospirosis setelah banjir"

| Hasil gabungan | Peringkat dense | Peringkat BM25 | Skor | Memuat kata "leptospirosis"? |
|---|:-:|:-:|---|:-:|
| **1. Kemenkes, hlm. 8** | 2 | 4 | 1/3 + 1/5 = **0,533** | ✅ |
| 2. BNPB buku saku, hlm. 39–42 | 1 | di luar 20 besar | 1/2 = 0,500 | ❌ |
| 3. BNPB keluarga, hlm. 36–39 | di luar 20 besar | 1 | 1/2 = 0,500 | ❌ |
| 4. Kemenkes, hlm. 7–8 | 3 | 5 | 1/4 + 1/6 = 0,417 | ✅ |

Potongan yang benar **bukan juara pertama di cara mana pun**, tetapi cukup baik di keduanya, sehingga naik ke peringkat 1. Inilah alasan memakai pencarian gabungan.

> Skor RRF hanya menunjukkan urutan. Nilai 0,533 **bukan** berarti "53% relevan".

README mencatat hasil uji 8 pertanyaan: potongan relevan ada di 3 teratas pada 7 pertanyaan (gabungan), 6 (BM25), dan 5 (dense). Daftar pertanyaan dan skrip ujinya belum ada di repo, jadi angka itu belum bisa diulang orang lain.

---

## 5. Langkah inti: tidak semuanya diserahkan ke pencarian

Pada uji 16 Desember 2026, pertanyaan "rumah saya mulai kebanjiran" pernah dijawab tanpa menyebut bahaya listrik dan pindah ke tempat tinggi, karena potongan yang ditemukan kebetulan tidak memuatnya. Untuk keadaan darurat, itu tidak boleh terjadi.

Karena itu, empat topik punya langkah inti yang **ditulis tetap**, diringkas dari buku saku BNPB 2019:

| Topik | Contoh pertanyaan | Halaman |
|---|---|---|
| Saat banjir | "Rumah saya mulai kebanjiran, harus gimana?" | 38–39 |
| Sebelum banjir | "Apa yang disiapkan sebelum banjir?" | 36–37 |
| Sesudah banjir | "Banjir sudah surut, lalu apa?" | 40–41 |
| Tas siaga | "Isi tas siaga apa saja?" | 63 |

Kalau topiknya cocok, langkah inti menjadi potongan pertama (`utama: true`), diikuti 3 hasil pencarian. Kalau tidak cocok, 4 hasil pencarian dipakai. Langkah inti tetap tersedia walaupun Qdrant mati.

Arti hujan ringan, sedang, dan lebat juga ditulis tetap, dari surat edaran BMKG 2024.

---

## 6. Dari potongan menjadi jawaban

Gemini menerima potongan seperti ini (teks maksimal 1.100 karakter):

```json
{
  "judul": "Buku Saku Petugas Lapangan Penanggulangan Krisis Kesehatan",
  "penerbit": "Kementerian Kesehatan", "tahun": 2014, "halaman": 8,
  "skor": 0.533,
  "teks": "... Leptospirosis. Penyebab - Bakteri leptospira, dengan hewan penular terutama tikus ..."
}
```

Aturan di system prompt:

1. Jawab hanya dari potongan, dan jangan menambah langkah yang tidak ada di sana.
2. Sebut penerbit, tahun, dan halaman, misalnya *(BNPB 2019, hlm. 63)*.
3. Kalau ada potongan `utama`, sampaikan semua langkahnya.
4. Kalau nyawa terancam, sarankan menelepon 112.

Daftar sumber di bawah jawaban hanya memuat potongan yang halamannya dikutip. Kalau tidak ada yang cocok, semua potongan yang diambil ditampilkan.

### Contoh jawaban nyata

Potongan jawaban untuk "Jakarta berisiko banjir? Apa yang perlu saya siapkan?":

> Yang perlu Anda siapkan menurut (BNPB 2019, hlm. 63):
> - Siapkan tas siaga tahan air berisi kebutuhan untuk 3 hari jika harus mengungsi.
> - Surat-surat penting seperti surat tanah, kendaraan, ijazah, dan akta kelahiran.
> - Air minum dan makanan tahan lama seperti biskuit atau mi instan. …

---

## 7. Saat ada yang tidak tersedia

| Kondisi | Yang terjadi |
|---|---|
| Gemini habis kuota | Pencarian tetap jalan. Mode hemat mengutip satu bagian yang paling dekat, dengan mengutamakan kata langka seperti "leptospirosis" |
| Qdrant mati, topiknya salah satu dari empat di atas | Langkah inti tetap diberikan |
| Qdrant mati, topik lain | Agen menyampaikan bahwa panduan sementara tidak tersedia |
| Model embedding diganti tanpa membangun ulang koleksi | Pencarian gagal dengan pesan untuk menjalankan `python -m pipeline.run knowledge` |

---

## 8. Keterbatasan

1. **Kecocokan isi belum diperiksa otomatis.** Validator memeriksa angka dan label, tetapi tidak memeriksa apakah setiap langkah di jawaban benar-benar ada di potongan. Saat ini yang menjaganya hanya instruksi di system prompt.
2. **Tidak ada batas skor minimum.** Pencarian selalu mengembalikan hasil, walaupun topiknya tidak ada di dokumen. Gemini yang harus mengenali bahwa potongannya tidak relevan. Contohnya, pencarian makna untuk "rumah kemasukan air" malah menempatkan potongan tentang kebutuhan air bersih pengungsi di urutan pertama.
3. **Nomor halaman adalah halaman PDF**, bukan nomor yang tercetak. Contohnya, hlm. 39 di buku saku BNPB tercetak sebagai halaman 37.
4. **Teks hasil ekstraksi PDF tidak selalu rapi**, misalnya "longso r" di dokumen ESDM. Pencarian kata kunci bisa meleset karena itu.
5. **Sebagian dokumen sudah lama** (2007 dan 2014) atau ditujukan untuk petugas, sehingga bahasanya lebih teknis.

---

## 9. Pertanyaan juri yang mungkin muncul

**"Kenapa perlu BM25 kalau sudah ada embedding?"**
Embedding bagus untuk makna, tetapi bisa meleset pada istilah khusus. Contoh leptospirosis di atas menunjukkan bahwa gabungan keduanya menaikkan potongan yang benar.

**"Kenapa data cuaca tidak dimasukkan ke RAG?"**
Data cuaca berupa angka yang berubah setiap jam. Membacanya langsung dari database lebih tepat dan selalu terbaru. RAG cocok untuk teks panjang yang jarang berubah.

**"Bagaimana menambah dokumen?"**
Tambahkan satu `Source` di `pipeline/knowledge.py`, taruh PDF-nya di `docs/` atau isi URL-nya, lalu jalankan job `knowledge`. Perbarui juga tabel di bagian 2.
