"""
Özellik 20: "Günaydın / Çalışma Modu" Senaryoları - Makro Komut Yöneticisi (tools/macro_runner.py)
Neden: Kullanıcının tek bir sesli komutla ("Jarvis çalışma modunu başlat" veya "Günaydın")
birden fazla aracı (Hava durumu, Takvim, Sistem Durumu, Hatırlatıcılar) senkronize çalıştırması için.
J.A.R.V.I.S. İletişim Prensibi: Cevaplar kısa, net, centilmen ve tam bilgili (özlü özet).
"""

import time
import datetime
import requests
from tools.system_control import SystemTools, WMO_WEATHER_CODES_TR
from tools.calendar_agent import CalendarAgent
from tools.reminder_manager import ReminderManager
from tools.memory_manager import MemoryManager
from core.logger import logger


class MacroRunner:
    """
    Çok adımlı senaryoları (Günaydın Brifingi, Çalışma Modu, Gün Sonu Özeti) yürütür.
    """

    def __init__(
        self,
        system_tools: SystemTools,
        calendar_agent: CalendarAgent,
        reminder_manager: ReminderManager,
        memory_manager: MemoryManager,
    ):
        self.system_tools = system_tools
        self.calendar_agent = calendar_agent
        self.reminder_manager = reminder_manager
        self.memory_manager = memory_manager

    def run_scenario(self, scenario_name: str, location: str = "") -> str:
        """
        Senaryo adına göre ilgili makro adımlarını sırayla çalıştırır ve birleştirilmiş rapor döner.
        """
        key = (scenario_name or "gunaydin").lower().strip()

        if any(w in key for w in ["çalışma", "calisma", "work", "odak"]):
            return self._run_work_mode(location)
        if any(w in key for w in ["gün sonu", "gun sonu", "iyi geceler", "gece"]):
            return self._run_evening_mode()
        return self._run_morning_briefing(location)

    def _run_morning_briefing(self, location: str) -> str:
        """
        Günaydın Brifingi: Kısa, net, centilmen ve tam bilgili J.A.R.V.I.S. sabah brifingi.
        Zaman + Hava Durumu + Günün Ajandası + Alarmlar.
        """
        now = datetime.datetime.now()
        time_str = now.strftime("%H:%M")
        gunler = ["Pazartesi", "Salı", "Çarşamba", "Perşembe", "Cuma", "Cumartesi", "Pazar"]
        gun_adi = gunler[now.weekday()]

        # 1. Hava durumu özeti
        weather_summary = ""
        try:
            place = self.system_tools._resolve_coordinates(location)
            if place:
                lat = place["latitude"]
                lon = place["longitude"]
                name = place.get("name", location)
                res = requests.get(
                    "https://api.open-meteo.com/v1/forecast",
                    params={
                        "latitude": lat,
                        "longitude": lon,
                        "current": "temperature_2m,weather_code",
                        "timezone": "auto",
                    },
                    timeout=4,
                )
                if res.status_code == 200:
                    cur = res.json().get("current", {})
                    temp = round(cur.get("temperature_2m", 0))
                    condition = WMO_WEATHER_CODES_TR.get(int(cur.get("weather_code", 0)), "Açık")
                    weather_summary = f"{name} {temp} derece, {condition.lower()}."
        except Exception:
            pass

        if not weather_summary:
            weather_summary = "Hava durumu bilgisi güncelleniyor."

        # 2. Ajanda kontrolü
        events = []
        try:
            today_iso = datetime.date.today().isoformat()
            events = [e for e in self.calendar_agent._load_events() if e.get("date") == today_iso]
        except Exception:
            pass

        # 3. Alarmlar ve hatırlatıcılar
        reminder_summary = ""
        try:
            now_ts = time.time()
            active_rem = [
                r for r in self.reminder_manager._load_all()
                if not r.get("fired") and r.get("trigger_epoch", 0) > now_ts
            ]
            if active_rem:
                reminder_summary = f"{len(active_rem)} aktif hatırlatıcınız var."
        except Exception:
            pass

        parts = [f"Günaydın efendim. Saat {time_str}, {gun_adi}."]
        if weather_summary and weather_summary != "Hava durumu bilgisi güncelleniyor.":
            parts.append(weather_summary)
        if reminder_summary:
            parts.append(reminder_summary)
        elif events:
            ev_title = events[0].get("title", "")
            ev_time = events[0].get("time", "")
            ev_info = f"Bugün saat {ev_time}'te '{ev_title}' planınız var." if ev_time else f"Bugün '{ev_title}' planınız var."
            parts.append(ev_info)
        else:
            parts.append("Bugün ajandanız boş.")

        # Yaklaşan sınav uyarısı (#28)
        try:
            from tools.exam_strategist import exam_strategist
            exam_alert = exam_strategist.get_exam_summary_for_briefing()
            if exam_alert:
                parts.append(exam_alert)
        except Exception:
            pass

        parts.append("Sistemler hazır.")

        logger.info({"scenario": "gunaydin", "location": location}, "Morning briefing macro executed")
        return " ".join(parts)

    def _run_work_mode(self, location: str) -> str:
        """Çalışma Modu: Sistem Telemetrisi + Odaklanma Optimizasyonu."""
        stats = self.system_tools.get_system_stats()
        ram_pct = stats.get("ram", {}).get("percent", 0)

        logger.info({"scenario": "calisma_modu", "ram_percent": ram_pct}, "Work mode macro executed")
        return f"Çalışma modu devrede efendim. Çalışma modu aktif edildi, bellek yüzde {ram_pct}."

    def _run_evening_mode(self) -> str:
        """Gün Sonu Modu: Yarının Takvimi + Gece Modu."""
        tomorrow_summary = "Yarın için ajandanız boş."
        try:
            tomorrow_iso = (datetime.date.today() + datetime.timedelta(days=1)).isoformat()
            events = [e for e in self.calendar_agent._load_events() if e.get("date") == tomorrow_iso]
            if events:
                tomorrow_summary = f"Yarın {len(events)} etkinliğiniz bulunuyor."
        except Exception:
            pass

        logger.info({"scenario": "gun_sonu"}, "Evening summary macro executed")
        return f"İyi akşamlar efendim. {tomorrow_summary} Gece modu devrede."
