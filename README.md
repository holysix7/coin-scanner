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

Coin lolos kalau candle terakhir yang sudah close memenuhi dua syarat:

- Breakout: close di atas high 55 candle sebelumnya.
- Tren naik: close dan EMA 50 di atas EMA 200 (butuh riwayat lebih dari 200 candle).

Kolom CATATAN (volume, RSI tinggi, funding) cuma info, tidak menentukan lolos atau tidak.
Aturan ini dipilih untuk timeframe 1d. Candle 1d Binance close jam 07:00 WIB, jadi scan setelah itu.

Hasilnya disimpan ke `export/potensi/spot.json` / `export/potensi/futures.json` (ditimpa tiap dijalankan),
isinya entry, stop loss, dan take profit per coin. Harga dibulatkan ke tick size Binance.

- Entry = harga saat scan.
- Stop loss = entry - 2 x ATR (rata-rata range 14 candle). Ubah dengan `--sl-atr`.
- Take profit = 2 x jarak stop loss. Ubah dengan `--rr`.
- Di uji historis, posisi yang belum kena SL/TP ditutup setelah 60 candle.

Uji historisnya positif tapi belum cukup kuat untuk disebut terbukti, dan futures belum diuji.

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
Error dikembalikan sebagai `{"error": "..."}`. Tidak ada login, jadi server cuma bisa diakses dari komputer ini.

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
