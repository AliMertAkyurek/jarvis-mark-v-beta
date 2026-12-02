"""
J.A.R.V.I.S. Otomasyon & Arka Plan Nöbetçileri (tools/automation_and_mail_watchers.py)

İçerdiği Optimize Özellikler:
- #1 Gmail Önemli Mail Nöbetçisi & Öncelik Sınıflandırıcı (GmailPriorityWatcher)
- #4 Haftalık / Günlük Tekrarlayan Doğal Zamanlayıcı (RecurringScheduler)
- #21 Günü Kapat & Akşam Rutini (EveningShutdownRoutine)
"""

from __future__ import annotations

import datetime
import email
import imaplib
import json
import os
import re
import threading
import time
import uuid
from typing import Any, Dict, List, Optional, Set, Tuple

from core.logger import logger
from tools.json_store import get_data_file_path


# =========================================================================
# #1 GMAIL ÖNEMLİ MAİL NÖBETÇİSİ & ÖNCELİK SINIFLANDIRICI
# =========================================================================

class GmailPriorityWatcher:
    """
    Gmail gelen kutusunu hafif aralıklarla (varsayılan 150 sn) BODY.PEEK ile kontrol eder;
    yalnızca yüksek öncelikli mailleri (banka, fatura, sınav, mülakat, acil vb.)
    Bildirim Çekmecesine ve AlertBus'a düşürür.
    """

    _HIGH_PRIORITY_TERMS: Tuple[Tuple[str, int], ...] = (
        ("acil", 3), ("urgent", 3), ("güvenlik", 3), ("doğrulama", 2), ("verification", 2),
        ("fatura", 2), ("ekstre", 2), ("ödeme", 2), ("banka", 2), ("havale", 2), ("eft", 2),
        ("mülakat", 3), ("interview", 3), ("sınav", 2), ("vize", 2), ("final", 2),
        ("maaş", 2), ("kargo", 1), ("teslimat", 1), ("randevu", 2), ("onay", 1),
    )

    def __init__(self, check_interval_sec: float = 150.0) -> None:
        self._lock = threading.Lock()
        self._enabled: bool = True
        self._interval: float = max(60.0, float(check_interval_sec))
        self._last_check_ts: float = 0.0
        self._seen_uids: Set[str] = set()
        self._recent_priority_mails: List[Dict[str, Any]] = []

    @classmethod
    def classify_priority(cls, sender: str, subject: str, snippet: str = "") -> Tuple[int, List[str]]:
        """E-posta metnini önem puanına (0+) ve eşleşen etiketlere göre sınıflandırır."""
        haystack = f"{sender} {subject} {snippet}".replace("İ", "i").replace("I", "ı").lower()
        score = 0
        tags: List[str] = []
        for term, weight in cls._HIGH_PRIORITY_TERMS:
            if term in haystack:
                score += weight
                tags.append(term)
        return score, tags

    def set_enabled(self, enabled: bool) -> Dict[str, Any]:
        with self._lock:
            self._enabled = bool(enabled)
        return self.get_status()

    def get_status(self) -> Dict[str, Any]:
        with self._lock:
            return {
                "enabled": self._enabled,
                "recent_count": len(self._recent_priority_mails),
                "recent": list(self._recent_priority_mails[:10]),
            }

    def poll_if_due(self, force: bool = False) -> List[Dict[str, Any]]:
        """Süresi dolduğunda okunmamış önemli mailleri tarar (test modunda ağa çıkmaz)."""
        if os.environ.get("JARVIS_TEST_MODE") == "1" and not force:
            return []
        now = time.time()
        with self._lock:
            if not self._enabled and not force:
                return []
            if not force and (now - self._last_check_ts) < self._interval:
                return []
            self._last_check_ts = now

        addr = os.getenv("GMAIL_ADDRESS", "").strip()
        app_pw = os.getenv("GMAIL_APP_PASSWORD", "").replace(" ", "").strip()
        if not addr or not app_pw or os.environ.get("JARVIS_TEST_MODE") == "1":
            return []

        found: List[Dict[str, Any]] = []
        try:
            from tools.gmail_agent import GmailAgent
            gm = GmailAgent()
            mail = imaplib.IMAP4_SSL("imap.gmail.com", 993, timeout=8)
            mail.login(addr, app_pw)
            mail.select("INBOX")
            status, response = mail.search(None, "UNSEEN")
            msg_ids = response[0].split() if (status == "OK" and response and response[0]) else []
            for raw_id in msg_ids[-6:]:
                uid_str = raw_id.decode("ascii", errors="ignore")
                if not force and uid_str in self._seen_uids:
                    continue
                _, msg_data = mail.fetch(raw_id, "(BODY.PEEK[])")
                for part in msg_data:
                    if isinstance(part, tuple):
                        msg = email.message_from_bytes(part[1])
                        sender = gm._decode_mime_text(msg.get("From", "Bilinmeyen"))
                        subject = gm._decode_mime_text(msg.get("Subject", "Konusuz"))
                        snippet = gm._extract_plain_body(msg, max_chars=120)
                        score, tags = self.classify_priority(sender, subject, snippet)
                        self._seen_uids.add(uid_str)
                        if score >= 2:
                            sender_short = re.sub(r"\s*<[^>]+>", "", sender).strip() or sender
                            item = {
                                "uid": uid_str,
                                "sender": sender_short,
                                "subject": subject,
                                "snippet": snippet,
                                "score": score,
                                "tags": tags[:4],
                                "time": datetime.datetime.now().strftime("%H:%M"),
                            }
                            found.append(item)
            mail.logout()
        except Exception as e:
            logger.debug({"error": str(e)}, "GmailPriorityWatcher poll error")
            return []

        if found:
            from tools.alert_bus import alert_bus
            with self._lock:
                self._recent_priority_mails = (found + self._recent_priority_mails)[:20]
            for it in found:
                alert_bus.push(
                    title=f"Önemli Mail: {it['sender']}",
                    message=f"{it['subject']} ({', '.join(it['tags'])})",
                    level="warning",
                    source="gmail_watcher",
                )
        return found


# =========================================================================
# #4 HAFTALIK / GÜNLÜK TEKRARLAYAN DOĞAL ZAMANLAYICI (CRON OTOMASYONU)
# =========================================================================

class RecurringScheduler:
    """
    "Her cuma 17:00'de notlarımı özetle" veya "her sabah 08:30'da dolar kuru söyle" gibi
    doğal Türkçe haftalık/günlük görevleri yönetir ve zamanı gelince çalıştırır.
    """

    _DAY_MAP: Dict[str, int] = {
        "pazartesi": 0, "salı": 1, "sali": 1, "çarşamba": 2, "carsamba": 2,
        "perşembe": 3, "persembe": 3, "cuma": 4, "cumartesi": 5, "pazar": 6,
    }

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._last_tick_ts: float = 0.0

    def _load(self) -> List[Dict[str, Any]]:
        path = get_data_file_path("recurring_schedules.json")
        if not path.exists():
            return []
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            return data if isinstance(data, list) else []
        except Exception:
            return []

    def _save(self, items: List[Dict[str, Any]]) -> None:
        path = get_data_file_path("recurring_schedules.json")
        path.write_text(json.dumps(items, ensure_ascii=False, indent=2), encoding="utf-8")

    @classmethod
    def parse_natural_schedule(cls, text: str) -> Optional[Dict[str, Any]]:
        """Doğal Türkçe metinden tekrarlayan zamanlama kuralı çıkarır."""
        raw = (text or "").strip()
        low = raw.replace("İ", "i").replace("I", "ı").lower()
        if not ("her " in low):
            return None

        # Saat yakalama (08:30, 17.00, saat 9)
        hour, minute = 9, 0
        m_hm = re.search(r"\b(\d{1,2})[:.](\d{2})\b", low)
        if m_hm:
            hour = max(0, min(23, int(m_hm.group(1))))
            minute = max(0, min(59, int(m_hm.group(2))))
        elif re.search(r"\bakşam\b", low):
            hour, minute = 20, 0
        elif re.search(r"\bsabah\b", low):
            hour, minute = 8, 30
        elif re.search(r"\böğle\b", low):
            hour, minute = 12, 30

        weekday: Optional[int] = None
        day_label = "Her gün"
        for d_name, d_idx in cls._DAY_MAP.items():
            if d_name in low:
                weekday = d_idx
                day_label = f"Her {d_name.capitalize()}"
                break

        # Görev komutunu saat/gün ifadesinin ardından ayır
        task_cmd = re.sub(
            r"^.*?\bher\s+(?:gün|sabah|akşam|öğle|hafta|pazartesi|salı|sali|çarşamba|carsamba|perşembe|persembe|cuma|cumartesi|pazar)\b",
            "",
            raw,
            flags=re.IGNORECASE,
        ).strip()
        task_cmd = re.sub(r"^(?:saat\s*)?\d{1,2}[:.]\d{2}(?:'?[td][ae])?\s*", "", task_cmd, flags=re.IGNORECASE).strip()
        task_cmd = re.sub(r"^(?:otomatik|olarak|zamanla|kur|ekle|:)+\s*", "", task_cmd, flags=re.IGNORECASE).strip()
        if len(task_cmd) < 3:
            return None

        return {
            "weekday": weekday,  # None => her gün
            "hour": hour,
            "minute": minute,
            "time_str": f"{hour:02d}:{minute:02d}",
            "day_label": day_label,
            "command": task_cmd,
        }

    def add_schedule(self, text_or_spec: str, command: str = "", hour: int = 9, minute: int = 0, weekday: Optional[int] = None) -> Dict[str, Any]:
        parsed = self.parse_natural_schedule(text_or_spec) if not command else None
        if parsed:
            entry = {
                "id": uuid.uuid4().hex[:8],
                "weekday": parsed["weekday"],
                "hour": parsed["hour"],
                "minute": parsed["minute"],
                "time_str": parsed["time_str"],
                "day_label": parsed["day_label"],
                "command": parsed["command"],
                "last_run_key": "",
                "enabled": True,
            }
        else:
            day_label = "Her gün"
            if weekday is not None:
                for k, v in self._DAY_MAP.items():
                    if v == weekday:
                        day_label = f"Her {k.capitalize()}"
                        break
            entry = {
                "id": uuid.uuid4().hex[:8],
                "weekday": weekday,
                "hour": int(hour) % 24,
                "minute": int(minute) % 60,
                "time_str": f"{int(hour)%24:02d}:{int(minute)%60:02d}",
                "day_label": day_label,
                "command": (command or text_or_spec).strip(),
                "last_run_key": "",
                "enabled": True,
            }
        with self._lock:
            items = self._load()
            items.append(entry)
            self._save(items)
        return entry

    def list_schedules(self) -> List[Dict[str, Any]]:
        with self._lock:
            return self._load()

    def remove_schedule(self, target: str) -> bool:
        t_low = (target or "").strip().lower()
        with self._lock:
            items = self._load()
            kept = [
                it for it in items
                if it.get("id", "").lower() != t_low and t_low not in it.get("command", "").lower()
            ]
            if len(kept) == len(items):
                return False
            self._save(kept)
            return True

    def tick_due(self, agent: Any = None, now_dt: Optional[datetime.datetime] = None) -> List[Dict[str, Any]]:
        """Zamanı gelen tekrarlayan görevleri bulup çalıştırır ve bildirim bırakır."""
        now = now_dt or datetime.datetime.now()
        if not now_dt and (time.time() - self._last_tick_ts) < 25.0:
            return []
        self._last_tick_ts = time.time()

        slot_key = now.strftime("%Y-%m-%d %H:%M")
        due_runs: List[Dict[str, Any]] = []
        with self._lock:
            items = self._load()
            changed = False
            for it in items:
                if not it.get("enabled", True):
                    continue
                if it.get("last_run_key") == slot_key:
                    continue
                if int(it.get("hour", -1)) != now.hour or int(it.get("minute", -1)) != now.minute:
                    continue
                wd = it.get("weekday")
                if wd is not None and int(wd) != now.weekday():
                    continue
                it["last_run_key"] = slot_key
                changed = True
                due_runs.append(dict(it))
            if changed:
                self._save(items)

        if due_runs:
            from tools.alert_bus import alert_bus
            for run in due_runs:
                output = ""
                if agent is not None:
                    try:
                        res = agent.process_input(run["command"])
                        output = str(res.get("reply", ""))[:180]
                    except Exception:
                        output = "Çalıştırıldı"
                alert_bus.push(
                    title=f"Zamanlı Görev ({run['time_str']})",
                    message=f"{run['command']}" + (f" -> {output}" if output else ""),
                    level="info",
                    source="cron",
                )
        return due_runs


# =========================================================================
# #21 GÜNÜ KAPAT & AKŞAM RUTİNİ
# =========================================================================

def run_evening_shutdown_routine(agent: Any) -> str:
    """
    Günü kapatırken bekleyen not/hatırlatıcıları, yarının takvimini ve günlük
    verimlilik özetini toparlar; güvenli kapanış/uyku için onay teklif eder.
    """
    parts: List[str] = []

    try:
        notes = agent.scratchpad_manager.list_notes() if hasattr(agent, "scratchpad_manager") else []
        if notes:
            parts.append(f"Karalama defterinde {len(notes)} bekleyen notunuz bulunuyor")
    except Exception:
        pass

    try:
        rems = agent.reminder_manager.list_active_reminders() if hasattr(agent, "reminder_manager") else []
        if rems:
            parts.append(f"{len(rems)} aktif hatırlatıcınız var")
    except Exception:
        pass

    try:
        if hasattr(agent, "daily_debrief_scorer"):
            deb = agent.daily_debrief_scorer.get_daily_debrief()
            parts.append(f"bugünkü Stark verimlilik skorunuz {deb.get('score', deb.get('total_score', 0))} üzerinden 100")
    except Exception:
        pass

    try:
        from tools.screen_time_tracker import screen_time_tracker
        st_sum = screen_time_tracker.get_daily_summary()
        if float(st_sum.get("total_minutes", 0.0)) > 0:
            parts.append(f"toplam ekran süreniz {st_sum['total_minutes']} dakika (en çok {st_sum.get('top_app', '-')})")
    except Exception:
        pass

    try:
        if hasattr(agent, "calendar_agent"):
            cal_txt = agent.calendar_agent.list_events()
            if cal_txt and "bulunmuyor" not in cal_txt.lower():
                parts.append(f"ajanda durumu: {cal_txt[:110]}")
    except Exception:
        pass

    summary = ", ".join(parts) if parts else "tüm günlük görevleriniz temiz görünüyor"
    return (
        f"Günün kapanış özetini hazırladım efendim: {summary}. "
        "Bilgisayarı uyku moduna almamı veya kapatmamı isterseniz söylemeniz yeterli."
    )


gmail_priority_watcher = GmailPriorityWatcher()
recurring_scheduler = RecurringScheduler()
