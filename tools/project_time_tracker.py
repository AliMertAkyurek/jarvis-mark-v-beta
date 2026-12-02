"""
Proje Kronometresi ve Zaman Takipçisi (tools/project_time_tracker.py)
SOLID Prensipleri:
- Single Responsibility: Projeler için harcanan çalışma sürelerini, aktif kronometre seanslarını
  ve günlük/haftalık zaman raporlarını yönetir.
- Dependency Inversion: Kalıcılık için JsonStore ortak deposunu kullanır.

Neden:
- Kullanıcının "X projesine başladım", "kronometreyi durdur", "bugün hangi projeye ne kadar süre harcadım?"
  taleplerini dakika ve saat bazlı hassasiyetle takip eder.
"""

import datetime
from typing import Dict, Any, List, Optional
from core.logger import logger
from tools.json_store import JsonStore


def _default_time_data() -> Dict[str, Any]:
    return {
        "active_session": None,
        "sessions": [],
    }


class ProjectTimeTracker:
    """Projelerin çalışma sürelerini kaydeden ve raporlayan sınıf."""

    def __init__(self, store: Optional[JsonStore] = None):
        self.store = store or JsonStore("time_tracker.json", _default_time_data)

    def start_project(self, project_name: str, notes: str = "") -> Dict[str, Any]:
        """Belirtilen proje için zaman takibini / kronometreyi başlatır."""
        name = project_name.strip()
        if not name:
            name = "Genel Çalışma"

        data = self.store.load()
        active = data.get("active_session")
        now_dt = datetime.datetime.now()
        now_iso = now_dt.isoformat()

        # Eğer zaten aktif bir proje varsa, önce onu otomatik kapatıp yenisini başlat
        auto_stopped_msg = ""
        if active and active.get("start_time"):
            old_name = active.get("project", "Bilinmeyen Proje")
            try:
                start_dt = datetime.datetime.fromisoformat(active["start_time"])
                elapsed_min = max(1, int((now_dt - start_dt).total_seconds() / 60))
                data["sessions"].append({
                    "id": len(data["sessions"]) + 1,
                    "project": old_name,
                    "start": active["start_time"],
                    "end": now_iso,
                    "duration_minutes": elapsed_min,
                    "date": now_dt.strftime("%Y-%m-%d"),
                    "notes": active.get("notes", ""),
                })
                auto_stopped_msg = f"Önceki aktif proje '{old_name}' ({elapsed_min} dk) tamamlandı. "
            except Exception:
                pass

        data["active_session"] = {
            "project": name,
            "start_time": now_iso,
            "notes": notes,
        }
        self.store.save(data)
        logger.info({"project": name, "start": now_iso}, "Project time tracking started")

        return {
            "success": True,
            "project": name,
            "start_time": now_dt.strftime("%H:%M"),
            "message": f"{auto_stopped_msg}Efendim, **{name}** projesi için kronometre başlatıldı (Saat: {now_dt.strftime('%H:%M')}). İyi çalışmalar dilerim!",
        }

    def stop_project(self, notes: str = "") -> Dict[str, Any]:
        """Aktif projenin kronometresini durdurur ve seansı kaydeder."""
        data = self.store.load()
        active = data.get("active_session")
        if not active or not active.get("start_time"):
            return {
                "success": False,
                "message": "Efendim, şu anda çalışan aktif bir proje kronometresi bulunmuyor.",
            }

        name = active.get("project", "Proje")
        now_dt = datetime.datetime.now()
        start_dt = datetime.datetime.fromisoformat(active["start_time"])
        elapsed_sec = int((now_dt - start_dt).total_seconds())
        elapsed_min = max(1, elapsed_sec // 60)
        hours = elapsed_min // 60
        rem_min = elapsed_min % 60

        duration_str = f"{hours} saat {rem_min} dakika" if hours > 0 else f"{elapsed_min} dakika"

        session_entry = {
            "id": len(data["sessions"]) + 1,
            "project": name,
            "start": active["start_time"],
            "end": now_dt.isoformat(),
            "duration_minutes": elapsed_min,
            "date": now_dt.strftime("%Y-%m-%d"),
            "notes": notes or active.get("notes", ""),
        }
        data["sessions"].append(session_entry)
        data["active_session"] = None
        self.store.save(data)
        logger.info({"project": name, "duration_minutes": elapsed_min}, "Project time tracking stopped")

        return {
            "success": True,
            "project": name,
            "duration_minutes": elapsed_min,
            "duration_formatted": duration_str,
            "message": f"Efendim, **{name}** projesi çalışması durduruldu. Toplam çalışma süreniz: **{duration_str}**.",
        }

    def get_active_status(self) -> Dict[str, Any]:
        """Şu an çalışan bir proje olup olmadığını ve geçen süreyi döner."""
        data = self.store.load()
        active = data.get("active_session")
        if not active or not active.get("start_time"):
            return {
                "active": False,
                "is_tracking": False,
                "project_name": "",
                "message": "Efendim, şu anda aktif bir proje kronometresi çalışmıyor.",
            }

        name = active.get("project", "Proje")
        start_dt = datetime.datetime.fromisoformat(active["start_time"])
        now_dt = datetime.datetime.now()
        elapsed_min = max(1, int((now_dt - start_dt).total_seconds() / 60))
        hours = elapsed_min // 60
        rem_min = elapsed_min % 60
        duration_str = f"{hours} saat {rem_min} dakika" if hours > 0 else f"{elapsed_min} dakika"

        return {
            "active": True,
            "is_tracking": True,
            "project": name,
            "project_name": name,
            "start_time": start_dt.strftime("%H:%M"),
            "elapsed_minutes": elapsed_min,
            "duration_formatted": duration_str,
            "elapsed_str": duration_str,
            "message": f"Efendim, şu anda **{name}** projesi üzerinde çalışıyorsunuz. Başlangıç: {start_dt.strftime('%H:%M')} (Geçen süre: {duration_str}).",
        }

    def get_summary_report(self, period: str = "today") -> str:
        """Belirtilen periyotta (bugün veya genel) proje bazlı çalışma sürelerini özetler."""
        data = self.store.load()
        sessions = data.get("sessions", [])
        today_str = datetime.datetime.now().strftime("%Y-%m-%d")

        if period in ["today", "bugün"]:
            filtered = [s for s in sessions if s.get("date") == today_str]
            label = "Bugünkü"
        else:
            filtered = sessions
            label = "Toplam"

        # Proje bazında süreleri topla
        project_totals: Dict[str, int] = {}
        total_all = 0
        for s in filtered:
            p = s.get("project", "Diğer")
            dur = int(s.get("duration_minutes", 0))
            project_totals[p] = project_totals.get(p, 0) + dur
            total_all += dur

        active = data.get("active_session")
        active_extra_str = ""
        if active and active.get("start_time"):
            start_dt = datetime.datetime.fromisoformat(active["start_time"])
            cur_min = max(1, int((datetime.datetime.now() - start_dt).total_seconds() / 60))
            active_extra_str = f"\n*(Şu anda aktif: {active.get('project')} - {cur_min} dk)*"

        if not project_totals and not active_extra_str:
            return f"Efendim, {label.lower()} tamamlanmış bir proje çalışma kaydı bulunmuyor."

        lines = [f"[Rapor] **{label} Çalışma Süreleri Özeti:**"]
        for p_name, p_min in sorted(project_totals.items(), key=lambda x: x[1], reverse=True):
            h = p_min // 60
            m = p_min % 60
            time_fmt = f"{h} sa {m} dk" if h > 0 else f"{m} dk"
            lines.append(f"• **{p_name}**: {time_fmt}")

        all_h = total_all // 60
        all_m = total_all % 60
        tot_str = f"{all_h} saat {all_m} dakika" if all_h > 0 else f"{all_m} dakika"
        lines.append(f"\n**Toplam Süre**: {tot_str}{active_extra_str}")

        return "\n".join(lines)


project_time_tracker = ProjectTimeTracker()
