# Prepped — Zero-Install Distribution & Deployment Guide (Phase 10G)

Prepped supports four zero-friction deployment targets from one shared codebase:

| Target | Audience | Server GPU Cost | Build / Run Command |
| :--- | :--- | :--- | :--- |
| **1. 1-Click Desktop App (Tauri v2 + PyInstaller)** | Students on Windows / Linux / macOS | ₹0 | `bash packaging/scripts/build_sidecar.sh` → `cd desktop && cargo tauri build` |
| **2. Zero-Install Browser Demo (`web-demo/`)** | Instant viral link (`prepped.in`) via WhatsApp / LinkedIn | ₹0 (static CDN + optional client WebGPU) | Deploy `web-demo/` to Cloudflare Pages or Vercel |
| **3. College Lab On-Prem LAN (`Docker`)** | B2B TPO & computer labs (60–120 students simultaneously) | ₹0 (or 1 optional lab GPU running Ollama) | `docker compose -f docker-compose.campus-lan.yml up -d` |
| **4. Android APK (`mobile/` Capacitor)** | Mobile Commute Mode & Podcast Revision | ₹0 | `cd mobile && npx cap sync android && npx cap open android` |

## Security Boundaries
- **Default mode (`PREPPED_ALLOW_LAN` unset):** Strictly bound to loopback (`127.0.0.1`). Remote peers are rejected with HTTP `400`.
- **College Lab LAN mode (`PREPPED_ALLOW_LAN=1`):** Accepts only RFC1918 private LAN peers (`10.x.x.x`, `172.16-31.x.x`, `192.168.x.x`) and `.local` / explicitly configured `PREPPED_ALLOWED_HOSTS` while still rejecting public internet traffic.
- **Desktop sidecar (`prepped/desktop_entry.py`):** Stores SQLite inside the OS user data folder (`PREPPED_DATA_DIR`) and shuts down cleanly on `stdin` EOF when the Tauri window closes.
