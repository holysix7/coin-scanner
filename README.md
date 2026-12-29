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

Setiap scan otomatis disimpan ke `spot.json` atau `futures.json` di folder ini.
Scan ulang menimpa file market yang sama. Isinya sama dengan coin yang ditampilkan
(ikut `--top`, `--bias`, dll), ditambah waktu scan dan interval. Kalau scan gagal, file lama tetap ada.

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
