"""
J.A.R.V.I.S. Mark VII HUD — Saf Python Ses, Mikrofon (STT) ve TTS Köprüsü (voice/audio_bridge.py)
PySide6 bağımlılığı olmadan arka planda 7/24 "Hey Jarvis" dinler, Paul Bettany Bariton DSP ile
sesleri sırayla oynatır ve Mark VII HUD arayüzü için canlı durum (state) ile ses genliği (RMS) üretir.
"""

import io
import os
import re
import time
import wave
import queue
import threading
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Optional, Callable, List, Dict, Any

import numpy as np
import sounddevice as sd

from core.logger import logger
from voice.tts import (
    TTSEngine,
    JARVIS_VOICE_PROFILES,
    enforce_jarvis_plain_text,
    expand_clock_times_turkish,
    strip_parenthetical_content,
)
from voice.dsp_chain import apply_jarvis_intercom_dsp, normalize_speech_loudness
BASE_DIR = Path(__file__).resolve().parent.parent


def decode_audio_bytes(audio_bytes: bytes) -> tuple[np.ndarray, int]:
    """WAV veya MP3 baytlarını float32 (-1.0 .. 1.0) numpy dizisine çözümler."""
    if not audio_bytes:
        return np.zeros(0, dtype=np.float32), 24000

    if audio_bytes[:4] == b"RIFF":
        try:
            with wave.open(io.BytesIO(audio_bytes), "rb") as wf:
                sr = wf.getframerate()
                n_channels = wf.getnchannels()
                sampwidth = wf.getsampwidth()
                raw = wf.readframes(wf.getnframes())
                if sampwidth == 2:
                    samples = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
                elif sampwidth == 4:
                    samples = np.frombuffer(raw, dtype=np.int32).astype(np.float32) / 2147483648.0
                else:
                    samples = np.frombuffer(raw, dtype=np.uint8).astype(np.float32) / 128.0 - 1.0
                if n_channels > 1:
                    samples = samples.reshape(-1, n_channels).mean(axis=1)
                return samples, sr
        except Exception as e:
            logger.warning({"error": str(e)}, "WAV decode fallback to PyAV")

    # MP3 / OGG / FLAC gibi RIFF dışı ses akışlarını öncelikle soundfile ile çöz
    try:
        import soundfile as sf
        samples, sr = sf.read(io.BytesIO(audio_bytes), dtype="float32", always_2d=False)
        samples = np.asarray(samples, dtype=np.float32)
        if samples.ndim > 1:
            samples = samples.mean(axis=1)
        if len(samples) > 0:
            return samples, int(sr or 24000)
    except Exception as e:
        logger.debug({"error": str(e)}, "Soundfile decode fallback")

    try:
        import av
        container = av.open(io.BytesIO(audio_bytes))
        audio_stream = next((s for s in container.streams if s.type == "audio"), None)
        if audio_stream is None:
            return np.zeros(0, dtype=np.float32), 24000

        frames = []
        sr = audio_stream.rate or 24000
        for frame in container.decode(audio_stream):
            arr = frame.to_ndarray()
            if arr.ndim > 1:
                arr = arr.mean(axis=0)
            frames.append(arr)

        if not frames:
            return np.zeros(0, dtype=np.float32), sr

        merged = np.concatenate(frames)
        if merged.dtype == np.int16:
            merged = merged.astype(np.float32) / 32768.0
        elif merged.dtype == np.int32:
            merged = merged.astype(np.float32) / 2147483648.0
        elif merged.dtype != np.float32:
            merged = merged.astype(np.float32)

        return merged.astype(np.float32), sr
    except Exception as e:
        logger.error({"error": str(e)}, "Audio decode error")
        return np.zeros(0, dtype=np.float32), 24000


def apply_jarvis_dsp(samples: np.ndarray, sample_rate: int = 24000) -> np.ndarray:
    """Paul Bettany (Iron Man J.A.R.V.I.S.) Akustik DSP Filtresi (Geriye Dönük Uyumluluk)."""
    return apply_jarvis_intercom_dsp(samples, sample_rate)


def generate_wake_chime() -> bytes:
    """Stark HUD uyandırma tınısı."""
    sr = 24000
    dur = 0.16
    t = np.linspace(0, dur, int(sr * dur), endpoint=False)
    tone1 = 0.22 * np.sin(2 * np.pi * 880 * t) * np.exp(-t * 16)
    t2 = np.linspace(0, dur * 0.65, int(sr * dur * 0.65), endpoint=False)
    tone2 = 0.32 * np.sin(2 * np.pi * 1760 * t2) * np.exp(-t2 * 20)
    wave_arr = np.zeros(int(sr * dur), dtype=np.float32)
    wave_arr += tone1
    wave_arr[int(sr * 0.04) : int(sr * 0.04) + len(tone2)] += tone2

    wav_io = io.BytesIO()
    with wave.open(wav_io, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes((wave_arr * 32767).astype(np.int16).tobytes())
    return wav_io.getvalue()


class MarkVIIAudioBridge:
    """
    Mark VII HUD için ses, mikrofon, durum (STANDBY / LISTENING / PROCESSING / SPEAKING)
    ve olay günlüğü (Event Log) köprüsü.
    Bölüm 4: Çift Kuyruklu Boru Hattı (_text_sentence_queue -> Sentezleyici + DSP -> _pcm_playback_queue -> Oynatıcı).
    """

    def __init__(
        self,
        tts_engine: Optional[TTSEngine] = None,
        on_voice_command: Optional[Callable[[str], None]] = None,
    ):
        self.tts_engine = tts_engine or TTSEngine()
        self.on_voice_command = on_voice_command
        self.dsp_mode: str = "jarvis_cinema"
        self.tts_enabled: bool = True

        # HUD Durum ve Telemetri Verileri
        self.current_state: str = "STANDBY"
        self.audio_level: float = 0.0
        self.mic_enabled: bool = True
        self._wake_word_enabled: bool = True
        self._wake_active_until: float = 0.0
        self.follow_up_window_sec: float = 6.0
        self._conversation_active: bool = False
        self._empty_follow_up_count: int = 0
        self._unaddressed_followup_turns: int = 0
        self._last_spoken_was_question: bool = False
        self.has_pending_prompt_cb: Optional[Callable[[], bool]] = None
        self._session_gen: int = 0
        self._command_busy: bool = False
        self._synthesizing: bool = False
        self._last_playback_end_ts: float = 0.0
        self._sr_recognizer = None
        self._stt_queue: queue.Queue = queue.Queue(maxsize=4)
        self._stt_thread: Optional[threading.Thread] = None

        # Arayüze aktarılacak canlı kuyruklar (Mesajlar ve Event Loglar)
        self._ui_events: deque = deque(maxlen=60)
        self._ui_messages: deque = deque(maxlen=40)
        self._event_seq: int = 0
        self._msg_seq: int = 0

        # Çift Kuyruklu Boru Hattı (Dual-Queue Pipeline)
        self._text_sentence_queue: queue.Queue = queue.Queue()
        self._pcm_playback_queue: queue.Queue = queue.Queue()
        self._speech_queue: queue.Queue = queue.Queue()  # Geriye dönük ham ses kuyruğu
        self._stop_playback_event = threading.Event()
        self._cancel_listen_event = threading.Event()
        self._is_playing_audio = False

        # Kuyruk 1 İş Parçacığı: Sentezleyici & DSP Filtreleme (3 cümleye kadar paralel önceden sentezleme)
        self._synth_executor = ThreadPoolExecutor(max_workers=2, thread_name_prefix="TTSPrefetch")
        self._synthesis_thread = threading.Thread(
            target=self._synthesis_worker_loop, daemon=True, name="MarkVIISynthesisThread"
        )
        self._synthesis_thread.start()

        # Kuyruk 2 İş Parçacığı: Ses Oynatıcı
        self._playback_thread = threading.Thread(
            target=self._playback_worker_loop, daemon=True, name="MarkVIIPlaybackThread"
        )
        self._playback_thread.start()

        self._mic_running = False
        self._mic_thread: Optional[threading.Thread] = None
        self._whisper_model = None
        self._whisper_checked = False
        self._whisper_lock = threading.Lock()
        self.barge_in_enabled: bool = True
        self._live_transcript_lock = threading.Lock()
        self._live_transcript: Dict[str, Any] = {"text": "", "status": "idle", "ts": 0.0}
        self._last_barge_check_ts: float = 0.0

    def push_event(self, module_name: str, message: str, level: str = "INFO") -> None:
        self._event_seq += 1
        self._ui_events.append({
            "id": self._event_seq,
            "module": module_name,
            "message": message,
            "level": level,
            "timestamp": time.strftime("%H:%M:%S"),
        })

    def push_message(self, sender: str, text: str, extra: Optional[Dict[str, Any]] = None) -> None:
        self._msg_seq += 1
        item: Dict[str, Any] = {
            "id": self._msg_seq,
            "sender": sender,
            "text": text,
            "timestamp": time.strftime("%H:%M:%S"),
        }
        if extra:
            item.update(extra)
        self._ui_messages.append(item)

    def set_live_transcript(self, text: str, status: str = "final") -> None:
        """HUD üzerinde gerçek zamanlı mikrofon algılama önizlemesini günceller."""
        with self._live_transcript_lock:
            self._live_transcript = {
                "text": (text or "").strip()[:220],
                "status": str(status or "idle"),
                "ts": time.time(),
            }

    def get_live_transcript(self) -> Dict[str, Any]:
        """5 saniyeden eski kesinleşmiş transkriptleri temizleyerek anlık durumu döner."""
        with self._live_transcript_lock:
            lt = dict(self._live_transcript)
        if lt.get("status") == "final" and lt.get("ts", 0.0) > 0 and (time.time() - float(lt["ts"])) > 5.0:
            return {"text": "", "status": "idle", "ts": 0.0}
        return lt

    def get_updates_since(self, last_event_id: int = 0, last_msg_id: int = 0) -> Dict[str, Any]:
        new_events = [e for e in list(self._ui_events) if e["id"] > last_event_id]
        new_msgs = [m for m in list(self._ui_messages) if m["id"] > last_msg_id]
        return {
            "state": self.current_state,
            "audio_level": round(self.audio_level, 3),
            "mic_enabled": self.mic_enabled,
            "tts_enabled": self.tts_enabled,
            "barge_in_enabled": self.barge_in_enabled,
            "live_transcript": self.get_live_transcript(),
            "events": new_events,
            "messages": new_msgs,
            "last_event_id": self._event_seq,
            "last_msg_id": self._msg_seq,
        }

    def set_state(self, state: str) -> None:
        st = state.upper()
        if st in ("STANDBY", "LISTENING", "PROCESSING", "SPEAKING"):
            self.current_state = st

    @staticmethod
    def _compress_excessive_internal_pauses(
        samples: np.ndarray,
        sr: int,
        max_pause_ms: int = 420,
        target_pause_ms: int = 210,
        silence_rms: float = 0.0014,
    ) -> np.ndarray:
        """Klip içindeki anormal uzun (> 420ms) sessiz duraklamaları doğal 210ms nefese sıkıştırır."""
        if samples is None or len(samples) == 0 or sr <= 0:
            return samples
        win = max(1, int(sr * 0.01))  # 10 ms analiz pencereleri
        n_frames = len(samples) // win
        if n_frames <= 10:
            return samples

        trimmed_len = n_frames * win
        frames = samples[:trimmed_len].reshape(n_frames, win)
        rms = np.sqrt(np.mean(frames**2, axis=1))
        silent_mask = rms < silence_rms

        max_frames = max(2, int(round(max_pause_ms / 10.0)))
        target_frames = max(1, int(round(target_pause_ms / 10.0)))

        # Yalnızca başta/sonda değil konuşma içindeki uzun sessizlik aralıklarını kısalt
        if not np.any(~silent_mask):
            return samples

        out_chunks: List[np.ndarray] = []
        fade_len = min(int(sr * 0.006), win)
        i = 0
        changed = False
        while i < n_frames:
            if not silent_mask[i]:
                j = i
                while j < n_frames and not silent_mask[j]:
                    j += 1
                out_chunks.append(samples[i * win : j * win])
                i = j
            else:
                j = i
                while j < n_frames and silent_mask[j]:
                    j += 1
                run_len = j - i
                # Klibin en başı veya en sonuysa kendi kırpma adımına bırak
                is_internal = (i > 0 and j < n_frames)
                if is_internal and run_len > max_frames:
                    changed = True
                    half_keep = max(1, target_frames // 2)
                    pre_end = (i + half_keep) * win
                    post_start = (j - (target_frames - half_keep)) * win
                    left = samples[i * win : pre_end].copy()
                    right = samples[post_start : j * win].copy()
                    if fade_len > 1 and len(left) >= fade_len and len(right) >= fade_len:
                        left[-fade_len:] *= np.linspace(1.0, 0.0, fade_len, dtype=samples.dtype)
                        right[:fade_len] *= np.linspace(0.0, 1.0, fade_len, dtype=samples.dtype)
                    out_chunks.append(left)
                    out_chunks.append(right)
                else:
                    out_chunks.append(samples[i * win : j * win])
                i = j

        if not changed:
            return samples
        if trimmed_len < len(samples):
            out_chunks.append(samples[trimmed_len:])
        return np.concatenate(out_chunks)

    @classmethod
    def _trim_and_pad_speech(cls, samples: np.ndarray, sr: int) -> np.ndarray:
        """Çerçeve RMS eşiğiyle dip gürültüyü temizler, uzun iç duraklamaları dengeler ve 180ms nefes payı ekler."""
        if samples is None or len(samples) == 0:
            return samples
        orig_len = len(samples)
        win = max(1, int(sr * 0.01))  # 10 ms çerçeve
        n_frames = orig_len // win
        start = 0
        end = orig_len

        if n_frames > 0:
            frames = samples[: n_frames * win].reshape(n_frames, win)
            frame_rms = np.sqrt(np.mean(frames**2, axis=1))
            active_frames = np.where(frame_rms > 0.0014)[0]
            if len(active_frames) > 0:
                lead_samples = int(sr * 0.025)
                tail_samples = int(sr * 0.095)
                start = max(0, int(active_frames[0]) * win - lead_samples)
                end = min(orig_len, (int(active_frames[-1]) + 1) * win + tail_samples)
                # Son kuyrukta (örneğin yarıda kalan son <10ms parçada) aktif örnek varsa koru
                if end < orig_len and np.any(np.abs(samples[n_frames * win :]) > 0.0014):
                    end = orig_len
        else:
            active_idx = np.where(np.abs(samples) > 0.0014)[0]
            if len(active_idx) > 0:
                start = max(0, int(active_idx[0]) - int(sr * 0.025))
                end = min(orig_len, int(active_idx[-1]) + 1 + int(sr * 0.095))

        samples = samples[start:end].copy()
        if start > 0:
            fade_in = min(len(samples), int(sr * 0.006))
            if fade_in > 1:
                samples[:fade_in] *= np.linspace(0.0, 1.0, fade_in, dtype=samples.dtype)
        if end < orig_len:
            fade_out = min(len(samples), int(sr * 0.008))
            if fade_out > 1:
                samples[-fade_out:] *= np.linspace(1.0, 0.0, fade_out, dtype=samples.dtype)

        samples = cls._compress_excessive_internal_pauses(samples, sr)
        tail_pad = int(sr * 0.180)
        return np.pad(samples, (0, tail_pad))

    def _unpack_text_queue_item(self, item: Any) -> tuple[str, str, Optional[str], float]:
        voice_override = None
        speed_mult = 1.0
        if len(item) == 4:
            sentence_text, dsp_setting, voice_override, speed_mult = item
        elif len(item) == 3:
            sentence_text, dsp_setting, voice_override = item
        else:
            sentence_text, dsp_setting = item
        return sentence_text, dsp_setting, voice_override, speed_mult

    def _synthesis_worker_loop(self) -> None:
        """
        Bölüm 4 - Kuyruk 1 İş Parçacığı:
        _text_sentence_queue'dan gelen cümleleri 3'lü pencereyle paralel önceden sentezler,
        FIFO sırasıyla DSP + seviye eşitlemeden geçirip _pcm_playback_queue'ya aktarır.
        """
        while True:
            try:
                # 1. Ham ses baytı kuyruğu (chime vb.) varsa önce işle
                raw_item = None
                try:
                    raw_item = self._speech_queue.get_nowait()
                except queue.Empty:
                    raw_item = None

                if raw_item is not None:
                    audio_bytes, dsp_setting = raw_item
                    if not self._stop_playback_event.is_set():
                        samples, sr = decode_audio_bytes(audio_bytes)
                        if len(samples) > 0:
                            samples = self._trim_and_pad_speech(samples, sr)
                            active_vp = getattr(self.tts_engine, "voice_name", "jarvis-local-piper")
                            if dsp_setting in ("jarvis_cinema", "warm"):
                                samples = apply_jarvis_intercom_dsp(
                                    samples, sr, voice_profile=active_vp, dsp_mode=dsp_setting
                                )
                            elif dsp_setting == "clean":
                                samples = normalize_speech_loudness(samples, target_dbfs=-17.5)
                            self._pcm_playback_queue.put((samples, sr))
                    self._speech_queue.task_done()
                    continue

                # 2. Metin cümlesi bekle + hazır sonraki en fazla 2 cümleyi paralel önceden sentezle
                try:
                    first_item = self._text_sentence_queue.get(timeout=0.2)
                except queue.Empty:
                    continue

                if first_item is None:
                    self._text_sentence_queue.task_done()
                    break

                batch = [first_item]
                stop_requested = False
                active_voice = getattr(self.tts_engine, "voice_name", "jarvis-local-piper")
                is_gemini_active = JARVIS_VOICE_PROFILES.get(active_voice, {}).get("engine") == "gemini"
                max_batch = 1 if is_gemini_active else 3
                while len(batch) < max_batch:
                    try:
                        nxt = self._text_sentence_queue.get_nowait()
                    except queue.Empty:
                        break
                    if nxt is None:
                        stop_requested = True
                        self._text_sentence_queue.task_done()
                        break
                    batch.append(nxt)

                if self._stop_playback_event.is_set():
                    for _ in batch:
                        self._text_sentence_queue.task_done()
                    if stop_requested:
                        break
                    continue

                self._synthesizing = True
                futures = []
                try:
                    for raw_it in batch:
                        sent_txt, dsp_set, v_ovr, spd = self._unpack_text_queue_item(raw_it)
                        fut = self._synth_executor.submit(
                            self.tts_engine.synthesize_bytes,
                            sent_txt,
                            voice_name=v_ovr,
                            speed_multiplier=spd,
                        )
                        futures.append((sent_txt, dsp_set, v_ovr, fut))

                    for sent_txt, dsp_set, v_ovr, fut in futures:
                        try:
                            audio_bytes = fut.result(timeout=25.0)
                            if audio_bytes and not self._stop_playback_event.is_set():
                                samples, sr = decode_audio_bytes(audio_bytes)
                                if len(samples) == 0:
                                    logger.warning(
                                        {"sentence": sent_txt[:40], "bytes": len(audio_bytes)},
                                        "Primary TTS decode produced empty samples; falling back to local Piper",
                                    )
                                    fallback_b64 = self.tts_engine._synthesize_with_piper(
                                        self.tts_engine._clean_text_for_speech(sent_txt)
                                    )
                                    if fallback_b64:
                                        import base64
                                        samples, sr = decode_audio_bytes(base64.b64decode(fallback_b64))
                                if len(samples) > 0:
                                    samples = self._trim_and_pad_speech(samples, sr)
                                    active_vp = v_ovr or getattr(self.tts_engine, "voice_name", "jarvis-local-piper")
                                    if dsp_set in ("jarvis_cinema", "warm"):
                                        samples = apply_jarvis_intercom_dsp(
                                            samples, sr, voice_profile=active_vp, dsp_mode=dsp_set
                                        )
                                    elif dsp_set == "clean":
                                        samples = normalize_speech_loudness(samples, target_dbfs=-17.5)
                                    self._pcm_playback_queue.put((samples, sr))
                                    self.push_event("NEURAL_TTS", f"Akustik ses dalgası hazırlandı ({v_ovr or 'varsayılan'}): {sent_txt[:28]}...", "OK")
                        except Exception as e:
                            logger.error({"sentence": sent_txt, "error": str(e)}, "Synthesis worker error")
                        finally:
                            self._text_sentence_queue.task_done()
                finally:
                    self._synthesizing = False

                if stop_requested:
                    break

            except Exception as e:
                self._synthesizing = False
                logger.error({"error": str(e)}, "Synthesis loop exception")

    def _should_keep_followup_open(self) -> bool:
        """Devam dinleme penceresinin yalnızca gerçek sohbet veya onay beklerken açık kalmasını sağlar."""
        if not self._conversation_active or self._stop_playback_event.is_set():
            return False
        if self._has_pending_prompt() or self._last_spoken_was_question:
            return True
        if self._is_external_voice_call_active():
            return False
        if self._unaddressed_followup_turns >= 2:
            return False
        return True

    def _on_audio_queues_empty(self) -> None:
        """Ses oynatma kuyrukları boşaldığında HUD durumunu ve devam dinleme penceresini günceller."""
        # Kuyruk boşaldığında oynatma bayraklarını mutlaka temizle; aksi halde _dispatch_voice_command yarış durumunda takılır
        self.audio_level = 0.0
        self._is_playing_audio = False
        self._last_playback_end_ts = time.time()
        if self._command_busy or self._synthesizing:
            return
        if self._should_keep_followup_open():
            self._wake_word_enabled = False
            self._wake_active_until = time.time() + self.follow_up_window_sec
            self._empty_follow_up_count = 0
            self.set_state("LISTENING")
        elif not self._wake_word_enabled and self._wake_active_until > time.time() and not self._stop_playback_event.is_set():
            self.set_state("LISTENING")
        else:
            self._conversation_active = False
            self._wake_word_enabled = True
            self._wake_active_until = 0.0
            self._empty_follow_up_count = 0
            self._unaddressed_followup_turns = 0
            self.set_state("STANDBY")

    def _playback_worker_loop(self) -> None:
        """
        Bölüm 4 - Kuyruk 2 İş Parçacığı:
        _pcm_playback_queue içindeki cümle seslerini tek açık OutputStream üzerinden kesintisiz (gapless) oynatır.
        Her cümlede ses aygıtını kapatıp açmadığı için nokta/virgül geçişlerinde yapay durma yaşanmaz.
        """
        chunk_size = 1024
        active_stream = None
        active_sr: Optional[int] = None

        def _close_active_stream(drain: bool = True) -> None:
            nonlocal active_stream, active_sr
            if active_stream is not None:
                if drain and not self._stop_playback_event.is_set():
                    time.sleep(0.12)
                try:
                    active_stream.stop()
                except Exception:
                    pass
                try:
                    active_stream.close()
                except Exception:
                    pass
                active_stream = None
                active_sr = None

        while True:
            try:
                try:
                    item = self._pcm_playback_queue.get(timeout=0.14)
                except queue.Empty:
                    if self._synthesizing and active_stream is not None and not self._stop_playback_event.is_set():
                        # Sonraki cümle bulutta/CPU'da sentezlenirken PortAudio çıkış tamponunu sessiz blokla açık tut
                        try:
                            active_stream.write(np.zeros(chunk_size, dtype=np.float32))
                        except Exception:
                            _close_active_stream(drain=False)
                        continue
                    if (
                        self._pcm_playback_queue.empty()
                        and self._text_sentence_queue.empty()
                        and self._speech_queue.empty()
                        and not self._synthesizing
                    ):
                        _close_active_stream(drain=True)
                        if self._is_playing_audio:
                            self._on_audio_queues_empty()
                    continue

                if item is None:
                    _close_active_stream(drain=False)
                    break

                samples, sr = item
                if self._stop_playback_event.is_set():
                    _close_active_stream(drain=False)
                    self._pcm_playback_queue.task_done()
                    continue

                if len(samples) == 0:
                    self._pcm_playback_queue.task_done()
                    continue

                self._is_playing_audio = True
                self.set_state("SPEAKING")

                try:
                    if active_stream is None or active_sr != sr:
                        _close_active_stream(drain=True)
                        active_stream = sd.OutputStream(
                            samplerate=sr, channels=1, dtype="float32", blocksize=chunk_size
                        )
                        active_stream.start()
                        active_sr = sr

                    total_len = len(samples)
                    idx = 0
                    while idx < total_len:
                        if self._stop_playback_event.is_set():
                            break
                        chunk = samples[idx : idx + chunk_size]
                        if len(chunk) < chunk_size:
                            chunk = np.pad(chunk, (0, chunk_size - len(chunk)))
                        active_stream.write(chunk)
                        idx += chunk_size
                        rms = float(np.sqrt(np.mean(chunk**2))) * 2.8
                        self.audio_level = min(1.0, max(0.0, rms))
                except Exception as e:
                    logger.error({"error": str(e)}, "Sounddevice playback error")
                    _close_active_stream(drain=False)
                finally:
                    self._pcm_playback_queue.task_done()
                    if self._stop_playback_event.is_set():
                        _close_active_stream(drain=False)
                    if (
                        self._pcm_playback_queue.empty()
                        and self._text_sentence_queue.empty()
                        and self._speech_queue.empty()
                        and not self._synthesizing
                    ):
                        _close_active_stream(drain=True)
                        self._on_audio_queues_empty()
                    else:
                        self.audio_level = 0.0
            except Exception as e:
                _close_active_stream(drain=False)
                logger.error({"error": str(e)}, "Playback worker exception")

    def stop_speaking(self) -> None:
        """Konuşmayı ve aktif dinleme oturumunu anında keser, kuyrukları sıfırlar ve STANDBY'a döner."""
        self._session_gen += 1
        self._stop_playback_event.set()
        self._cancel_listen_event.set()
        for q in [self._text_sentence_queue, self._pcm_playback_queue, self._speech_queue, self._stt_queue]:
            while not q.empty():
                try:
                    q.get_nowait()
                    q.task_done()
                except Exception:
                    break
        self.audio_level = 0.0
        self._is_playing_audio = False
        self._conversation_active = False
        self._wake_word_enabled = True
        self._wake_active_until = 0.0
        self._empty_follow_up_count = 0
        self._unaddressed_followup_turns = 0
        self.set_state("STANDBY")

    @staticmethod
    def _split_for_streaming_tts(clean_text: str, max_clause_chars: int = 260) -> List[str]:
        """Metni yalnızca tam cümle sınırlarından (. ! ?) böler; cümle içi virgül prozodisinin kesilmesini önler."""
        raw_sentences = [
            s.strip()
            for s in re.split(r"(?<!\d)(?<=[.!?])\s+|\n+", clean_text)
            if s.strip()
        ]
        chunks: List[str] = []
        for sent in raw_sentences:
            if len(sent) <= max_clause_chars:
                chunks.append(sent)
                continue
            sub_parts = [p.strip() for p in re.split(r"(?<=[,;])\s+", sent) if p.strip()]
            buf = ""
            for p in sub_parts:
                if buf and len(buf) + 1 + len(p) > max_clause_chars:
                    chunks.append(buf)
                    buf = p
                else:
                    buf = f"{buf} {p}".strip() if buf else p
            if buf:
                chunks.append(buf)
        return chunks

    def speak_text(
        self,
        text: str,
        status: str = "SUCCESS",
        is_proactive: bool = False,
        full_read: bool = False,
    ) -> None:
        """
        Metni temizler, parantez içlerini çıkarır, cümle/parça bazında böler ve
        Çift Kuyruklu Sentezleme & Oynatma hattına aktarır.
        DND (Rahatsız Etme) aktifse arka plan proaktif uyarıları sesli okumadan bastırılır;
        full_read=True iken (örn. Ekran Analizi) metnin tamamı kesilmeden cümle cümle okunur.
        """
        if not self.tts_enabled or not text or not text.strip():
            return
        if is_proactive:
            try:
                from tools.notification_center import notification_center
                if notification_center.is_dnd_active():
                    notification_center.add_notification(
                        title="Sessiz Uyarı (DND)",
                        message=text.strip()[:220],
                        level="info",
                        source="dnd_suppressed",
                    )
                    return
            except Exception:
                pass

        max_sentences = 10 if full_read else 3
        speed_mult = 1.0
        try:
            from tools.adaptive_speech import adaptive_speech
            prof = adaptive_speech.get_current_profile()
            if prof.get("enabled", True):
                if not full_read:
                    max_sentences = max(1, min(4, int(prof.get("max_sentences", 2))))
                speed_mult = float(prof.get("speed_multiplier", 1.0))
        except Exception:
            pass

        self._stop_playback_event.clear()
        speech_ready = expand_clock_times_turkish(strip_parenthetical_content(text))
        # İlk cümle yalnızca gerçek kısa selamlamaysa ("Günaydın efendim.", "Elbette efendim.") sınırı 2'ye çıkar
        if max_sentences == 1:
            preview_parts = [p.strip() for p in re.split(r"(?<!\d)(?<=[.!?])\s+", speech_ready) if p.strip()]
            _openers = ("günaydın", "iyi akşamlar", "iyi geceler", "merhaba", "elbette", "emredersiniz")
            if (
                len(preview_parts) >= 2
                and len(preview_parts[0]) < 28
                and preview_parts[0].lower().startswith(_openers)
            ):
                max_sentences = 2
        clean_text = enforce_jarvis_plain_text(speech_ready, max_sentences=max_sentences)
        if not clean_text:
            return
        if not is_proactive:
            self._last_spoken_was_question = clean_text.rstrip().endswith("?")

        active_voice = getattr(self.tts_engine, "voice_name", "jarvis-local-piper")
        is_gemini = JARVIS_VOICE_PROFILES.get(active_voice, {}).get("engine") == "gemini"
        if is_gemini and (not full_read) and len(clean_text) <= 340:
            chunks = [clean_text]
        else:
            chunks = self._split_for_streaming_tts(clean_text, max_clause_chars=320 if is_gemini else 260)

        for chunk in chunks:
            if chunk:
                self._text_sentence_queue.put((chunk, self.dsp_mode, None, speed_mult))

    def speak_sentence(self, sentence: str, dsp_setting: str = "jarvis_cinema") -> None:
        """Akışlı LLM cümlelerini doğrudan sentezleme hattına aktarır."""
        if not self.tts_enabled or not sentence or not sentence.strip():
            return
        self._stop_playback_event.clear()
        clean_sent = enforce_jarvis_plain_text(sentence, max_sentences=1)
        if clean_sent:
            self._text_sentence_queue.put((clean_sent, dsp_setting))

    def enqueue_multi_voice_dialogue(self, turns: List[Dict[str, str]]) -> None:
        """
        Özellik #37: Çoklu Ajan Konseyi Diyaloğu (J.A.R.V.I.S. + F.R.I.D.A.Y. + ULTRON).
        Sıralı replikleri her ajanın kendi özgün ses profiliyle sentezleme hattına kuyruklar.
        """
        if not self.tts_enabled or not turns:
            return
        self._stop_playback_event.clear()

        speaker_voice_map = {
            "JARVIS": "jarvis-local-piper",
            "FRIDAY": "jarvis-friday",
            "ULTRON": "jarvis-local-piper",
        }

        for turn in turns:
            speaker = str(turn.get("speaker", "JARVIS")).upper()
            text = str(turn.get("text", "")).strip()
            voice_name = turn.get("voice") or turn.get("voice_name") or speaker_voice_map.get(speaker, "jarvis-local-piper")
            dsp_mode = "jarvis_cinema"

            clean_text = enforce_jarvis_plain_text(text, max_sentences=1)
            if clean_text:
                self.push_event("COUNCIL_TURN", f"{speaker}: {clean_text}", "OK")
                self._text_sentence_queue.put((clean_text, dsp_mode, voice_name))

    def play_chime(self) -> None:
        if not self.tts_enabled:
            return
        chime_bytes = generate_wake_chime()
        self._stop_playback_event.clear()
        self._speech_queue.put((chime_bytes, "none"))

    def _get_whisper_model(self):
        if getattr(self, "_whisper_checked", False):
            return self._whisper_model
        with self._whisper_lock:
            if not getattr(self, "_whisper_checked", False):
                try:
                    model_dir = BASE_DIR / "models" / "whisper-medium"
                    if model_dir.exists():
                        from faster_whisper import WhisperModel
                        self._whisper_model = WhisperModel(str(model_dir), device="cpu", compute_type="int8")
                except Exception:
                    self._whisper_model = None
                finally:
                    self._whisper_checked = True
        return self._whisper_model

    @staticmethod
    def _match_wake_word(text: str) -> Optional[str]:
        """Yalnızca cümle başında veya kısa hitapta doğrudan Jarvis/Friday çağrısı varsa komutu ayıklar."""
        raw = (text or "").strip()
        if not raw:
            return None
        low = raw.replace("İ", "i").replace("I", "ı").lower().replace("i\u0307", "i")

        lead_pat = (
            r"^\s*(?:(?:hey|hay|ey|alo|merhaba|selam|pardon)\s+)?"
            r"(?:jarvis|jarviz|yarvis|carvis|carviz|charvis|cervis|garvis|harvis|friday|fridey|fraydey|fraydi)\b[,:;.!?\s]*"
            r"|^\s*(?:hey|hay|ey)\s+(?:yavuz|jarv[ıi]s|friday|fraydey)\b[,:;.!?\s]*"
        )
        if re.match(lead_pat, low):
            return re.sub(lead_pat, "", raw, flags=re.IGNORECASE).strip()

        trail_pat = r"[,\s]+\b(?:jarvis|jarviz|yarvis|carvis|friday|fridey|fraydey)\s*[.!?]*$"
        if len(low.split()) <= 9 and re.search(trail_pat, low):
            return re.sub(trail_pat, "", raw, flags=re.IGNORECASE).strip()

        return None

    def _is_external_voice_call_active(self) -> bool:
        """Discord, Zoom, Teams veya oyun sesli sohbeti açıkken devam penceresinin ortam konuşmasını kapmasını önler."""
        if os.environ.get("JARVIS_TEST_MODE") == "1":
            return False
        try:
            from tools.snooping_detector import snooping_detector
            call_keywords = (
                "discord", "zoom", "teams", "skype", "whatsapp", "telegram",
                "obs", "ts3", "steam", "valorant", "cs2", "overwatch", "fortnite", "league",
            )
            return any(
                any(k in str(app).lower() for k in call_keywords)
                for app in getattr(snooping_detector, "_last_active_mic", set())
            )
        except Exception:
            return False

    def _has_pending_prompt(self) -> bool:
        cb = getattr(self, "has_pending_prompt_cb", None)
        if callable(cb):
            try:
                return bool(cb())
            except Exception:
                return False
        return False

    def _is_unaddressed_side_speech(self, text: str) -> tuple[bool, bool]:
        """İnsanlara yönelik yan konuşma veya anlamsız mırıltıları ayırır: (yoksay, oturumu_kapat)."""
        low = re.sub(r"[.!?,;:]+$", "", (text or "").replace("İ", "i").replace("I", "ı").strip().lower())
        low = re.sub(r"\s+", " ", low)

        side_words_pat = (
            r"\b(?:kanka|knk|abi|abim|abla|kardeşim|moruk|oğlum|lan|ulen|bro|dostum|anne|baba|aşkım|canım|hocam)\b"
        )
        side_phrases = (
            "sesim geliyor mu", "beni duyuyor musun", "duyuyor musun beni", "alo alo",
        )
        if re.search(side_words_pat, low) or any(p in low for p in side_phrases):
            return True, True

        if not self._has_pending_prompt():
            filler_set = {
                "hmm", "hımm", "ha", "haa", "he", "hee", "eee", "şey", "yani", "işte",
                "aynen", "vallahi", "valla", "yok artık", "hadi ya", "ciddi misin",
                "off", "uff", "aman", "hayda", "pardon", "evet ya", "yok ya", "boşver ya",
            }
            if len(low) < 3 or low in filler_set:
                return True, False

        return False, False

    @staticmethod
    def _is_closing_phrase(text: str) -> bool:
        """Kullanıcının konuşmayı sonlandırmak istediğini belirten kalıpları tespit eder."""
        low = re.sub(r"[.!?,;:]+$", "", (text or "").strip().lower())
        low = re.sub(r"\s+", " ", low)
        # Başta veya sondaki hitap/uyandırma kelimelerini ayıklayarak çekirdek kapanış ifadesini kontrol et
        core = re.sub(
            r"^(?:jarvis|yarvis|carvis|charvis|friday|fridey|fraydey|fraydi|efendim)\s+|"
            r"\s+(?:jarvis|yarvis|carvis|charvis|friday|fridey|fraydey|fraydi|efendim)$",
            "",
            low,
        ).strip()
        closing_set = {
            "tamam", "tamamdır", "tamam teşekkürler", "tamamdır teşekkürler",
            "teşekkürler", "teşekkür ederim", "çok teşekkürler", "sağ ol", "sağol",
            "sağolasın", "eyvallah", "bu kadar", "bu kadardı", "yeter", "yeterli",
            "bitti", "kapat", "sus", "dur", "tamam kapat", "tamam dur", "artık dinleme",
            "beklemeye geç", "dinlemeyi kapat", "dinlemeyi durdur", "dinlemeyi bitir",
            "konuşmayı bitir", "konuşmayı kapat", "uyku moduna geç", "kapatabilirsin",
            "görüşürüz", "hoşça kal", "hoşçakal", "iyi geceler", "bay bay",
        }
        return low in closing_set or core in closing_set

    @staticmethod
    def is_barge_in_phrase(text: str) -> bool:
        """Jarvis konuşurken kullanıcının sözünü kesmek için söylediği kısa komutları tanır."""
        low = re.sub(r"[.!?,;:]+$", "", (text or "").replace("İ", "i").replace("I", "ı").strip().lower())
        low = re.sub(r"\s+", " ", low)
        if not low:
            return False
        exact_set = {
            "dur", "bekle", "sustur", "sus", "kes", "yeter",
            "jarvis dur", "jarvis bekle", "jarvis sus", "jarvis sustur",
            "friday dur", "friday bekle", "friday sus",
            "tamam dur", "tamam anladım", "kesebilirsin",
        }
        if low in exact_set:
            return True
        return bool(re.match(r"^(?:jarvis\s+|friday\s+)?(?:dur|bekle|sustur|kes)\b", low))

    def _handle_barge_in_text(self, text: str) -> bool:
        """Söz kesme ifadesi yakalanırsa konuşmayı anında keser ve varsa devam komutunu yürütür."""
        if not self.is_barge_in_phrase(text):
            return False
        self.stop_speaking()
        self.push_event("BARGE_IN", f"Konuşma söz kesme komutuyla durduruldu: '{text}'", "WARN")
        self.set_live_transcript(text, "final")
        # Eğer "dur saat kaç" gibi söz kesip yeni komut verildiyse onu hemen işle
        remainder = re.sub(
            r"^\s*(?:(?:jarvis|friday)\s+)?(?:dur|bekle|sustur|kes|tamam)\b[,\s]*",
            "",
            (text or "").strip(),
            flags=re.IGNORECASE,
        ).strip()
        if remainder and len(remainder) >= 4 and not self.is_barge_in_phrase(remainder):
            self._conversation_active = True
            self._wake_word_enabled = False
            self._dispatch_voice_command(remainder)
        return True

    def _dispatch_voice_command(self, cmd_text: str) -> None:
        """Sesli komutu mikrofon döngüsünü kilitlemeden arka plan iş parçacığında yürütür."""
        if not self.on_voice_command or not cmd_text:
            return
        cmd_gen = self._session_gen

        def _worker():
            self._command_busy = True
            self._wake_active_until = time.time() + 45.0
            try:
                self.on_voice_command(cmd_text)
            except Exception as e:
                logger.error({"error": str(e)}, "Voice command dispatch error")
            finally:
                self._command_busy = False
                # Kullanıcı komut çalışırken konuşmayı/dinlemeyi iptal ettiyse kesinlikle STANDBY'da kal
                if self._session_gen != cmd_gen or self._stop_playback_event.is_set():
                    self._conversation_active = False
                    self._wake_word_enabled = True
                    self._wake_active_until = 0.0
                    self._empty_follow_up_count = 0
                    self.set_state("STANDBY")
                else:
                    # Eğer komut ses kuyruğuna bir şey eklemediyse doğrudan devam dinleme penceresini başlat
                    queues_empty = (
                        not self._is_playing_audio
                        and not self._synthesizing
                        and self._text_sentence_queue.empty()
                        and self._pcm_playback_queue.empty()
                        and self._speech_queue.empty()
                    )
                    if queues_empty:
                        if self._should_keep_followup_open():
                            self._wake_word_enabled = False
                            self._wake_active_until = time.time() + self.follow_up_window_sec
                            self._empty_follow_up_count = 0
                            self.set_state("LISTENING")
                        else:
                            self._conversation_active = False
                            self._wake_word_enabled = True
                            self._wake_active_until = 0.0
                            self._empty_follow_up_count = 0
                            self._unaddressed_followup_turns = 0
                            self.set_state("STANDBY")

        threading.Thread(target=_worker, daemon=True, name="MarkVIICommandDispatch").start()

    def _handle_transcribed_utterance(self, text: str) -> None:
        """Çözümlenen metni uyandırma kelimesi ve sürekli sohbet penceresine göre yönlendirir."""
        if not text:
            if not self._wake_word_enabled:
                self._empty_follow_up_count += 1
                if self._wake_active_until > time.time() and self._empty_follow_up_count < 2:
                    self.set_state("LISTENING")
                    return
                # Süre dolduysa veya art arda boş/gürültü kaydı geldiyse oturumu kesin kapat
                self._conversation_active = False
                self._wake_word_enabled = True
                self._wake_active_until = 0.0
                self._empty_follow_up_count = 0
            self.set_state("STANDBY")
            return

        self._empty_follow_up_count = 0
        matched_cmd = self._match_wake_word(text)

        if self._wake_word_enabled:
            if matched_cmd is not None:
                clean = matched_cmd
                self._conversation_active = True
                self._wake_word_enabled = False
                self._unaddressed_followup_turns = 0
                if clean:
                    self._wake_active_until = time.time() + 45.0
                    self.push_event("WAKE_WORD", f"Hey Jarvis komutu algılandı: '{clean}'", "OK")
                    self._dispatch_voice_command(clean)
                else:
                    self._wake_active_until = time.time() + self.follow_up_window_sec
                    self.push_event("WAKE_WORD", f"'Hey Jarvis' tetiklendi ({int(self.follow_up_window_sec)}sn kesintisiz sohbet).", "OK")
                    self.play_chime()
                    self.speak_text("Dinliyorum efendim.")
                    self.set_state("LISTENING")
            else:
                self.set_state("STANDBY")
            return

        # Aktif sürekli konuşma (Follow-Up) penceresindeyiz: yan konuşma ve mırıltıları ayıkla
        if matched_cmd == "":
            self._wake_active_until = time.time() + self.follow_up_window_sec
            self._unaddressed_followup_turns = 0
            self.set_state("LISTENING")
            return

        clean_follow = matched_cmd if matched_cmd is not None else text.strip()
        if self._is_closing_phrase(clean_follow):
            self._conversation_active = False
            self._wake_word_enabled = True
            self._wake_active_until = 0.0
            self._empty_follow_up_count = 0
            self._unaddressed_followup_turns = 0
            self.push_event("FOLLOW_UP", "Kullanıcı sohbeti sonlandırdı, beklemeye geçiliyor.", "INFO")
            if self.tts_enabled:
                self.speak_text("Emredersiniz efendim, beklemedeyim.")
            else:
                self.set_state("STANDBY")
            return

        if matched_cmd is None:
            ignore, close_sess = self._is_unaddressed_side_speech(clean_follow)
            if ignore:
                if close_sess:
                    self._conversation_active = False
                    self._wake_word_enabled = True
                    self._wake_active_until = 0.0
                    self._empty_follow_up_count = 0
                    self._unaddressed_followup_turns = 0
                    self.push_event("FOLLOW_UP", "Yan konuşma algılandı, beklemeye geçildi.", "INFO")
                    self.set_state("STANDBY")
                else:
                    if self._wake_active_until > time.time():
                        self.set_state("LISTENING")
                    else:
                        self.set_state("STANDBY")
                return
            self._unaddressed_followup_turns += 1
        else:
            self._unaddressed_followup_turns = 0

        self._conversation_active = True
        self._wake_word_enabled = False
        self._wake_active_until = time.time() + 45.0
        self.push_event("STT_ENGINE", f"Devam komutu çözümlendi: '{clean_follow}'", "OK")
        self._dispatch_voice_command(clean_follow)

    def transcribe_audio_samples(self, samples_int16: np.ndarray, sr: int = 16000) -> str:
        if len(samples_int16) < int(sr * 0.32):
            return ""
        arr_f32 = samples_int16.astype(np.float32)
        peak = int(np.max(np.abs(samples_int16))) if len(samples_int16) > 0 else 0
        rms = float(np.sqrt(np.mean(arr_f32 ** 2))) if len(arr_f32) > 0 else 0.0
        if peak < 320 or rms < 95.0:
            return ""
        # Uzaktan konuşmalarda arka plan gürültüsünü abartmadan yumuşak kazanç dengelemesi (en fazla 4x)
        if 420 <= peak < 4500:
            gain = min(4.0, 8000.0 / float(peak))
            samples_int16 = np.clip(arr_f32 * gain, -32767.0, 32767.0).astype(np.int16)

        wav_buf = io.BytesIO()
        with wave.open(wav_buf, "wb") as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)
            wf.setframerate(sr)
            wf.writeframes(samples_int16.tobytes())
        wav_bytes = wav_buf.getvalue()

        try:
            import speech_recognition as sr_lib
            if self._sr_recognizer is None:
                self._sr_recognizer = sr_lib.Recognizer()
                self._sr_recognizer.operation_timeout = 3.0
            r = self._sr_recognizer
            with sr_lib.AudioFile(io.BytesIO(wav_bytes)) as source:
                audio_data = r.record(source)
            text = r.recognize_google(audio_data, language="tr-TR")
            if text and text.strip():
                return text.strip()
        except Exception as e:
            if "UnknownValueError" in type(e).__name__:
                return ""
            logger.warning({"error": str(e)}, "Google STT failed, fallback to Whisper")

        whisper = self._get_whisper_model()
        if whisper:
            try:
                audio_float = samples_int16.astype(np.float32) / 32768.0
                segments, _ = whisper.transcribe(audio_float, language="tr", beam_size=1, vad_filter=True)
                return " ".join(seg.text for seg in segments).strip()
            except Exception:
                pass
        return ""

    def start_background_listener(self) -> None:
        if self._mic_running:
            return
        self._mic_running = True
        self.mic_enabled = True

        def _stt_worker():
            # PortAudio mikrofon akışını bloke etmeden ağ/Whisper çözümlemesini ayrı kuyrukta çalıştır
            while self._mic_running:
                try:
                    item = self._stt_queue.get(timeout=0.5)
                except queue.Empty:
                    continue
                if item is None:
                    break
                samples, sample_rate = item
                stt_gen = self._session_gen
                try:
                    text = self.transcribe_audio_samples(samples, sr=sample_rate)
                    # STT sürerken kullanıcı dinlemeyi/konuşmayı iptal ettiyse eski kaydı yoksay
                    if self._session_gen != stt_gen:
                        continue
                    self.set_live_transcript(text, "final" if text else "idle")
                    self._handle_transcribed_utterance(text)
                except Exception as e:
                    logger.debug({"error": str(e)}, "Async STT worker error")
                finally:
                    self._stt_queue.task_done()

        def _mic_worker():
            sr = 16000
            chunk_size = 512  # 32ms bloklar (2 kat daha hızlı ses başlangıcı ve uyandırma tepkisi)
            preroll = deque(maxlen=12)  # 384ms ön tampon: "Hey" başlangıcı kesinlikle kesilmez
            buffer: List[np.ndarray] = []
            barge_buffer: List[np.ndarray] = []
            barge_loud_blocks = 0
            is_recording = False
            silent_blocks = 0
            base_noise = 50.0
            silence_threshold = 95.0
            calibrated = False
            ambient_measurements: List[float] = []
            cached_mic_sens = 1.0
            last_sens_check = 0.0

            while self._mic_running:
                if not self.mic_enabled:
                    time.sleep(0.2)
                    continue
                try:
                    with sd.InputStream(samplerate=sr, channels=1, dtype="int16", blocksize=chunk_size) as mic_stream:
                        while self._mic_running and self.mic_enabled:
                            data, _ = mic_stream.read(chunk_size)
                            now = time.time()

                            # Kullanıcı mikrofon/yüz butonuna ikinci kez basıp dinlemeyi iptal ettiyse yarım kaydı sıfırla
                            if self._cancel_listen_event.is_set():
                                self._cancel_listen_event.clear()
                                is_recording = False
                                buffer.clear()
                                barge_buffer.clear()
                                barge_loud_blocks = 0
                                silent_blocks = 0
                                preroll.clear()
                                self.audio_level = 0.0
                                self.set_live_transcript("", "idle")
                                continue

                            block = data.flatten()
                            energy = float(np.sqrt(np.mean(block.astype(np.float32) ** 2)))

                            # Jarvis konuşurken (Barge-In aktifse yüksek eşikle söz kesme yakala) veya meşgulken ana kaydı temiz tut
                            if self._is_playing_audio or self._command_busy or (now - self._last_playback_end_ts < 0.22):
                                if is_recording:
                                    is_recording = False
                                    buffer.clear()
                                    silent_blocks = 0
                                    self.audio_level = 0.0
                                preroll.clear()
                                if self._is_playing_audio and self.barge_in_enabled and calibrated:
                                    barge_thresh = max(silence_threshold * 2.8, 360.0 + self.audio_level * 950.0)
                                    if energy > barge_thresh:
                                        barge_loud_blocks += 1
                                        barge_buffer.append(block)
                                    elif barge_buffer:
                                        barge_buffer.append(block)
                                    if len(barge_buffer) >= 38 or (barge_loud_blocks >= 5 and len(barge_buffer) >= 22 and energy < barge_thresh * 0.7):
                                        if (now - self._last_barge_check_ts) >= 0.8:
                                            self._last_barge_check_ts = now
                                            snap = np.concatenate(barge_buffer)
                                            barge_buffer.clear()
                                            barge_loud_blocks = 0

                                            def _check_barge(arr=snap, sample_r=sr):
                                                try:
                                                    b_txt = self.transcribe_audio_samples(arr, sr=sample_r)
                                                    if b_txt:
                                                        self._handle_barge_in_text(b_txt)
                                                except Exception:
                                                    pass

                                            threading.Thread(target=_check_barge, daemon=True, name="BargeInSTT").start()
                                        else:
                                            barge_buffer.clear()
                                            barge_loud_blocks = 0
                                else:
                                    barge_buffer.clear()
                                    barge_loud_blocks = 0
                                continue

                            if not calibrated:
                                ambient_measurements.append(energy)
                                if len(ambient_measurements) >= 10:
                                    base_noise = float(np.percentile(ambient_measurements, 25))
                                    silence_threshold = max(85.0, min(280.0, base_noise * 2.15))
                                    calibrated = True
                                continue

                            # Devam dinleme penceresi (Follow-Up) zaman aşımı kontrolü
                            if not self._wake_word_enabled and self._wake_active_until > 0:
                                if (now > self._wake_active_until and not is_recording) or (now > self._wake_active_until + 1.5):
                                    is_recording = False
                                    buffer.clear()
                                    silent_blocks = 0
                                    preroll.clear()
                                    self._wake_word_enabled = True
                                    self._conversation_active = False
                                    self._wake_active_until = 0.0
                                    self._empty_follow_up_count = 0
                                    self._unaddressed_followup_turns = 0
                                    self.audio_level = 0.0
                                    self.set_state("STANDBY")
                            elif (
                                not self._wake_word_enabled
                                and self._wake_active_until <= 0
                                and not self._command_busy
                                and not self._is_playing_audio
                                and not self._synthesizing
                            ):
                                # Zamanlayıcısız yetim kalmış dinleme oturumunu güvenli biçimde kapat
                                self._wake_word_enabled = True
                                self._conversation_active = False
                                self._empty_follow_up_count = 0
                                self.audio_level = 0.0
                                self.set_state("STANDBY")

                            silence_limit_blocks = 11 if self._wake_word_enabled else 15
                            max_record_blocks = 160 if self._wake_word_enabled else 380

                            if now - last_sens_check >= 2.0:
                                last_sens_check = now
                                try:
                                    from tools.desktop_utilities import voice_persona_studio
                                    cached_mic_sens = float(voice_persona_studio.get_settings().get("mic_sensitivity", 1.0))
                                except Exception:
                                    cached_mic_sens = 1.0
                            mic_sens = cached_mic_sens
                            eff_threshold = max(30.0, min(320.0, silence_threshold / max(0.5, min(2.0, mic_sens))))

                            if energy > eff_threshold:
                                if not is_recording:
                                    is_recording = True
                                    buffer = list(preroll)
                                    self.set_live_transcript("Ses algılanıyor...", "recording")
                                    if not self._wake_word_enabled:
                                        self.set_state("LISTENING")
                                buffer.append(block)
                                silent_blocks = 0
                                # Kullanıcı konuşurken HUD merkez animasyonunu tetiklememek için audio_level yalnızca TTS çıkışında güncellenir
                                if len(buffer) >= max_record_blocks:
                                    # Uzun gürültüde tamponu kilitlemeden çözümlemeye gönder
                                    silent_blocks = silence_limit_blocks
                            elif is_recording:
                                buffer.append(block)
                                silent_blocks += 1

                            if is_recording and silent_blocks >= silence_limit_blocks:
                                is_recording = False
                                self.audio_level = 0.0
                                self.set_live_transcript("Çözümleniyor...", "transcribing")
                                if not self._wake_word_enabled:
                                    self.set_state("PROCESSING")
                                full_audio = np.concatenate(buffer)
                                buffer = []
                                preroll.clear()
                                silent_blocks = 0

                                # Kuyruk doluysa en eski gürültü kaydını at ki yeni "Hey Jarvis" asla kaçmasın
                                if self._stt_queue.full():
                                    try:
                                        self._stt_queue.get_nowait()
                                        self._stt_queue.task_done()
                                    except queue.Empty:
                                        pass
                                try:
                                    self._stt_queue.put_nowait((full_audio, sr))
                                except queue.Full:
                                    pass
                            elif not is_recording:
                                preroll.append(block)
                                # Ortam gürültü tabanını yavaşça uyarla
                                if energy < silence_threshold * 1.15:
                                    base_noise = 0.985 * base_noise + 0.015 * energy
                                    silence_threshold = max(85.0, min(280.0, base_noise * 2.15))
                except Exception as e:
                    if not self._mic_running:
                        break
                    logger.warning({"error": str(e)}, "Mic stream reconnect in 0.5s")
                    time.sleep(0.5)
                    calibrated = False
                    ambient_measurements.clear()

        self._stt_thread = threading.Thread(target=_stt_worker, daemon=True, name="MarkVIISttWorker")
        self._stt_thread.start()
        self._mic_thread = threading.Thread(target=_mic_worker, daemon=True, name="MarkVIIMicThread")
        self._mic_thread.start()

    def set_mic_enabled(self, enabled: bool) -> None:
        self.mic_enabled = bool(enabled)
        if not self.mic_enabled:
            self._conversation_active = False
            self._wake_word_enabled = True
            self._wake_active_until = 0.0
            if not self._is_playing_audio:
                self.set_state("STANDBY")

    def trigger_manual_listen(self) -> None:
        """Arayüzden 'DİNLENİYOR (LISTENING)' veya çekirdeğe tıklandığında kesintisiz dinleme başlatır."""
        self._session_gen += 1
        self._stop_playback_event.clear()
        self._cancel_listen_event.clear()
        self.mic_enabled = True
        self._conversation_active = True
        self._wake_word_enabled = False
        self._empty_follow_up_count = 0
        self._unaddressed_followup_turns = 0
        self.audio_level = 0.0
        self._wake_active_until = time.time() + self.follow_up_window_sec
        self.set_state("LISTENING")
        self.push_event("WAKE_WORD", f"Manuel çekirdek tetiklemesi: Akustik dinleme aktif ({int(self.follow_up_window_sec)}sn).", "OK")

    def stop_listening(self) -> None:
        self._mic_running = False
        self._wake_active_until = 0.0

    def cleanup(self) -> None:
        """Tüm arka plan ses ve mikrofon iş parçacıklarını güvenle kapatır."""
        self.stop_speaking()
        self.stop_listening()
        try:
            self._text_sentence_queue.put_nowait(None)
            self._pcm_playback_queue.put_nowait(None)
            self._speech_queue.put_nowait(None)
            self._stt_queue.put_nowait(None)
        except Exception:
            pass
        if hasattr(self, "_synth_executor") and self._synth_executor:
            try:
                self._synth_executor.shutdown(wait=False)
            except Exception:
                pass
        if hasattr(self, "_synthesis_thread") and self._synthesis_thread and self._synthesis_thread.is_alive():
            try:
                self._synthesis_thread.join(timeout=0.6)
            except Exception:
                pass
        if self._playback_thread and self._playback_thread.is_alive():
            try:
                self._playback_thread.join(timeout=0.6)
            except Exception:
                pass
        if self._stt_thread and self._stt_thread.is_alive():
            try:
                self._stt_thread.join(timeout=0.6)
            except Exception:
                pass
        if self._mic_thread and self._mic_thread.is_alive():
            try:
                self._mic_thread.join(timeout=0.6)
            except Exception:
                pass


# Global singleton ses köprüsü nesnesi
audio_bridge = MarkVIIAudioBridge()
