import os
import unittest
import numpy as np

os.environ["JARVIS_TEST_MODE"] = "1"

from voice.tts import (
    TTSEngine,
    enforce_jarvis_plain_text,
    expand_clock_times_turkish,
    format_turkish_spoken_time,
    strip_parenthetical_content,
)
from voice.audio_bridge import MarkVIIAudioBridge
from voice.dsp_chain import apply_jarvis_intercom_dsp


class TestSpeechFormatting(unittest.TestCase):
    """Parantez temizleme, Türkçe saat okunuşu ve cümle cümle seslendirme testleri."""

    def test_strip_parenthetical_content(self):
        cleaned = strip_parenthetical_content("Sistem hazır (Arka plan taraması tamam) [OK].")
        self.assertNotIn("Arka plan", cleaned)
        self.assertNotIn("OK", cleaned)
        self.assertIn("Sistem hazır", cleaned)

        eng = TTSEngine()
        spoken = eng._clean_text_for_speech("Bellek kullanımı yüzde 65 (10.4 GB / 16 GB). Sistem stabil.")
        self.assertNotIn("on virgül dört", spoken)
        self.assertIn("bellek kullanımı", spoken.lower())

    def test_turkish_clock_formatting(self):
        self.assertEqual(format_turkish_spoken_time(18, 18), "altıyı on sekiz geçiyor")
        self.assertEqual(format_turkish_spoken_time(18, 0), "altı")
        self.assertEqual(format_turkish_spoken_time(14, 30), "iki buçuk")
        self.assertEqual(format_turkish_spoken_time(9, 15), "dokuzu çeyrek geçiyor")
        self.assertEqual(format_turkish_spoken_time(18, 45), "yediye çeyrek var")
        self.assertEqual(format_turkish_spoken_time(0, 5), "on ikiyi beş geçiyor")

        expanded = expand_clock_times_turkish("Saat 18:18, alarm 07:30 için kuruldu.")
        self.assertIn("altıyı on sekiz geçiyor", expanded)
        self.assertIn("yedi buçuk", expanded)

    def test_tts_clean_skips_parens_and_formats_time(self):
        eng = TTSEngine()
        out = eng._clean_text_for_speech("Saat 18:18 (yerel saat). Tüm sistemler hazır (test).")
        self.assertNotIn("yerel", out)
        self.assertNotIn("test", out)
        self.assertIn("altıyı on sekiz geçiyor", out)

    def test_streaming_sentence_split(self):
        chunks = MarkVIIAudioBridge._split_for_streaming_tts(
            "Birinci cümle burada. İkinci cümle burada."
        )
        self.assertEqual(len(chunks), 2)
        long_clause = (
            "Birinci uzun analiz bölümü sistem verilerini tarıyor, "
            "ikinci bölüm belleği doğruluyor, "
            "üçüncü bölüm sonuçları size aktarıyor."
        )
        clause_chunks = MarkVIIAudioBridge._split_for_streaming_tts(long_clause, max_clause_chars=70)
        self.assertGreaterEqual(len(clause_chunks), 2)

        comma_sentence = "Merhaba efendim, sistemler aktif ve arka planda çalışmaya devam ediyor."
        default_chunks = MarkVIIAudioBridge._split_for_streaming_tts(comma_sentence)
        self.assertEqual(len(default_chunks), 1)

    def test_strip_parens_preserves_adjacent_punctuation(self):
        self.assertEqual(strip_parenthetical_content("kelime (açıklama)."), "kelime.")
        self.assertEqual(strip_parenthetical_content("hazır (şimdilik), devam"), "hazır, devam")
        eng = TTSEngine()
        spoken = eng._clean_text_for_speech("Sistem hazır (şu anda).")
        self.assertEqual(spoken, "Sistem hazır.")

    def test_trim_and_pad_preserves_quiet_consonant_tail(self):
        sr = 24000
        # Ana vokal + kelime sonu kısık ünsüz kuyruğu (0.002 genlikte 40ms)
        main = np.ones(int(sr * 0.1), dtype=np.float32) * 0.25
        quiet_consonant = np.ones(int(sr * 0.04), dtype=np.float32) * 0.002
        silence = np.zeros(int(sr * 0.05), dtype=np.float32)
        raw = np.concatenate([main, quiet_consonant, silence])
        trimmed = MarkVIIAudioBridge._trim_and_pad_speech(raw, sr)
        # Kısık ünsüz kuyruğu tamamen korunmalı (0.14s aktif + 0.05s sessizlik içi + 0.055s pad >= 0.195s)
        self.assertGreaterEqual(len(trimmed), len(main) + len(quiet_consonant) + int(sr * 0.055))
        self.assertGreater(np.max(np.abs(trimmed[len(main) : len(main) + len(quiet_consonant)])), 0.0015)

    def test_dsp_attenuates_background_high_freq_hiss(self):
        sr = 24000
        t = np.linspace(0, 0.5, int(sr * 0.5), endpoint=False, dtype=np.float32)
        low_body = 0.25 * np.sin(2 * np.pi * 300.0 * t)
        high_hiss = 0.25 * np.sin(2 * np.pi * 9200.0 * t)
        filtered = apply_jarvis_intercom_dsp((low_body + high_hiss).astype(np.float32), sr, "jarvis-baritone")
        spectrum = np.abs(np.fft.rfft(filtered))
        freqs = np.fft.rfftfreq(len(filtered), 1.0 / sr)
        low_energy = spectrum[(freqs >= 250) & (freqs <= 350)].max()
        hiss_energy = spectrum[(freqs >= 8800) & (freqs <= 9600)].max()
        self.assertLess(hiss_energy, low_energy * 0.45)


if __name__ == "__main__":
    unittest.main()
