# Chronicle Notes

Notepad minimalis untuk penulis: **tab file + sub-tab**, tanpa akun, tanpa internet, tanpa instalasi library tambahan.

*English: a minimal, fully offline Windows notepad with file tabs and sub-tabs inside a single plain `.txt` file, built with Python's tkinter. No external dependencies.*

<!-- Ganti dengan tangkapan layar kamu (pakai teks contoh, jangan tulisan pribadi):
![Chronicle Notes](docs/screenshot.png)
-->

## Kenapa dibuat

Notepad bawaan Windows tidak punya sub-tab, dan tab lama selalu muncul lagi saat dibuka. Chronicle Notes dibuat supaya satu file tulisan bisa berisi banyak bagian (bab, karakter, catatan dunia, dan seterusnya) dan **kamu yang menentukan tab mana yang terbuka saat aplikasi dimulai**.

## Fitur

**Tab & Sub-Tab**
- Tab File `.txt` di baris atas, Sub-Tab di dalam tiap file. Semuanya tetap satu file `.txt` biasa.
- **Pin Tab Startup**: file yang di-pin otomatis terbuka saat aplikasi dijalankan.
- Pin Sub-Tab favorit (selalu paling kiri), duplikat, geser, rename, export sub-tab ke `.txt`.
- Sesi Terakhir (bisa dimatikan atau dibatasi 0-10 tab), File Terbaru, drag-and-drop file `.txt`, jendela baru.
- **Split View**: dua Sub-Tab berdampingan. Lebar panel bisa digeser dengan menarik garis pemisah (klik dua kali untuk kembali 50:50).

**Menulis**
- Stabilo (highlight), checklist `[ ]` / `[x]`, list bullet dan bernomor, judul `#`, garis pemisah adegan.
- Outline untuk lompat antar judul, Quick Stats (kata, karakter, baris), sisip tanggal/waktu.
- Cari & Ganti, **cari lintas tab**, filter tab.
- Zoom dengan Ctrl + scroll, dialog font, Auto Word Wrap, Smart Pair untuk tanda kurung.
- 3 tema: Gelap, Terang, Obsidian. Opsi "Selalu di Atas".

**Keamanan tulisan**
- **Cadangan versi otomatis**: sebelum file ditimpa, versi lamanya disalin ke folder tersembunyi (10 versi terakhir per file). Tidak ada file `.bak` di folder tulisanmu. Pulihkan lewat **File → Pulihkan Versi Sebelumnya...**
- Auto-Save opsional (tiap 25 detik) dan auto-recovery draft kalau aplikasi tertutup mendadak.
- Penyimpanan atomik (tulis ke file sementara dulu, baru diganti).

## Cara menjalankan

Syarat: **Python 3.8 atau lebih baru** (di Windows, centang *tcl/tk* saat instalasi, biasanya sudah otomatis).

```bash
python chronicle_notes.py
```

Bisa juga membuka file langsung:

```bash
python chronicle_notes.py "D:\Tulisan\Kronik.txt"
```

### Membuat `.exe`

Klik dua kali `build_exe.bat` (PyInstaller dipasang otomatis kalau belum ada).

Hasilnya ada di `dist\ChronicleNotes.exe`. Kalau kamu punya `app_icon.ico` di folder yang sama, ikonnya ikut dipakai.

> **Catatan antivirus:** `.exe` buatan PyInstaller kadang ditandai mencurigakan oleh Windows Defender atau antivirus lain (false positive). Kode sumbernya terbuka di repositori ini; kamu bisa menjalankannya langsung dengan Python atau membuat `.exe` sendiri.

## Format file

Satu file `.txt` biasa. Tiap Sub-Tab diawali penanda:

```
---SUB: Nama Sub-Tab---
isi tulisan di sini
---SUB: Sub-Tab Berikutnya---
isi tulisan berikutnya
```

- File `.txt` polos tanpa penanda dibuka sebagai satu Sub-Tab bernama "Catatan".
- Format lama `===TAB: Nama===` tetap terbaca.
- Nama sub-tab tidak boleh mengandung `===` atau `---`.

## Di mana data aplikasi disimpan

Semua di folder user Windows (`C:\Users\<nama>\`), tersembunyi di balik titik:

| Isi | Lokasi |
|---|---|
| Setting (tema, font, tab pin, sesi terakhir) | `.chroniclenotes_settings.json` |
| Stabilo | `.chroniclenotes_highlights.json` |
| Draft recovery | `.chroniclenotes_recovery\` |
| Cadangan versi | `.chroniclenotes_backups\` |

Stabilo **tidak** disimpan di dalam `.txt` supaya file tetap polos dan bisa dibuka di aplikasi lain. Kalau memindahkan file ke komputer lain, salin juga file stabilo dan folder cadangan kalau ingin ikut terbawa.

## Shortcut

| Aksi | Shortcut |
|---|---|
| File baru / Buka / Simpan / Simpan Sebagai | `Ctrl+N` / `Ctrl+O` / `Ctrl+S` / `Ctrl+Shift+S` |
| Tutup tab file / Keluar | `Ctrl+W` / `Ctrl+Q` |
| Sub-Tab baru | `Ctrl+T` |
| Rename tab file | `F2` |
| Lompat ke tab file ke-1..9 | `Ctrl+1` .. `Ctrl+9` |
| Lompat ke sub-tab ke-1..9 | `Alt+1` .. `Alt+9` |
| Sub-tab kiri / kanan | `Alt+←` / `Alt+→` |
| Pindah antar tab file | `Ctrl+Tab` / `Ctrl+Shift+Tab` |
| Cari / filter tab | `Ctrl+K` |
| Cari & Ganti | `Ctrl+H` atau `Ctrl+F` |
| Cari lintas tab | `Ctrl+Shift+F` |
| Undo / Redo | `Ctrl+Z` / `Ctrl+Y` (atau `Ctrl+Shift+Z`) |
| Stabilo / Hapus stabilo | `Ctrl+Alt+H` / `Ctrl+Alt+X` |
| Checklist | `Ctrl+Alt+C` |
| List bullet / bernomor | `Ctrl+Shift+L` / `Ctrl+Shift+O` |
| Judul `#` | `Ctrl+Alt+J` |
| Outline | `Ctrl+Alt+O` |
| Quick Stats | `Ctrl+Alt+I` |
| Sisip tanggal/waktu | `F5` |
| Sisip garis pemisah | `Ctrl+Alt+G` |
| Split View | `Ctrl+Alt+S` |
| Dialog font | `Ctrl+Alt+F` |
| Perbesar / perkecil font | `Ctrl+=` / `Ctrl+-` |
| Ganti tema (Gelap → Terang → Obsidian) | `Ctrl+Alt+T` |
| Selalu di atas | `Ctrl+Alt+P` |

## Catatan

- Dirancang dan diuji untuk **Windows**. Beberapa fitur (drag-and-drop dari Explorer, ikon taskbar) khusus Windows; di sistem lain aplikasi mungkin jalan tapi belum diuji.
- Berbasis tkinter, satu file Python, tidak ada library pihak ketiga.
- Belum ada tes otomatis. Laporkan bug lewat Issues, sertakan langkah untuk mengulanginya.
- Dibuat menggunakan beberapa AI, dibuild oleh gemini, icon di desain chat gpt dan dicek lalu disempurnakan Claude.

## Lisensi

[MIT](LICENSE)
