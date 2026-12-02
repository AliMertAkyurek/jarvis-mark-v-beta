"""
Özellik 15: Google Takvim & Günlük Ajanda Agent'ı (tools/calendar_agent.py)
Neden: Kullanıcının sesli veya yazılı olarak etkinlik eklemesini ("Yarın saat 14:00'e toplantı ekle")
ve günlük ajandasını ("Bugün takvimimde ne var?") sorgulamasını sağlar.
Ayrıca Google Takvim uyumlu .ics dosyası üretir.
"""

import json
import datetime
from pathlib import Path
from typing import List, Dict, Any
from core.logger import logger
from tools.json_store import get_data_file_path

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"
DATA_DIR.mkdir(parents=True, exist_ok=True)


def _get_calendar_file() -> Path:
    return get_data_file_path("calendar_events.json")


class CalendarAgent:
    """
    Günlük ajanda ve takvim etkinliklerini kalıcı olarak yönetir.
    """

    def __init__(self):
        cal_file = _get_calendar_file()
        if not cal_file.exists():
            cal_file.write_text("[]", encoding="utf-8")

    def _load_events(self) -> List[Dict[str, Any]]:
        cal_file = _get_calendar_file()
        try:
            if not cal_file.exists():
                return []
            return json.loads(cal_file.read_text(encoding="utf-8"))
        except Exception:
            return []

    def _save_events(self, events: List[Dict[str, Any]]) -> None:
        cal_file = _get_calendar_file()
        cal_file.write_text(json.dumps(events, ensure_ascii=False, indent=2), encoding="utf-8")

    @staticmethod
    def resolve_date_str(date_hint: str) -> str:
        """
        'bugün', 'yarın', 'öbür gün' gibi Türkçe tarih ifadelerini YYYY-MM-DD formatına çevirir.
        """
        today = datetime.date.today()
        low = (date_hint or "bugün").lower().strip()

        if low in ["bugün", "bugun", "today", ""]:
            return today.isoformat()
        if low in ["yarın", "yarin", "tomorrow"]:
            return (today + datetime.timedelta(days=1)).isoformat()
        if low in ["öbür gün", "ertesi gün", "2 gün sonra"]:
            return (today + datetime.timedelta(days=2)).isoformat()

        # Doğrudan YYYY-MM-DD girildiyse doğrula
        try:
            parsed = datetime.date.fromisoformat(low)
            return parsed.isoformat()
        except Exception:
            return today.isoformat()

    def add_event(self, title: str, date_str: str = "bugün", time_str: str = "09:00", notes: str = "") -> str:
        """
        Takvime yeni bir etkinlik ekler.
        """
        clean_title = title.strip() or "Genel Etkinlik"
        resolved_date = self.resolve_date_str(date_str)
        clean_time = time_str.strip() or "09:00"

        events = self._load_events()
        new_event = {
            "id": len(events) + 1,
            "title": clean_title,
            "date": resolved_date,
            "time": clean_time,
            "notes": notes.strip(),
            "created_at": datetime.datetime.now().isoformat(timespec="seconds"),
        }
        events.append(new_event)
        events.sort(key=lambda x: (x.get("date", ""), x.get("time", "")))
        self._save_events(events)

        logger.info({"title": clean_title, "date": resolved_date, "time": clean_time}, "Calendar event added")
        return (
            f"Takviminize eklendi efendim: {resolved_date} tarihinde saat {clean_time} için '{clean_title}' kaydı oluşturuldu."
        )

    def list_events(self, date_filter: str = "all") -> str:
        """
        Belirli bir günün ('bugün', 'yarın') veya tüm yaklaşan etkinliklerin listesini döner.
        """
        events = self._load_events()
        if not events:
            return "Takviminizde kayıtlı bir etkinlik bulunmuyor efendim."

        low_filter = (date_filter or "all").lower().strip()
        if low_filter in ["bugün", "bugun", "yarın", "yarin"]:
            target_date = self.resolve_date_str(low_filter)
            filtered = [e for e in events if e.get("date") == target_date]
            label = f"{low_filter.capitalize()} ({target_date})"
        else:
            today_iso = datetime.date.today().isoformat()
            filtered = [e for e in events if e.get("date", "") >= today_iso]
            label = "Yaklaşan takvim"

        if not filtered:
            return f"{label} ajandanızda kayıtlı bir etkinlik görünmüyor efendim."

        items_text = [f"Saat {e['time']} - {e['title']} ({e['date']})" for e in filtered[:8]]
        return f"{label} ajandanızda {len(filtered)} etkinlik var: " + "; ".join(items_text) + "."

    def delete_event(self, title_or_id: str) -> str:
        """
        Kullanıcı onayından sonra belirtilen etkinliği takvimden kaldırır.
        """
        events = self._load_events()
        query = str(title_or_id).strip().lower()
        remaining = []
        removed = []

        for ev in events:
            if str(ev.get("id")) == query or query in ev.get("title", "").lower():
                removed.append(ev.get("title", ""))
            else:
                remaining.append(ev)

        if not removed:
            return f"Takvimde '{title_or_id}' ile eşleşen bir etkinlik bulunamadı efendim."

        self._save_events(remaining)
        logger.info({"removed_count": len(removed)}, "Calendar event removed")
        return f"Takvimden şu etkinlik kaldırıldı efendim: {', '.join(removed)}."
