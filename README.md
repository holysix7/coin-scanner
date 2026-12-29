# Coin Scanner

Cari coin yang lagi menarik dipantau di Binance. Cukup Python 3, tanpa API key dan tanpa install apa pun.

```sh
python3 script/scan.py spot
python3 script/scan.py futures
python3 script/scan.py futures --interval 4h --top 10 --bias naik
python3 script/scan.py spot --watch 15      # scan ulang tiap 15 menit
python3 script/scan.py futures --json       # tampilkan JSON di terminal
python3 script/scan.py --help               # semua opsi
```

Setiap scan otomatis disimpan ke `export/trade/spot.json` atau `export/trade/futures.json`.
Scan ulang menimpa file market yang sama. Isinya sama dengan coin yang ditampilkan
(ikut `--top`, `--bias`, dll), ditambah waktu scan dan interval. Kalau scan gagal, file lama tetap ada.

## Cari coin yang berpotensi naik

```sh
python3 script/scan.py spot --top 500   # simpan semua coin yang discan, bukan cuma 15 teratas
python3 script/potensi.py spot          # nilai export/trade/spot.json (tanpa argumen: spot dan futures)
python3 script/potensi.py --detail      # tampilkan juga coin yang dicoret dan alasannya
```

Yang dinilai adalah candle terakhir yang sudah close:

| Posisi | Market | Syarat |
|---|---|---|
| Beli / long | spot, futures | Close di atas high 55 candle sebelumnya, dan tren naik (close dan EMA 50 di atas EMA 200) |
| Short | futures saja | Close di bawah low 55 candle sebelumnya, dan tren turun (close dan EMA 50 di bawah EMA 200) |

Butuh riwayat lebih dari 200 candle. Posisinya ada di field `side` (`long` atau `short`), alasannya di `reason`.
Kolom CATATAN (volume, RSI, funding) cuma info, tidak menentukan lolos atau tidak.
Aturan ini dipilih untuk timeframe 1d. Candle 1d Binance close jam 07:00 WIB, jadi scan setelah itu.

Hasilnya disimpan ke `export/potensi/spot.json` / `export/potensi/futures.json` (ditimpa tiap dijalankan),
isinya entry, stop loss, dan take profit per coin. Harga dibulatkan ke tick size Binance.

- Entry = harga saat scan.
- Stop loss = 2 x ATR (rata-rata range 14 candle) dari entry. Ubah dengan `--sl-atr`.
  Untuk long di bawah entry, untuk short di atas entry.
- Take profit = 2 x jarak stop loss, ke arah sebaliknya. Ubah dengan `--rr`.
- Di uji historis, posisi yang belum kena SL/TP ditutup setelah 60 candle.

Hasil uji historis 1d (rata-rata per trade dalam kelipatan risiko, sudah dipotong biaya, dan funding untuk futures):

| Posisi | Sampai pertengahan 2025 | Setelahnya |
|---|---|---|
| Spot beli | +0,25 | +0,18 |
| Futures long | +0,13 | +0,05 |
| Futures short | -0,24 | +0,03 |

Belum ada yang cukup kuat untuk disebut terbukti, dan short belum menguntungkan. Coin yang diuji adalah yang ramai
sekarang, jadi coin yang sudah mati tidak ikut terhitung.

## UI

```sh
python3 script/server.py              # lalu buka http://127.0.0.1:8000
```

Pilih Spot atau Futures, lalu klik tombol scan. Sekali klik menjalankan scan dan potensi sekaligus.
Halaman Potensi menampilkan entry, stop loss, dan take profit; halaman Trade menampilkan semua coin yang discan.

## Pengaturan (.env)

```sh
cp .env.example .env
```

Isi `.env` jadi nilai bawaan semua command, server, dan UI. Penjelasan tiap baris ada di `.env.example`.
Opsi di command dan environment variable tetap menang atas `.env`. Restart server setelah mengubahnya.

## Deploy ke Vercel

Yang berbeda dari versi di komputer sendiri:

- File di Vercel tidak bertahan, jadi hasil scan terakhir disimpan di browser masing-masing perangkat.
  `GET /trade/...` dan `GET /potensi/...` tidak bisa diandalkan di sana.
- Situsnya bisa dibuka siapa saja, jadi wajib pakai password. Tanpa `APP_PASSWORD`, server menolak jalan.
- `--watch` dan `PORT` tidak dipakai, dan `EXPORT_DIR` diabaikan.

Langkahnya:

1. Commit dan push project ini ke GitHub. File `.env` memang tidak ikut.
2. Buka <https://vercel.com/new>, login dengan GitHub, lalu import repo `coin-scanner`.
3. Di halaman konfigurasi, pilih Framework Preset **Other**. Build Command dan Output Directory biarkan bawaannya.
4. Buka **Environment Variables**, tambahkan `APP_PASSWORD` dengan password yang panjang dan acak.
   Variabel lain dari `.env.example` cuma perlu ditambahkan kalau nilainya mau diubah.
5. Klik **Deploy**, lalu buka alamat yang diberikan. Browser akan minta login: username bebas, password dari langkah 4.
6. Klik tombol scan di Spot dan Futures untuk memastikan Binance bisa diakses dari sana.

Setelah itu, setiap push ke branch `main` otomatis di-deploy. Kalau mengubah Environment Variables,
buka **Deployments** lalu pilih **Redeploy** supaya nilainya dipakai.

Kalau ada masalah:

| Gejala | Yang dicek |
|---|---|
| "isi APP_PASSWORD di Environment Variables" | Tambahkan variabelnya, lalu redeploy |
| "Binance HTTP 451" atau 403 | Binance menolak lokasi servernya. `vercel.json` memakai Singapura (`sin1`); coba region lain di `regions`. Khusus spot, bisa juga isi `BINANCE_SPOT_URL=https://data-api.binance.vision/api/v3` |
| "kena rate limit Binance" | Alamat IP Vercel dipakai bersama. Tunggu beberapa menit atau kecilkan `SCAN_UNIVERSE` |
| Scan berhenti karena timeout | Batasnya 60 detik. Naikkan `maxDuration` di `vercel.json` atau kecilkan `SCAN_UNIVERSE` |

## Endpoint HTTP

```sh
curl -X POST 'http://127.0.0.1:8000/trade/spot?top=500'
curl -X POST 'http://127.0.0.1:8000/potensi/spot'
curl 'http://127.0.0.1:8000/potensi/spot'
```

| Endpoint | Fungsi |
|---|---|
| `GET /` | UI |
| `GET /api` | Daftar endpoint, parameter, dan nilai bawaan |
| `POST /trade/{spot,futures}` | Jalankan `scan.py`, simpan, kembalikan hasilnya |
| `GET /trade/{spot,futures}` | Hasil scan terakhir |
| `POST /potensi/{spot,futures}` | Jalankan `potensi.py` dari scan terakhir, simpan, kembalikan hasilnya |
| `GET /potensi/{spot,futures}` | Hasil potensi terakhir |

Parameter ditulis di query string dan sama dengan opsi command-nya: `interval`, `top`, `universe`,
`min-volume`, `min-score`, `bias`, `quote` untuk `/trade`; `sl-atr` dan `rr` untuk `/potensi`.
Error dikembalikan sebagai `{"error": "..."}`. Server cuma bisa diakses dari komputer ini.
Kalau `APP_PASSWORD` diisi, tambahkan `-u x:PASSWORD` di `curl`.

## Arti kolom

| Kolom | Arti |
|---|---|
| SKOR | 0-100, seberapa tidak biasa pergerakannya. Bukan sinyal beli/jual. |
| ARAH | Condong naik/turun dari breakout dan susunan EMA 20/50 |
| RVOL | Volume candle terakhir dibanding rata-rata 20 candle sebelumnya |
| FUNDING/8H | Disamakan ke per 8 jam. Positif = long bayar short |
| OI 24H | Perubahan open interest (jumlah kontrak) 24 jam |

Sinyal `squeeze` artinya volatilitas lagi sempit banget dibanding 100 candle terakhir.
Indikator dihitung dari candle yang sudah close, jadi sinyal tidak berubah di tengah candle.

Bobot skor: volume 30, breakout 25, candle kuat 20, squeeze 15, RSI ekstrem 10.
Futures ditambah OI 20 dan funding 10, lalu dinormalkan lagi ke 100.

Test: `python3 -m unittest discover script`
