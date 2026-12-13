<div align="center">
  <h1>Zed-i18n</h1>
  <p><strong>Terjemahkan antarmuka editor Zed ke bahasa Anda dengan mudah.</strong></p>

  [![Zed v1.32.0](https://img.shields.io/badge/Zed-v1.32.0-blue?logo=zedindustries&logoColor=white)](https://github.com/zed-industries/zed/releases/tag/v1.32.0)
  [![Python ≥3.12](https://img.shields.io/badge/Python-≥3.12-3776AB?logo=python&logoColor=white)](https://www.python.org/)
  [![Source: MIT](https://img.shields.io/badge/Source-MIT-brightgreen)](../../LICENSE-MIT)
  [![Release: GPL-3.0](https://img.shields.io/badge/Release-GPL--3.0-orange)](../../LICENSE)
  <br>
  [![Release build](https://github.com/LI-NA/zed-i18n/actions/workflows/i18n-release.yml/badge.svg)](https://github.com/LI-NA/zed-i18n/actions/workflows/i18n-release.yml)
  [![Latest release](https://img.shields.io/github/v/release/LI-NA/zed-i18n?include_prereleases&label=latest)](https://github.com/LI-NA/zed-i18n/releases/latest)
  [![Downloads](https://img.shields.io/github/downloads/LI-NA/zed-i18n/total)](https://github.com/LI-NA/zed-i18n/releases)

  <p>
    <a href="cs-CZ.md">Čeština</a> ·
    <a href="de-DE.md">Deutsch</a> ·
    <a href="../../README.md">English</a> ·
    <a href="es-ES.md">Español</a> ·
    <a href="fr-FR.md">Français</a> ·
    Bahasa Indonesia ·
    <a href="it-IT.md">Italiano</a> ·
    <a href="ja-JP.md">日本語</a> ·
    <a href="ko-KR.md">한국어</a> ·
    <a href="pl-PL.md">Polski</a> ·
    <a href="pt-BR.md">Português</a> ·
    <a href="ru-RU.md">Русский</a> ·
    <a href="tr-TR.md">Türkçe</a> ·
    <a href="zh-CN.md">简体中文</a> ·
    <a href="zh-TW.md">繁體中文</a>
  </p>
</div>

## Tentang Proyek

Zed-i18n mengekstrak teks antarmuka (UI) dari versi rilis editor [Zed](https://zed.dev), lalu menerapkan terjemahannya untuk menghasilkan build multibahasa.

> Zed-i18n adalah proyek komunitas independen. Proyek ini tidak berafiliasi dengan Zed Industries serta tidak disponsori, didukung, atau disertifikasi secara resmi oleh Zed Industries.

## Bahasa yang Didukung

Direktori `translations/` saat ini berisi terjemahan untuk 14 bahasa. Semua terjemahan dibuat dengan AI. Kami menyambut kontribusi dari penutur asli setiap bahasa.

cs-CZ · de-DE · es-ES · fr-FR · id-ID · it-IT · ja-JP · ko-KR · pl-PL · pt-BR · ru-RU · tr-TR · zh-CN · zh-TW

## Unduhan

Anda dapat mengunduh build terbaru dari tabel di bawah ini atau dari halaman [Releases](https://github.com/LI-NA/zed-i18n/releases).

> [!IMPORTANT]
> Sejak versi `v1.15.0-i18n.2`, semua bahasa digabungkan dalam satu build. Saat pertama kali dijalankan, Zed menggunakan bahasa sistem. Untuk menggunakan bahasa Indonesia, pilih `Bahasa Indonesia (id-ID)` di pengaturan `Display Language` (Bahasa Tampilan) atau atur `"ui_locale": "id-ID"` di `settings.json`. Build lama untuk bahasa tertentu akan beralih ke build multibahasa melalui pembaruan otomatis, sehingga Anda dapat memilih kembali bahasa yang diinginkan di pengaturan jika perlu. Jika Anda menginstal melalui Scoop, manifest lama untuk masing-masing bahasa (seperti `zed-i18n-ko-KR`) tetap berfungsi, tetapi kini semuanya menginstal build yang sama.

| Platform | aarch64 (arm64) | x86_64 (x64) |
| --- | --- | --- |
| Linux | [tar.gz](https://github.com/LI-NA/zed-i18n/releases/latest/download/zed-i18n-linux-aarch64.tar.gz) / [deb](https://github.com/LI-NA/zed-i18n/releases/latest/download/zed-i18n-linux-aarch64.deb) | [tar.gz](https://github.com/LI-NA/zed-i18n/releases/latest/download/zed-i18n-linux-x86_64.tar.gz) / [deb](https://github.com/LI-NA/zed-i18n/releases/latest/download/zed-i18n-linux-x86_64.deb) |
| macOS | [dmg](https://github.com/LI-NA/zed-i18n/releases/latest/download/Zed-i18n-macos-aarch64.dmg) | [dmg](https://github.com/LI-NA/zed-i18n/releases/latest/download/Zed-i18n-macos-x86_64.dmg) |
| Windows | [exe](https://github.com/LI-NA/zed-i18n/releases/latest/download/Zed-i18n-windows-aarch64.exe) / [zip](https://github.com/LI-NA/zed-i18n/releases/latest/download/Zed-i18n-windows-aarch64.zip) | [exe](https://github.com/LI-NA/zed-i18n/releases/latest/download/Zed-i18n-windows-x86_64.exe) / [zip](https://github.com/LI-NA/zed-i18n/releases/latest/download/Zed-i18n-windows-x86_64.zip) |

Untuk mengetahui proses pembuatan build terbaru, lihat [Build Rilis](#build-rilis). Jika ingin melakukan build sendiri, ikuti panduan [Build Manual](#build-manual).

### Kepercayaan Build

- File biner yang didistribusikan saat ini belum memiliki code signing (penandatanganan kode). Windows atau macOS mungkin menampilkan peringatan keamanan.
- Semua rilis dibuat melalui `.github/workflows/i18n-release.yml`. Anda dapat memeriksa log setiap build di tab [Actions](https://github.com/LI-NA/zed-i18n/actions).
- Nilai SHA pada `zed_commit` di `config/project.toml` menentukan commit Zed yang digunakan untuk build. Anda dapat memeriksa kode sumbernya di commit tersebut.

Gunakan hanya build dari sumber tepercaya. Jika memungkinkan, bangun sendiri dari kode sumber untuk mengurangi risiko keamanan.

### Jika Aplikasi Tidak Dapat Dibuka di macOS

Lakukan langkah ini hanya jika Anda memercayai file yang diunduh. Klik kanan aplikasi di Finder, lalu pilih `Buka`. Anda juga dapat menghapus atribut karantina melalui Terminal dengan menjalankan `xattr -dr com.apple.quarantine /path/to/Zed\ i18n.app`. Sesuaikan jalur dalam perintah tersebut dengan lokasi aplikasi Anda.

## Instalasi dengan Pengelola Paket

Di macOS dan Linux, Anda dapat menginstal Zed-i18n melalui Homebrew Cask.

```bash
brew trust LI-NA/zed-i18n
brew tap LI-NA/zed-i18n
brew install --cask zed-i18n
```

Di Linux, versi yang diinstal melalui Homebrew tidak mendukung pembaruan otomatis bawaan Zed. Gunakan `brew upgrade --cask zed-i18n` untuk memperbaruinya. Karena Homebrew tidak menambahkan entri ke menu aplikasi secara otomatis, jalankan `zed-i18n` dari terminal.

Di Windows, tambahkan bucket Scoop terlebih dahulu, lalu instal Zed-i18n.

```powershell
scoop bucket add zed-i18n https://github.com/LI-NA/scoop-zed-i18n
scoop install zed-i18n/zed-i18n
```

Versi yang diinstal melalui Scoop tidak mendukung pembaruan otomatis bawaan Zed. Gunakan `scoop update` untuk memperbaruinya.

## Menyiapkan Lingkungan Pengembangan

Anda memerlukan Python 3.12 atau yang lebih baru dan [`uv`](https://docs.astral.sh/uv/).

```powershell
uv sync
```

Jalankan semua perintah dengan format `uv run zed-i18n <command>`.

## Penggunaan

Tentukan versi target Zed di `config/project.toml`. Perintah `fetch-zed` menyiapkan dua checkout kode sumber Zed: satu checkout untuk menerapkan terjemahan dan melakukan build, serta satu clean checkout (salinan bersih) untuk mengekstrak dan meninjau string UI.

Untuk melakukan build dari fork Zed, ubah `zed_repository` ke URL repositori fork tersebut. Isi `zed_ref` dengan nama branch atau tag yang ingin Anda gunakan, lalu sesuaikan `zed_commit` dengan SHA commit di fork tersebut.

```powershell
uv run zed-i18n fetch-zed
uv run zed-i18n extract --zed-root .cache/zed/<version>-clean-extract
# Hanya saat memperbarui versi Zed
uv run zed-i18n generate-version-diff
uv run zed-i18n audit-candidates --zed-root .cache/zed/<version>-clean-extract
uv run zed-i18n prepare-translation --language id-ID --zed-root .cache/zed/<version>-clean-extract
uv run zed-i18n merge-translation --language id-ID
uv run zed-i18n validate --language id-ID
uv run zed-i18n apply --language id-ID
```

Perintah `extract` memindai kode sumber Rust Zed untuk mencari kandidat string UI dan mencatatnya di `catalog/en-US.json` serta `manifest/ui-strings.json`. Hasil terjemahan disimpan di `translations/<language>.json`.

Saat Anda memperbarui versi Zed, `generate-version-diff` mencatat perubahan kunci dari versi sebelumnya dalam file `key-changes.json` di bawah `reports/version-diff/`. Perintah `prepare-translation` otomatis membaca laporan tersebut dan menyertakan terjemahan lama dari kunci yang serupa sebagai referensi dalam batch. Anda tetap dapat membuat batch tanpa laporan ini.

String yang baru ditemukan mendapat status `needs_review` di `manifest/ui-strings.json`. Ubah statusnya menjadi `accepted` hanya jika string tersebut benar-benar ditampilkan di antarmuka, lalu terjemahkan.

## Penerjemahan dengan AI

Ikuti panduan di `prompts/commands/translation-start.md` untuk menerjemahkan dengan AI. Gunakan `prompts/commands/translation-review.md` untuk membandingkan dan menggabungkan hasil dari beberapa model.

Jika Anda hanya ingin menerjemahkan kunci baru tanpa mengubah terjemahan yang ada, gunakan panduan dengan akhiran `new-keys` pada nama filenya.

Untuk menyertakan terjemahan VS Code sebagai referensi, siapkan kedua repositori berikut sebelum menjalankan `prepare-translation`. Anda tetap dapat membuat batch tanpa kedua repositori ini.

```powershell
git clone https://github.com/microsoft/vscode-loc .cache/vscode-loc
git clone https://github.com/microsoft/vscode .cache/vscode-upstream
```

Untuk menambahkan bahasa baru, ikuti langkah-langkah berikut.

1. Tulis panduan gaya di `prompts/translation/<language>.md` dan susun glosarium terkurasi di `prompts/translation/glossary/<lang>.md`.
2. Buat batch terjemahan dengan `prepare-translation`.
3. Gabungkan file JSON yang dihasilkan AI dengan `merge-translation`.
4. Validasi hasilnya dengan `validate`.

Panduan penerjemahan untuk setiap bahasa disimpan di `prompts/translation/<language>.md`. Jika file tersebut tidak ada, alat ini menggunakan `prompts/translation/TEMPLATE.md`.

## Build Manual

Di Windows, Anda memerlukan [Visual Studio Build Tools](https://visualstudio.microsoft.com/downloads/#build-tools-for-visual-studio-2022), Windows SDK, CMake, dan [Rust](https://rustup.rs/). Sebaiknya gunakan direktori `.cache/zed/target` sebagai cache build bersama untuk semua versi Zed. Berikut contoh perintah untuk menjalankan build.

```powershell
$env:CARGO_TARGET_DIR = (Resolve-Path .cache\zed\target).Path
$env:CARGO_INCREMENTAL = "1"
cd .cache\zed\v1.32.0
cargo build --release --package zed --target x86_64-pc-windows-msvc -j 8
```

## Build Rilis

Build rilis dijalankan secara otomatis melalui GitHub Actions mengikuti workflow di `.github/workflows/i18n-release.yml`. Tag `zed_version` dan SHA `zed_commit` di `config/project.toml` menentukan versi kode sumber Zed yang digunakan.

Workflow rilis menerapkan `config/distribution.toml` untuk melakukan patch pada pengidentifikasi `zed-i18n`, informasi dialog “Tentang” (About), dan pembaruan otomatis, sehingga pemeriksaan pembaruan dialihkan ke `zed-i18n`.

> **Catatan:** Build Zed-i18n mengalihkan endpoint pembaruan otomatis dari server resmi Zed ke file `manifest.json` pada halaman rilis repositori ini. Anda dapat menonaktifkan pembaruan otomatis di pengaturan jika tidak memerlukannya.

### Telemetri

Zed-i18n tidak mengubah cara kerja telemetri Zed. Secara default, Zed dapat mengirim metrik penggunaan anonim dan laporan crash ke server Zed Industries. Untuk menonaktifkan telemetri, atur `telemetry.metrics` dan `telemetry.diagnostics` ke `false` di pengaturan Zed.

## Keterbatasan yang Diketahui

Zed-i18n mengganti sebagian besar string antarmuka, termasuk menu, tombol, tooltip, pengaturan, dan deskripsi tindakan, dengan pemanggilan fungsi yang menampilkan terjemahan. Beberapa nama tindakan di palet perintah dan editor keymap dibuat secara dinamis saat runtime. Nama-nama tersebut memerlukan patch tersendiri dan saat ini belum diterjemahkan.

Kami menyambut kontribusi jika Anda menemukan cara untuk menerjemahkan bagian yang tersisa dengan patch yang tetap berfungsi saat versi Zed berubah.

Di Linux dan Windows, gunakan nama menu tetap dalam bahasa Inggris seperti `File`, `Edit`, dan `View` saat mengatur pintasan untuk menu aplikasi (`app_menu::OpenApplicationMenu`). Dengan begitu, pintasan akan tetap berfungsi saat Anda mengganti bahasa antarmuka. Lihat contohnya di [panduan pintasan menu aplikasi](../menu-access-keys.md) (dalam bahasa Inggris).

## Penggunaan AI

Sebagian besar kode proyek ini ditulis dengan bantuan AI. Semua terjemahan juga dihasilkan oleh AI. Karena hasil terjemahan belum ditinjau secara langsung oleh manusia, mungkin masih ada kesalahan terjemahan atau masalah branding. Jika Anda menemukan masalah atau memiliki usulan terjemahan yang lebih baik, termasuk untuk dokumen ini, silakan buka issue atau ajukan pull request.

### Proses Penerjemahan

Semua terjemahan mengikuti proses yang dijelaskan di bagian [Penerjemahan dengan AI](#penerjemahan-dengan-ai).

1. `extract` mengekstrak kandidat string UI dari kode sumber Zed dan menyimpan hasilnya di `catalog/en-US.json` serta `manifest/ui-strings.json`.
2. `audit-candidates` membantu memeriksa string yang tertangkap oleh aturan ekstraksi dan kandidat yang terlewat. Hasilnya digunakan untuk menentukan string yang perlu diterjemahkan (`accepted`).
3. `prepare-translation` membuat batch untuk setiap bahasa. Setiap batch menyertakan panduan gaya, glosarium, dan referensi dari paket bahasa VS Code jika tersedia.
4. Model AI menulis hasil terjemahan setiap batch dalam format JSON.
5. `merge-translation` menggabungkan hasilnya. Kemudian, `validate` memeriksa entri yang hilang atau berlebih serta kesesuaian placeholder dan token yang dilindungi.

Pada tahap penerjemahan awal, `Sonnet 4.6` dan `GPT-5.5` masing-masing menerjemahkan seluruh teks secara independen untuk setiap bahasa dan meninjau kembali hasilnya. Kedua terjemahan tersebut kemudian ditinjau ulang dan digabungkan menggunakan `Opus 4.6`.

Sejak itu, kami terus menggunakan model terbaru untuk menambah dan menyempurnakan terjemahan. Saat ini kami terutama menggunakan `Sonnet 5`, `Opus 5`, dan `GPT-5.6 Sol`.

Untuk informasi lebih lanjut tentang proses penerjemahan dengan AI, lihat file di `prompts/commands`.

## Lisensi

Konten turunan dari kode sumber Zed, termasuk `catalog/`, `translations/`, `manifest/`, dan file rilis, dilisensikan di bawah [GPL-3.0](../../LICENSE). Proyek ini mendistribusikan build Zed yang telah dimodifikasi. Kode `zed-i18n` dan materi yang dirujuk dari [Visual Studio Code Localization Packs](https://github.com/microsoft/vscode-loc) dilisensikan di bawah [MIT](../../LICENSE-MIT).

Zed dan logo Zed adalah milik Zed Industries. Hak cipta atas VS Code dan konten paket bahasa VS Code dimiliki oleh Microsoft Corporation.
