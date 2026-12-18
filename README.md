# NewsUpdateSystem — Automated Daily 7:00 AM IST News Briefing

A 100% free, zero-card, cloud-scheduled news briefing system running on **GitHub Actions + GitHub Pages + Gemini/Groq free tiers + ntfy**, delivering verified news every morning at **7:00 AM IST** to Android and Windows 11.

**Live Briefing URL:** `https://yuvarajj-git.github.io/NewsUpdateSystem/`

---

## 1. Architecture
1. **GitHub Actions (`daily.yml`)** starts at `00:25 UTC` (`05:55 AM IST`) to absorb GitHub cron jitter.
2. **Collect & Dedupe:** Fetches RSS/official feeds (`config/sources.yaml`) and market closes (`yfinance`), filters items seen in the past 3 days (`data/seen.json`), clusters corroborating sources (`rapidfuzz`).
3. **LLM Editorial Pass:** Calls Gemini → Groq → OpenRouter (all configured in `config/llm.yaml`) sequentially, returning strict JSON using `candidate_id`s only. Falls back to rules-based ranking if all AI providers fail.
4. **Validation:** Python code enforces quotas, URLs from candidate table, tag rules (`OFFICIAL`, `EXCLUSIVE`, `BREAKTHROUGH`, `MARKET-MOVING`), cross-section deduplication, and Section E numeric grounding.
5. **Publish & Notify:** Commits static HTML + JSON + Atom feed to `docs/`, waits until `07:00 AM IST`, then pushes via **ntfy** (and optional Gmail SMTP).
6. **Watchdog (`watchdog.yml`)** checks at `07:20 AM IST` whether today's `docs/latest.json` exists; if missing, sends a high-priority alert and publishes a rules-based fallback.

---

## 2. GitHub Secrets & Pages Setup
In `https://github.com/yuvarajj-git/NewsUpdateSystem/settings/secrets/actions`:
- `GEMINI_API_KEY` — from Google AI Studio (`aistudio.google.com`)
- `GROQ_API_KEY` — from Groq Console (`console.groq.com`)
- `NTFY_TOPIC` — long random string (e.g. `yuvaraj-briefing-8f3a91c4d2e74b10`)
- *(Optional)* `OPENROUTER_API_KEY` — tertiary free model fallback
- *(Optional, only if `email_backup_enabled: true`)* `GMAIL_USER`, `GMAIL_APP_PASSWORD`, `EMAIL_TO`

Note: Telegram is **not** used.

Enable GitHub Pages:
- **Settings → Pages → Build and deployment → Source:** `Deploy from a branch` → Branch: `main`, Folder: `/docs`.
- **Settings → Actions → General → Workflow permissions:** `Read and write permissions`.

---

## 3. Phone Setup (Redmi Note 15 Pro — Android / HyperOS / MIUI)
HyperOS/MIUI kills background apps aggressively, so follow all 5 steps:
1. Install **ntfy** from Google Play Store or F-Droid.
2. Open ntfy → `+` → subscribe to your exact `NTFY_TOPIC` on `https://ntfy.sh`.
   - *(Optional)* Enable **Instant delivery** in ntfy settings if notifications delay when idle.
3. **Allow Autostart:** Phone `Settings → Apps → Manage apps → ntfy → Autostart` → **ON**.
4. **Disable Battery Restrictions:** `ntfy App info → Battery saver` → **No restrictions**.
5. **Lock in Recents & High-Priority Notifications:** Open recent apps screen, long-press **ntfy**, tap the **Lock** icon. Also enable all notification channels & floating/lockscreen notifications for ntfy.
6. **Add Briefing Page to Home Screen:** Open `https://yuvarajj-git.github.io/NewsUpdateSystem/` in Chrome → menu `⋮` → **Add to Home screen**.

---

## 4. Windows 11 Laptop Setup (Both Methods)

### Method A — ntfy Web App (PWA)
1. Open `https://ntfy.sh/<YOUR_NTFY_TOPIC>` in **Microsoft Edge** or **Chrome**.
2. Allow site **Notifications** when prompted.
3. Click the browser menu → **Apps → Install this site as an app**.
4. Open Windows **Settings → System → Notifications** → ensure Edge/Chrome notifications are ON and not silenced by Focus Assist.
   *(Note: The browser must be open or running in background to receive web push.)*

### Method B — Offline/Reconnect Toast (`tools/windows_toast.py`)
Shows a Windows 11 toast automatically at 7:00 AM, at logon, or whenever Wi-Fi reconnects if you haven't seen today's briefing yet (no admin rights needed):
1. Ensure repo is cloned at `%USERPROFILE%\NewsUpdateSystem` (`C:\Users\<YourName>\NewsUpdateSystem`).
2. Open **Task Scheduler** (`Win + R` → `taskschd.msc`).
3. Click **Import Task...** → select `tools\task_scheduler.xml`.
4. Confirm triggers include: **Daily 07:00**, **At log on**, and **On an event** (`Microsoft-Windows-NetworkProfile/Operational`, Event ID `10000`).
5. Confirm **Conditions → Start only if the following network connection is available** and **Settings → Run task as soon as possible after a scheduled start is missed** are checked.
6. Click **OK** and right-click the task → **Run** to test!

---

## 5. Running Manually & Customising
```powershell
pip install -r requirements.txt
python tools/check_feeds.py            # Verify RSS feeds
pytest -v                              # Run unit tests
python -m src.main --dry-run           # Offline fixture test
python -m src.main --no-llm --skip-notify  # Live feeds, no AI, no push