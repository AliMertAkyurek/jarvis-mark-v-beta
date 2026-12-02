"""
J.A.R.V.I.S. Bildirim Çekmecesi & "Rahatsız Etme" (DND) Yöneticisi (tools/notification_center.py)

Özellik #24:
- Tüm arka plan uyarılarını (alert_bus, zamanlayıcılar, fiyat alarmları, USB/güvenlik olayları)
  tek bir okunmamış sayaçlı bildirim çekmecesinde toplar.
- "Rahatsız etme" komutu veya HUD anahtarıyla süreli/süresiz DND modunu etkinleştirir;
  DND aktifken proaktif sesli uyarıları susturur ve bildirimleri sessizce çekmecede biriktirir.
"""

from __future__ import annotations

import datetime
import re
import threading
import time
import uuid
from typing import Any, Dict, List, Optional, Tuple


class NotificationCenter:
    """Thread-safe bildirim geçmişi ve Rahatsız Etme (DND) zamanlayıcı yöneticisi."""

    MAX_ITEMS = 80

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._items: List[Dict[str, Any]] = []
        self._dnd_enabled: bool = False
        self._dnd_until: float = 0.0
        self._dnd_reason: str = ""

    def _expire_if_needed_locked(self) -> Optional[Dict[str, Any]]:
        """Zamanlı Rahatsız Etme süresi dolduysa modu kapatır (kilit altında çağrılır)."""
        if self._dnd_enabled and self._dnd_until > 0.0 and time.time() >= self._dnd_until:
            self._dnd_enabled = False
            self._dnd_until = 0.0
            self._dnd_reason = ""
            item = {
                "id": uuid.uuid4().hex[:8],
                "time": datetime.datetime.now().strftime("%H:%M:%S"),
                "title": "Rahatsız Etme Sona Erdi",
                "message": "Zamanlayıcı süresi dolduğu için bildirimler yeniden aktifleştirildi.",
                "level": "info",
                "source": "dnd",
                "read": False,
            }
            self._items.insert(0, item)
            if len(self._items) > self.MAX_ITEMS:
                self._items = self._items[: self.MAX_ITEMS]
            return item
        return None

    def is_dnd_active(self) -> bool:
        """Rahatsız Etme modunun şu an aktif olup olmadığını döner (süre dolmuşsa kapatır)."""
        with self._lock:
            self._expire_if_needed_locked()
            return self._dnd_enabled

    def enable_dnd(self, duration_minutes: Optional[int] = None, reason: str = "") -> Dict[str, Any]:
        """Rahatsız Etme modunu süreli veya süresiz olarak etkinleştirir."""
        with self._lock:
            self._dnd_enabled = True
            if duration_minutes is not None and int(duration_minutes) > 0:
                mins = int(duration_minutes)
                self._dnd_until = time.time() + mins * 60.0
                dur_label = f"{mins} dakika"
            else:
                self._dnd_until = 0.0
                dur_label = "süresiz"
            self._dnd_reason = reason.strip()

        msg = f"Rahatsız Etme modu {dur_label} süreyle açıldı. Arka plan sesli uyarıları sessizce çekmecede biriktirilecek."
        self.add_notification(
            title="Rahatsız Etme Aktif",
            message=msg,
            level="info",
            source="dnd",
            mark_read=True,
        )
        return self.get_snapshot()

    def disable_dnd(self) -> Dict[str, Any]:
        """Rahatsız Etme modunu kapatır."""
        with self._lock:
            self._dnd_enabled = False
            self._dnd_until = 0.0
            self._dnd_reason = ""
        self.add_notification(
            title="Rahatsız Etme Kapatıldı",
            message="Tüm sesli ve görsel bildirimler yeniden aktif.",
            level="info",
            source="dnd",
            mark_read=True,
        )
        return self.get_snapshot()

    def toggle_dnd(self, duration_minutes: Optional[int] = None) -> Dict[str, Any]:
        """Rahatsız Etme durumunu açar/kapatır."""
        if self.is_dnd_active():
            return self.disable_dnd()
        return self.enable_dnd(duration_minutes=duration_minutes)

    def add_notification(
        self,
        title: str,
        message: str,
        level: str = "info",
        source: str = "system",
        mark_read: bool = False,
    ) -> Dict[str, Any]:
        """Çekmeceye yeni bir bildirim ekler."""
        item = {
            "id": uuid.uuid4().hex[:8],
            "time": datetime.datetime.now().strftime("%H:%M:%S"),
            "title": (title or "Sistem Bildirimi").strip(),
            "message": (message or title or "").strip(),
            "level": (level or "info").lower(),
            "source": (source or "system").lower(),
            "read": bool(mark_read),
        }
        with self._lock:
            self._items.insert(0, item)
            if len(self._items) > self.MAX_ITEMS:
                self._items = self._items[: self.MAX_ITEMS]
        return item

    def mark_all_read(self) -> Dict[str, Any]:
        """Tüm bildirimleri okundu olarak işaretler."""
        with self._lock:
            for it in self._items:
                it["read"] = True
        return self.get_snapshot()

    def clear_all(self) -> Dict[str, Any]:
        """Tüm bildirim geçmişini temizler."""
        with self._lock:
            self._items.clear()
        return self.get_snapshot()

    def get_snapshot(self, limit: int = 40) -> Dict[str, Any]:
        """HUD senkronizasyonu için bildirim çekmecesi özetini döner."""
        with self._lock:
            self._expire_if_needed_locked()
            rem_sec = 0
            until_str = ""
            if self._dnd_enabled and self._dnd_until > 0.0:
                rem_sec = max(0, int(round(self._dnd_until - time.time())))
                until_str = datetime.datetime.fromtimestamp(self._dnd_until).strftime("%H:%M")
            items_copy = [dict(it) for it in self._items[:limit]]
            unread = sum(1 for it in self._items if not it.get("read", False))
            return {
                "dnd_enabled": self._dnd_enabled,
                "dnd_remaining_sec": rem_sec,
                "dnd_until_str": until_str,
                "dnd_reason": self._dnd_reason,
                "unread_count": unread,
                "total_count": len(self._items),
                "items": items_copy,
            }

    @staticmethod
    def parse_dnd_command(text: str) -> Optional[Tuple[str, Optional[int]]]:
        """
        Kullanıcı metninden Rahatsız Etme (DND) açma/kapama komutunu ve süresini ayrıştırır.
        Örnekler:
        - "rahatsız etme" -> ("enable", None)
        - "30 dakika rahatsız etme" -> ("enable", 30)
        - "2 saat rahatsız etme modunu aç" -> ("enable", 120)
        - "rahatsız etmeyi kapat" -> ("disable", None)
        """
        low = (text or "").replace("İ", "i").replace("I", "ı").lower().strip()
        if not low:
            return None

        # Kapatma ifadeleri önce kontrol edilir
        disable_patterns = (
            "rahatsız etmeyi kapat",
            "rahatsız etme modunu kapat",
            "rahatsız etmeyi durdur",
            "rahatsız etmeyi bitir",
            "rahatsız etme kapalı",
            "rahatsız etme iptal",
            "bildirimleri yeniden aç",
            "bildirimleri aç",
            "sessiz modu kapat",
        )
        if any(p in low for p in disable_patterns):
            return ("disable", None)

        enable_keywords = (
            "rahatsız etme",
            "rahatsız etmeyin",
            "dnd aç",
            "bildirimleri sustur",
            "bildirimleri kapat",
        )
        if any(k in low for k in enable_keywords):
            # Süre ayrıştırma: "30 dakika", "45 dk", "2 saat"
            m_hour = re.search(r"(\d+)\s*(?:saat|sa)\b", low)
            m_min = re.search(r"(\d+)\s*(?:dakika|dk)\b", low)
            total_mins = 0
            if m_hour:
                total_mins += int(m_hour.group(1)) * 60
            if m_min:
                total_mins += int(m_min.group(1))
            return ("enable", total_mins if total_mins > 0 else None)

        return None


notification_center = NotificationCenter()
