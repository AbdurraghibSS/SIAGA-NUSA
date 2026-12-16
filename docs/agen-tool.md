# 🧭 Cara Agen Memilih dan Memakai Tool

Dokumen ini menjelaskan apa yang terjadi sejak warga mengetik pertanyaan sampai jawabannya muncul: siapa yang memilih tool, bagaimana tool dijalankan, dan apa yang diperiksa sebelum jawaban dikirim.

Semua contoh berasal dari agen sungguhan pada **16 Desember 2026**, termasuk contoh yang keliru.

Dokumen terkait: [RAG panduan resmi](agen-rag.md) · [Cara agen menjelaskan prediksi](agen-penjelasan-prediksi.md) · [Dasar setiap angka](dasar-angka.md)

---

## 1. Ringkasnya

**Gemini memilih, Python menjalankan.** Gemini hanya menerima daftar tool beserta deskripsinya, lalu membalas "tolong jalankan tool X dengan argumen Y". Kode Python yang memeriksa permintaan itu, mengambil data, dan mengirim hasilnya kembali. Gemini tidak pernah menyentuh database.

Tidak ada aturan `if pertanyaan mengandung "hujan"` di jalur ini. Aturan kata kunci hanya dipakai di [mode hemat](#6-kalau-gemini-tidak-tersedia-mode-hemat), saat Gemini tidak tersedia.

```mermaid
flowchart TB
    Q(["Pertanyaan warga"]) --> C{"Ada di cache<br/>10 menit?"}
    C -->|ya| OUT
    C -->|tidak| L{"Kunci Gemini ada dan<br/>batas harian belum habis?"}
    L -->|tidak| H["Mode hemat<br/>kata kunci + template"]
    L -->|ya| G1{"Penjaga input:<br/>panjang, pola injeksi"}
    G1 -->|ditolak| OUT
    G1 -->|lolos| M["Gemini membaca pertanyaan<br/>+ deskripsi 10 tool"]
    M -->|"minta tool"| T["Python memeriksa argumen,<br/>menjalankan tool"]
    T -->|"hasil tool"| M
    M -->|"teks jawaban"| S["Pengaman keselamatan<br/>+ rapikan label"]
    M -.->|"semua model<br/>habis kuota / sibuk"| H
    S --> V["Validator: angka,<br/>status, label sumber"]
    V --> OUT(["Jawaban + langkah agen + sumber"])
    H --> OUT
```

Kode: [`api/agent/core.py`](../api/agent/core.py) (alur), [`api/agent/tools.py`](../api/agent/tools.py) (tool), `chat()` di [`api/main.py`](../api/main.py) (cache dan batas harian).

---

## 2. Sepuluh tool yang tersedia

| Tool | Dipakai untuk pertanyaan seperti | Argumen | Label sumber |
|---|---|---|---|
| `get_weather_forecast` | "Nanti malam Jakarta hujan?" | `city` (wajib) | Data model cuaca + Resmi BMKG |
| `get_cities_overview` | "Di mana hujan paling deras?" | – | Data model cuaca + Resmi BMKG |
| `get_rain_chance_tomorrow` | "Besok hujan deras di mana?" | – | Prediksi SIAGA NUSA (Model A) |
| `get_flood_risk` | "Daerah mana paling rawan banjir?" | `city` atau `all` | Prediksi SIAGA NUSA + Resmi BMKG |
| `get_river_conditions` | "Ciliwung lagi tinggi nggak?" | `city` (wajib) | Data model cuaca |
| `get_flood_reports` | "Ada laporan banjir minggu ini?" | `days` 1–365 | Laporan warga |
| `get_rain_history` | "Seminggu terakhir hujan terus?" | `city` (wajib), `days` 1–30 | Data model cuaca |
| `get_official_warnings` | "Ada peringatan BMKG?" | `city`, `kecamatan` | Resmi BMKG |
| `get_prediction_accuracy` | "Prediksinya bisa dipercaya?" | – | Prediksi SIAGA NUSA |
| `search_preparedness_guide` | "Apa yang disiapkan sebelum banjir?" | `query` (wajib) | Panduan resmi ([RAG](agen-rag.md)) |

Semua tool **hanya membaca**. Tidak ada tool untuk menulis data, mengirim pesan, atau menjalankan SQL bebas.

Tool data memanggil fungsi yang sama dengan endpoint dasbor, jadi angka di chat dan di dasbor selalu sama.

---

## 3. Apa yang membuat Gemini memilih tool tertentu

Ada tiga bahan yang dibaca Gemini setiap kali:

| Bahan | Contoh isinya | Letak |
|---|---|---|
| **Deskripsi tool** | `get_flood_risk`: "WAJIB dipakai untuk pertanyaan 'daerah mana paling rawan banjir' (termasuk besok)" | `DECLARATIONS` di `tools.py` |
| **Bentuk argumen** | `city` hanya boleh salah satu dari 8 slug kota | `DECLARATIONS` di `tools.py` |
| **System prompt** | "Untuk pertanyaan 'apa yang harus dilakukan', panggil `search_preparedness_guide`" | `SYSTEM_PROMPT` di `core.py` |

Mode function calling-nya `AUTO`: Gemini bebas memanggil satu tool, beberapa tool, atau tidak sama sekali. **Kalau agen salah memilih tool, yang pertama diperbaiki adalah deskripsi tool-nya**, bukan menambah aturan kata kunci.

### Contoh nyata

| Pertanyaan | Tool yang dipilih | Putaran |
|---|---|:-:|
| "Halo, kamu bisa bantu apa?" | Tidak ada, langsung menjawab | 1 |
| "Cuaca di Tokyo besok gimana?" | Tidak ada, menolak karena di luar 8 kota | 1 |
| "Daerah mana yang paling rawan banjir sekarang, dan kenapa?" | `get_flood_risk(all)` | 2 |
| "Jakarta berisiko banjir? Apa yang perlu saya siapkan?" | `get_flood_risk(jakarta)` + `search_preparedness_guide("tas siaga banjir persiapan sebelum banjir")` | 2 |

Baris terakhir menunjukkan kenapa ini disebut agen: satu kalimat berisi dua kebutuhan, dan Gemini memecahnya menjadi dua tool dalam satu putaran. Kata kunci pencarian panduannya juga disusun Gemini sendiri.

---

## 4. Satu pertanyaan, langkah demi langkah

Contoh: **"Jakarta berisiko banjir? Apa yang perlu saya siapkan?"** (8,8 detik, 7.249 token masuk, 297 token keluar)

1. **Penjaga input.** Panjang maksimal 500 karakter dan tidak cocok dengan pola prompt injection. Lolos.
2. **Putaran 1.** Gemini membalas dengan dua permintaan tool.
3. **Python menjalankan keduanya.** Argumen yang tidak dikenal dibuang, dan nama kota dinormalkan ("jogja" → `yogyakarta`). Hasilnya dikirim balik ke Gemini.
4. **Putaran 2.** Gemini tidak meminta tool lagi, lalu menulis jawaban dari kedua hasil itu.
5. **Pengaman keselamatan** memeriksa apakah ada hal penting yang hilang ([bagian 5](#5-pemeriksaan-setelah-jawaban-ditulis)).
6. **Validator** mencocokkan angka dan label dengan hasil tool.
7. **Dicatat di `agent_logs`**: pertanyaan, tool, argumen, durasi, token, dan hasil validator. Pengguna melihat langkah yang sama di "Lihat langkah agen".

### Bentuk hasil tool

Setiap hasil membawa `label` (asal informasi), waktu data, dan sering kali `untuk_warga`, yaitu kalimat siap pakai dalam bahasa sehari-hari.

Kalau gagal, tool tidak melempar error. Hasilnya tetap data yang bisa dibaca Gemini, lengkap dengan petunjuk:

```json
{
  "ok": false,
  "error": "Kota 'palembang' belum kami pantau",
  "hint": "Kota yang dipantau: Jakarta, Bogor, ... Sampaikan ke pengguna bahwa kota lain belum dicakup."
}
```

### Batas

| Batas | Nilai | Alasan |
|---|---|---|
| Putaran tool | 5, lalu wajib menjawab | Mencegah agen berputar tanpa henti |
| Waktu total | 30 detik, lalu wajib menjawab | Warga tidak menunggu terlalu lama |
| Satu panggilan Gemini | 12 detik | Model yang lambat cepat diganti cadangan |
| Ukuran hasil satu tool | 8.000 karakter | Menghemat token |
| Pertanyaan per IP | 10 per menit | Mencegah penyalahgunaan |
| Pertanyaan ber-LLM, semua pengguna | 300 per 24 jam | Menjaga kuota |

Lima nilai bisa diatur di [`pipeline/config.py`](../pipeline/config.py); ukuran hasil ada di `tools.py`.

---

## 5. Pemeriksaan setelah jawaban ditulis

Gemini bisa lalai walaupun sudah diberi instruksi. Karena itu, hal yang menyangkut keselamatan dijaga oleh kode biasa.

**Yang diperbaiki otomatis** (`_ensure_safety` di `core.py`):

| Kalau | Maka |
|---|---|
| Warga sedang kebanjiran, tetapi jawaban tidak menyebut listrik **dan** tempat tinggi | Jawaban diganti langkah inti BNPB |
| Hasil tool berisi peringatan BMKG yang masih berlaku, tetapi tidak disampaikan | Peringatan ditambahkan di awal jawaban |

Peringatan BMKG ditempelkan ke hasil `get_weather_forecast`, `get_cities_overview`, dan `get_flood_risk`, jadi tetap terbawa walau Gemini tidak memanggil `get_official_warnings`.

**Yang hanya ditandai** (`check_answer` di [`guard.py`](../api/agent/guard.py)). Jawabannya tetap tampil, disertai catatan:

| Pemeriksaan | Contoh yang ditandai |
|---|---|
| Angka harus ada di hasil tool atau di pertanyaan | "87 mm" padahal tidak ada di hasil mana pun |
| Status Waspada/Siaga/Awas harus disertai konteks lembaga resmi | "status Siaga" tanpa menyebut BMKG atau BPBD |
| Label sumber harus berasal dari tool yang berhasil dipanggil | Pada contoh "paling rawan banjir", Gemini menulis `[Panduan resmi]` tanpa memanggil tool panduan. Validator menandainya |

---

## 6. Kalau Gemini tidak tersedia: mode hemat

Model dicoba berurutan: `gemini-3.8-flash` → `gemini-3.6-flash` → `gemini-3.5-flash-lite`. Model yang habis kuota (429) diistirahatkan 60 detik, dan yang sedang ramai (503 atau timeout) 20 detik.

Kalau semuanya gagal, [`fallback.py`](../api/agent/fallback.py) mengambil alih tanpa LLM:

| | Jalur Gemini | Mode hemat |
|---|---|---|
| Memilih tool | Gemini, dari makna pertanyaan | Kata kunci (regex) |
| Menjalankan tool | `tools.execute` | `tools.execute`, sama persis |
| Menyusun jawaban | Gemini | Template dari [`plain.py`](../api/agent/plain.py) |
| Pertanyaan majemuk | Bisa beberapa tool | Umumnya satu maksud saja |

Datanya sama, hanya jawabannya lebih kaku. Pengguna diberi tahu di baris pertama bahwa jawaban disusun otomatis.

---

## 7. Keterbatasan

**Pilihan tool bisa kurang lengkap.** Contoh nyata, 16 Desember 2026, dijawab oleh `gemini-3.5-flash-lite` karena dua model lain habis kuota:

> **Tanya:** "Besok Bogor hujan lebat nggak?"<br>
> **Tool yang dipanggil:** `get_weather_forecast(bogor)`, `get_official_warnings(bogor)`<br>
> **Jawaban:** "Besok di Bogor diperkirakan tidak ada hujan lebat, yang ada hanya hujan ringan…"

`get_rain_chance_tomorrow` tidak dipanggil. Padahal saat itu Model A memberi Bogor peluang **45% (kelas Tinggi)** untuk hujan sedang sampai lebat, tertinggi dari 8 kota. Warga jadi hanya mendengar satu sisi. Validator tidak menangkapnya, karena semua angka di jawaban memang benar.

Pada "Aman nggak saya ke Bogor besok?", agen memanggil ketiga tool itu. Jadi perilakunya tidak konsisten. Kemungkinan perbaikan, **belum dikerjakan**:

- menulis di deskripsi `get_rain_chance_tomorrow` bahwa tool itu wajib untuk semua pertanyaan hujan besok, termasuk satu kota; atau
- menempelkan peluang Model A ke hasil `get_weather_forecast`, seperti yang sudah dilakukan untuk peringatan BMKG.

**Label yang salah ketik lolos dari validator.** Pada jawaban yang sama, Gemini menulis `[Resmi BMGK]`. Validator hanya mengenali ejaan yang tepat, sehingga label itu tidak diperiksa.

**Hasil tool tidak diingat antargiliran.** Riwayat percakapan hanya berisi teks, jadi pertanyaan lanjutan yang butuh angka harus memanggil tool lagi.

---

## 8. Pertanyaan juri yang mungkin muncul

**"Apa bedanya dengan chatbot RAG biasa?"**
Chatbot RAG selalu mencari dokumen dulu, lalu menjawab. Di sini pencarian dokumen hanya satu dari 10 tool. Sapaan dijawab tanpa tool, pertanyaan cuaca mengambil data, dan pertanyaan panduan baru mencari dokumen.

**"Kenapa tidak pakai LangChain?"**
Alurnya hanya satu perulangan. Dengan menulisnya sendiri, setiap langkah bisa dicatat, dibatasi, dan ditampilkan ke pengguna.

**"Bagaimana kalau Gemini meminta tool yang tidak ada?"**
`execute` hanya menjalankan tool yang terdaftar. Selain itu hasilnya `ok: false`, dan percakapan tetap berjalan.

**"Bagaimana menambah tool baru?"**
Tulis fungsinya di `tools.py`, tambahkan deskripsi ke `DECLARATIONS`, dan daftarkan di `REGISTRY`. Test `test_every_declaration_has_an_implementation` memastikan keduanya cocok. Tambahkan juga kata kuncinya di `fallback.py` supaya mode hemat mengenalnya.
