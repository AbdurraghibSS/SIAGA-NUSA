# 🗣️ Cara Agen Menjelaskan Hasil Prediksi

Model menghasilkan angka seperti `0.447`. Warga butuh jawaban seperti *"cukup mungkin, kira-kira 4 dari 10"*. Dokumen ini menjelaskan apa yang terjadi di antara keduanya.

Semua angka dan contoh berasal dari sistem lokal pada **16 Desember 2026, sekitar pukul 21.22 WIB**.

Dokumen terkait: [Cara agen memilih tool](agen-tool.md) · [Dasar setiap angka](dasar-angka.md) · [Eksperimen MLflow](eksperimen-mlflow.md)

---

## 1. Prinsip

1. **LLM tidak menghitung prediksi.** Angka dihitung model atau rumus, dan Gemini hanya menyampaikannya.
2. **Terjemahan ke bahasa warga ditulis di kode**, bukan diserahkan sepenuhnya ke Gemini. Hasilnya masuk ke field `untuk_warga`.
3. **Yang disampaikan adalah arti dan alasannya**, bukan skor atau istilah teknis. Ini masukan mentor: "46 (Sedang)" tidak memberi tahu warga apa pun.
4. **Risiko rendah tidak disebut "aman"**, dan prediksi tidak disebut peringatan resmi.

```mermaid
flowchart LR
    M["Model A<br/>0.447"] --> K["Kelas<br/>Tinggi"]
    K --> P["plain.py<br/>'cukup mungkin,<br/>kira-kira 4 dari 10'"]
    P --> T["Hasil tool<br/>untuk_warga"]
    T --> G["Gemini menyusun<br/>jawaban"]
    T --> H["Mode hemat<br/>memakai template"]
    G --> V["Validator<br/>mencocokkan angka"]
    V --> W(["Warga"])
    H --> W
```

Karena jalur Gemini dan mode hemat memakai [`plain.py`](../api/agent/plain.py) yang sama, keduanya menjelaskan hal yang sama dengan kata yang sama.

Ada **dua hasil prediksi**, dan cara menjelaskannya berbeda:

| | Model A | Indeks risiko banjir |
|---|---|---|
| Menjawab | Seberapa mungkin hujan sedang sampai lebat **besok**? | Seberapa besar risiko banjir **saat ini sampai 24 jam ke depan**? |
| Jenis | Model machine learning | Rumus berbobot, bukan machine learning |
| Hasil | Peluang 0–1 | Skor 0–100 |
| Tool | `get_rain_chance_tomorrow` | `get_flood_risk` |
| Bisa menjelaskan alasannya? | Tidak di jawaban ([bagian 5](#5-keterbatasan)) | Ya, dari setiap komponennya |

---

## 2. Model A: dari peluang menjadi kata

Job `predict` berjalan setiap pukul 05.30 WIB dan menyimpan hasilnya di tabel `rain_predictions`. Saat ada pertanyaan, agen membaca tabel itu dan **tidak menjalankan model lagi**.

### Aturan terjemahan

| Peluang | Kelas | Kata untuk warga |
|---|---|---|
| < 13% | Rendah | "kecil kemungkinannya" |
| 13–35% | Sedang | "ada kemungkinan, kira-kira *x* dari 10" |
| ≥ 35% | Tinggi | "cukup mungkin, kira-kira *x* dari 10" |

Nilai *x* adalah peluang × 10, dibulatkan. Asal batas 13% dan 35% ada di [`dasar-angka.md`](dasar-angka.md#ambang-kelas-peluang).

### Contoh nyata: prediksi untuk 17 Desember 2026

| Kota | Peluang | Kelas | Kata untuk warga |
|---|--:|---|---|
| Bogor | 44,7% | Tinggi | cukup mungkin, kira-kira 4 dari 10 |
| Makassar | 36,7% | Tinggi | cukup mungkin, kira-kira 4 dari 10 |
| Bandung | 31,4% | Sedang | ada kemungkinan, kira-kira 3 dari 10 |
| Yogyakarta | 17,1% | Sedang | ada kemungkinan, kira-kira 2 dari 10 |
| Medan | 14,2% | Sedang | ada kemungkinan, kira-kira 1 dari 10 |
| Semarang | 11,5% | Rendah | kecil kemungkinannya |
| Jakarta | 10,5% | Rendah | kecil kemungkinannya |
| Surabaya | 10,0% | Rendah | kecil kemungkinannya |

### Kenapa ditulis seperti itu

- **"4 dari 10", bukan "45%".** Hitungan lebih mudah dibayangkan. Penyebutan ini wajar karena peluang Model A sudah dikalibrasi: dari semua hari dengan peluang serupa, kira-kira sebanyak itu yang benar-benar terjadi.
- **"Cukup mungkin", bukan "sangat mungkin".** Kelas Tinggi dimulai dari 35%, jadi sering kali hujannya tetap tidak terjadi.
- **"Hujan sedang sampai lebat", bukan "hujan".** Model A hanya memperkirakan hujan ≥ 20 mm sehari. Peluang kecil tidak berarti tidak hujan sama sekali.

### Kalau prediksinya basi

Kalau job pagi gagal, tabel hanya berisi prediksi untuk tanggal yang sudah lewat. Tool menandainya dengan `basi: true` dan melarang agen menyebutnya "besok".

---

## 3. Indeks risiko banjir: dari skor menjadi alasan

Skor dihitung dari empat komponen, masing-masing bernilai 0–1. Di sinilah penjelasan "kenapa" berasal.

### Contoh nyata: Jakarta

| Komponen | Nilai | Bobot | Poin | Layak disebut mulai | Alasan untuk warga |
|---|--:|--:|--:|:-:|---|
| Riwayat laporan banjir | 1,00 | 20 | 20,0 | 0,5 | wilayahnya sering dilaporkan banjir saat musim hujan |
| Debit Ciliwung | 0,90 | 25 | 22,5 | 0,4 | aliran Ciliwung lebih besar dari biasanya |
| Hujan 72 jam terakhir | 0,42 | 30 | 12,6 | 0,4 | hujan 3 hari terakhir lebih banyak dari biasanya |
| Prakiraan 24 jam | 0,30 | 25 | 7,5 | 0,3 | hujan sedang diperkirakan turun dalam 24 jam ke depan |
| **Skor** | | | **63 → Sedang** | | |

Kode melakukan tiga hal (`risk_reasons` dan `risk_sentence` di `plain.py`):

1. **Menyaring.** Komponen di bawah batasnya tidak disebut, supaya warga tidak membaca alasan yang lemah.
2. **Mengurutkan** dari nilai komponen tertinggi.
3. **Merangkai** menjadi satu kalimat:

> "Risiko banjir di Jakarta saat ini sedang, **karena** wilayahnya sering dilaporkan banjir saat musim hujan, aliran Ciliwung lebih besar dari biasanya, hujan 3 hari terakhir lebih banyak dari biasanya, dan hujan sedang diperkirakan turun dalam 24 jam ke depan."

Kalau risikonya rendah tetapi ada tanda yang perlu diketahui, kata sambungnya berubah:

> "Risiko banjir di Bogor saat ini rendah, **walaupun** aliran Cisadane lebih besar dari biasanya."

**Kota tanpa laporan warga.** Bandung tidak punya komponen riwayat, jadi bobotnya dibagi ke tiga komponen lain. Skornya (0,97 × 30 + 0,30 × 25 + 0 × 25) ÷ 80 = 46.

### Jawaban akhir dari Gemini

Pertanyaan: "Daerah mana yang paling rawan banjir sekarang, dan kenapa?" (dipotong)

> Saat ini Jakarta paling perlu diperhatikan. Risiko banjirnya sedang, belum tinggi.
> - Wilayahnya sering dilaporkan banjir saat musim hujan.
> - Aliran Ciliwung lebih besar dari biasanya.
> - Hujan 3 hari terakhir lebih banyak dari biasanya.
> - Hujan sedang diperkirakan turun dalam 24 jam ke depan.
>
> Kota Bandung, Surabaya, dan Yogyakarta juga berisiko sedang, sedangkan kota lain berisiko rendah [Prediksi SIAGA NUSA].

Skor 63 dan istilah seperti "persentil" tidak muncul. Alasannya sama persis dengan hasil kode, dan Gemini hanya menyusunnya. Agen baru memberi angka kalau pengguna memintanya.

---

## 4. Menjawab "seberapa akurat?"

`get_prediction_accuracy` membaca hasil uji Model A yang tercatat di [`accuracy.py`](../api/agent/accuracy.py), lalu menyampaikan kelebihan **dan** kekurangannya:

| Angka uji (Jan–Nov 2026) | Istilah | Kata untuk warga |
|---|---|---|
| 95 dari 126 kejadian tertangkap | Recall 0,75 | "sekitar 3 dari 4 kejadian berhasil diperkirakan" |
| 95 dari 360 perkiraan benar | Presisi 0,26 | "sekitar 3 dari 4 perkiraan ternyata tidak terjadi" |

- **Terikat versi model.** Kalau champion diganti dan hasil ujinya belum dicatat, agen mengatakan hasil ujinya belum tersedia, bukan memakai angka model lama.
- **Hasil sejak dipakai** juga dihitung, dengan membandingkan prediksi dan hujan ERA5. Saat ini baru 32 prediksi dari 4 hari, jadi agen dilarang menarik kesimpulan darinya.
- **Indeks risiko banjir tidak diberi angka ketepatan**, karena belum bisa dinilai per hari dengan cara yang sama.

---

## 5. Keterbatasan

1. **Model A belum menjelaskan alasannya.** Agen bisa berkata "cukup mungkin, kira-kira 4 dari 10", tetapi tidak bisa menjawab "kenapa 4 dari 10?" dari dalam model. Karena modelnya regresi logistik, sumbangan setiap fitur sebenarnya bisa dihitung. Ini belum dibuat.
2. **Prediksi Model A tidak selalu ikut disampaikan.** Pada "Besok Bogor hujan lebat nggak?", agen hanya memakai prakiraan cuaca dan menjawab "tidak ada hujan lebat", padahal Model A memberi kelas Tinggi. Rinciannya ada di [`agen-tool.md`](agen-tool.md#7-keterbatasan).
3. **Dua angka bisa tampak bertentangan.** Di Bogor, prakiraan 24 jam menunjukkan 14,2 mm (ringan), sedangkan Model A memberi 45% untuk ≥ 20 mm. Keduanya bisa benar, karena yang satu perkiraan jumlah dan yang lain peluang melewati batas. Agen belum diberi cara menjelaskan perbedaan ini.
4. **Alasan yang menetap bisa muncul paling atas.** Riwayat banjir Jakarta selalu bernilai 1,00, sehingga disebut sebelum kondisi hari ini seperti debit sungai.
5. **Pembulatan menghilangkan selisih kecil.** Bogor (44,7%) dan Makassar (36,7%) sama-sama menjadi "4 dari 10".

---

## 6. Pertanyaan juri yang mungkin muncul

**"Bagaimana memastikan LLM tidak mengarang angka?"**
Angka berasal dari hasil tool, lalu validator mencocokkan setiap angka di jawaban dengan hasil itu. Angka yang tidak ditemukan ditandai di layar. Angka kecil dan ambang umum seperti 0–10, 20, dan 50 dikecualikan, jadi pemeriksaan ini tidak sempurna.

**"Kenapa tidak membiarkan Gemini menerjemahkan sendiri?"**
Peluang 45% bisa ditulis "kemungkinan besar" oleh satu model dan "belum tentu" oleh model lain. Dengan aturan di kode, artinya tetap sama di setiap jawaban, termasuk saat Gemini tidak tersedia.

**"Kalau presisinya 26%, apa gunanya?"**
Model A dibuat supaya tidak banyak kejadian terlewat: 75% hari hujan ≥ 20 mm tertangkap, sedangkan aturan biasa hanya 35%. Akibatnya alarm palsu lebih sering, dan agen menyampaikannya secara terbuka.
