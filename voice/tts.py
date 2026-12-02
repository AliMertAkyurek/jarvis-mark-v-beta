"""
Jarvis Sinematik Ses Üretim Modülü (Text-to-Speech / TTS - voice/tts.py)
Neden:
1. Iron Man filmindeki J.A.R.V.I.S. (Paul Bettany) karakterinin sakin, centilmen,
   kusursuz diksiyonlu ve doğal insan konuşması kalitesindeki ses profillerini sunar.
2. %100 Ücretsiz ve Sınırsız 24kHz Stüdyo Kalitesinde Neural TTS (Edge Neural Multilingual & Turkish)
   ve Google Gemini 3.8 Studio AI (Charon) seçeneklerini destekler.
3. İnternet kesintisi durumunda yerel GPU (DirectML Piper Neural) motoruna kesintisiz yedeklenir.
4. Hata mesajlarında tüm teknik metni okumak yerine yalnızca kısa hata kodunu söyler.
"""

import os
import io
import re
import wave
import json
import socket
import base64
import asyncio
import threading
import subprocess
from pathlib import Path
from typing import Optional, Dict, Any
import aiohttp
import requests
from dotenv import load_dotenv
from core.logger import logger
from voice.voice_cloner import xtts_cloner, rvc_converter
from voice.dsp_chain import apply_jarvis_intercom_dsp

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env", override=True)


_HOUR_NAMES: Dict[int, str] = {
    1: "bir", 2: "iki", 3: "üç", 4: "dört", 5: "beş", 6: "altı",
    7: "yedi", 8: "sekiz", 9: "dokuz", 10: "on", 11: "on bir", 12: "on iki",
}
_HOUR_ACC: Dict[int, str] = {
    1: "biri", 2: "ikiyi", 3: "üçü", 4: "dördü", 5: "beşi", 6: "altıyı",
    7: "yediyi", 8: "sekizi", 9: "dokuzu", 10: "onu", 11: "on biri", 12: "on ikiyi",
}
_HOUR_DAT: Dict[int, str] = {
    1: "bire", 2: "ikiye", 3: "üçe", 4: "dörde", 5: "beşe", 6: "altıya",
    7: "yediye", 8: "sekize", 9: "dokuza", 10: "ona", 11: "on bire", 12: "on ikiye",
}


def format_turkish_spoken_time(hour: int, minute: int) -> str:
    """24 saatlik dilimi doğal Türkçe konuşma saatine çevirir (18:18 -> altıyı on sekiz geçiyor)."""
    h12 = (int(hour) % 12) or 12
    m = int(minute) % 60
    if m == 0:
        return _HOUR_NAMES[h12]
    if m == 30:
        return f"{_HOUR_NAMES[h12]} buçuk"
    if m == 15:
        return f"{_HOUR_ACC[h12]} çeyrek geçiyor"
    if m == 45:
        next_h12 = (h12 % 12) + 1
        return f"{_HOUR_DAT[next_h12]} çeyrek var"
    min_words = TTSEngine._turkish_num_to_words(m)
    return f"{_HOUR_ACC[h12]} {min_words} geçiyor"


def strip_parenthetical_content(text: str) -> str:
    """Parantez içindeki açıklamaları ve köşeli parantez etiketlerini önceki kelimenin noktalamasını bozmadan çıkarır."""
    if not text:
        return ""
    t = text
    # Noktalama/satır sonu hemen öncesindeki parantezi önceki boşluğuyla silerek kelime sonu prosodisini koru
    for _ in range(3):
        t = re.sub(r"\s*\([^()]*\)(?=\s*(?:[,.!?;:]|$))", "", t)
        t = re.sub(r"\s*\[[^\[\]]*\](?=\s*(?:[,.!?;:]|$))", "", t)
        t = re.sub(r"\([^()]*\)", " ", t)
        t = re.sub(r"\[[^\[\]]*\]", " ", t)
    t = re.sub(r"\s+([,.!?;:])", r"\1", t)
    return re.sub(r" {2,}", " ", t).strip()


def expand_clock_times_turkish(text: str) -> str:
    """Metindeki HH:MM ve 'saat HH.MM' saat ifadelerini doğal Türkçe okunuşa çevirir."""
    if not text:
        return ""

    def _colon_sub(m: re.Match) -> str:
        return format_turkish_spoken_time(int(m.group(1)), int(m.group(2)))

    def _dot_time_sub(m: re.Match) -> str:
        prefix = m.group(1) or ""
        return prefix + format_turkish_spoken_time(int(m.group(2)), int(m.group(3)))

    t = re.sub(r"\b([01]?\d|2[0-3]):([0-5]\d)\b(?!:\d)", _colon_sub, text)
    t = re.sub(r"(\bsaat\s+)([01]?\d|2[0-3])\.([0-5]\d)\b", _dot_time_sub, t, flags=re.IGNORECASE)
    return t


def _normalize_dotted_agent_names(text: str) -> str:
    """F.R.I.D.A.Y. ve J.A.R.V.I.S. kısaltma noktalarını büyük harfle başlayan yeni cümle sınırını koruyarak temizler."""
    t = re.sub(r"\b(?i:F\.R\.I\.D\.A\.Y\.)(?=\s+[A-ZÇĞİÖŞÜ])", "Friday.", text)
    t = re.sub(r"\b(?i:F\.R\.I\.D\.A\.Y\.?)", "Friday", t)
    t = re.sub(r"\b(?i:J\.A\.R\.V\.I\.S\.)(?=\s+[A-ZÇĞİÖŞÜ])", "Jarvis.", t)
    t = re.sub(r"\b(?i:J\.A\.R\.V\.I\.S\.?)", "Jarvis", t)
    return t


def enforce_jarvis_plain_text(text: str, max_sentences: int = 2) -> str:
    """
    J.A.R.V.I.S. Sıfır Sembollü Düz Metin Kuralı:
    1. Ünlem işaretlerini (!) noktaya (.) çevirir.
    2. Tüm markdown kod bloklarını, ters tırnakları, linkleri kaldırır.
    3. Tüm yıldız (*), diyez (#), alt çizgi (_), tilde (~), boru (|), büyüktür (>), şapka (^) sembollerini kaldırır.
    4. Emojileri temizler.
    5. Madde ve liste işaretlerini (-, •, 1., 2.) temizler.
    6. Yapay nezaket kalıplarını ('Tabii ki', 'Memnuniyetle', 'Harika bir soru', 'Size hemen yardımcı oluyorum') temizler.
    7. Metin 2 cümleyi aşıyorsa en anlamlı ilk 2 cümlede keser.
    8. Sadece doğrudan seslendirilecek pürüzsüz düz metin (plain text) döndürür.
    """
    if not text:
        return ""

    t = text.strip()
    # 1. Kod blokları ve tek tırnak kodları
    t = re.sub(r"```[\s\S]*?```", "", t)
    t = re.sub(r"`[^`]+`", "", t)
    # 2. Markdown linkleri: [metin](link) -> metin
    t = re.sub(r"\[([^\]]+)\]\([^\)]+\)", r"\1", t)
    # 3. Ünlem işaretlerini noktaya çevir
    t = t.replace("!", ".")
    # 4. Liste / madde işaretleri
    t = re.sub(r"^\s*[-*+•]\s+", "", t, flags=re.MULTILINE)
    t = re.sub(r"^\s*\d+[\.)]\s+", "", t, flags=re.MULTILINE)
    # 5. Yasaklı karakterler: * # _ ~ | > < ^ `
    t = re.sub(r"[*#_~|><^`]+", " ", t)
    # 6. Emojiler
    emoji_pattern = re.compile(
        r"[\U00010000-\U0010FFFF]|[\u2600-\u27FF]|[\u2300-\u23FF]|[\u2B50-\u2B55]|[\u200D\uFE0F]",
        flags=re.UNICODE,
    )
    t = emoji_pattern.sub("", t)
    # 7. Yapay nezaket ve chatbot kapanış kalıpları
    polite_fillers = [
        r"\btabii ki\b[,.]?",
        r"\bmemnuniyetle\b[,.]?",
        r"\bharika bir soru\b[,.]?",
        r"\bözetlemek gerekirse\b[,.]?",
        r"\belbette,?\s+hemen\s+yardımcı\s+olayım\.?",
        r"\bsize hemen yardımcı oluyorum\b[,.]?",
        r"\bbugün\s+size\s+nasıl\s+(?:yardımcı|destek)\s+olabilirim\??",
        r"\bsize\s+nasıl\s+(?:yardımcı|destek)\s+olabilirim\??",
        r"\bnasıl\s+(?:yardımcı|destek)\s+olabilirim\??",
        r"\b(?:size\s+)?yardımcı\s+olurum\b[,.]?",
        r"\b(?:size\s+)?yardımcı\s+olayım\b[,.]?",
        r"\byardımcı olmaktan mutluluk duyarım\b[,.]?",
        r"\bbaşka\s+bir\s+(?:sorunuz|arzunuz|isteğiniz|konuda\s+yardım)\s*(?:var\s+mı|olursa\s+buradayım)?\??\.?",
        r"\bsizin\s+için\s+yapabileceğim\s+başka\s+bir\s+şey\s+var\s+mı\??",
        r"\bherhangi\s+bir\s+konuda\s+yardımcı\s+olabilirim\.?",
        r"\biyi\s+çalışmalar\s+dilerim\.?",
    ]
    for p in polite_fillers:
        t = re.sub(p, "", t, flags=re.IGNORECASE)

    # 7.1 Türkçe metinlerde araya 'Sir' sıkıştırılmasını engelle, 'efendim' hitabına çevir
    is_pure_english = bool(re.search(r"\b(the|this|that|please|all systems nominal|at your service|good morning)\b", t, flags=re.IGNORECASE))
    if not is_pure_english:
        t = re.sub(r"\bSir\b", "efendim", t)
        t = re.sub(r"\bsir\b", "efendim", t)

    # 7.2 Kısaltma içi noktaların cümle bölmesini ve TTS telaffuzunu bozmasını önle
    t = _normalize_dotted_agent_names(t)

    # 8. Boşluk ve sarkan virgül normalizasyonu
    t = re.sub(r"\s+", " ", t).strip()
    t = re.sub(r",\s*([.?]|$)", r"\1", t)
    t = re.sub(r"^[,\s]+", "", t).strip()

    # 9. Cümle bölme (ondalık sayılardaki noktaları korumak için (?<!\d)(?<=[.?])\s+)
    sentence_pattern = r"(?<!\d)(?<=[.?])\s+"
    raw_parts = [s.strip() for s in re.split(sentence_pattern, t) if s.strip()]
    if not raw_parts:
        return "Sistemler hazır efendim."

    # Tekil kalan 'efendim.' hitabını sonraki cümleyle birleştir
    parts = []
    for p in raw_parts:
        clean_p = p.rstrip(".?!, ")
        if clean_p.lower() == "efendim" and not parts:
            parts.append("Efendim,")
        elif parts and parts[-1].endswith(","):
            parts[-1] = parts[-1] + " " + p
        else:
            parts.append(p)

    kept = parts[:max_sentences]
    res = " ".join(kept).strip()
    res = re.sub(r"[,\s]+([.?])$", r"\1", res)
    if not res.endswith(".") and not res.endswith("?"):
        res += "."
    return res


def wsola_time_stretch(samples: Any, rate: float, sample_rate: int = 24000) -> Any:
    """
    Zaman-uzayı (WSOLA - Waveform Similarity Overlap-Add) ile perdeyi ve ses tınısını
    bozmadan konuşma hızını ayarlar (STFT faz vokoderindeki tını kaymasını önler).
    """
    import numpy as np

    arr = np.asarray(samples, dtype=np.float32)
    if len(arr) == 0 or abs(rate - 1.0) < 1e-3:
        return arr

    win_len = int(0.025 * sample_rate)
    if win_len % 2 == 1:
        win_len += 1
    if len(arr) <= win_len:
        return arr

    hs = win_len // 2
    ha = max(1, int(round(hs * rate)))
    tol = int(0.008 * sample_rate)
    hann = np.hanning(win_len).astype(np.float32)

    out_len = int(np.ceil(len(arr) / rate)) + win_len
    y = np.zeros(out_len, dtype=np.float32)
    norm = np.zeros(out_len, dtype=np.float32)

    n0 = min(win_len, len(arr))
    y[:n0] += arr[:n0] * hann[:n0]
    norm[:n0] += hann[:n0]

    in_pos = ha
    out_pos = hs
    ov = win_len - hs

    while in_pos + win_len < len(arr) and out_pos + win_len < out_len:
        ref = y[out_pos:out_pos + ov]
        s_lo = max(0, in_pos - tol)
        s_hi = min(len(arr) - win_len, in_pos + tol)
        best_pos = in_pos
        best_corr = -1e18
        ref_norm = float(np.linalg.norm(ref)) + 1e-8
        for p in range(s_lo, s_hi + 1, 2):
            cand = arr[p:p + ov]
            c = float(np.dot(ref, cand)) / (ref_norm * (float(np.linalg.norm(cand)) + 1e-8))
            if c > best_corr:
                best_corr = c
                best_pos = p
        frame = arr[best_pos:best_pos + win_len] * hann
        y[out_pos:out_pos + win_len] += frame
        norm[out_pos:out_pos + win_len] += hann
        in_pos += ha
        out_pos += hs

    valid = norm > 1e-4
    y[valid] /= norm[valid]
    return y[:out_pos + ov]


# J.A.R.V.I.S. v5.0 Sinematik Ses Profilleri (Yalnızca 2 Seçenek: J.A.R.V.I.S. & F.R.I.D.A.Y.)
JARVIS_VOICE_PROFILES: Dict[str, Dict[str, str]] = {
    "jarvis-local-piper": {
        "label": "J.A.R.V.I.S. — Klasik Mavi HUD (Gemini 3.8 Stüdyo • Charon)",
        "engine": "gemini",
        "character": "jarvis",
        "gemini_model": "gemini-3.8-flash-lite-tts",
        "gemini_voice": "Charon",
        "gemini_fallback_model": "gemini-3.8-flash-tts",
        "gemini_fallback_voice": "Charon",
        "pocket_voice": "jarvis",
        "emotion": "sakin",
        "speed": "1.0",
        "sentence_gap_ms": "180",
        "model_name": "fahrettin",
        "edge_voice": "tr-TR-AhmetNeural",
        "rate": "-3%",
        "pitch": "-5Hz",
        "theme": "classic",
    },
    "jarvis-friday": {
        "label": "F.R.I.D.A.Y. — Yeşil HUD (Gemini Stüdyo • Kore)",
        "engine": "gemini",
        "character": "friday",
        "gemini_voice": "Kore",
        "pocket_voice": "female_1",
        "emotion": "",
        "speed": "1.0",
        "sentence_gap_ms": "180",
        "edge_voice": "tr-TR-EmelNeural",
        "edge_voice_en": "en-IE-EmilyNeural",
        "rate": "+0%",
        "pitch": "+0Hz",
        "theme": "stealth",
    },
}

VOICE_THEME_MAP: Dict[str, str] = {
    "jarvis-local-piper": "classic",
    "jarvis-friday": "stealth",
}

# Eski ve kaldırılmış ses adlarını aktif 2 profile (J.A.R.V.I.S. / F.R.I.D.A.Y.) güvenle yükselt
LEGACY_VOICE_MAP: Dict[str, str] = {
    "jarvis": "jarvis-local-piper",
    "friday": "jarvis-friday",
    "ultron": "jarvis-local-piper",
    "jarvis-ultron": "jarvis-local-piper",
    "jarvis-paul-bettany": "jarvis-local-piper",
    "jarvis-xtts-clone": "jarvis-local-piper",
    "jarvis-rvc-clone": "jarvis-local-piper",
    "jarvis-local-gpu": "jarvis-local-piper",
    "jarvis-local-dfki": "jarvis-local-piper",
    "jarvis-classic-tr": "jarvis-local-piper",
    "jarvis-film-original": "jarvis-local-piper",
    "jarvis-mark-85": "jarvis-local-piper",
    "jarvis-academic-pro": "jarvis-local-piper",
    "jarvis-british-butler": "jarvis-local-piper",
    "jarvis-gemini-charon": "jarvis-local-piper",
    "tr-TR-FahrettinNeural": "jarvis-local-piper",
    "tr-TR-AhmetNeural": "jarvis-local-piper",
    "tr-TR-EmelNeural": "jarvis-friday",
    "browser-natural-ahmet": "jarvis-local-piper",
    "tolga": "jarvis-local-piper",
    "en-AU-WilliamMultilingualNeural": "jarvis-local-piper",
    "en-US-BrianMultilingualNeural": "jarvis-local-piper",
    "de-DE-FlorianMultilingualNeural": "jarvis-local-piper",
    "fr-FR-RemyMultilingualNeural": "jarvis-local-piper",
}


class TTSEngine:
    """
    J.A.R.V.I.S. v5.0 Sinematik Ses Motoru.
    Yerel Piper ONNX (sıcak oturum), 24kHz Paul Bettany Bariton (edge-tts),
    Coqui XTTS-v2 Zero-Shot Ses Klonlama ve RVC Dönüştürücü mimarilerini destekler.
    """

    DEFAULT_VOICE = "jarvis-local-piper"

    def __init__(
        self,
        voice_name: str = "jarvis-local-piper",
        rate: str = "-3%",
        pitch: str = "-3Hz",
    ):
        self._voice_name = self.normalize_voice_name(voice_name)
        self.rate = rate
        self.pitch = pitch
        self._cache: Dict[str, str] = {}
        self._gemini_rate_limited_until: Dict[str, float] = {}
        self._lock = threading.Lock()
        self._worker_proc: Optional[subprocess.Popen] = None
        self._piper_voice = None
        self._piper_voices: Dict[str, Any] = {}
        self._syn_config = None
        self._piper_ready_event = threading.Event()
        self._piper_loader_lock = threading.Lock()
        self._piper_loader_started = False
        self._pocket_tts = None
        self._pocket_ready_event = threading.Event()
        self._pocket_loader_lock = threading.Lock()
        self._pocket_loader_started = False
        self._pocket_lock = threading.Lock()
        self._pocket_voices_registered = set()

        # Kalıcı arka plan asyncio döngüsü (edge-tts için sıfır başlatma gecikmesi sağlar)
        self._loop: Optional[asyncio.AbstractEventLoop] = None
        self._loop_thread: Optional[threading.Thread] = None
        self._start_async_loop()

        # Uygulama açılışında import-lock/GIL çakışmasını önlemek için Piper ONNX ve
        # gerekiyorsa Pocket-TTS önyüklemesi arka planda başlatılır.
        if os.environ.get("JARVIS_TEST_MODE") == "1":
            self._piper_ready_event.set()
            self._pocket_ready_event.set()
        else:
            self._start_piper_loader_once()
            if any(p.get("engine") == "pocket" for p in JARVIS_VOICE_PROFILES.values()):
                self._start_pocket_loader_once()
            else:
                self._pocket_ready_event.set()

    def _start_piper_loader_once(self) -> None:
        """Piper ONNX yükleyici thread'ini yalnızca bir kez başlatır."""
        with self._piper_loader_lock:
            if self._piper_loader_started:
                return
            self._piper_loader_started = True
        threading.Thread(
            target=self._init_piper_offline_fallback,
            name="PiperModelLoader",
            daemon=True,
        ).start()

    @classmethod
    def normalize_voice_name(cls, name: str) -> str:
        """Eski veya geçersiz ses kodlarını aktif J.A.R.V.I.S. ses profiline dönüştürür."""
        raw = (name or "").strip()
        if raw in JARVIS_VOICE_PROFILES:
            return raw
        if raw in LEGACY_VOICE_MAP:
            return LEGACY_VOICE_MAP[raw]
        return cls.DEFAULT_VOICE

    @classmethod
    def get_theme_for_voice(cls, voice_name: str) -> str:
        """Seçili ses karakterine karşılık gelen HUD renk temasını döner (J.A.R.V.I.S.=classic, F.R.I.D.A.Y.=stealth, ULTRON=ultron)."""
        norm = cls.normalize_voice_name(voice_name)
        return VOICE_THEME_MAP.get(norm, "classic")

    @property
    def voice_name(self) -> str:
        return self._voice_name

    @voice_name.setter
    def voice_name(self, val: str) -> None:
        self._voice_name = self.normalize_voice_name(val)

    def _start_async_loop(self) -> None:
        """Arka planda kalıcı bir asyncio event loop çalıştırır."""
        def _run_loop(loop: asyncio.AbstractEventLoop):
            asyncio.set_event_loop(loop)
            loop.run_forever()

        try:
            self._loop = asyncio.new_event_loop()
            self._loop_thread = threading.Thread(
                target=_run_loop, args=(self._loop,), daemon=True, name="JarvisEdgeTTSLoop"
            )
            self._loop_thread.start()
        except Exception as e:
            logger.error({"error": str(e)}, "Failed to start async TTS loop")
            self._loop = None

    def _init_piper_offline_fallback(self) -> None:
        """İnternet kesildiğinde veya yerel profilde devreye girecek Piper Neural modellerini hazırlar."""
        try:
            if os.environ.get("JARVIS_TEST_MODE") == "1":
                return

            # J.A.R.V.I.S. Kusursuz Diksiyon & Ağırbaşlı Konuşma Konfigürasyonu:
            # length_scale=1.04 -> Sakin, ağırbaşlı, zeki ve tane tane konuşma temposu
            # noise_scale=0.60 -> VITS difüzyon akustik kararlılığı (perde kaymasını önler)
            # noise_w_scale=0.35 -> Düzenli ve kararlı hece süresi
            try:
                from piper.config import SynthesisConfig
                # length_scale=1.02 -> Sakin, net ve doğal Marvel temposu (aşırı hızı önler)
                self._syn_config = SynthesisConfig(
                    length_scale=1.02,
                    noise_scale=0.58,
                    noise_w_scale=0.35,
                    normalize_audio=True,
                    volume=1.0,
                )
            except Exception:
                self._syn_config = None

            candidate_dirs = [BASE_DIR / "voice" / "models", BASE_DIR / "models" / "piper"]
            for m_name in ["fahrettin", "dfki", "alan"]:
                prefix = "en_GB" if m_name == "alan" else "tr_TR"
                m_path = None
                c_path = None
                for c_dir in candidate_dirs:
                    mp = c_dir / f"{prefix}-{m_name}-medium.onnx"
                    cp = c_dir / f"{prefix}-{m_name}-medium.onnx.json"
                    if mp.exists() and cp.exists():
                        m_path = mp
                        c_path = cp
                        break
                if m_path and c_path:
                    try:
                        import onnxruntime
                        from piper import PiperVoice
                        from piper.config import PiperConfig

                        with open(c_path, "r", encoding="utf-8") as f:
                            c_dict = json.load(f)

                        # CPUExecutionProvider ile ~30-50ms sıfır gecikme ve kararlı bellek oturumu
                        providers = ["CPUExecutionProvider"]
                        session = onnxruntime.InferenceSession(str(m_path), providers=providers)
                        self._piper_voices[m_name] = PiperVoice(
                            config=PiperConfig.from_dict(c_dict),
                            session=session,
                        )
                        if m_name in ("fahrettin", "dfki") and self._piper_voice is None:
                            self._piper_voice = self._piper_voices[m_name]
                    except Exception as e:
                        logger.warning({"model": m_name, "error": str(e)}, "Piper model loading skipped")

            self._piper_voice = self._piper_voices.get("fahrettin") or self._piper_voices.get("dfki")
        finally:
            self._piper_ready_event.set()

    async def _edge_synthesize_coro(self, text: str, edge_voice: str, rate: str, pitch: str) -> Optional[bytes]:
        """
        Microsoft Azure 24kHz Multilingual v2 Neural TTS üzerinden gerçek zamanlı ses akışı alır.
        Windows'ta IPv6 DNS gecikmesini (5sn) önlemek için doğrudan IPv4 (AF_INET) TCPConnector kullanır.
        """
        import edge_tts

        # Sesin 1 cümleliğine farklı bir karaktere/aksana kaymaması için DAİMA aynı ses profiliyle tekrar dene
        attempts = [
            (edge_voice, rate, pitch),
            (edge_voice, rate, pitch),
            (edge_voice, rate, pitch),
        ]
        for v_name, v_rate, v_pitch in attempts:
            try:
                conn = aiohttp.TCPConnector(family=socket.AF_INET)
                communicate = edge_tts.Communicate(
                    text=text, voice=v_name, rate=v_rate, pitch=v_pitch, connector=conn
                )
                audio_chunks = bytearray()
                async for chunk in communicate.stream():
                    if chunk.get("type") == "audio" and chunk.get("data"):
                        audio_chunks.extend(chunk["data"])
                if len(audio_chunks) > 400:
                    return bytes(audio_chunks)
            except Exception:
                await asyncio.sleep(0.1)
        return None

    def _synthesize_with_edge_neural(
        self, clean_text: str, profile: Dict[str, str], speed_multiplier: float = 1.0
    ) -> Optional[str]:
        """Kalıcı asyncio döngüsü üzerinde stüdyo kalitesinde 24kHz Neural ses üretir."""
        # Saf İngilizce cümlelerde karaktere özel İngilizce ses (örn. İrlandalı F.R.I.D.A.Y.) varsa seç
        is_english = bool(re.search(r"\b(the|this|that|please|systems|nominal|welcome|sir|initializing)\b", clean_text, flags=re.IGNORECASE))
        edge_voice = profile.get("edge_voice_en") if (is_english and profile.get("edge_voice_en")) else profile.get("edge_voice", "tr-TR-EmelNeural")
        base_rate_str = profile.get("rate", "+8%")
        rate = base_rate_str
        if abs(float(speed_multiplier) - 1.0) > 1e-3:
            m_rate = re.search(r"([+-]?\d+)", str(base_rate_str))
            base_pct = int(m_rate.group(1)) if m_rate else 0
            delta_pct = int(round((float(speed_multiplier) - 1.0) * 100))
            final_pct = max(-10, min(6, base_pct + delta_pct))
            rate = f"{final_pct:+d}%"
        pitch = profile.get("pitch", "+0Hz")

        try:
            if self._loop and self._loop.is_running():
                future = asyncio.run_coroutine_threadsafe(
                    self._edge_synthesize_coro(clean_text, edge_voice, rate, pitch),
                    self._loop,
                )
                audio_bytes = future.result(timeout=14.0)
            else:
                audio_bytes = asyncio.run(
                    self._edge_synthesize_coro(clean_text, edge_voice, rate, pitch)
                )
            if audio_bytes and len(audio_bytes) > 400:
                return base64.b64encode(audio_bytes).decode("ascii")
        except Exception as e:
            logger.warning({"voice": edge_voice, "error": repr(e)}, "Edge neural TTS fallback triggered")
        return None

    @staticmethod
    def _wrap_pcm16_to_wav_b64(raw_pcm: bytes, sample_rate: int = 24000) -> str:
        """Ham 16-bit mono PCM baytlarını standart RIFF WAV Base64 formatına sarar."""
        wav_io = io.BytesIO()
        with wave.open(wav_io, "wb") as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)
            wf.setframerate(sample_rate)
            wf.writeframes(raw_pcm)
        return base64.b64encode(wav_io.getvalue()).decode("ascii")

    def _synthesize_with_gemini_studio(
        self, clean_text: str, profile: Dict[str, str], speed_multiplier: float = 1.0
    ) -> Optional[str]:
        """
        Google Gemini Stüdyo Native Audio TTS (J.A.R.V.I.S. voice_hequfotytgmt / Charon / Kore) ile
        24 kHz doğal stüdyo kalitesinde ses üretir (WSOLA bozulması olmadan).
        """
        if os.environ.get("JARVIS_TEST_MODE") == "1":
            return None
        api_key = os.getenv("GEMINI_API_KEY", "").strip().strip("\"'")
        if not api_key:
            return None

        primary_voice = profile.get("gemini_voice", "Charon")
        primary_model = profile.get("gemini_model", "gemini-3.8-flash-lite-tts")
        fallback_model = profile.get(
            "gemini_fallback_model",
            "gemini-3.8-flash-tts" if primary_model == "gemini-3.8-flash-lite-tts" else "gemini-3.8-flash-lite-tts",
        )
        fallback_voice = profile.get("gemini_fallback_voice", primary_voice)

        candidates_list = [(primary_model, primary_voice)]
        if fallback_model and fallback_model != primary_model:
            candidates_list.append((fallback_model, fallback_voice))

        import time as _t
        rate_limited = getattr(self, "_gemini_rate_limited_until", None)
        if rate_limited is None:
            rate_limited = {}
            self._gemini_rate_limited_until = rate_limited

        for model_id, voice_id in candidates_list:
            now_mono = _t.monotonic()
            if now_mono < rate_limited.get(model_id, 0.0):
                continue

            payload = {
                "contents": [{"parts": [{"text": clean_text}]}],
                "generationConfig": {
                    "responseModalities": ["AUDIO"],
                    "speechConfig": {
                        "voiceConfig": {
                            "prebuiltVoiceConfig": {
                                "voiceName": voice_id,
                            }
                        }
                    },
                },
            }
            url = f"https://generativelanguage.googleapis.com/v1beta/models/{model_id}:generateContent?key={api_key}"
            max_tries = 2
            for attempt_idx in range(max_tries):
                try:
                    res = requests.post(url, json=payload, timeout=(4, 12))
                    if res.status_code == 429:
                        cd = 30.0
                        ra = res.headers.get("Retry-After") if hasattr(res, "headers") else None
                        if ra:
                            try:
                                cd = max(15.0, min(60.0, float(ra)))
                            except (TypeError, ValueError):
                                cd = 30.0
                        rate_limited[model_id] = _t.monotonic() + cd
                        logger.warning({"model": model_id, "voice": voice_id, "status": 429, "cooldown_sec": cd}, "Gemini TTS rate-limited; cooling down and switching")
                        break
                    if res.status_code >= 500:
                        logger.warning({"model": model_id, "voice": voice_id, "status": res.status_code}, "Gemini TTS server error")
                        if attempt_idx == 0:
                            _t.sleep(0.2)
                            continue
                        break
                    if res.status_code != 200:
                        logger.warning({"model": model_id, "voice": voice_id, "status": res.status_code}, "Gemini TTS model returned non-200")
                        break
                    data = res.json()
                    candidates = data.get("candidates", [])
                    if not candidates:
                        break
                    parts = candidates[0].get("content", {}).get("parts", [])
                    if not parts:
                        break
                    inline_data = parts[0].get("inlineData", {})
                    b64_audio = inline_data.get("data", "")
                    mime_type = str(inline_data.get("mimeType", "")).lower()
                    if not b64_audio or len(b64_audio) <= 500:
                        break
                    rate_limited.pop(model_id, None)
                    if "wav" in mime_type:
                        return b64_audio
                    # Ham audio/L16 PCM yanıtları için 24 kHz WAV başlığı ekle
                    raw_bytes = base64.b64decode(b64_audio)
                    if raw_bytes[:4] == b"RIFF":
                        return b64_audio
                    sr_match = re.search(r"rate=(\d+)", mime_type)
                    sr = int(sr_match.group(1)) if sr_match else 24000
                    return self._wrap_pcm16_to_wav_b64(raw_bytes, sample_rate=sr)
                except Exception as e:
                    logger.warning({"model": model_id, "voice": voice_id, "error": str(e)}, "Gemini Studio TTS fallback")
                    break
        return None

    def _synthesize_with_piper(self, clean_text: str, model_name: Optional[str] = None) -> Optional[str]:
        """Yerel Piper ONNX motoru ile WAV sentezler (~180ms)."""
        pv = None
        if model_name and hasattr(self, "_piper_voices"):
            pv = self._piper_voices.get(model_name)
        if not pv and not model_name:
            pv = getattr(self, "_piper_voice", None)

        # Arka plan Piper yüklemesi henüz bitmediyse yalnızca gerçekten gerektiğinde hemen başlat ve bekle
        if not pv and hasattr(self, "_piper_ready_event") and not self._piper_ready_event.is_set():
            if hasattr(self, "_start_piper_loader_once"):
                self._start_piper_loader_once()
            self._piper_ready_event.wait(timeout=8.0)
            if model_name and hasattr(self, "_piper_voices"):
                pv = self._piper_voices.get(model_name)
        if not pv:
            pv = getattr(self, "_piper_voice", None)
        if not pv:
            return None
        try:
            wav_io = io.BytesIO()
            with wave.open(wav_io, "wb") as wav_file:
                pv.synthesize_wav(
                    clean_text, wav_file, syn_config=getattr(self, "_syn_config", None)
                )
            wav_bytes = wav_io.getvalue()
            if len(wav_bytes) > 500:
                return base64.b64encode(wav_bytes).decode("ascii")
        except Exception as e:
            logger.warning({"error": str(e)}, "Piper synthesis failed")
        return None

    def _start_pocket_loader_once(self) -> None:
        """Pocket-TTS-Turkish modelini (CPU / 0 VRAM) arka planda yalnızca bir kez yükler."""
        with self._pocket_loader_lock:
            if self._pocket_loader_started:
                return
            self._pocket_loader_started = True
        threading.Thread(
            target=self._init_pocket_tts,
            name="PocketTTSModelLoader",
            daemon=True,
        ).start()

    @staticmethod
    def _find_cached_pocket_snapshot() -> Optional[str]:
        """Yerel HuggingFace önbelleğinde hazır Pocket-TTS-Turkish anlık görüntüsünü ağ kontrolsüz bulur."""
        try:
            hub_dir = (
                Path.home()
                / ".cache"
                / "huggingface"
                / "hub"
                / "models--wite-tech--pocket-tts-turkish"
                / "snapshots"
            )
            if hub_dir.is_dir():
                for snap in sorted(hub_dir.iterdir(), key=lambda p: p.stat().st_mtime, reverse=True):
                    if (snap / "model.safetensors").is_file() and (snap / "config.yaml").is_file():
                        return str(snap)
        except Exception:
            pass
        return None

    def _init_pocket_tts(self) -> None:
        """Pocket-TTS-Turkish modelini oyun GPU VRAM'ini kilitlememek için CPU üzerinde hazırlar."""
        try:
            if os.environ.get("JARVIS_TEST_MODE") == "1":
                return
            from pocket_tts_turkish import TurkishTTS

            # Yerel önbellek varsa doğrudan klasörden yükle (açılışta HF ağ yoklamasını önler)
            # device="cpu": 0 MB GPU VRAM tüketir (~0.8sn sentez), oyunlarda VRAM taşması/FPS düşüşü yapmaz
            cached_snap = self._find_cached_pocket_snapshot()
            tts_model = (
                TurkishTTS.from_pretrained(cached_snap, device="cpu")
                if cached_snap
                else TurkishTTS.from_pretrained(device="cpu")
            )
            jarvis_ref = BASE_DIR / "voice" / "reference_samples" / "jarvis_clean.wav"
            if jarvis_ref.exists():
                tts_model.voice_from_file(str(jarvis_ref), name="jarvis")
                self._pocket_voices_registered.add("jarvis")
            self._pocket_tts = tts_model
            logger.info({"voices": list(self._pocket_voices_registered), "device": "cpu"}, "Pocket-TTS-Turkish ready (CPU / 0 VRAM)")
        except Exception as e:
            logger.warning({"error": str(e)}, "Pocket-TTS-Turkish initialization failed; will use fallback")
        finally:
            self._pocket_ready_event.set()

    def _synthesize_with_pocket(
        self, clean_text: str, profile: Dict[str, str], speed_multiplier: float = 1.0
    ) -> Optional[str]:
        """Pocket-TTS-Turkish ile sentezler; model yüklenirken hattı bekletmeden yedeğe düşer."""
        if os.environ.get("JARVIS_TEST_MODE") == "1":
            return None
        if not self._pocket_ready_event.is_set():
            self._start_pocket_loader_once()
            # Açılış sırasında ilk komutun 30 saniye susmaması için kısa bekleme; hazır değilse Edge/Piper'a geç
            self._pocket_ready_event.wait(timeout=1.2)
        if not self._pocket_tts:
            return None

        voice_key = profile.get("pocket_voice", "female_1")
        if voice_key == "jarvis" and "jarvis" not in self._pocket_voices_registered:
            voice_key = "male_1"
        emotion = profile.get("emotion") or None
        try:
            gap_ms = float(profile.get("sentence_gap_ms", 90))
        except (TypeError, ValueError):
            gap_ms = 90.0
        try:
            base_speed = float(profile.get("speed", 1.0))
        except (TypeError, ValueError):
            base_speed = 1.0
        speed = max(0.84, min(1.24, base_speed * float(speed_multiplier or 1.0)))

        try:
            with self._pocket_lock:
                wav = self._pocket_tts.generate(
                    clean_text,
                    voice=voice_key,
                    emotion=emotion,
                    sentence_gap_ms=gap_ms,
                )
            if wav is None or len(wav) < 400:
                return None
            if abs(speed - 1.0) > 1e-3:
                wav = wsola_time_stretch(wav, speed, sample_rate=24000)
            return self._samples_to_wav_base64(wav, 24000)
        except Exception as e:
            logger.warning({"voice": voice_key, "error": str(e)}, "Pocket-TTS synthesis failed; falling back")
            return None

    @staticmethod
    def summarize_for_speech(text: str, status: str = "SUCCESS", full_read: bool = False) -> str:
        """
        Ekranda tam metin görünürken sesli okunacak metni optimize eder:
        1. Eğer bir hata mesajıysa tüm teknik metni/JSON'u okumak yerine sadece kısa hata kodunu söyler.
        2. full_read=True ise (örn. Ekran İzleme) tüm içeriği kesmeden okur; aksi halde 3 cümlede özetler.
        """
        if not text:
            return ""

        raw = text.strip()
        low = raw.lower()

        is_error = (
            status in ["ERROR", "FORBIDDEN"]
            or low.startswith("hata:")
            or "bulut api yanıt veremedi" in low
            or "bağlantı hatası" in low
            or "hata oluştu" in low
            or "http 4" in low
            or "http 5" in low
        )
        if is_error:
            if status == "FORBIDDEN" or low.startswith("güvenlik engeli"):
                return "Efendim, bu işlem güvenlik politikamız gereği engellendi. Detaylar sağ paneldedir."

            code_match = re.search(r"\b(400|401|403|404|408|429|500|502|503|504)\b", raw)
            if code_match:
                err_code = code_match.group(1)
                return f"Efendim, işlem sırasında hata oluştu. Hata kodu {err_code}. Detayları sağ panele yazdım."

            if "api anahtarı" in low:
                return "Efendim, bulut API anahtarı hatası oluştu. Lütfen ayarları kontrol edin."

            return "Efendim, bir sistem hatası oluştu. Hata detaylarını sağ panele yazdım."

        if full_read:
            return enforce_jarvis_plain_text(raw, max_sentences=10)

        # J.A.R.V.I.S. Sesli Cevap İlkesi: Soğukkanlı, özlü, gereksiz uzatmasız en fazla 2 cümle
        cleaned = enforce_jarvis_plain_text(raw, max_sentences=2)
        if len(raw) > len(cleaned) + 80 and not cleaned.endswith("ekrandadır efendim."):
            cleaned = cleaned.rstrip(".!? ") + ". Detaylar ekrandadır efendim."
        return cleaned

    @staticmethod
    def split_into_speech_chunks(text: str, min_chunk_len: int = 14, max_chunk_len: int = 240) -> List[str]:
        """
        1 + N Hızlı Paketleme Mimarisi (First Sentence Fast + Rest Merged).
        İlk kısa cümle anında seslendirilmek üzere ayrılır (~400-800ms içinde çalmaya başlar).
        Kalan tüm cümleler tek bir blok olarak birleştirilir ve ilk cümle çalarken
        arka planda tek bir istekte indirilip hazır edilir.
        Böylece cümleler arası duraklama sıfıra iner ve 5 cümlede 10+ saniye bekleme tamamen biter.
        """
        if not text:
            return []

        raw = text.strip()
        pattern = r"(?<!\d)(?<=[.!?])\s+|\n+"
        raw_parts = [p.strip() for p in re.split(pattern, raw) if p.strip()]

        if len(raw_parts) <= 1:
            return [raw]

        first_chunk = raw_parts[0]
        idx = 1
        # Eğer ilk parça çok kısaysa (örn: "Evet.", "Peki efendim.") sonraki cümleyle birleştir
        if len(first_chunk) < min_chunk_len and len(raw_parts) > 1:
            first_chunk = f"{first_chunk} {raw_parts[1]}"
            idx = 2

        rest_parts = raw_parts[idx:]
        if not rest_parts:
            return [first_chunk]

        rest_chunk = " ".join(rest_parts).strip()
        return [first_chunk, rest_chunk]

    @staticmethod
    def _turkish_num_to_words(n: int) -> str:
        """Sayıları doğal Türkçe sözcüklere çevirir (örn: 50 -> elli, 7230 -> yedi bin iki yüz otuz)."""
        if n == 0:
            return "sıfır"
        ones = ["", "bir", "iki", "üç", "dört", "beş", "altı", "yedi", "sekiz", "dokuz"]
        tens = ["", "on", "yirmi", "otuz", "kırk", "elli", "altmış", "yetmiş", "seksen", "doksan"]

        def _triplet(val: int) -> str:
            res = []
            h = val // 100
            t = (val % 100) // 10
            o = val % 10
            if h > 1:
                res.append(ones[h] + " yüz")
            elif h == 1:
                res.append("yüz")
            if t > 0:
                res.append(tens[t])
            if o > 0:
                res.append(ones[o])
            return " ".join(res)

        parts = []
        billions = n // 1000000000
        n %= 1000000000
        millions = n // 1000000
        n %= 1000000
        thousands = n // 1000
        remainder = n % 1000

        if billions:
            parts.append(_triplet(billions) + " milyar")
        if millions:
            parts.append(_triplet(millions) + " milyon")
        if thousands == 1:
            parts.append("bin")
        elif thousands > 1:
            parts.append(_triplet(thousands) + " bin")
        if remainder:
            parts.append(_triplet(remainder))
        return " ".join(parts).strip()

    @classmethod
    def _expand_numbers_turkish(cls, text: str) -> str:
        """Metin içindeki ondalık ve tam sayıları doğal Türkçe okunuşlarına genişletir."""
        def _dec_sub(m):
            wh = int(m.group(1))
            dec = m.group(2)
            wh_str = cls._turkish_num_to_words(wh)
            if dec.startswith("0") and len(dec) == 2:
                dec_str = "sıfır " + cls._turkish_num_to_words(int(dec[1:]))
            else:
                dec_str = cls._turkish_num_to_words(int(dec))
            return f"{wh_str} virgül {dec_str}"

        t = re.sub(r"\b(\d+)[,.](\d{1,3})\b", _dec_sub, text)

        def _int_sub(m):
            val = int(m.group(1))
            if val < 100000000:
                return cls._turkish_num_to_words(val)
            return m.group(0)

        return re.sub(r"\b(\d+)\b", _int_sub, t)

    def _clean_text_for_speech(self, text: str) -> str:
        """
        Metni Türkçe seslendirme motorunun en doğal, diksiyonlu ve insansı okuyacağı hale getirir.
        Neden cümle birleştirme uygulanır:
        Microsoft Azure MultilingualNeural (örn: en-AU-WilliamMultilingualNeural) her cümlede ('.', '!', '?')
        bağımsız dil tespiti (LID) yapar. Eğer bir cümlede hiç Türkçe harf (ç, ğ, ı, ö, ş, ü) yoksa
        (örn: 'Merhaba efendim!', 'Sistemlerim aktif ve dinlemede.', 'Kontrol ediyorum efendim.')
        veya cümle çok kısaysa, model o 1 cümleyi İngilizce sanıp yabancı sesle okur ve sonraki cümlede
        Türkçeye döner. Bunu önlemek için Türkçe karakter içermeyen veya kısa cümleler virgül ile
        komşu Türkçe cümleye bağlanır; böylece model baştan sona tek ve sabit Türkçe sesle konuşur.
        """
        if not text:
            return ""
        clean = text

        # 0. Parantez içindeki yan bilgileri seslendirmeden çıkar, satır sonlarını duraklamaya çevir
        clean = re.sub(r"\[([^\]]+)\]\([^\)]+\)", r"\1", clean)
        clean = strip_parenthetical_content(clean)
        clean = re.sub(r"\r?\n+", ", ", clean)

        # 1. Saat ifadelerini (örn: 18:18 -> altıyı on sekiz geçiyor) iki nokta silinmeden önce çevir
        clean = expand_clock_times_turkish(clean)

        # 2. Emojileri ve Markdown sembollerini kaldır
        clean = re.sub(
            r"[🛡️⚠️✓✗•*`_#<>\ufffd⏰☀️💼💵📰🖥️📋📅🗂️👂🟢🔊🔇🎙️🍅🎨⚡✏️🗑️➕📊🚨📸🕒⏳💸🎲📚🌐📐🔧🗂🚫🔒🧠📓🎯\[\]\(\)\{\}\"\'\^~]",
            " ",
            clean,
        )

        # 3. Ondalık ve tam sayı sonlarındaki '.00' ifadelerini ve sayı önündeki +/- işaretlerini temizle (15000.00 -> 15000)
        clean = re.sub(r"[+\-](\d)", r"\1", clean)
        clean = re.sub(r"\b(\d+)[.,]00\b", r"\1", clean)
        clean = re.sub(r"\bv([0-9]+)\.([0-9]+)\b", r"versiyon \1 nokta \2", clean, flags=re.IGNORECASE)

        # 4. İki nokta, noktalı virgül ve tireleri doğal nefes duraklamasına çevir
        clean = clean.replace(":", ", ")
        clean = clean.replace(";", ", ")
        clean = clean.replace(" - ", ", ")
        clean = clean.replace("/", " ")
        clean = clean.replace("|", ", ")

        # 5. Kısaltmaları ve İngilizce özel kelimeleri Türkçe fonetik diksiyona çevir
        clean = _normalize_dotted_agent_names(clean)
        clean = re.sub(r"\bAI\b|\bA\.I\.\b", "yapay zeka", clean, flags=re.IGNORECASE)
        clean = re.sub(r"\bAPI\b", "A-P-İ", clean, flags=re.IGNORECASE)
        clean = re.sub(r"\bHUD\b", "had", clean, flags=re.IGNORECASE)
        clean = re.sub(r"\bURL\b", "u-re-le", clean, flags=re.IGNORECASE)
        clean = re.sub(r"\bID\b", "ay-di", clean, flags=re.IGNORECASE)
        clean = re.sub(r"\bPC\b", "bilgisayar", clean, flags=re.IGNORECASE)
        clean = re.sub(r"\bRAM\b", "rem", clean, flags=re.IGNORECASE)
        clean = re.sub(r"\bCPU\b", "sipiyu", clean, flags=re.IGNORECASE)
        clean = re.sub(r"\bGPU\b", "cipiyu", clean, flags=re.IGNORECASE)
        clean = re.sub(r"\bGB\b", " gigabayt", clean, flags=re.IGNORECASE)
        clean = re.sub(r"\bMB\b", " megabayt", clean, flags=re.IGNORECASE)
        clean = re.sub(r"\bKB\b", " kilobayt", clean, flags=re.IGNORECASE)
        clean = re.sub(r"\bTL\b", " Türk Lirası", clean, flags=re.IGNORECASE)
        clean = re.sub(r"\bdk\.?\b", " dakika", clean, flags=re.IGNORECASE)
        clean = re.sub(r"\bsn\.?\b", " saniye", clean, flags=re.IGNORECASE)
        clean = re.sub(r"\bWhatsApp\b", "Vatsap", clean, flags=re.IGNORECASE)
        clean = re.sub(r"\bYouTube\b", "Yutub", clean, flags=re.IGNORECASE)
        clean = re.sub(r"\bGoogle\b", "Gugıl", clean, flags=re.IGNORECASE)
        clean = re.sub(r"\bChrome\b", "Krom", clean, flags=re.IGNORECASE)
        clean = re.sub(r"\bSpotify\b", "Spotifay", clean, flags=re.IGNORECASE)
        clean = re.sub(r"\bWindows\b", "Vindovs", clean, flags=re.IGNORECASE)
        clean = re.sub(r"\bBitcoin\b", "Bitkoin", clean, flags=re.IGNORECASE)
        clean = re.sub(r"\bcommit\b", "komit", clean, flags=re.IGNORECASE)
        clean = re.sub(r"\bstatus\b", "durum", clean, flags=re.IGNORECASE)
        clean = re.sub(r"\bdiff\b", "fark", clean, flags=re.IGNORECASE)
        clean = clean.replace("%", " yüzde ")
        clean = clean.replace("°C", " derece ")
        clean = clean.replace("$", " dolar ")
        clean = clean.replace("€", " euro ")

        # 5.1 Şapkalı harfleri düzelt (â -> a, î -> i, û -> u) — espeak'in heceyi yapay uzatmasını önler
        clean = clean.replace("â", "a").replace("Â", "A")
        clean = clean.replace("î", "i").replace("Î", "I")
        clean = clean.replace("û", "u").replace("Û", "U")

        # 5.2 Telaffuzu yavaşlatan ve espeak'in hece uzattığı ağdalı kalıpları akıcı/modern Türkçe karşılıklarına çevir
        clean = re.sub(r"\b(?:her\s+zaman\s+)?(?:emrinize|hizmetinize)\s+amadeyim\b", "emrinizdeyim", clean, flags=re.IGNORECASE)
        clean = re.sub(r"\b(?:emrinize|hizmetinize)\s+amadedir\b", "emrinizdedir", clean, flags=re.IGNORECASE)
        clean = re.sub(r"\b(?:emrinize|hizmetinize)\s+amade\b", "emrinizde", clean, flags=re.IGNORECASE)
        clean = re.sub(r"\bamadeyim\b", "hazırım", clean, flags=re.IGNORECASE)
        clean = re.sub(r"\bamadedir\b", "hazırdır", clean, flags=re.IGNORECASE)
        clean = re.sub(r"\bamade\b", "hazır", clean, flags=re.IGNORECASE)
        clean = re.sub(r"\bmüsaadenizle\b", "izninizle", clean, flags=re.IGNORECASE)
        clean = re.sub(r"\bmüsaade\b", "izin", clean, flags=re.IGNORECASE)
        clean = re.sub(r"\bfevkalade\b", "mükemmel", clean, flags=re.IGNORECASE)
        clean = re.sub(r"\bhalihazırda\b", "şu anda", clean, flags=re.IGNORECASE)
        clean = re.sub(r"\bbinaen\b", "dayanarak", clean, flags=re.IGNORECASE)
        clean = re.sub(r"\bmuazzam\b", "harika", clean, flags=re.IGNORECASE)
        clean = re.sub(r"\bbilmukabele\b", "ben de", clean, flags=re.IGNORECASE)

        # 6. Doğal hitap ve nefes virgülleri (İkili kalıpları tek nefeste birleştirir, ardışık duraklamayı önler)
        clean = re.sub(r"\b(Elbette|Emredersiniz|Peki|Memnuniyetle)\s+(efendim)\b(?!\s*[,.!?])", r"\1 \2,", clean, flags=re.IGNORECASE)
        clean = re.sub(r"\b(Efendim)\s+(emredersiniz|buyrun|dinliyorum)\b(?!\s*[,.!?])", r"\1 \2,", clean, flags=re.IGNORECASE)

        # Bağımsız tekil kalan hitaplara nefes virgülü ekle
        clean = re.sub(r"(?<!\bElbette\s)(?<!\bEmredersiniz\s)(?<!\bPeki\s)(?<!\bMemnuniyetle\s)\b(Efendim)\b(?!\s+(?:emredersiniz|buyrun|dinliyorum))(?!\s*[,.!?])", r"\1,", clean, flags=re.IGNORECASE)
        clean = re.sub(r"\b(Emredersiniz|Elbette|Memnuniyetle)\b(?!\s+efendim)(?!\s*[,.!?])", r"\1,", clean, flags=re.IGNORECASE)
        clean = re.sub(r"\b(Özetle|Ayrıca|Sonuç olarak)\b(?!\s*[,.!?])", r"\1,", clean, flags=re.IGNORECASE)

        # 7. Sayıları doğal Türkçe sözcüklere genişlet
        clean = self._expand_numbers_turkish(clean)

        # 8. Boşluk ve noktalama normalizasyonu (çakışan virgül/nokta yığılmalarını önler)
        clean = re.sub(r"\s+([,.!?;:])", r"\1", clean)
        clean = re.sub(r",\s*,+", ", ", clean)
        clean = re.sub(r"([.!?])\s*,+", r"\1 ", clean)
        clean = re.sub(r",\s*([.!?])", r"\1", clean)
        clean = re.sub(r"^[,;:\s]+", "", clean)
        clean = re.sub(r"\s*,\s*", ", ", clean)
        clean = re.sub(r"\s*\.\s*", ". ", clean)
        clean = re.sub(r",+", ",", clean)
        clean = re.sub(r"\.+", ".", clean)
        clean = re.sub(r"\s+", " ", clean).strip()

        if clean and clean[-1] not in ".!?":
            clean += "."

        return clean

    @staticmethod
    def _samples_to_wav_base64(samples: Any, sample_rate: int = 24000) -> str:
        """24kHz float32 ses dizisini 16-bit mono PCM WAV Base64'e dönüştürür."""
        import numpy as np
        arr = np.asarray(samples, dtype=np.float32)
        wav_io = io.BytesIO()
        with wave.open(wav_io, "wb") as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)
            wf.setframerate(sample_rate)
            wf.writeframes((np.clip(arr, -1.0, 1.0) * 32767.0).astype(np.int16).tobytes())
        return base64.b64encode(wav_io.getvalue()).decode("ascii")

    def synthesize_base64(
        self,
        text: str,
        status: str = "SUCCESS",
        voice_name: Optional[str] = None,
        speed_multiplier: float = 1.0,
        full_read: bool = False,
    ) -> Optional[str]:
        """
        Metni seçili J.A.R.V.I.S. v5.0 ses profiliyle sentezleyip Base64 döner.
        voice_name parametresi verilirse anlık olarak o profil (örn. 'jarvis-friday', 'jarvis-ultron') kullanılır.
        """
        spoken_summary = self.summarize_for_speech(text, status=status, full_read=full_read)
        clean_text = self._clean_text_for_speech(spoken_summary)
        if not clean_text:
            return None

        target_voice = voice_name or self._voice_name
        active_voice_key = self.normalize_voice_name(target_voice)
        profile = JARVIS_VOICE_PROFILES.get(
            active_voice_key, JARVIS_VOICE_PROFILES[self.DEFAULT_VOICE]
        )

        speed_mult = max(0.85, min(1.2, float(speed_multiplier or 1.0)))
        cache_key = f"jarvis_v5:{active_voice_key}:{speed_mult:.2f}:{clean_text}"
        with self._lock:
            if cache_key in self._cache:
                return self._cache[cache_key]

        b64_out: Optional[str] = None
        used_temporary_fallback = False

        # 1. XTTS-v2 Sıfır-Atış Ses Klonlama
        if not b64_out and profile.get("engine") == "xtts" and xtts_cloner.is_available():
            try:
                lang = "en" if any(w in clean_text.lower() for w in ["sir", "nominal", "diagnostics", "service"]) else "tr"
                samples = xtts_cloner.clone_and_synthesize(clean_text, language=lang)
                if samples is not None and len(samples) > 500:
                    b64_out = self._samples_to_wav_base64(samples, 24000)
            except Exception as e:
                logger.warning({"error": str(e)}, "XTTS clone synthesis fallback")

        # 2. Google Gemini Stüdyo Native Audio TTS (Charon / Kore / Fenrir — 24kHz Doğal İnsan Sesi)
        if not b64_out and profile.get("engine") == "gemini":
            b64_out = self._synthesize_with_gemini_studio(clean_text, profile, speed_multiplier=speed_mult)

        # 2b. Yerel Pocket-TTS-Turkish (CUDA Neural — J.A.R.V.I.S. referans & F.R.I.D.A.Y. female_1)
        if not b64_out and profile.get("engine") == "pocket":
            b64_out = self._synthesize_with_pocket(clean_text, profile, speed_multiplier=speed_mult)

        # 3. Yerel Piper ONNX motoru (~30-50ms)
        if not b64_out and profile.get("engine") == "piper":
            m_target = profile.get("model_name", "fahrettin")
            b64_out = self._synthesize_with_piper(clean_text, model_name=m_target)

        # 4. Birincil Bulut Yedeği: Microsoft Azure 24kHz Neural (edge-tts)
        if not b64_out:
            if profile.get("engine") in ("pocket", "gemini"):
                used_temporary_fallback = True
            b64_out = self._synthesize_with_edge_neural(clean_text, profile, speed_multiplier=speed_mult)

        # 5. Çevrimdışı / Hızlı Yedek: Yerel Piper Neural (~30-50ms)
        if not b64_out:
            if profile.get("engine") in ("pocket", "gemini"):
                used_temporary_fallback = True
            b64_out = self._synthesize_with_piper(clean_text)

        # 6. RVC Dönüştürücü Hattı: Eğer rvc profili seçildiyse ve ses üretildiyse RVC/DSP uygula
        if b64_out and profile.get("engine") == "rvc" and rvc_converter.is_available():
            try:
                raw_bytes = base64.b64decode(b64_out)
                from voice.audio_bridge import decode_audio_bytes
                samples, sr = decode_audio_bytes(raw_bytes)
                if len(samples) > 0:
                    conv_samples = rvc_converter.convert_audio(samples, sr)
                    b64_out = self._samples_to_wav_base64(conv_samples, sr)
            except Exception as e:
                logger.warning({"error": str(e)}, "RVC post-processing fallback")

        if b64_out:
            # Pocket-TTS açılırken geçici Edge/Piper yedeğine düşerse bunu önbellekleme; model hazır olunca gerçek J.A.R.V.I.S. sesi çalsın
            if not used_temporary_fallback:
                with self._lock:
                    if len(self._cache) >= 120:
                        first_k = next(iter(self._cache))
                        self._cache.pop(first_k, None)
                    self._cache[cache_key] = b64_out
            return b64_out

        return None

    def synthesize_bytes(
        self,
        text: str,
        status: str = "SUCCESS",
        voice_name: Optional[str] = None,
        speed_multiplier: float = 1.0,
        full_read: bool = False,
    ) -> Optional[bytes]:
        """
        Metni seçili ses profiliyle sentezler ve doğrudan ham ses baytları (bytes) olarak döner.
        voice_name parametresi verilirse anlık olarak o profil kullanılır.
        """
        b64_str = self.synthesize_base64(
            text,
            status=status,
            voice_name=voice_name,
            speed_multiplier=speed_multiplier,
            full_read=full_read,
        )
        if not b64_str:
            return None
        try:
            return base64.b64decode(b64_str)
        except Exception as e:
            logger.error({"error": str(e)}, "Failed to decode synthesized base64 audio")
            return None

    @staticmethod
    def _get_jarvis_reference_paths() -> tuple[Path, Path]:
        """J.A.R.V.I.S. referans WAV ve yedek yolunu döner (test modunda gerçek dosyayı izole eder)."""
        ref_dir = BASE_DIR / "voice" / "reference_samples"
        if os.environ.get("JARVIS_TEST_MODE") == "1":
            return ref_dir / "_test_jarvis_clean.wav", ref_dir / "_test_jarvis_clean.backup.wav"
        return ref_dir / "jarvis_clean.wav", ref_dir / "jarvis_clean.backup.wav"

    def get_jarvis_reference_info(self) -> Dict[str, Any]:
        """Aktif J.A.R.V.I.S. referans ses dosyasının süresini ve yedek durumunu döner."""
        ref_path, bak_path = self._get_jarvis_reference_paths()
        dur_sec = 0.0
        exists = ref_path.exists()
        if exists:
            try:
                with wave.open(str(ref_path), "rb") as wf:
                    sr = wf.getframerate() or 24000
                    dur_sec = round(float(wf.getnframes()) / float(sr), 2)
            except Exception:
                dur_sec = 0.0
        return {
            "exists": exists,
            "filename": ref_path.name,
            "duration_sec": dur_sec,
            "has_backup": bak_path.exists(),
            "pocket_loaded": self._pocket_tts is not None,
        }

    def set_jarvis_reference_audio(self, raw_bytes: bytes, filename: str = "custom.wav") -> Dict[str, Any]:
        """Kullanıcının seçtiği ses kaydını 24 kHz mono WAV'a dönüştürür, kaydeder ve Pocket-TTS'e sıcak yükler."""
        if not raw_bytes or len(raw_bytes) < 200:
            return {"status": "ERROR", "message": "Ses dosyası boş veya okunamadı efendim."}

        import numpy as np
        from voice.audio_bridge import decode_audio_bytes
        from voice.dsp_chain import normalize_speech_loudness

        samples, sr = decode_audio_bytes(raw_bytes)
        if len(samples) == 0 or sr <= 0:
            return {"status": "ERROR", "message": "Ses dosyası çözümlenemedi. Lütfen .wav, .mp3, .ogg veya .flac seçin."}

        if sr != 24000:
            try:
                from math import gcd
                from scipy.signal import resample_poly
                g = gcd(int(sr), 24000)
                samples = resample_poly(samples, 24000 // g, int(sr) // g).astype(np.float32)
            except Exception:
                new_len = max(1, int(round(len(samples) * (24000.0 / float(sr)))))
                x_old = np.linspace(0.0, 1.0, len(samples), endpoint=False)
                x_new = np.linspace(0.0, 1.0, new_len, endpoint=False)
                samples = np.interp(x_new, x_old, samples).astype(np.float32)
            sr = 24000

        # Baş/son sessizliği kırp ve en fazla 12 saniyelik temiz referans oluştur
        active = np.where(np.abs(samples) > 0.002)[0]
        if len(active) > 0:
            s_idx = max(0, int(active[0]) - int(sr * 0.05))
            e_idx = min(len(samples), int(active[-1]) + 1 + int(sr * 0.08))
            samples = samples[s_idx:e_idx]
        if len(samples) < int(sr * 1.2):
            return {"status": "ERROR", "message": "Referans klonlama için en az 2 saniyelik konuşma kaydı gereklidir efendim."}
        if len(samples) > sr * 12:
            samples = samples[: sr * 12]

        samples = normalize_speech_loudness(samples, target_dbfs=-18.0)

        ref_path, bak_path = self._get_jarvis_reference_paths()
        ref_path.parent.mkdir(parents=True, exist_ok=True)
        if ref_path.exists() and not bak_path.exists():
            try:
                bak_path.write_bytes(ref_path.read_bytes())
            except Exception:
                pass

        pcm_int16 = (np.clip(samples, -1.0, 1.0) * 32767.0).astype(np.int16).tobytes()
        with wave.open(str(ref_path), "wb") as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)
            wf.setframerate(24000)
            wf.writeframes(pcm_int16)

        with self._lock:
            self._cache.clear()

        if self._pocket_tts is not None and os.environ.get("JARVIS_TEST_MODE") != "1":
            try:
                with self._pocket_lock:
                    self._pocket_tts.voice_from_file(str(ref_path), name="jarvis", cut=False)
                    self._pocket_voices_registered.add("jarvis")
            except Exception as e:
                logger.warning({"error": str(e)}, "Pocket-TTS hot reference reload failed")

        dur_sec = round(float(len(samples)) / 24000.0, 2)
        logger.info({"source_file": filename, "duration_sec": dur_sec}, "Custom J.A.R.V.I.S. reference voice updated")
        return {
            "status": "OK",
            "filename": filename,
            "duration_sec": dur_sec,
            "has_backup": bak_path.exists(),
            "message": f"'{filename}' ({dur_sec} sn) yeni J.A.R.V.I.S. referans sesi olarak aktif edildi efendim.",
        }

    def restore_default_jarvis_reference(self) -> Dict[str, Any]:
        """Yedeklenen önceki J.A.R.V.I.S. referans sesini geri yükler ve sıcak yeniden başlatır."""
        ref_path, bak_path = self._get_jarvis_reference_paths()
        if not bak_path.exists():
            return {"status": "WARN", "message": "Geri dönülecek yedek referans ses bulunamadı efendim."}

        ref_path.write_bytes(bak_path.read_bytes())
        with self._lock:
            self._cache.clear()

        if self._pocket_tts is not None and os.environ.get("JARVIS_TEST_MODE") != "1":
            try:
                with self._pocket_lock:
                    self._pocket_tts.voice_from_file(str(ref_path), name="jarvis", cut=False)
                    self._pocket_voices_registered.add("jarvis")
            except Exception as e:
                logger.warning({"error": str(e)}, "Pocket-TTS backup reference reload failed")

        info = self.get_jarvis_reference_info()
        return {
            "status": "OK",
            **info,
            "message": "Önceki J.A.R.V.I.S. referans sesi geri yüklendi efendim.",
        }

    def speak(self, text: str) -> None:
        pass
