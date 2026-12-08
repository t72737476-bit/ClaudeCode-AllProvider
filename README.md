# PocketClaude

![](assets/pocketclaude-mark.png)

![](https://img.shields.io/badge/Termux-aarch64-brightgreen?style=flat-square) ![](https://img.shields.io/badge/python-3.10+-informational?style=flat-square)

**PocketClaude** menjalankan [Claude Code](https://code.claude.com/docs/en/overview) resmi di Termux dan mengarahkan seluruh trafik API-nya ke **proxy lokal di perangkatmu** — bukan ke server Anthropic. Proxy ini berperan sebagai *Anthropic API* dan menerjemahkan permintaan ke provider pilihanmu: NVIDIA NIM, OpenRouter, DeepSeek, Groq, Cerebras, model lokal (Ollama / LM Studio), atau **custom provider apa pun**.

Binary Claude Code **tidak dimodifikasi**. Memori dan konteks tetap ditangani native oleh Claude Code — proxy hanya pipa translasi yang stateless.

> Proyek independen. Tidak berafiliasi dengan Anthropic. Claude dan Claude Code adalah trademark Anthropic.

## Get Started

Install sekali:

```bash
curl -fsSL https://raw.githubusercontent.com/t72737476-bit/ClaudeCode-AllProvider/dev/install.sh | bash
```

Lalu jalankan seperti Claude Code biasa:

```bash
claude
```

Perintah `claude` otomatis:

1. **First-run setup** — mengunduh server proxy, membuat Python venv, memasang dependensi (payload Claude Code sudah dipasang oleh installer)
2. **Menjalankan proxy** di `http://127.0.0.1:8082` (single-instance, self-healing, wake-lock)
3. **Menjalankan Claude Code** dengan `ANTHROPIC_BASE_URL` mengarah ke proxy

**Admin UI**: buka `http://127.0.0.1:8082/admin` di browser — kelola provider, API key, model, fallback, dan lihat usage.

## Providers

| Kategori | Provider | API Key | Catatan |
|---|---|---|---|
| Cloud | NVIDIA NIM | Wajib | Free tier ±40 req/menit — default terbaik |
| Cloud | OpenRouter | Wajib | Ratusan model, ada varian `:free` harian |
| Cloud | DeepSeek | Wajib | Pay-as-you-go, cepat & stabil |
| Cloud | Groq | Wajib | Free tier, inferensi sangat cepat |
| Cloud | Cerebras | Wajib | Free kuota harian, sangat cepat |
| Lokal | Ollama | Tidak perlu | Gratis, offline — `ollama serve` |
| Lokal | LM Studio | Tidak perlu | Gratis, offline — jalankan server lokalnya |
| Custom | Bebas | Opsional | Base URL + format (OpenAI/Anthropic-compatible) |

Key divalidasi langsung ke provider sebelum disimpan, dan hanya tampil ter-mask setelahnya.

## Fallback Otomatis

Atur urutan fallback di Admin UI → **Routing**. Saat provider aktif gagal:

- **429 rate limit** → langsung pindah ke provider berikutnya di chain
- **5xx / timeout / koneksi gagal** → retry 2× lalu pindah
- **401/403 key invalid** → key ditandai invalid, coba key lain / provider lain
- **Provider belum setup (tanpa key) atau sedang cooldown** → **dilewati tanpa mencoba**, begitu saja
- **Semua gagal** → Claude Code menerima error 503 yang jelas, bukan hang

Provider yang gagal berulang (5× beruntun) di-*cooldown* otomatis dan pulih sendiri lewat health probe. Setiap perpindahan tercatat di event log, dan header `X-Proxy-Provider` menunjukkan provider/model yang melayani jawabanmu.

## Yang Terlihat di Claude Code

- `/model` menampilkan **model server-mu** — bukan daftar Claude bawaan (via endpoint `/v1/models`)
- Tier routing: `Opus`/`Sonnet`/`Haiku`/`Fable` dipetakan ke model pilihanmu
- Streaming, tool calls, dan thinking blocks diteruskan utuh
- `/update`, `claude update` tetap berfungsi melalui updater lama

## Admin UI

Dashboard real-time dengan tema hangat khas PocketClaude:

- **Usage** — token in/out, request, hitungan 429 per provider/model (hari ini / 7 hari / semua)
- **Providers** — kartu dengan logo asli, status ready/cooldown, tambah-hapus key, enable/disable, test koneksi
- **Routing** — default model, tier mapping, fallback chain (urut + skip preview)
- **Settings** — proxy token & admin token (bearer auth opsional)

Server hanya listen di `127.0.0.1`. Jika dibuka lewat `?t=<token>`, token tersimpan lokal di browser dan langsung dibersihkan dari address bar.

## Arsitektur

```text
$ claude  (wrapper: setup → server → exec launcher)
   │
   ├─ PocketClaude server (FastAPI, 127.0.0.1:8082)
   │    ├─ POST /v1/messages   Anthropic Messages API (SSE, tools, thinking)
   │    ├─ GET  /v1/models     model catalog → tampil di /model Claude Code
   │    ├─ POST /v1/messages/count_tokens
   │    ├─ GET  /healthz
   │    └─ /admin              Admin UI + /admin/api/*
   │
   └─ claude-core (launcher C resmi) → claude.glibc (payload resmi)
```

- `server/` — backend FastAPI (`pocketclaude/`) + Admin UI Vite/React/Tailwind (`web/`)
- `lib/claude_helper.c`, `build.sh` — launcher Termux asli (tidak berubah)
- `install.sh` — memasang payload Claude + server PocketClaude sekaligus
- `claude-termux-update` — updater transaksional; kini memasang launcher resmi sebagai `claude-core` agar wrapper `claude` tidak tertimpa

## File & Konfigurasi

| Path | Isi |
|---|---|
| `~/.claude-proxy/config.json` | provider, key (ter-obfuscate), tier, fallback |
| `~/.claude-proxy/usage.json` | agregat usage (tanpa konten percakapan) |
| `~/.claude-proxy/server.log` | log server |
| `~/.claude-proxy/venv/` | Python environment server |

Env: `POCKETCLAUDE_HOME` (lokasi data), `POCKETCLAUDE_PORT` (override port), `POCKETCLAUDE_REPO`/`POCKETCLAUDE_BRANCH` (sumber server), `POCKETCLAUDE_OPEN_ADMIN=1` (buka Admin UI tiap start), `POCKETCLAUDE_SKIP_SERVER=1` (install tanpa server).

## Troubleshooting

- **Server gagal start** — lihat `~/.claude-proxy/server.log`; port 8082 terpakai otomatis digeser
- **`claude` menjalankan launcher lama** — re-run installer untuk memasang wrapper
- **Semua provider gagal** — buka Admin UI → Providers → Test; periksa event log di Dashboard
- **Server mati mendadak** — Android mematikan background process; jalankan `termux-wake-lock` atau buka `claude` lagi (server pulih sendiri)

## Kepatuhan

PocketClaude adalah BYOK proxy: kamu memakai akun dan API key milikmu sendiri di setiap provider. Ketentuan layanan tiap provider tetap berlaku. Untuk masalah produk Claude Code, gunakan `/bug` atau laporkan ke Anthropic.
