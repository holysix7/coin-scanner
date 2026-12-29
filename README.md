# Coin Scanner

Cari coin yang lagi menarik dipantau di Binance. Cukup Python 3, tanpa API key dan tanpa install apa pun.

```sh
python3 scan.py spot
python3 scan.py futures
python3 scan.py futures --interval 4h --top 10 --bias naik
python3 scan.py spot --watch 15      # scan ulang tiap 15 menit
python3 scan.py futures --json       # tampilkan JSON di terminal
python3 scan.py --help               # semua opsi
```

Setiap scan otomatis disimpan ke `export/trade/spot.json` atau `export/trade/futures.json`.
Scan ulang menimpa file market yang sama. Isinya sama dengan coin yang ditampilkan
(ikut `--top`, `--bias`, dll), ditambah waktu scan dan interval. Kalau scan gagal, file lama tetap ada.

## Cari coin yang berpotensi naik

```sh
python3 scan.py spot --top 500   # simpan semua coin yang discan, bukan cuma 15 teratas
python3 potensi.py spot          # nilai export/trade/spot.json (tanpa argumen: spot dan futures)
python3 potensi.py --detail      # tampilkan juga coin yang dicoret dan alasannya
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

Test: `python3 -m unittest`
