"""
Toplantı Geri Sayım ve Uyarı Şeridi (tools/meeting_countdown.py)
SOLID Prensipleri:
- Single Responsibility: Ajandadaki yaklaşan toplantıları analiz eder, kalan süreyi hesaplar
  ve HUD için canlı geri sayım verisi ile erken sesli uyarıları üretir.
- Open/Closed: Harici takvim entegrasyonlarına (Outlook, Google vb.) genişletilebilir.

Neden:
- Kullanıcının "Sıradaki toplantım ne zaman?", "Toplantıya ne kadar var?" sorularını yanıtlar
  ve HUD üst barında canlı mini geri sayım şeridi sunar.
"""

import json
import datetime
from pathlib import Path
from typing import Dict, Any, Optional, List
from core.logger import logger
from tools.alert_bus import alert_bus
from tools.json_store import get_data_file_path

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"
CALENDAR_FILE = DATA_DIR / "calendar_events.json"


class MeetingCountdown:
    """Yaklaşan toplantıları takip eden ve geri sayım şeridi verisi üreten sınıf."""

    def __init__(self, calendar_file: Optional[Path] = None):
        self._custom_calendar_file = calendar_file
        self._last_warned_event_id: Optional[int] = None

    @property
    def calendar_file(self) -> Path:
        if self._custom_calendar_file is not None:
            return self._custom_calendar_file
        return get_data_file_path("calendar_events.json")

    @calendar_file.setter
    def calendar_file(self, val: Optional[Path]) -> None:
        self._custom_calendar_file = val

    def _load_events(self) -> List[Dict[str, Any]]:
        if not self.calendar_file.exists():
            return []
        try:
            return json.loads(self.calendar_file.read_text(encoding="utf-8"))
        except Exception:
            return []

    def get_next_meeting(self) -> Dict[str, Any]:
        """Sırada bekleyen en yakın toplantıyı ve kalan dakikayı hesaplar."""
        events = self._load_events()
        now = datetime.datetime.now()
        upcoming: List[Dict[str, Any]] = []

        for ev in events:
            date_str = ev.get("date", "")
            time_str = ev.get("time", "09:00")
            try:
                # Saat ayrıştırma (09:00 veya 9:00)
                if ":" in time_str:
                    parts = time_str.split(":")
                    hour = int(parts[0])
                    minute = int(parts[1])
                else:
                    hour = int(time_str)
                    minute = 0

                ev_date = datetime.date.fromisoformat(date_str)
                ev_dt = datetime.datetime(ev_date.year, ev_date.month, ev_date.day, hour, minute)

                diff_seconds = (ev_dt - now).total_seconds()
                if diff_seconds > -1800:  # Toplantı başlayalı 30 dk geçmediyse aktif kabul et
                    diff_min = int(diff_seconds / 60)
                    upcoming.append({
                        "id": ev.get("id"),
                        "title": ev.get("title", "Toplantı"),
                        "date": date_str,
                        "time": time_str,
                        "dt": ev_dt,
                        "diff_minutes": diff_min,
                        "notes": ev.get("notes", ""),
                    })
            except Exception:
                continue

        if not upcoming:
            return {
                "has_upcoming": False,
                "message": "Efendim, ajandanızda bekleyen yaklaşan bir toplantı veya etkinlik bulunmuyor.",
            }

        # En yakın olana göre sırala
        upcoming.sort(key=lambda x: x["dt"])
        next_ev = upcoming[0]
        diff_m = next_ev["diff_minutes"]

        urgency = "normal"
        if diff_m <= 5:
            urgency = "critical"
        elif diff_m <= 15:
            urgency = "warning"

        # Kalan süre formatı
        if diff_m < 0:
            time_left_str = f"Şu anda devam ediyor ({abs(diff_m)} dk önce başladı)"
        elif diff_m == 0:
            time_left_str = "Şu anda başlıyor!"
        elif diff_m < 60:
            time_left_str = f"{diff_m} dakika kaldı"
        else:
            h = diff_m // 60
            m = diff_m % 60
            time_left_str = f"{h} saat {m} dk kaldı" if m > 0 else f"{h} saat kaldı"

        # Erken Uyarı: 5 dakika veya daha az kaldıysa ve daha önce uyarılmadıysa AlertBus'a fırlat
        ev_id = next_ev.get("id")
        if 0 <= diff_m <= 5 and self._last_warned_event_id != ev_id:
            self._last_warned_event_id = ev_id
            alert_bus.push(
                title="TOPLANTI HATIRLATICI",
                message=f"'{next_ev['title']}' etkinliğinize {time_left_str}!",
                level="WARNING",
            )
            logger.info({"title": next_ev["title"], "minutes": diff_m}, "Meeting countdown alert triggered")

        return {
            "has_upcoming": True,
            "id": next_ev.get("id"),
            "title": next_ev["title"],
            "date": next_ev["date"],
            "time": next_ev["time"],
            "time_str": next_ev["time"],
            "minutes_left": diff_m,
            "minutes_remaining": diff_m,
            "time_left_str": time_left_str,
            "urgency": urgency,
            "notes": next_ev.get("notes", ""),
            "message": f"Efendim, bir sonraki etkinliğiniz: **{next_ev['title']}** (Saat: {next_ev['time']}, {time_left_str}).",
        }

    def get_summary_speech(self) -> str:
        """Kullanıcı 'sıradaki toplantım ne zaman?' dediğinde seslendirilecek yanıt."""
        res = self.get_next_meeting()
        return res.get("message", "Ajandanızda toplantı bulunmuyor efendim.")


meeting_countdown = MeetingCountdown()
