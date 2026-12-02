"""
J.A.R.V.I.S. Akustik Kask İçi İnterkom DSP Filtre Zinciri (voice/dsp_chain.py)
Neden:
1. Paul Bettany (Iron Man J.A.R.V.I.S.) karakterinin ikonik kask içi interkom tınısını
   gerçek stüdyo kalitesinde üretir.
2. 4 Aşamalı DSP Zinciri:
   - Aşama 1: High-Pass Filter (120 Hz altındaki çamurlu bas frekanslarını kesme)
   - Aşama 2: Presence / Mid-High Boost (2100 Hz, Q=1.2, +3.2 dB peaking EQ ile metalik netlik)
   - Aşama 3: İkonik Çift Katmanlı AI Tınısı (12 ms mikro-delay / %18 wet mix Chorus)
   - Aşama 4: Dinamik Compressor (Threshold -18 dB, Ratio 3.5:1, Attack 5ms, Release 75ms, Makeup +2.5 dB)
             ve -0.5 dBFS Yumuşak Sınırlayıcı (Soft Limiter).
3. Pedalboard (Spotify) yüklüyse donanım hızlandırmalı çalışır; değilse Scipy.signal ile sıfır bağımlılık hatasıyla çalışır.
"""

import math
from typing import Optional
import numpy as np

# Başlangıç hızını korumak için ağır DSP kütüphaneleri ilk kullanım anında (lazy) yüklenir
_signal_mod = None
_HAS_SCIPY: Optional[bool] = None
_pedalboard_mod = None
_HAS_PEDALBOARD: Optional[bool] = None


def _get_scipy_signal():
    global _signal_mod, _HAS_SCIPY
    if _HAS_SCIPY is None:
        try:
            import scipy.signal as sig
            _signal_mod = sig
            _HAS_SCIPY = True
        except ImportError:
            _HAS_SCIPY = False
    return _signal_mod


def _apply_transparent_limiter(samples: np.ndarray, knee: float = 0.88, ceiling: float = 0.95) -> np.ndarray:
    """Normal sinyali 1:1 doğrusal geçirip yalnızca tepe değerleri ceiling altında yumuşak sınırlar."""
    abs_s = np.abs(samples)
    head = max(1e-4, ceiling - knee)
    out = np.where(
        abs_s <= knee,
        samples,
        np.sign(samples) * (knee + head * np.tanh((abs_s - knee) / head)),
    )
    return np.nan_to_num(out, nan=0.0, posinf=ceiling, neginf=-ceiling).astype(np.float32)


def normalize_speech_loudness(
    samples: np.ndarray,
    target_dbfs: float = -17.5,
    max_gain_db: float = 12.0,
    min_gain_db: float = -12.0,
) -> np.ndarray:
    """
    Yalnızca aktif konuşma bölgelerinin (> 0.012) RMS enerjisini ölçerek J.A.R.V.I.S. ve F.R.I.D.A.Y.
    arasındaki ses yüksekliği farkını tepe kırpması olmadan (-17.5 dBFS hedefine) eşitler.
    """
    if samples is None or len(samples) == 0:
        return np.zeros(0, dtype=np.float32)
    arr = np.nan_to_num(samples, nan=0.0).astype(np.float32)
    active = arr[np.abs(arr) > 0.012]
    if len(active) < 64:
        active = arr[np.abs(arr) > 0.002]
    if len(active) < 16:
        return _apply_transparent_limiter(arr)

    active_rms = float(np.sqrt(np.mean(active**2)))
    if active_rms < 1e-5:
        return _apply_transparent_limiter(arr)

    cur_dbfs = 20.0 * math.log10(active_rms)
    gain_db = max(float(min_gain_db), min(float(max_gain_db), float(target_dbfs) - cur_dbfs))
    gain_lin = 10.0 ** (gain_db / 20.0)
    return _apply_transparent_limiter(arr * gain_lin)


def _get_character_dsp_params(voice_profile: str, dsp_mode: str = "jarvis_cinema") -> dict:
    """Seçilen ses karakterine (J.A.R.V.I.S. / F.R.I.D.A.Y.) ve DSP moduna göre Mark VII stüdyo/interkom DSP parametrelerini döner."""
    vp = (voice_profile or "").lower()
    if "friday" in vp:
        params = {
            "hp_hz": 85.0,
            "low_shelf_hz": 0.0,
            "low_shelf_db": 0.0,
            "mud_cut_hz": 350.0,
            "mud_cut_db": -0.8,
            "mud_cut_q": 1.2,
            "peak_hz": 3400.0,
            "peak_db": 1.2,
            "peak_q": 1.0,
            "air_hz": 5200.0,
            "air_db": 0.8,
            "air_q": 1.1,
            "deess_hz": 6600.0,
            "deess_db": -1.4,
            "lp_hz": 8600.0,
            "holo_room_mix": 0.06,
            "holo_sheen_mix": 0.0,
            "cyber_delay_ms": 0.0,
            "cyber_mix": 0.0,
            "thresh_db": -14.0,
            "ratio": 1.8,
            "makeup_db": 0.8,
        }
    else:
        # J.A.R.V.I.S.: Mark VII Holografik İnterkom — Gemini stüdyo bariton için tok gövde ve kristal kask içi derinlik
        params = {
            "hp_hz": 70.0,
            "low_shelf_hz": 125.0,
            "low_shelf_db": 2.2,
            "mud_cut_hz": 380.0,
            "mud_cut_db": -2.0,
            "mud_cut_q": 1.25,
            "peak_hz": 2500.0,
            "peak_db": 3.0,
            "peak_q": 1.30,
            "air_hz": 4800.0,
            "air_db": 1.2,
            "air_q": 1.10,
            "deess_hz": 6800.0,
            "deess_db": -2.2,
            "lp_hz": 8400.0,
            "holo_room_mix": 0.20,
            "holo_sheen_mix": 0.08,
            "cyber_delay_ms": 0.0,
            "cyber_mix": 0.0,
            "thresh_db": -17.0,
            "ratio": 2.5,
            "makeup_db": 1.4,
        }

    if str(dsp_mode).lower() == "warm" and params["low_shelf_hz"] > 0:
        params["low_shelf_db"] += 1.5

    try:
        from tools.desktop_utilities import voice_persona_studio
        st = voice_persona_studio.get_settings()
        bass_off = float(st.get("bass_boost_db", 0.0))
        treb_off = float(st.get("treble_clarity_db", 0.0))
        if abs(bass_off) > 0.05 and params["low_shelf_hz"] > 0:
            params["low_shelf_db"] = max(-3.0, min(8.0, params["low_shelf_db"] + bass_off))
        if abs(treb_off) > 0.05:
            params["peak_db"] = max(-3.0, min(5.5, params["peak_db"] + treb_off))
    except Exception:
        pass
    return params


def _apply_holographic_intercom_layer(
    signal,
    samples: np.ndarray,
    sample_rate: int,
    room_mix: float,
    sheen_mix: float,
) -> np.ndarray:
    """Bas frekansları bulandırmadan yalnız orta-üst banda kask içi mikro-yansıma ve hafif AI parlaklığı ekler."""
    room_mix = float(room_mix or 0.0)
    sheen_mix = float(sheen_mix or 0.0)
    if (room_mix <= 0.0 and sheen_mix <= 0.0) or len(samples) < 64 or sample_rate < 4000:
        return samples.astype(np.float32)

    low_hz = min(650.0, sample_rate * 0.20)
    high_hz = min(4800.0, sample_rate * 0.44)
    if high_hz <= low_hz + 100.0:
        return samples.astype(np.float32)

    sos_bp = signal.butter(2, [low_hz, high_hz], btype="bandpass", fs=sample_rate, output="sos")
    band = signal.sosfilt(sos_bp, samples).astype(np.float32)
    n = len(samples)

    out = samples.astype(np.float32, copy=True)

    # Mikro Hologram Odası: asal oranlı 4 kısa difüze erken yansıma tap'ı
    if room_mix > 0.0:
        room_layer = np.zeros(n, dtype=np.float32)
        taps = (
            (8.5, 0.11),
            (14.5, -0.08),
            (23.0, 0.055),
            (34.0, -0.035),
        )
        for delay_ms, gain in taps:
            d = int(round(sample_rate * (delay_ms / 1000.0)))
            if 0 < d < n:
                room_layer[d:] += gain * band[:-d]
        out += room_mix * room_layer

    # Hafif AI Armonik Parlaklık: 900-4500 Hz odakli LFO modülasyonlu mikro-çiftleyici
    if sheen_mix > 0.0:
        s_low = min(900.0, sample_rate * 0.25)
        s_high = min(4500.0, sample_rate * 0.43)
        if s_high > s_low + 100.0:
            sos_sheen = signal.butter(2, [s_low, s_high], btype="bandpass", fs=sample_rate, output="sos")
            sheen_src = signal.sosfilt(sos_sheen, samples).astype(np.float32)
        else:
            sheen_src = band
        idx = np.arange(n, dtype=np.float64)
        lfo_delays = (3.2 + 0.9 * np.sin(2.0 * math.pi * 1.1 * (idx / sample_rate))) * (sample_rate / 1000.0)
        read_pos = np.clip(idx - lfo_delays, 0.0, max(0, n - 1))
        sheen_layer = np.interp(read_pos, idx, sheen_src).astype(np.float32)
        out += sheen_mix * sheen_layer

    return np.nan_to_num(out, nan=0.0).astype(np.float32)


def _apply_peaking_eq(signal, samples: np.ndarray, sample_rate: int, f0: float, gain_db: float, q_val: float) -> np.ndarray:
    """Scipy biquad peaking EQ uygulayıcı ortak yardımcı."""
    if f0 <= 0 or abs(gain_db) < 0.05:
        return samples
    a_lin = 10.0 ** (gain_db / 40.0)
    w0 = 2.0 * math.pi * f0 / sample_rate
    alpha = math.sin(w0) / (2.0 * max(0.1, q_val))
    cos_w0 = math.cos(w0)
    b0 = 1.0 + alpha * a_lin
    b1 = -2.0 * cos_w0
    b2 = 1.0 - alpha * a_lin
    a0 = 1.0 + alpha / a_lin
    a1 = -2.0 * cos_w0
    a2 = 1.0 - alpha / a_lin
    b = np.array([b0, b1, b2], dtype=np.float64) / a0
    a = np.array([a0, a1, a2], dtype=np.float64) / a0
    return signal.lfilter(b, a, samples)


def _apply_scipy_intercom_dsp(
    samples: np.ndarray,
    sample_rate: int = 24000,
    voice_profile: str = "jarvis-local-piper",
    dsp_mode: str = "jarvis_cinema",
) -> Optional[np.ndarray]:
    """Scipy & NumPy tabanlı Mark VII Holografik İnterkom / F.R.I.D.A.Y. DSP Zinciri."""
    signal = _get_scipy_signal()
    if signal is None:
        return None
    if len(samples) < 32:
        return samples.astype(np.float32)

    cfg = _get_character_dsp_params(voice_profile, dsp_mode=dsp_mode)

    # 1. Aşama: Yumuşak 2. Derece High-Pass Filter (göğüs basını kesmeden sadece dip gürültüyü temizler)
    sos = signal.butter(2, cfg["hp_hz"], btype="highpass", fs=sample_rate, output="sos")
    y = signal.sosfilt(sos, samples)

    # 2. Aşama: Bariton gövde, çamur temizliği (mud cut), kask netliği, HUD parlaklığı, de-ess ve üst hiss süzgeci
    if cfg["low_shelf_hz"] > 0:
        y = _apply_peaking_eq(signal, y, sample_rate, cfg["low_shelf_hz"], cfg["low_shelf_db"], 0.9)
    if cfg.get("mud_cut_hz", 0.0) > 0 and abs(cfg.get("mud_cut_db", 0.0)) >= 0.05:
        y = _apply_peaking_eq(signal, y, sample_rate, cfg["mud_cut_hz"], cfg["mud_cut_db"], cfg.get("mud_cut_q", 1.2))
    y = _apply_peaking_eq(signal, y, sample_rate, cfg["peak_hz"], cfg["peak_db"], cfg["peak_q"])
    air_hz = float(cfg.get("air_hz", 0.0))
    if air_hz > 0 and air_hz < sample_rate * 0.45 and abs(cfg.get("air_db", 0.0)) >= 0.05:
        y = _apply_peaking_eq(signal, y, sample_rate, air_hz, cfg["air_db"], cfg.get("air_q", 1.1))
    deess_db = float(cfg.get("deess_db", -1.2))
    deess_hz = float(cfg.get("deess_hz", 6400.0))
    if deess_db < 0.0 and deess_hz < sample_rate * 0.45:
        y = _apply_peaking_eq(signal, y, sample_rate, deess_hz, deess_db, 1.5)
    lp_hz = min(float(cfg.get("lp_hz", 8400.0)), sample_rate * 0.45)
    if lp_hz > 1000.0:
        sos_lp = signal.butter(4, lp_hz / (0.5 * sample_rate), btype="low", output="sos")
        y = signal.sosfilt(sos_lp, y)

    # 3. Aşama: Mark VII Holografik İnterkom katmanı (ve varsa legacy cyber gecikme)
    y = _apply_holographic_intercom_layer(
        signal,
        y,
        sample_rate,
        room_mix=cfg.get("holo_room_mix", 0.0),
        sheen_mix=cfg.get("holo_sheen_mix", 0.0),
    )
    if cfg["cyber_mix"] > 0.0 and cfg["cyber_delay_ms"] > 0.0:
        d_samples = max(1, int(sample_rate * (cfg["cyber_delay_ms"] / 1000.0)))
        if len(y) > d_samples:
            delayed = np.zeros_like(y)
            delayed[d_samples:] = y[:-d_samples]
            y = (1.0 - cfg["cyber_mix"]) * y + cfg["cyber_mix"] * delayed

    # 4. Aşama: Doğal Dinamik Mastering Compressor ve Şeffaf Peak Sınırlayıcı
    thresh_lin = 10.0 ** (cfg["thresh_db"] / 20.0)
    ratio = cfg["ratio"]
    makeup_lin = 10.0 ** (cfg["makeup_db"] / 20.0)
    alpha_att = float(math.exp(-1.0 / (0.005 * sample_rate)))
    alpha_rel = float(math.exp(-1.0 / (0.075 * sample_rate)))

    abs_y = np.abs(y)
    curr_env = 0.0
    env = np.empty_like(y)
    block_size = 64
    for i in range(0, len(y), block_size):
        block_max = float(np.max(abs_y[i : i + block_size]))
        if block_max > curr_env:
            curr_env = alpha_att * curr_env + (1.0 - alpha_att) * block_max
        else:
            curr_env = alpha_rel * curr_env + (1.0 - alpha_rel) * block_max
        env[i : i + block_size] = curr_env

    gain = np.ones_like(env)
    over = env > thresh_lin
    if np.any(over):
        gain[over] = (env[over] / thresh_lin) ** (1.0 / ratio - 1.0)

    compressed = y * gain * makeup_lin
    return normalize_speech_loudness(compressed, target_dbfs=-17.5)


def _apply_pedalboard_intercom_dsp(
    samples: np.ndarray,
    sample_rate: int = 24000,
    voice_profile: str = "jarvis-local-piper",
    dsp_mode: str = "jarvis_cinema",
) -> Optional[np.ndarray]:
    """Spotify Pedalboard donanım hızlandırmalı Hi-Fi stüdyo DSP zinciri."""
    global _HAS_PEDALBOARD
    if _HAS_PEDALBOARD is False:
        return None
    try:
        from pedalboard import Pedalboard, HighpassFilter, LowpassFilter, PeakFilter, Chorus, Compressor, Limiter
        _HAS_PEDALBOARD = True
    except ImportError:
        _HAS_PEDALBOARD = False
        return None

    cfg = _get_character_dsp_params(voice_profile, dsp_mode=dsp_mode)
    chain = [
        HighpassFilter(cutoff_frequency_hz=cfg["hp_hz"]),
        PeakFilter(cutoff_frequency_hz=cfg["peak_hz"], gain_db=cfg["peak_db"], q=cfg["peak_q"]),
    ]
    if cfg.get("mud_cut_hz", 0.0) > 0 and abs(cfg.get("mud_cut_db", 0.0)) >= 0.05:
        chain.append(PeakFilter(cutoff_frequency_hz=cfg["mud_cut_hz"], gain_db=cfg["mud_cut_db"], q=cfg.get("mud_cut_q", 1.2)))
    air_hz = float(cfg.get("air_hz", 0.0))
    if air_hz > 0 and air_hz < sample_rate * 0.45 and abs(cfg.get("air_db", 0.0)) >= 0.05:
        chain.append(PeakFilter(cutoff_frequency_hz=air_hz, gain_db=cfg["air_db"], q=cfg.get("air_q", 1.1)))
    deess_db = float(cfg.get("deess_db", -1.2))
    deess_hz = float(cfg.get("deess_hz", 6400.0))
    if deess_db < 0.0 and deess_hz < sample_rate * 0.45:
        chain.append(PeakFilter(cutoff_frequency_hz=deess_hz, gain_db=deess_db, q=1.5))
    lp_hz = min(float(cfg.get("lp_hz", 8400.0)), sample_rate * 0.45)
    if lp_hz > 1000.0:
        chain.append(LowpassFilter(cutoff_frequency_hz=lp_hz))
    if cfg["low_shelf_hz"] > 0:
        chain.append(PeakFilter(cutoff_frequency_hz=cfg["low_shelf_hz"], gain_db=cfg["low_shelf_db"], q=0.9))
    if cfg["cyber_mix"] > 0.0:
        chain.append(Chorus(rate_hz=1.4, depth=0.30, centre_delay_ms=max(4.0, cfg["cyber_delay_ms"]), feedback=0.22, mix=cfg["cyber_mix"]))
    chain.extend([
        Compressor(threshold_db=cfg["thresh_db"], ratio=cfg["ratio"], attack_ms=5.0, release_ms=75.0),
        Limiter(threshold_db=-0.5),
    ])

    board = Pedalboard(chain)
    in_arr = samples.astype(np.float32)
    effected = board(in_arr, sample_rate)
    cleaned = np.nan_to_num(effected, nan=0.0, posinf=0.95, neginf=-0.95).astype(np.float32)
    sig = _get_scipy_signal()
    if sig is not None:
        cleaned = _apply_holographic_intercom_layer(
            sig,
            cleaned,
            sample_rate,
            room_mix=cfg.get("holo_room_mix", 0.0),
            sheen_mix=cfg.get("holo_sheen_mix", 0.0),
        )
    return normalize_speech_loudness(cleaned, target_dbfs=-17.5)


def apply_jarvis_intercom_dsp(
    samples: np.ndarray,
    sample_rate: int = 24000,
    voice_profile: str = "jarvis-local-piper",
    dsp_mode: str = "jarvis_cinema",
) -> np.ndarray:
    """
    Karakter duyarlı Hi-Fi Stüdyo Ses DSP Filtresi (J.A.R.V.I.S. / F.R.I.D.A.Y. / ULTRON).
    dsp_mode='clean' olduğunda EQ uygulamadan yalnızca şeffaf tepe korumasıyla ham 24 kHz ses döner.
    """
    if samples is None or len(samples) == 0:
        return np.zeros(0, dtype=np.float32)

    # 2D stereo veya çok kanallı geldiyse mono yap
    if samples.ndim > 1:
        samples = samples.mean(axis=-1)

    samples = np.nan_to_num(samples, nan=0.0).astype(np.float32)

    if str(dsp_mode or "jarvis_cinema").lower() == "clean":
        return _apply_transparent_limiter(samples)

    try:
        pb_out = _apply_pedalboard_intercom_dsp(samples, sample_rate, voice_profile=voice_profile, dsp_mode=dsp_mode)
        if pb_out is not None:
            return pb_out
    except Exception:
        pass

    try:
        sc_out = _apply_scipy_intercom_dsp(samples, sample_rate, voice_profile=voice_profile, dsp_mode=dsp_mode)
        if sc_out is not None:
            return sc_out
    except Exception:
        pass

    return _apply_transparent_limiter(samples)
