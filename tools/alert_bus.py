"""
Arka Plan Uyarı Kanalı (tools/alert_bus.py)
Neden: Nöbetçi Modu (hareket algılama) ve Odak Engelleyici gibi arka planda çalışan
iş parçacıkları, kullanıcı bir şey sormadan HUD'a uyarı gönderebilmelidir.
Bu modül, bu uyarıları thread-safe bir kuyrukta biriktirir; HUD her /api/status
sorgusunda kuyruğu boşaltıp uyarıları sesli/görsel olarak gösterir.
"""

import threading
import datetime
from typing import List, Dict


class AlertBus:
    """Thread-safe, sınırlı boyutlu uyarı kuyruğu."""

    MAX_PENDING = 50

    def __init__(self):
        self._lock = threading.Lock()
        self._pending: List[Dict[str, str]] = []

    def push(
        self,
        text: str = "",
        level: str = "warning",
        source: str = "system",
        title: str = "",
        message: str = "",
    ) -> None:
        """
        Yeni bir uyarı ekler. Kuyruk doluysa en eski uyarı atılır (bellek şişmesin diye).
        Hem push("mesaj", "warning") hem de push(title="Başlık", message="Mesaj", level="WARNING")
        çağrı imzalarını destekler.
        """
        final_text = text.strip()
        if not final_text:
            if title and message:
                final_text = f"[{title.strip()}] {message.strip()}"
            else:
                final_text = (title or message).strip()
        norm_level = (level or "warning").lower()

        item = {
            "time": datetime.datetime.now().strftime("%H:%M:%S"),
            "text": final_text,
            "title": title.strip(),
            "message": (message or final_text).strip(),
            "level": norm_level,
            "source": source,
        }
        with self._lock:
            self._pending.append(item)
            if len(self._pending) > self.MAX_PENDING:
                self._pending = self._pending[-self.MAX_PENDING:]

        # #24 Bildirim Çekmecesi ile otomatik senkronizasyon
        try:
            from tools.notification_center import notification_center
            notification_center.add_notification(
                title=item["title"] or f"{source.upper()} Uyarısı",
                message=item["message"],
                level=item["level"],
                source=source,
            )
        except Exception:
            pass

    def pop_all(self) -> List[Dict[str, str]]:
        """Bekleyen tüm uyarıları döner ve kuyruğu temizler."""
        with self._lock:
            items = self._pending
            self._pending = []
        return items


# Tüm modüllerin paylaştığı tekil (singleton) uyarı kanalı
alert_bus = AlertBus()
