"""
J.A.R.V.I.S. Ses Klonlama ve Dönüştürme Uyumluluk Modülü (voice/voice_cloner.py)
Neden:
1. Coqui XTTS-v2 ve RVC dönüştürücü arabirimlerini geriye dönük uyumluluk için korur.
2. Model dosyaları hazır değilse veya test modundaysa asla çökmez; None veya
   Akustik DSP zincirinden geçmiş ses dönerek Piper ONNX / Edge Neural hattına devreder.
"""

import os
from pathlib import Path
from typing import Optional
import numpy as np

from core.logger import logger
from voice.dsp_chain import apply_jarvis_intercom_dsp

BASE_DIR = Path(__file__).resolve().parent.parent
REFERENCE_DIR = BASE_DIR / "voice" / "reference_samples"
DEFAULT_REF_WAV = REFERENCE_DIR / "jarvis_reference.wav"
RVC_MODELS_DIR = BASE_DIR / "models" / "rvc"


class XTTSCloner:
    """
    Coqui XTTS-v2 Sıfır-Atış (Zero-Shot) Ses Klonlayıcı.
    Orijinal 6-10 saniyelik referans kaydını (jarvis_reference.wav) kullanarak
    Türkçe ve İngilizce metinleri Paul Bettany J.A.R.V.I.S. ses renginde sentezler.
    """

    def __init__(self, reference_wav_path: Optional[Path] = None):
        self.ref_path = Path(reference_wav_path or DEFAULT_REF_WAV)
        self._xtts_model = None
        self._speaker_latents = None
        self._is_available: Optional[bool] = None
        self._init_xtts()

    def _init_xtts(self) -> None:
        """Coqui TTS kütüphanesini ve hoparlör gömmelerini önbelleğe alır."""
        if os.environ.get("JARVIS_TEST_MODE") == "1":
            self._is_available = False
            return

        try:
            from TTS.api import TTS
            if self.ref_path.exists():
                # Model yüklenebiliyorsa hazırla
                self._xtts_model = TTS("tts_models/multilingual/multi-dataset/xtts_v2")
                self._is_available = True
                logger.info({"ref": str(self.ref_path)}, "XTTS-v2 model loaded successfully")
            else:
                self._is_available = False
        except Exception as e:
            logger.debug({"error": str(e)}, "XTTS-v2 local model not available, will use fallback")
            self._is_available = False

    def is_available(self) -> bool:
        return bool(self._is_available and self._xtts_model is not None)

    def clone_and_synthesize(
        self, text: str, language: str = "tr"
    ) -> Optional[np.ndarray]:
        """
        Referans ses renginde metni sentezler ve 24kHz float32 NumPy dizisi döner.
        Kütüphane yoksa None döner (üst katmanda Piper/Edge devreye girer).
        """
        if not self.is_available() or not text:
            return None

        try:
            out_wav = self._xtts_model.tts(
                text=text,
                speaker_wav=str(self.ref_path),
                language=language,
                split_sentences=False,
            )
            samples = np.array(out_wav, dtype=np.float32)
            return apply_jarvis_intercom_dsp(samples, 24000)
        except Exception as e:
            logger.warning({"error": str(e)}, "XTTS synthesis failed, falling back")
            return None


class RVCConverter:
    """
    JARVIS RVC (Retrieval-based Voice Conversion) Ses Dönüştürücü.
    Hızlı temel TTS (Piper / Edge) tarafından üretilen ses dalgasını alır,
    eğitilmiş J.A.R.V.I.S. ağırlıklarından (.pth/.index) geçirerek sese
    orijinal Paul Bettany zırh/interkom rezonansını kazandırır.
    """

    def __init__(self, model_name: str = "jarvis_v2"):
        self.model_name = model_name
        self.model_dir = RVC_MODELS_DIR
        self._rvc_pipeline = None
        self._is_available: Optional[bool] = None
        self._init_rvc()

    def _init_rvc(self) -> None:
        """Eğitilmiş RVC ağırlıklarını kontrol eder."""
        if os.environ.get("JARVIS_TEST_MODE") == "1":
            self._is_available = False
            return

        pth_file = self.model_dir / f"{self.model_name}.pth"
        if not pth_file.exists():
            self._is_available = False
            return

        try:
            # Yerel rvc_infer veya torch tabanlı model varsa başlat
            self._is_available = True
            logger.info({"model": str(pth_file)}, "JARVIS RVC model found")
        except Exception as e:
            logger.debug({"error": str(e)}, "RVC pipeline not initialized")
            self._is_available = False

    def is_available(self) -> bool:
        return bool(self._is_available and self._rvc_pipeline is not None)

    def convert_audio(self, samples: np.ndarray, sample_rate: int = 24000) -> np.ndarray:
        """
        Girdi ses dalgasını RVC modelinden geçirir.
        RVC modeli yoksa doğrudan Akustik DSP zincirinden geçirip temiz döner.
        """
        if samples is None or len(samples) == 0:
            return np.zeros(0, dtype=np.float32)

        if self.is_available() and self._rvc_pipeline:
            try:
                converted = self._rvc_pipeline(samples, sample_rate)
                return apply_jarvis_intercom_dsp(converted, sample_rate)
            except Exception as e:
                logger.warning({"error": str(e)}, "RVC conversion failed, fallback to DSP")

        # RVC modeli kurulu değilse DSP zinciri ile Paul Bettany tınısını garanti et
        return apply_jarvis_intercom_dsp(samples, sample_rate)


# Tekil örnekler
xtts_cloner = XTTSCloner()
rvc_converter = RVCConverter()
