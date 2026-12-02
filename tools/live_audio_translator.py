"""
Özellik 7: Canlı Video / Toplantı Çevirmeni ve Anlık Altyazı (tools/live_audio_translator.py)
Neden: Bilgisayarda oynatılan yabancı video/toplantı seslerini dinleyip HUD üzerinde
canlı Türkçe altyazı olarak göstermek ve oturum sonunda özet çıkarmak.
"""

from __future__ import annotations

import datetime
import threading
import time
from typing import Any, Dict, List, Optional

from core.logger import logger


class LiveAudioTranslator:
    """Canlı video ve toplantı konuşmalarını anlık Türkçe altyazıya çeviren yönetici."""

    def __init__(self, translator=None):
        self.translator = translator
        self._lock = threading.Lock()
        self.active: bool = False
        self.target_lang: str = "tr"
        self.subtitles: List[Dict[str, str]] = []
        self._thread: Optional[threading.Thread] = None

    @property
    def is_active(self) -> bool:
        return self.active

    def start_live_translation(
        self,
        target_lang: str = "tr",
        translator=None,
        llm_client=None,
    ) -> str:
        """Canlı altyazı ve çeviri oturumunu başlatır."""
        with self._lock:
            self.active = True
            self.target_lang = target_lang or "tr"
            if translator:
                self.translator = translator
            # Oturum başlangıcı
            logger.info({"target_lang": self.target_lang}, "Live audio translation started")

        return "Canlı ses çevirmeni ve anlık Türkçe altyazı katmanı başlatıldı efendim."

    def stop_live_translation(self) -> str:
        """Canlı çeviri ve altyazıyı sonlandırır."""
        with self._lock:
            self.active = False
            logger.info({"subtitles_count": len(self.subtitles)}, "Live audio translation stopped")

        return "Canlı çeviri ve altyazı katmanı kapatıldı efendim."

    def push_subtitle_chunk(
        self,
        original_text: str,
        translator=None,
        llm_client=None,
        manual_translation: str = "",
    ) -> Dict[str, str]:
        """Yeni bir konuşma parçasını çevirip altyazı akışına ekler."""
        clean = (original_text or "").strip()
        if not clean:
            return {}

        now_str = datetime.datetime.now().strftime("%H:%M:%S")
        translated = clean
        if isinstance(translator, str) and not manual_translation:
            manual_translation = translator

        if manual_translation:
            translated = manual_translation
        else:
            # Çeviri yap
            active_trans = translator or self.translator
            if active_trans and hasattr(active_trans, "translate"):
                try:
                    res = active_trans.translate(clean, target_lang=self.target_lang, llm_client=llm_client)
                    if isinstance(res, str) and res.strip():
                        translated = res.strip()
                except Exception as e:
                    logger.debug({"error": str(e)}, "Subtitle translation fallback used")

        item = {
            "time": now_str,
            "original": clean,
            "translated": translated,
            "text": clean,
            "translation": translated,
        }

        with self._lock:
            self.subtitles.append(item)
            if len(self.subtitles) > 100:
                self.subtitles = self.subtitles[-100:]

        return item

    def get_live_state(self) -> Dict[str, Any]:
        """HUD durum senkronizasyonu için anlık altyazı verisini döner."""
        with self._lock:
            latest = self.subtitles[-1] if self.subtitles else None
            return {
                "active": self.active,
                "latest": latest,
                "count": len(self.subtitles),
                "chunks": list(self.subtitles),
            }

    def summarize_session(self, llm_client=None) -> str:
        """Tüm oturumda geçen konuşmaları 1-2 cümlede özetler."""
        with self._lock:
            if not self.subtitles:
                return "Henüz kaydedilmiş bir canlı konuşma altyazısı bulunmuyor efendim."
            all_text = " ".join(s.get("translated", "") for s in self.subtitles[-30:])

        if llm_client and len(all_text) > 40:
            try:
                prompt = (
                    f"Aşağıdaki konuşma kayıtlarını J.A.R.V.I.S. olarak maksimum 1-2 kısa, net ve anlamlı "
                    f"cümlede Türkçe özetle:\n\n{all_text}"
                )
                summary = llm_client.chat([{"role": "user", "content": prompt}], format_json=False)
                if summary and len(summary.strip()) > 5:
                    return f"Canlı oturum özeti: {summary.strip()}"
            except Exception:
                pass

        return f"Canlı oturum tamamlandı efendim. Toplam {len(self.subtitles)} altyazı satırı işlendi."


live_audio_translator = LiveAudioTranslator()
live_translator = live_audio_translator
