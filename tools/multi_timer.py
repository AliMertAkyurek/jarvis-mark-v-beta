"""
J.A.R.V.I.S. // Çoklu Doğal Dil Zamanlayıcı Yöneticisi (tools/multi_timer.py)
Özellik #16: Birden fazla paralel geri sayım sayacını doğal Türkçe ifadelerden
ayrıştırır, takip eder ve süresi dolanları HUD + ses motoruna bildirir.
"""

import re
import time
import threading
import uuid
from typing import Any, Dict, List, Optional, Tuple
from core.logger import logger

_UNIT_SECONDS = {
    "saniye": 1,
    "sn": 1,
    "dakika": 60,
    "dk": 60,
    "saat": 3600,
    "sa": 3600,
}

_TIMER_CLAUSE_RE = re.compile(
    r"(\d+(?:[.,]\d+)?)\s*(saniye|sn|dakika|dk|saat|sa)\s*(?:sonra\s+)?(.*)",
    re.IGNORECASE,
)

_TRAILING_NOISE_RE = re.compile(
    r"\b(?:hatırlat(?:ır\s*mısın)?|kur|başlat|ekle|ayarla|sayaç|sayacı|zamanlayıcı(?:yı)?|alarm(?:ı)?|lütfen)\b\.?",
    re.IGNORECASE,
)


def parse_multi_timers(text: str) -> List[Tuple[int, str]]:
    """
    Doğal Türkçe cümleden bir veya birden fazla (süre_saniye, etiket) çifti çıkarır.
    Örnek: "12 dakika sonra makarnayı, 45 dakika sonra toplantıyı hatırlat"
    -> [(720, "Makarnayı"), (2700, "Toplantıyı")]
    """
    if not text or not isinstance(text, str):
        return []

    # Virgül veya 've' bağlacıyla ayrılmış paralel sayaç parçalarını böl
    raw_parts = re.split(r"\s*(?:,|\bve\b)\s*", text.strip(), flags=re.IGNORECASE)
    results: List[Tuple[int, str]] = []

    for part in raw_parts:
        part_clean = part.strip()
        if not part_clean:
            continue
        match = _TIMER_CLAUSE_RE.search(part_clean)
        if not match:
            continue
        amount_str = match.group(1).replace(",", ".")
        unit_str = match.group(2).lower()
        tail = (match.group(3) or "").strip()

        try:
            amount = float(amount_str)
        except ValueError:
            continue

        seconds = max(1, int(round(amount * _UNIT_SECONDS.get(unit_str, 60))))
        label = _TRAILING_NOISE_RE.sub("", tail).strip(" ,.-:")
        if not label:
            label = f"{int(amount) if amount.is_integer() else amount} {unit_str} Sayaç"
        else:
            label = label[0].upper() + label[1:]
        results.append((seconds, label[:48]))

    return results


class MultiTimerManager:
    """Thread-safe paralel geri sayım sayacı yöneticisi."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._timers: Dict[str, Dict[str, Any]] = {}

    def create_timer(self, seconds: int, label: str = "Sayaç") -> Dict[str, Any]:
        """Yeni bir geri sayım sayacı oluşturur ve özet sözlüğünü döner."""
        dur = max(1, int(seconds))
        now = time.time()
        timer_id = uuid.uuid4().hex[:8]
        clean_label = (label or "Sayaç").strip()[:48]
        entry = {
            "id": timer_id,
            "label": clean_label,
            "total_sec": dur,
            "start_ts": now,
            "end_ts": now + dur,
        }
        with self._lock:
            self._timers[timer_id] = entry
        logger.info({"timer_id": timer_id, "total_sec": dur}, "Multi-timer created")
        return {
            "id": timer_id,
            "label": clean_label,
            "total_sec": dur,
            "remaining_sec": dur,
        }

    def cancel_timer(self, timer_id: str) -> bool:
        """Belirtilen ID'ye sahip aktif sayacı iptal eder."""
        with self._lock:
            removed = self._timers.pop(str(timer_id), None)
        if removed:
            logger.info({"timer_id": timer_id}, "Multi-timer cancelled")
            return True
        return False

    def get_active_timers(self) -> List[Dict[str, Any]]:
        """HUD senkronizasyonu için kalan süreleriyle aktif sayaç listesini döner."""
        now = time.time()
        items: List[Dict[str, Any]] = []
        with self._lock:
            for t in self._timers.values():
                rem = max(0, int(round(t["end_ts"] - now)))
                if rem > 0:
                    items.append(
                        {
                            "id": t["id"],
                            "label": t["label"],
                            "total_sec": t["total_sec"],
                            "remaining_sec": rem,
                        }
                    )
        items.sort(key=lambda x: x["remaining_sec"])
        return items

    def pop_due_timers(self) -> List[Dict[str, Any]]:
        """Süresi dolan sayaçları listeden çıkarır ve bildirim için döner."""
        now = time.time()
        due: List[Dict[str, Any]] = []
        with self._lock:
            expired_ids = [tid for tid, t in self._timers.items() if t["end_ts"] <= now]
            for tid in expired_ids:
                due.append(self._timers.pop(tid))
        if due:
            logger.info({"count": len(due)}, "Multi-timers expired")
        return due


multi_timer_manager = MultiTimerManager()
