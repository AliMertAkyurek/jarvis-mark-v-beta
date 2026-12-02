"""
Özellik #5b: Sesli & Biyometrik Kimlik Kilidi (tools/voice_security.py)
SOLID Prensipleri:
- Single Responsibility: Hassas sistem ve finans işlemleri için hafif FFT tabanlı ses izi,
  güvenlik parolası ve yüz biyometrisi doğrulamasını koordine eder.
- Open/Closed: Korunan eylem listesi ve doğrulama yöntemleri yapılandırılabilir.
"""

from __future__ import annotations

import json
import threading
import time
from typing import Any, Dict, List, Optional, Tuple

import numpy as np

from core.logger import logger
from tools.json_store import get_data_file_path

DEFAULT_PROTECTED_ACTIONS: List[str] = [
    "lock_pc",
    "shutdown_pc",
    "restart_pc",
    "sleep_pc",
    "execute_btcturk_order",
    "financial_transaction",
    "send_whatsapp",
    "send_email",
]


class VoiceIdentityGuard:
    """Hassas eylemler öncesinde ses parolası, ses izi veya yüz biyometrisi doğrulaması yapar."""

    def __init__(self) -> None:
        self._lock = threading.Lock()

    def _default_state(self) -> Dict[str, Any]:
        return {
            "enabled": False,
            "passphrase": "stark onay",
            "protected_actions": list(DEFAULT_PROTECTED_ACTIONS),
            "voiceprint": None,
            "updated_at": 0.0,
        }

    def _load_state(self) -> Dict[str, Any]:
        path = get_data_file_path("voice_security.json")
        default = self._default_state()
        if not path.exists():
            return default
        try:
            loaded = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                default.update(loaded)
        except Exception:
            pass
        return default

    def _save_state(self, state: Dict[str, Any]) -> None:
        path = get_data_file_path("voice_security.json")
        path.parent.mkdir(parents=True, exist_ok=True)
        state["updated_at"] = time.time()
        path.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")

    def is_enabled(self) -> bool:
        with self._lock:
            return bool(self._load_state().get("enabled", False))

    def set_enabled(self, enabled: bool) -> Dict[str, Any]:
        with self._lock:
            st = self._load_state()
            st["enabled"] = bool(enabled)
            self._save_state(st)
        logger.info({"enabled": bool(enabled)}, "Voice security guard toggled")
        return self.get_status()

    def set_passphrase(self, phrase: str) -> Dict[str, Any]:
        clean = re_clean_phrase(phrase)
        if not clean:
            return self.get_status()
        with self._lock:
            st = self._load_state()
            st["passphrase"] = clean
            self._save_state(st)
        logger.info({"length": len(clean)}, "Voice security passphrase updated")
        return self.get_status()

    @staticmethod
    def extract_voice_features(samples: np.ndarray, sr: int = 16000) -> Optional[List[float]]:
        """NumPy FFT ile 8 log-aralıklı spektral bant enerjisi + spektral merkez + ZCR çıkarır."""
        if samples is None:
            return None
        arr = np.asarray(samples, dtype=np.float32).flatten()
        if len(arr) < max(512, int(sr * 0.15)):
            return None

        max_abs = float(np.max(np.abs(arr)))
        if max_abs < 1e-4:
            return None
        arr = arr / max_abs

        # Kısa zamanlı FFT güç spektrumu
        win = np.hanning(len(arr)).astype(np.float32)
        spec = np.abs(np.fft.rfft(arr * win))
        freqs = np.fft.rfftfreq(len(arr), d=1.0 / float(sr or 16000))
        power = spec ** 2

        edges = np.geomspace(80.0, min(7500.0, float(sr) * 0.48), num=9)
        band_feats: List[float] = []
        for i in range(8):
            mask = (freqs >= edges[i]) & (freqs < edges[i + 1])
            energy = float(np.sum(power[mask])) if np.any(mask) else 0.0
            band_feats.append(float(np.log1p(energy)))

        total_spec = float(np.sum(spec)) + 1e-8
        centroid = float(np.sum(freqs * spec) / total_spec) / 4000.0
        zcr = float(np.mean(np.abs(np.diff(np.signbit(arr).astype(np.float32))))) * 2.0

        vec = np.array(band_feats + [centroid, zcr], dtype=np.float32)
        norm = float(np.linalg.norm(vec))
        if norm < 1e-8:
            return None
        vec = vec / norm
        return [round(float(v), 6) for v in vec.tolist()]

    def enroll_voiceprint(self, samples: np.ndarray, sr: int = 16000) -> Dict[str, Any]:
        """Kullanıcının ses izini güvenlik profiline kaydeder."""
        feats = self.extract_voice_features(samples, sr=sr)
        if not feats:
            return {"success": False, "message": "Ses izi çıkarılamadı; lütfen daha net konuşun efendim."}
        with self._lock:
            st = self._load_state()
            st["voiceprint"] = feats
            self._save_state(st)
        logger.info({"dims": len(feats)}, "Voiceprint enrolled")
        return {"success": True, "message": "Ses iziniz başarıyla kaydedildi efendim."}

    def verify_voiceprint(
        self, samples: np.ndarray, sr: int = 16000, threshold: float = 0.80
    ) -> Tuple[bool, float]:
        """Gelen sesi kayıtlı ses iziyle kosinüs benzerliği üzerinden karşılaştırır."""
        with self._lock:
            stored = self._load_state().get("voiceprint")
        if not stored or not isinstance(stored, list):
            return False, 0.0
        feats = self.extract_voice_features(samples, sr=sr)
        if not feats or len(feats) != len(stored):
            return False, 0.0
        a = np.asarray(stored, dtype=np.float32)
        b = np.asarray(feats, dtype=np.float32)
        denom = (float(np.linalg.norm(a)) * float(np.linalg.norm(b))) + 1e-8
        sim = float(np.dot(a, b) / denom)
        return sim >= float(threshold), round(sim, 4)

    def get_status(self) -> Dict[str, Any]:
        with self._lock:
            st = self._load_state()
        return {
            "enabled": bool(st.get("enabled", False)),
            "has_voiceprint": bool(st.get("voiceprint")),
            "passphrase_configured": bool(st.get("passphrase")),
            "protected_actions": list(st.get("protected_actions", DEFAULT_PROTECTED_ACTIONS)),
        }

    def verify_sensitive_action(
        self,
        action_name: str,
        passphrase_text: str = "",
        face_guard: Any = None,
        audio_samples: Optional[np.ndarray] = None,
    ) -> Dict[str, Any]:
        """Hassas eylem öncesinde parola, ses izi veya yüz biyometrisi doğrulaması yapar."""
        with self._lock:
            st = self._load_state()

        if not st.get("enabled", False):
            return {"verified": True, "method": "not_required"}

        protected = set(st.get("protected_actions", DEFAULT_PROTECTED_ACTIONS))
        if action_name not in protected:
            return {"verified": True, "method": "not_required"}

        expected = re_clean_phrase(str(st.get("passphrase", "stark onay")))
        incoming = re_clean_phrase(passphrase_text)
        if expected and incoming and (expected == incoming or expected in incoming):
            return {"verified": True, "method": "passphrase"}

        if audio_samples is not None and st.get("voiceprint"):
            ok_vp, score = self.verify_voiceprint(audio_samples)
            if ok_vp:
                return {"verified": True, "method": "voiceprint", "score": score}

        if face_guard is not None:
            try:
                fg_st = face_guard.get_status()
                if fg_st.get("enrolled") and hasattr(face_guard, "verify_owner_quick"):
                    if face_guard.verify_owner_quick():
                        return {"verified": True, "method": "face"}
            except Exception:
                pass

        return {
            "verified": False,
            "method": "none",
            "reason": "Güvenlik parolası veya ses/yüz doğrulaması gerekli.",
        }


def re_clean_phrase(text: str) -> str:
    return " ".join((text or "").replace("İ", "i").replace("I", "ı").lower().split()).strip()


voice_security_guard = VoiceIdentityGuard()
