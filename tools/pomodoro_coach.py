"""
Özellik 29: Pomodoro Odaklanma Koçu (tools/pomodoro_coach.py)
Neden: Kullanıcının 25 dakika odaklanma + 5 dakika mola döngüsüyle verimli çalışmasını sağlar,
süre bitiminde HUD üzerinden sesli alarm çalar ve günlük odaklanma istatistiklerini kaydeder.
"""

import json
import time
import datetime
from pathlib import Path
from typing import Dict, Any, Optional
from core.logger import logger
from tools.reminder_manager import ReminderManager
from tools.json_store import get_data_file_path

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"
DATA_DIR.mkdir(parents=True, exist_ok=True)


def _get_pomodoro_file() -> Path:
    return get_data_file_path("pomodoro.json")


class PomodoroCoach:
    """
    25 dk çalışma / 5 dk mola Pomodoro seanslarını ve günlük odaklanma istatistiklerini yönetir.
    """

    def __init__(self, reminder_mgr: Optional[ReminderManager] = None):
        self.reminder_mgr = reminder_mgr or ReminderManager()
        if not _get_pomodoro_file().exists():
            self._save_state(self._default_state())

    @staticmethod
    def _default_state() -> Dict[str, Any]:
        return {
            "active": False,
            "mode": "idle",  # 'work' | 'break' | 'idle'
            "task_name": "",
            "started_epoch": 0.0,
            "ends_epoch": 0.0,
            "duration_minutes": 25,
            "daily_stats": {},
        }

    def _load_state(self) -> Dict[str, Any]:
        pf = _get_pomodoro_file()
        try:
            data = json.loads(pf.read_text(encoding="utf-8"))
            if not isinstance(data, dict):
                return self._default_state()
            return data
        except Exception:
            return self._default_state()

    def _save_state(self, state: Dict[str, Any]) -> None:
        _get_pomodoro_file().write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")

    def _sync_expired_session(self, state: Dict[str, Any]) -> Dict[str, Any]:
        """Aktif seansın süresi dolmuşsa otomatik olarak günlük istatistiğe işler."""
        now_ts = time.time()
        if state.get("active") and state.get("ends_epoch", 0) <= now_ts:
            today_key = datetime.date.today().isoformat()
            stats = state.setdefault("daily_stats", {})
            day_rec = stats.setdefault(today_key, {"completed_sessions": 0, "total_minutes": 0})
            if state.get("mode") == "work":
                day_rec["completed_sessions"] += 1
                day_rec["total_minutes"] += int(state.get("duration_minutes", 25))
            state["active"] = False
            state["mode"] = "idle"
            self._save_state(state)
        return state

    def _cancel_existing_pomodoro_reminders(self) -> None:
        """Önceki seanslardan kalan Pomodoro alarmlarını iptal eder, mükerrer alarmları önler."""
        try:
            items = self.reminder_mgr._load_all()
            changed = False
            now_ts = time.time()
            for r in items:
                if not r.get("fired") and r.get("trigger_epoch", 0) > now_ts:
                    if "pomodoro" in str(r.get("text", "")).lower():
                        r["fired"] = True
                        changed = True
            if changed:
                self.reminder_mgr._save_all(items[-30:])
        except Exception as e:
            logger.debug({"error": str(e)}, "Error canceling stale pomodoro reminders")

    def start_pomodoro(self, duration_minutes: int = 25, task_name: str = "Odaklanma Seansı") -> str:
        """Yeni bir Pomodoro odaklanma seansı başlatır ve sesli alarm kurar."""
        mins = max(1, min(180, int(duration_minutes)))
        clean_task = (task_name or "Odaklanma Seansı").strip()
        now_ts = time.time()

        state = self._sync_expired_session(self._load_state())
        # Mükerrer / Çift oturum koruması: Zaten aktif seans varsa uyar ve ikinci alarm açma
        if state.get("active"):
            rem_sec = state.get("ends_epoch", 0) - now_ts
            if rem_sec > 0:
                rem_mins = max(1, int(round(rem_sec / 60)))
                existing_task = state.get("task_name", "Odaklanma Seansı")
                return f"Zaten devam eden bir '{existing_task}' oturumunuz var efendim ({rem_mins} dakika kaldı)."

        ends_ts = now_ts + (mins * 60)
        state.update(
            {
                "active": True,
                "mode": "work",
                "task_name": clean_task,
                "started_epoch": now_ts,
                "ends_epoch": ends_ts,
                "duration_minutes": mins,
            }
        )
        self._save_state(state)

        # Eski veya mükerrer pomodoro alarmlarını temizle ve tek bir yeni alarm kur
        self._cancel_existing_pomodoro_reminders()
        self.reminder_mgr.set_reminder(
            text=f"Pomodoro '{clean_task}' seansı tamamlandı! 5 dakika mola verebilirsiniz",
            duration_seconds=mins * 60,
        )

        end_time_str = datetime.datetime.fromtimestamp(ends_ts).strftime("%H:%M")
        logger.info({"duration_minutes": mins, "task": clean_task}, "Pomodoro work session started")
        return (
            f"Pomodoro odaklanma seansı başlatıldı efendim, görev '{clean_task}', süre {mins} dakika. "
            f"Bitiş saati {end_time_str}, süre dolduğunda sizi sesli olarak uyaracağım."
        )

    def start_break(self, duration_minutes: int = 5) -> str:
        """Pomodoro mola seansını (varsayılan 5 dk) başlatır."""
        mins = max(1, min(60, int(duration_minutes)))
        now_ts = time.time()
        ends_ts = now_ts + (mins * 60)

        state = self._sync_expired_session(self._load_state())
        # Eğer aktif bir çalışma seansı varsa ve mola başlatılıyorsa çalışmayı tamamlanmış say
        if state.get("active") and state.get("mode") == "work":
            today_key = datetime.date.today().isoformat()
            stats = state.setdefault("daily_stats", {})
            day_rec = stats.setdefault(today_key, {"completed_sessions": 0, "total_minutes": 0})
            elapsed_mins = max(1, int((now_ts - state.get("started_epoch", now_ts)) // 60))
            day_rec["completed_sessions"] += 1
            day_rec["total_minutes"] += elapsed_mins

        state.update(
            {
                "active": True,
                "mode": "break",
                "task_name": "Kısa Mola",
                "started_epoch": now_ts,
                "ends_epoch": ends_ts,
                "duration_minutes": mins,
            }
        )
        self._save_state(state)

        self._cancel_existing_pomodoro_reminders()
        self.reminder_mgr.set_reminder(
            text="Pomodoro molanız sona erdi efendim, yeni odaklanma seansına geçebilirsiniz",
            duration_seconds=mins * 60,
        )

        end_time_str = datetime.datetime.fromtimestamp(ends_ts).strftime("%H:%M")
        logger.info({"duration_minutes": mins}, "Pomodoro break started")
        return f"{mins} dakikalık Pomodoro molası başlatıldı efendim (Bitiş: {end_time_str}). İyi dinlenmeler."

    def stop_pomodoro(self) -> str:
        """Aktif Pomodoro seansını sonlandırır ve geçen süreyi kaydeder."""
        state = self._sync_expired_session(self._load_state())
        self._cancel_existing_pomodoro_reminders()
        if not state.get("active"):
            return "Şu anda çalışan aktif bir Pomodoro seansı bulunmuyor efendim."

        now_ts = time.time()
        elapsed_mins = max(1, int((now_ts - state.get("started_epoch", now_ts)) // 60))
        mode = state.get("mode")

        if mode == "work":
            today_key = datetime.date.today().isoformat()
            stats = state.setdefault("daily_stats", {})
            day_rec = stats.setdefault(today_key, {"completed_sessions": 0, "total_minutes": 0})
            day_rec["completed_sessions"] += 1
            day_rec["total_minutes"] += elapsed_mins

        state["active"] = False
        state["mode"] = "idle"
        self._save_state(state)
        logger.info({"elapsed_minutes": elapsed_mins, "mode": mode}, "Pomodoro session stopped")
        return (
            f"Pomodoro seansı sonlandırıldı efendim. Bu seansta {elapsed_mins} dakika odaklandınız."
        )

    def get_status(self) -> str:
        """Mevcut Pomodoro durumunu ve bugünkü toplam odaklanma istatistiğini döner."""
        state = self._sync_expired_session(self._load_state())
        today_key = datetime.date.today().isoformat()
        day_rec = state.get("daily_stats", {}).get(
            today_key, {"completed_sessions": 0, "total_minutes": 0}
        )
        sessions = day_rec.get("completed_sessions", 0)
        total_mins = day_rec.get("total_minutes", 0)

        if state.get("active"):
            rem_sec = max(1, int(state["ends_epoch"] - time.time()))
            mins, secs = divmod(rem_sec, 60)
            mode_label = "Odaklanma" if state.get("mode") == "work" else "Mola"
            return (
                f"Aktif {mode_label} seansı devam ediyor efendim ('{state.get('task_name')}'). "
                f"Kalan süre: {mins} dakika {secs} saniye. "
                f"Bugün tamamlanan: {sessions} Pomodoro ({total_mins} dakika)."
            )

        return (
            f"Şu anda aktif bir Pomodoro seansı yok efendim. "
            f"Bugün toplam {sessions} Pomodoro seansı ({total_mins} dakika odaklanma) tamamladınız."
        )

    def get_live_data(self) -> Dict[str, Any]:
        """HUD üst barında canlı sayaç göstermek için yapılandırılmış durumu döner."""
        state = self._sync_expired_session(self._load_state())
        active = bool(state.get("active"))
        ends_epoch = float(state.get("ends_epoch", 0.0))
        rem_sec = max(0, int(ends_epoch - time.time())) if active else 0
        if active and rem_sec <= 0:
            active = False
            state = self._sync_expired_session(state)
        mins, secs = divmod(rem_sec, 60)
        return {
            "active": active,
            "mode": state.get("mode", "idle"),  # 'work' | 'break' | 'idle'
            "task_name": state.get("task_name", ""),
            "remaining_seconds": rem_sec,
            "formatted_remaining": f"{mins:02d}:{secs:02d}",
        }

