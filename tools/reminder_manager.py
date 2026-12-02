"""
Özellik 17: Sesli Zamanlayıcı, Alarm ve Hatırlatıcı (tools/reminder_manager.py)
Neden: Kullanıcının hem göreceli süre ('2 saat sonraya alarm kur', '10 dakika sonra fırını kapat')
hem de hedef saat ('saat 9 a alarm kur', 'saat 09:30'a alarm kur') belirterek
zamanlayıcı/alarm kurmasını ve süre dolduğunda HUD ekranında sesli/görsel uyarı almasını sağlar.
"""

import os
import re
import json
import time
import datetime
from pathlib import Path
from typing import List, Dict, Any, Optional
from core.logger import logger

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"
DATA_DIR.mkdir(parents=True, exist_ok=True)


def _get_reminders_file() -> Path:
    """Test modundayken asıl reminders.json dosyasına yazmayarak kullanıcı verisini korur."""
    if os.environ.get("JARVIS_TEST_MODE") == "1":
        return DATA_DIR / "reminders_test.json"
    return DATA_DIR / "reminders.json"


class ReminderManager:
    """
    Zamanlayıcı, saatlik alarm ve hatırlatıcıları yönetir; süresi dolanları HUD arayüzüne bildirir.
    """

    def __init__(self):
        f = _get_reminders_file()
        if not f.exists():
            f.write_text("[]", encoding="utf-8")
        else:
            self._cleanup_expired_on_startup()

    def _cleanup_expired_on_startup(self) -> None:
        """
        Uygulama açılırken bilgisayar kapalıyken süresi dolmuş eski alarmları
        sessizce fired=True yapar; açılır açılmaz yanlışlıkla alarm sireninin çalmasını önler.
        """
        now_ts = time.time()
        items = self._load_all()
        changed = False
        for r in items:
            if not r.get("fired") and r.get("trigger_epoch", 0) <= now_ts:
                r["fired"] = True
                changed = True
        if changed:
            self._save_all(items[-30:])
            logger.info({}, "Past expired reminders cleaned up silently on startup")

    def _load_all(self) -> List[Dict[str, Any]]:
        f = _get_reminders_file()
        try:
            return json.loads(f.read_text(encoding="utf-8"))
        except Exception:
            return []

    def _save_all(self, items: List[Dict[str, Any]]) -> None:
        f = _get_reminders_file()
        f.write_text(json.dumps(items, ensure_ascii=False, indent=2), encoding="utf-8")

    @staticmethod
    def _format_duration(sec: int) -> str:
        """Saniye cinsinden süreyi okunaklı Türkçe metne ('2 saat 15 dakika' vb.) çevirir."""
        sec = max(1, int(sec))
        hours, rem = divmod(sec, 3600)
        mins, secs = divmod(rem, 60)
        parts = []
        if hours > 0:
            parts.append(f"{hours} saat")
        if mins > 0:
            parts.append(f"{mins} dakika")
        if secs > 0 and hours == 0:
            parts.append(f"{secs} saniye")
        return " ".join(parts) if parts else f"{sec} saniye"

    def set_reminder(self, text: str = "Alarm / Zamanlayıcı", duration_seconds: int = 60) -> str:
        """
        Belirtilen saniye/dakika/saat sonrası için yeni bir zamanlayıcı veya alarm kurar.
        """
        clean_text = (text or "").strip() or "Alarm / Zamanlayıcı"
        sec = max(5, int(duration_seconds))
        trigger_epoch = time.time() + sec
        trigger_dt = datetime.datetime.fromtimestamp(trigger_epoch).strftime("%H:%M:%S")

        items = self._load_all()
        new_item = {
            "id": int(time.time() * 1000),
            "text": clean_text,
            "trigger_epoch": trigger_epoch,
            "trigger_time_str": trigger_dt,
            "fired": False,
        }
        items.append(new_item)
        self._save_all(items)

        dur_label = self._format_duration(sec)
        logger.info({"duration_seconds": sec, "trigger_time": trigger_dt}, "Reminder scheduled")
        return (
            f"Alarm ve zamanlayıcı kuruldu efendim. {dur_label} sonra (saat {trigger_dt} itibarıyla) "
            f"size '{clean_text}' uyarısını sesli olarak bildireceğim."
        )

    def set_alarm_at_time(
        self,
        target_time_str: str,
        text: str = "Saatlik Alarm",
        period_hint: Optional[str] = None,
    ) -> str:
        """
        Belirli bir saat için ('9', '09:30', '21:15', '9 buçuk') alarm kurar.
        Neden: Kullanıcı 'saat 9 a alarm kur' dediğinde en yakın 09:00 veya 21:00 hedefini
        otomatik hesaplayarak zamanlayıcıya ekler.
        """
        raw = (target_time_str or "").strip().lower()
        hint = (period_hint or "").strip().lower()

        hour = None
        minute = 0

        # '9 buçuk' / '9 buçuğa' kontrolü
        half_match = re.search(r"(\d{1,2})\s*buçu[kğ]", raw)
        if half_match:
            hour = int(half_match.group(1))
            minute = 30
        else:
            # '09:30', '9.30', '9' formatları
            tm_match = re.search(r"(\d{1,2})(?:[:\.](\d{1,2}))?", raw)
            if tm_match:
                hour = int(tm_match.group(1))
                minute = int(tm_match.group(2)) if tm_match.group(2) else 0

        if hour is None or not (0 <= hour <= 23) or not (0 <= minute <= 59):
            return "Hedef saati tam anlayamadım efendim. Lütfen 'Saat 09:00'a alarm kur' gibi belirtin."

        now = datetime.datetime.now()

        # Sabah / Akşam ipucu varsa 24 saatlik dilime uyarla
        if hint in ("akşam", "öğleden sonra") and hour < 12:
            hour += 12
        elif hint == "gece" and hour == 12:
            hour = 0
        elif hint == "sabah" and hour == 12:
            hour = 0

        target_dt = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
        is_leading_zero = bool(re.match(r"^0\d", target_time_str.strip()))

        if target_dt <= now:
            # Eğer sabah/akşam belirtilmemişse, 24 saatlik açık format (Örn: 09:30) değilse
            # ve saat 1-11 arasındaysa, gün içindeki akşam karşılığını (hour + 12) kontrol et
            if not hint and not is_leading_zero and 1 <= hour <= 11:
                alt_dt = now.replace(hour=hour + 12, minute=minute, second=0, microsecond=0)
                if alt_dt > now:
                    target_dt = alt_dt
                else:
                    target_dt = target_dt + datetime.timedelta(days=1)
            else:
                target_dt = target_dt + datetime.timedelta(days=1)

        diff_seconds = max(5, int((target_dt - now).total_seconds()))
        clean_text = (text or "").strip() or f"Saat {target_dt.strftime('%H:%M')} Alarmı"
        trigger_epoch = target_dt.timestamp()
        trigger_str = target_dt.strftime("%H:%M")

        items = self._load_all()
        items.append(
            {
                "id": int(time.time() * 1000),
                "text": clean_text,
                "trigger_epoch": trigger_epoch,
                "trigger_time_str": f"{trigger_str}:00",
                "fired": False,
            }
        )
        self._save_all(items)

        dur_label = self._format_duration(diff_seconds)
        logger.info({"target_time": trigger_str, "diff_seconds": diff_seconds}, "Clock alarm scheduled")
        return (
            f"Saat {trigger_str} için alarmınız kuruldu efendim ({dur_label} sonra çalacak)."
        )

    def cancel_all_reminders(self) -> str:
        """Tüm aktif zamanlayıcıları ve alarmları iptal eder."""
        now_ts = time.time()
        items = self._load_all()
        active_count = 0
        for r in items:
            if not r.get("fired") and r.get("trigger_epoch", 0) > now_ts:
                r["fired"] = True
                active_count += 1
        self._save_all(items[-30:])
        if active_count == 0:
            return "İptal edilecek aktif bir alarm veya zamanlayıcı bulunmuyor efendim."
        logger.info({"cancelled_count": active_count}, "All active reminders cancelled")
        return f"Toplam {active_count} aktif alarm ve zamanlayıcı iptal edildi efendim."

    def delete_last_reminder(self) -> bool:
        """En son kurulan henüz çalmamış alarm veya zamanlayıcıyı iptal eder."""
        now_ts = time.time()
        items = self._load_all()
        for i in reversed(range(len(items))):
            if not items[i].get("fired") and items[i].get("trigger_epoch", 0) > now_ts:
                items[i]["fired"] = True
                self._save_all(items)
                logger.info({"cancelled_reminder": items[i].get("text")}, "Last active reminder cancelled")
                return True
        return False

    def list_active_reminders(self) -> str:
        """
        Henüz süresi dolmamış aktif hatırlatıcıları ve alarmları listeler.
        """
        now_ts = time.time()
        items = [r for r in self._load_all() if not r.get("fired") and r.get("trigger_epoch", 0) > now_ts]
        if not items:
            return "Şu anda aktif bir alarm veya zamanlayıcınız bulunmuyor efendim."

        parts = []
        for r in items:
            rem_sec = max(1, int(r["trigger_epoch"] - now_ts))
            time_left = self._format_duration(rem_sec)
            parts.append(f"'{r['text']}' (Saat: {r['trigger_time_str']}, Kalan: {time_left})")

        return f"Aktif {len(items)} alarm/zamanlayıcınız var efendim: " + "; ".join(parts) + "."

    def pop_due_reminders(self) -> List[Dict[str, Any]]:
        """
        Süresi dolan hatırlatıcıları tespit eder, 'fired=True' olarak işaretler ve döner.
        Neden: HUD arayüzü /api/status sorgusunda süresi dolan alarmları alıp
        sesli olarak kullanıcıya okuyabilsin diye.
        """
        now_ts = time.time()
        items = self._load_all()
        due_list: List[Dict[str, Any]] = []
        changed = False

        for r in items:
            if not r.get("fired") and r.get("trigger_epoch", 0) <= now_ts:
                r["fired"] = True
                due_list.append(r)
                changed = True

        if changed:
            self._save_all(items[-30:])
            logger.info({"due_count": len(due_list)}, "Due reminders triggered")

        return due_list
