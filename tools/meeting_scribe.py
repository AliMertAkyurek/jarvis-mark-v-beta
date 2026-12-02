"""
Özellik #3: Ders & Toplantı Yazmanı (tools/meeting_scribe.py)
SOLID Prensipleri:
- Single Responsibility: Ses oturumunu kaydeder, metin segmentlerini zaman damgasıyla toplar,
  anahtar kavramları / aksiyon maddelerini çıkarır ve özetler.
- Dependency Inversion: STT için audio_bridge, özetleme için llm_client ve görev kaydı için
  scratchpad_manager arayüzlerini parametre olarak alır.
"""

from __future__ import annotations

import datetime
import json
import os
import re
import threading
import time
import uuid
from collections import Counter
from typing import Any, Dict, List, Optional

from core.logger import logger
from tools.json_store import get_data_file_path

_TR_STOPWORDS = {
    "acaba", "ama", "ancak", "artık", "aslında", "az", "bazı", "belki", "ben", "beni",
    "benim", "beri", "beş", "bile", "bir", "biraz", "birçok", "biri", "birkaç", "birşey",
    "biz", "bize", "bizi", "bizim", "böyle", "bu", "buna", "bunda", "bundan", "bunu",
    "bunun", "burada", "çok", "çünkü", "da", "daha", "dahi", "de", "defa", "değil",
    "diğer", "diye", "dokuz", "dolayı", "dört", "efendim", "eğer", "en", "et", "etti",
    "fakat", "falan", "filan", "gibi", "göre", "halen", "hangi", "hani", "hatta",
    "hem", "henüz", "hep", "hepsi", "her", "herkes", "hiç", "için", "iki", "ile",
    "ilgili", "ise", "işte", "kadar", "karşı", "kendi", "kendine", "kez", "ki", "kim",
    "kime", "kimi", "kimin", "kimse", "mı", "mi", "mu", "mü", "nasıl", "ne", "neden",
    "nerede", "nereden", "nereye", "niçin", "niye", "o", "olan", "olarak", "oldu",
    "olduğu", "olduğunu", "olmak", "olsa", "olur", "olursa", "on", "ona", "ondan",
    "onlar", "onu", "onun", "orada", "oysa", "öyle", "pek", "sadece", "sanki", "sekiz",
    "sen", "senden", "seni", "senin", "siz", "size", "sizi", "sizin", "sonra", "şu",
    "şuna", "şunu", "tabi", "tam", "tüm", "üç", "üzere", "var", "vardı", "ve", "veya",
    "ya", "yani", "yapılan", "yapmak", "yedi", "yerine", "yine", "yok", "zaten",
}

_ACTION_REGEX = re.compile(
    r"(?:ödev|yapılacak|teslim|hatırlat|toplantı|sınav|yarın|kontrol\s+et|gönder|hazırla|saat\s+\d)",
    re.IGNORECASE,
)


class MeetingScribe:
    """Ders ve toplantı konuşmalarını yazıya döküp özet ve görev listesi çıkaran yönetici."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._active: bool = False
        self._session_id: str = ""
        self._title: str = "Ders / Toplantı"
        self._source: str = "auto"
        self._started_ts: float = 0.0
        self._segments: List[Dict[str, Any]] = []
        self._stop_event = threading.Event()
        self._capture_thread: Optional[threading.Thread] = None

    def _load_history(self) -> List[Dict[str, Any]]:
        path = get_data_file_path("meeting_notes.json")
        if not path.exists():
            return []
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            return data if isinstance(data, list) else []
        except Exception:
            return []

    def _save_history(self, items: List[Dict[str, Any]]) -> None:
        path = get_data_file_path("meeting_notes.json")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(items[-30:], ensure_ascii=False, indent=2), encoding="utf-8")

    @staticmethod
    def _find_capture_device(source: str = "auto") -> Optional[int]:
        """Loopback/Stereo Mix veya varsayılan giriş ses aygıtının indeksini bulur."""
        try:
            import sounddevice as sd
            devices = sd.query_devices()
            want_loop = str(source or "auto").lower() in ("system", "loopback", "auto")
            if want_loop:
                for idx, dev in enumerate(devices):
                    if int(dev.get("max_input_channels", 0)) > 0:
                        name_low = str(dev.get("name", "")).lower()
                        if any(k in name_low for k in ("stereo mix", "stereo karışımı", "loopback", "what u hear", "wasapi")):
                            return idx
            default_in = sd.default.device[0] if isinstance(sd.default.device, (list, tuple)) else sd.default.device
            if isinstance(default_in, int) and default_in >= 0:
                return default_in
        except Exception as e:
            logger.debug({"error": str(e)}, "Capture device discovery failed")
        return None

    def start_session(
        self,
        title: str = "Ders / Toplantı",
        source: str = "auto",
        audio_bridge: Any = None,
    ) -> Dict[str, Any]:
        """Yeni bir ders veya toplantı kayıt oturumu başlatır."""
        clean_title = (title or "Ders / Toplantı").strip() or "Ders / Toplantı"
        with self._lock:
            self._stop_event.set()
            self._active = True
            self._session_id = uuid.uuid4().hex[:8]
            self._title = clean_title
            self._source = (source or "auto").strip().lower()
            self._started_ts = time.time()
            self._segments = []
            self._stop_event = threading.Event()
            stop_ev = self._stop_event

        # Canlı modda ve audio_bridge verilmişse 5 saniyelik pencerelerle ses yakalayıp metne döker
        if os.environ.get("JARVIS_TEST_MODE") != "1" and audio_bridge is not None:
            dev_idx = self._find_capture_device(self._source)

            def _capture_loop() -> None:
                import numpy as np
                try:
                    import sounddevice as sd
                except Exception:
                    return
                sr = 16000
                chunk_samples = sr * 5
                while not stop_ev.is_set():
                    try:
                        rec = sd.rec(chunk_samples, samplerate=sr, channels=1, dtype="int16", device=dev_idx)
                        # Bekleme sırasında erken durdurma sinyaline hızlı yanıt ver
                        for _ in range(50):
                            if stop_ev.wait(timeout=0.1):
                                sd.stop()
                                return
                        sd.wait()
                        arr = np.asarray(rec).flatten().astype(np.int16)
                        if len(arr) > 0 and float(np.max(np.abs(arr))) > 160.0:
                            text = audio_bridge.transcribe_audio_samples(arr, sr=sr)
                            if text and text.strip():
                                self.add_transcript_segment(text.strip(), speaker="Kayıt")
                    except Exception as e:
                        logger.debug({"error": str(e)}, "MeetingScribe capture tick error")
                        if stop_ev.wait(timeout=1.5):
                            return

            self._capture_thread = threading.Thread(
                target=_capture_loop, daemon=True, name="MeetingScribeThread"
            )
            self._capture_thread.start()

        logger.info({"session_id": self._session_id, "title": self._title}, "MeetingScribe session started")
        return self.get_status()

    def add_transcript_segment(self, text: str, speaker: str = "Konuşmacı") -> Dict[str, Any]:
        """Aktif oturuma zaman damgalı bir konuşma segmenti ekler."""
        clean = (text or "").strip()
        if not clean:
            return {}
        seg = {
            "time": datetime.datetime.now().strftime("%H:%M:%S"),
            "speaker": (speaker or "Konuşmacı").strip() or "Konuşmacı",
            "text": clean,
        }
        with self._lock:
            if not self._active:
                self._active = True
                self._session_id = self._session_id or uuid.uuid4().hex[:8]
                self._started_ts = self._started_ts or time.time()
            self._segments.append(seg)
            if len(self._segments) > 400:
                self._segments = self._segments[-400:]
        return seg

    @staticmethod
    def _extract_key_concepts(full_text: str, limit: int = 6) -> List[str]:
        """Metinden Türkçe durak kelimelerini eleyerek öne çıkan anahtar kavramları döndürür."""
        words = re.findall(r"[a-zA-ZçğıöşüÇĞİÖŞÜ0-9]{4,}", (full_text or "").lower())
        filtered = [w for w in words if w not in _TR_STOPWORDS and not w.isdigit()]
        if not filtered:
            return []
        counts = Counter(filtered)
        return [w for w, _ in counts.most_common(limit)]

    @staticmethod
    def _extract_action_items(segments: List[Dict[str, Any]]) -> List[str]:
        """Konuşma cümleleri içinden görev, ödev, toplantı ve hatırlatıcı aksiyonlarını ayıklar."""
        actions: List[str] = []
        seen = set()
        for seg in segments:
            raw_txt = str(seg.get("text", "")).strip()
            for sent in re.split(r"(?<=[.!?])\s+|\n+", raw_txt):
                clean = sent.strip()
                if len(clean) < 8:
                    continue
                if _ACTION_REGEX.search(clean):
                    key = clean.lower()
                    if key not in seen:
                        seen.add(key)
                        actions.append(clean)
        return actions

    def stop_and_summarize(
        self,
        llm_client: Any = None,
        reminder_manager: Any = None,
        scratchpad_manager: Any = None,
        auto_create_tasks: bool = True,
    ) -> Dict[str, Any]:
        """Aktif oturumu durdurur, özet + anahtar kavram + aksiyon çıkarır ve kaydeder."""
        with self._lock:
            self._stop_event.set()
            was_active = self._active
            self._active = False
            title = self._title
            session_id = self._session_id or uuid.uuid4().hex[:8]
            started = self._started_ts or time.time()
            segments = list(self._segments)
            cap_thread = self._capture_thread
            self._capture_thread = None

        if cap_thread and cap_thread.is_alive():
            try:
                cap_thread.join(timeout=0.5)
            except Exception:
                pass

        duration_sec = max(1, int(round(time.time() - started))) if was_active else 0
        full_text = " ".join(str(s.get("text", "")).strip() for s in segments if s.get("text"))
        key_concepts = self._extract_key_concepts(full_text, limit=6)
        action_items = self._extract_action_items(segments)

        summary = ""
        if full_text and llm_client is not None and getattr(llm_client, "is_configured", lambda: False)():
            try:
                prompt = (
                    f"Aşağıdaki '{title}' oturum metnini J.A.R.V.I.S. üslubunda 2-3 kısa Türkçe cümleyle "
                    f"özetle, ardından öne çıkan görevleri belirt:\n\n{full_text[:5000]}"
                )
                llm_out = llm_client.chat([{"role": "user", "content": prompt}], format_json=False)
                if llm_out and "API anahtarı" not in llm_out and len(llm_out.strip()) > 10:
                    summary = llm_out.strip()
            except Exception as e:
                logger.debug({"error": str(e)}, "MeetingScribe LLM summary fallback")

        if not summary:
            if not segments:
                summary = f"'{title}' kaydı durduruldu ancak henüz konuşma metni yakalanmadı."
            else:
                preview_sents = [str(s.get("text", "")).strip() for s in segments[:3]]
                concept_str = ", ".join(key_concepts[:4]) if key_concepts else "genel başlıklar"
                summary = (
                    f"'{title}' oturumu tamamlandı ({len(segments)} bölüm). "
                    f"Öne çıkan kavramlar: {concept_str}. Özet akış: {' '.join(preview_sents)[:260]}"
                )

        created_tasks: List[str] = []
        if auto_create_tasks and action_items:
            for item in action_items[:3]:
                if scratchpad_manager is not None and hasattr(scratchpad_manager, "add_note"):
                    try:
                        scratchpad_manager.add_note(f"[Toplantı] {item}")
                        created_tasks.append(item)
                    except Exception:
                        pass
                elif reminder_manager is not None and hasattr(reminder_manager, "add_reminder"):
                    created_tasks.append(item)

        record = {
            "id": session_id,
            "title": title,
            "date": datetime.datetime.now().strftime("%Y-%m-%d %H:%M"),
            "duration_sec": duration_sec,
            "segment_count": len(segments),
            "summary": summary,
            "key_concepts": key_concepts,
            "action_items": action_items,
            "created_tasks": created_tasks,
            "transcript_preview": full_text[:400],
        }

        with self._lock:
            history = self._load_history()
            history.append(record)
            self._save_history(history)

        logger.info({"session_id": session_id, "segments": len(segments), "actions": len(action_items)}, "MeetingScribe session summarized")
        return {"status": "SUCCESS", **record}

    def get_status(self) -> Dict[str, Any]:
        with self._lock:
            elapsed = int(max(0, time.time() - self._started_ts)) if self._active and self._started_ts else 0
            return {
                "active": self._active,
                "session_id": self._session_id,
                "title": self._title,
                "source": self._source,
                "elapsed_sec": elapsed,
                "segment_count": len(self._segments),
                "latest_segment": self._segments[-1] if self._segments else None,
            }

    def list_sessions(self, limit: int = 5) -> List[Dict[str, Any]]:
        with self._lock:
            items = self._load_history()
        return list(reversed(items))[: max(1, int(limit))]


meeting_scribe = MeetingScribe()
