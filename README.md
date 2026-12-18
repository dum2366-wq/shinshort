# shinshort

Aplikasi web **mobile-first** untuk mengubah hasil skrip `anime-short-recap` menjadi video pendek portrait 9:16 (YouTube Shorts / TikTok / Reels) secara otomatis menggunakan `FastAPI`, `edge-tts`, dan `FFmpeg`.

Dirancang khusus agar ringan, stabil, dan nyaman dijalankan headless di **proot-distro Ubuntu ARM64** (misalnya pada Sony Xperia XZ3 RAM 8 GB di dalam `tmux`) lalu diakses dari browser HP lain melalui Wi-Fi lokal atau Tailscale.

## Fitur Utama
- **Parser `anime-short-recap`**: Mendukung Bagian B (`B1:`), Bagian C (tabel Markdown ber-pipe maupun teks copy-paste tanpa pipe), serta Bagian D (`H1:`/`H2:`). Otomatis membersihkan karakter tak terlihat (`\u200b`) dan menormalkan en-dash (`–`).
- **Editor Beat Mobile-First**: Tombol sentuh minimal `44px`, preview frame (`start`/`mid`/`end`) dengan overlay **Safe Zone** Shorts/TikTok, duplikat/split beat, geser urutan, serta pengaturan framing per beat.
- **Hybrid Portrait 9:16 & Auto-Track**: Preset `blur_fit`, `blur_zoom`, `smart_track`, `crop_center`, `crop_track` dengan tracker gerak/tepi ringan OpenCV (graceful fallback ke `0.0` jika OpenCV tidak tersedia).
- **TTS & Auto-Sync**: Menggunakan `edge-tts` (`id-ID-ArdiNeural` / `id-ID-GadisNeural`) dengan `WordBoundary` + fallback proporsional, serta auto-sync klip video (trim / slow-motion aman `>= 0.8x` / `tpad` freeze frame).
- **Subtitle `.ass` Dinamis & Hook**: Highlight kata aktif warna kuning, posisi zona aman bawah, dan hook headline 3 detik pertama.
- **Render 2 Mode**: `Draft` (`540x960`, `ultrafast`) untuk cek cepat dan `Final` (`1080x1920`, `veryfast`, `+faststart`) untuk upload.

## Instalasi di `proot-distro` Ubuntu (Sony Xperia XZ3)

1. Masuk ke `proot-distro` Ubuntu dan clone/salin folder `shinshort`:
   ```bash
   cd ~/shinshort
   chmod +x install_ubuntu.sh run.sh
   ./install_ubuntu.sh
   ```
2. Jika ingin langsung membaca folder Download Android dari dalam `proot-distro`, jalankan `proot-distro` dengan bind mount:
   ```bash
   proot-distro login ubuntu --bind /sdcard/Download:/mnt/downloads
   ```
   `shinshort` otomatis mendeteksi `/mnt/downloads`, `/sdcard/Download`, `/root/storage/downloads`, atau `./inputs`.

## Menjalankan di `tmux` & Akses via Tailscale

1. Buat sesi `tmux` agar server tetap hidup saat layar HP mati:
   ```bash
   tmux new -s shinshort
   ./run.sh
   ```
   Tekan `Ctrl+B` lalu `D` untuk detach dari `tmux`.
2. Buka browser di HP lain (atau HP yang sama) dan akses alamat Tailscale atau IP Wi-Fi lokal yang tampil di terminal, misalnya `http://100.x.y.z:8080`.
3. Di Chrome Android, pilih **Tambahkan ke Layar Utama (Add to Home Screen)** agar tampil seperti aplikasi native (PWA).

## Troubleshooting Singkat
- **OpenCV gagal install di ARM64**: Tidak masalah, `shinshort` tetap berjalan dengan fallback `offset_x = 0.0`.
- **Render gagal / kehabisan RAM**: Pastikan hanya menjalankan 1 render dalam satu waktu (sudah dikunci otomatis) dan gunakan tombol **Bersihkan Cache Klip** setelah selesai export.
