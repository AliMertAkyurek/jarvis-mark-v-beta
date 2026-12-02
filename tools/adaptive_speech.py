"""
J.A.R.V.I.S. Duruma Göre Adaptif Konuşma Hızı & Uzunluk Denetleyicisi (tools/adaptive_speech.py)

Özellik #21:
- Kullanıcının verdiği komutun kısalığına/aciliyetine ve günün saatine göre
  sesli yanıtın hızını (speed_multiplier) ve maksimum cümle sayısını (max_sentences)
  dinamik olarak uyarlar.
- Kısa ve hızlı komutlarda daha seri ve öz yanıt; gece geç saatlerde daha sakin
  ve yormayan okuma hızı; "detaylı/adım adım" isteklerde ise tam 3 cümlelik akış sunar.
"""

from __future__ import annotations

import datetime
import re
import threading
from typing import Any, Dict, Optional


class AdaptiveSpeechController:
    """Bağlama göre TTS okuma hızı ve cümle uzunluğu belirleyen tekil denetleyici."""

    _URGENT_WORDS = (
        "hızlı", "hızlıca", "kısaca", "çabuk", "hemen", "acil", "tek cümle",
    )
    _DETAILED_WORDS = (
        "detaylı", "ayrıntılı", "uzun anlat", "uzun açıkla", "adım adım",
        "makale", "ödev", "tez", "belge özeti", "metin özeti", "kitap özeti",
        "ders özeti", "konu özeti", "özet çıkar", "özetini çıkar", "özetle",
        "özeti", "kapsamlı", "derinlemesine",
    )
    _BRIEFING_WORDS = (
        "günaydın", "brifing", "rapor", "haber", "portföy",
        "günü kapat", "günün kapanışı", "akşam rutini", "takvim", "mail", "gmail", "konsey",
    )

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._enabled: bool = True
        self._last_profile: Dict[str, Any] = {
            "enabled": True,
            "mode_label": "Dengeli",
            "speed_multiplier": 1.0,
            "max_sentences": 2,
            "reason": "Varsayılan konuşma dengesi",
        }

    def set_enabled(self, enabled: bool) -> Dict[str, Any]:
        """Adaptif konuşma modunu açar veya kapatır."""
        with self._lock:
            self._enabled = bool(enabled)
            if not self._enabled:
                self._last_profile = {
                    "enabled": False,
                    "mode_label": "Sabit (Kapalı)",
                    "speed_multiplier": 1.0,
                    "max_sentences": 2,
                    "reason": "Kullanıcı tarafından sabitlendi",
                }
            else:
                self._last_profile["enabled"] = True
        return self.get_status()

    def compute_profile(
        self,
        user_text: str = "",
        hour: Optional[int] = None,
        dnd_active: bool = False,
    ) -> Dict[str, Any]:
        """Komut metni ve saate göre hız çarpanı ile cümle sınırını hesaplar."""
        with self._lock:
            enabled = self._enabled
        if not enabled:
            return {
                "enabled": False,
                "mode_label": "Sabit (Kapalı)",
                "speed_multiplier": 1.0,
                "max_sentences": 2,
                "reason": "Adaptif mod devre dışı",
            }

        cur_hour = datetime.datetime.now().hour if hour is None else int(hour)
        clean = (user_text or "").strip()
        low = clean.replace("İ", "i").replace("I", "ı").lower()
        words = [w for w in re.findall(r"[a-zA-ZçğıöşüÇĞİÖŞÜ0-9]+", low) if w]

        is_night = cur_hour >= 23 or cur_hour < 7
        is_detailed = any(k in low for k in self._DETAILED_WORDS) or len(words) >= 22
        is_briefing = any(k in low for k in self._BRIEFING_WORDS)
        is_short_or_urgent = (
            any(k in low for k in self._URGENT_WORDS)
            or (0 < len(words) <= 9 and not is_detailed and not is_briefing)
        )

        # Gece geç saatlerde veya DND modunda daha sakin ve yormayan tempo
        if is_night or dnd_active:
            speed = 0.92 if not is_short_or_urgent else 0.95
            max_sent = 4 if is_detailed else (3 if is_briefing else (1 if is_short_or_urgent else 2))
            reason = "Gece / sessiz saat tonu" if is_night else "Rahatsız Etme sakin tonu"
            label = "Gece Sakin"
        elif is_detailed:
            speed = 1.0
            max_sent = 4
            reason = "Ayrıntılı analiz veya özet isteği"
            label = "Detaylı Analiz"
        elif is_briefing:
            speed = 1.0
            max_sent = 3
            reason = "Brifing ve rapor akışı"
            label = "Brifing"
        elif is_short_or_urgent:
            speed = 1.06
            max_sent = 1
            reason = "Kısa ve öz komut/soru temposu"
            label = "Hızlı & Öz"
        else:
            speed = 1.0
            max_sent = 2
            reason = "Standart akış temposu"
            label = "Dengeli"

        return {
            "enabled": True,
            "mode_label": label,
            "speed_multiplier": round(speed, 3),
            "max_sentences": max_sent,
            "reason": reason,
        }

    def record_user_utterance(self, user_text: str, hour: Optional[int] = None, dnd_active: bool = False) -> Dict[str, Any]:
        """Kullanıcının son mesajını analiz ederek aktif konuşma profilini günceller."""
        profile = self.compute_profile(user_text=user_text, hour=hour, dnd_active=dnd_active)
        with self._lock:
            self._last_profile = profile
        return dict(profile)

    def get_current_profile(self) -> Dict[str, Any]:
        """Güncel adaptif profili döner."""
        with self._lock:
            if not self._enabled:
                return {
                    "enabled": False,
                    "mode_label": "Sabit (Kapalı)",
                    "speed_multiplier": 1.0,
                    "max_sentences": 2,
                    "reason": "Adaptif mod devre dışı",
                }
            return dict(self._last_profile)

    def get_status(self) -> Dict[str, Any]:
        """HUD senkronizasyonu için aktif durumu döner."""
        return self.get_current_profile()


adaptive_speech = AdaptiveSpeechController()
