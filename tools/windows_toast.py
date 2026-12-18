"""
Windows 11 offline-reconnect notifier (runs as normal user, no admin required).
Fetches latest.json from GitHub Pages, checks local last_shown.txt, and shows a native toast.
"""
from __future__ import annotations

import json
import os
import subprocess
import urllib.request
from pathlib import Path
from xml.sax.saxutils import escape

LATEST_JSON_URL = "https://yuvarajj-git.github.io/NewsUpdateSystem/latest.json"
SITE_URL = "https://yuvarajj-git.github.io/NewsUpdateSystem/"
STATE_DIR = Path(os.environ.get("LOCALAPPDATA", Path.home())) / "NewsUpdateSystem"
STATE_FILE = STATE_DIR / "last_shown.txt"


def show_windows_toast(title: str, body: str, click_url: str) -> None:
    t_esc = escape(title)
    b_esc = escape(body)
    u_esc = escape(click_url)
    ps_script = f"""
[Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType = WindowsRuntime] | Out-Null
[Windows.Data.Xml.Dom.XmlDocument, Windows.Data.Xml.Dom.XmlDocument, ContentType = WindowsRuntime] | Out-Null
$xml = @"
<toast activationType="protocol" launch="{u_esc}">
  <visual>
    <binding template="ToastGeneric">
      <text>{t_esc}</text>
      <text>{b_esc}</text>
    </binding>
  </visual>
</toast>
"@
$doc = New-Object Windows.Data.Xml.Dom.XmlDocument
$doc.LoadXml($xml)
$toast = New-Object Windows.UI.Notifications.ToastNotification $doc
$appId = "{{1AC14E77-02E7-4E5D-B744-2EB1AE5198B7}}\\WindowsPowerShell\\v1.0\\powershell.exe"
[Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier($appId).Show($toast)
"""
    subprocess.run(
        ["powershell", "-NoProfile", "-NonInteractive", "-WindowStyle", "Hidden", "-Command", ps_script],
        check=False,
    )


def main() -> None:
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    last_shown = STATE_FILE.read_text(encoding="utf-8").strip() if STATE_FILE.exists() else ""

    try:
        req = urllib.request.Request(LATEST_JSON_URL, headers={"User-Agent": "NewsUpdateSystem-WinToast/1.0"})
        with urllib.request.urlopen(req, timeout=12) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except Exception:
        return  # Network still unavailable; exit quietly until next trigger

    date_ist = str(data.get("date_ist", "")).strip()
    if not date_ist or date_ist == last_shown:
        return

    top_5 = data.get("top_5", [])
    headlines = [f"{i+1}. [{t['priority']}] {t['headline']}" for i, t in enumerate(top_5[:3])]
    body = "\n".join(headlines) or "Today's briefing is ready. Click to read."
    show_windows_toast(f"Daily Briefing — {date_ist}", body[:240], SITE_URL)
    STATE_FILE.write_text(date_ist, encoding="utf-8")


if __name__ == "__main__":
    main()