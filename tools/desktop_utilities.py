"""
J.A.R.V.I.S. Masaüstü Hesap, Anlık Çeviri & Ses/Persona Stüdyosu (tools/desktop_utilities.py)

İçerdiği Optimize Özellikler:
- #19 Çoklu Dövizli Sesli Hesap Bantı (MultiCurrencyCalculator)
- #20 Seçili Metin Anlık Çeviri Balonu (SelectionTranslatorBubble)
- #25 Ses & Persona İnce Ayar Stüdyosu (VoiceAndPersonaStudio)
"""

from __future__ import annotations

import json
import os
import re
import threading
import time
from typing import Any, Dict, Optional

from tools.json_store import get_data_file_path


# =========================================================================
# #19 ÇOKLU DÖVİZLİ SESLİ HESAPLAMA BANTI
# =========================================================================

class MultiCurrencyCalculator:
    """
    "350 dolar + 1200 TL - %18 KDV kaç euro eder?" gibi ifadeleri canlı (yoksa güvenli yedek)
    kurlarla tek seferde hesaplar.
    """

    _DEFAULT_RATES_TRY: Dict[str, float] = {
        "TRY": 1.0,
        "USD": 34.50,
        "EUR": 37.20,
        "GBP": 43.80,
        "ALTIN": 3050.0,
        "GUMUS": 35.0,
    }

    @classmethod
    def _get_try_rates(cls, finance_manager: Any = None) -> Dict[str, float]:
        rates = dict(cls._DEFAULT_RATES_TRY)
        if finance_manager is not None and os.environ.get("JARVIS_TEST_MODE") != "1":
            try:
                metals = finance_manager.metals.get_rates() if hasattr(finance_manager, "metals") else {}
                for k_src, k_dst in (("USD_TRY", "USD"), ("EUR_TRY", "EUR"), ("GRAM_ALTIN_TRY", "ALTIN"), ("GRAM_GUMUS_TRY", "GUMUS")):
                    val = metals.get(k_src)
                    if val and float(val) > 0:
                        rates[k_dst] = float(val)
            except Exception:
                pass
        return rates

    @classmethod
    def _detect_target_currency(cls, text: str) -> str:
        low = text.replace("İ", "i").replace("I", "ı").lower()
        m = re.search(r"kaç\s+(dolar|usd|euro|eur|sterlin|gbp|tl|türk lirası|lira|gram altın|altın)\b", low)
        if not m:
            return "TRY"
        tok = m.group(1)
        if "dolar" in tok or "usd" in tok:
            return "USD"
        if "euro" in tok or "eur" in tok:
            return "EUR"
        if "sterlin" in tok or "gbp" in tok:
            return "GBP"
        if "altın" in tok:
            return "ALTIN"
        return "TRY"

    @classmethod
    def evaluate_expression(cls, text: str, finance_manager: Any = None) -> Optional[Dict[str, Any]]:
        """Çoklu para birimi + yüzde ifadelerini TRY tabanında toplayıp hedef birime çevirir."""
        raw = (text or "").strip()
        low = raw.replace("İ", "i").replace("I", "ı").lower()

        # İfade kısmını "kaç ..." öncesinden ayır
        expr_part = re.split(r"\bkaç\b", low, maxsplit=1)[0]
        unit_pattern = r"(?:([+\-])\s*)?(\d+(?:[.,]\d+)?)\s*(dolar|usd|euro|eur|sterlin|gbp|gram\s+altın|altın|tl|türk\s+lirası|lira)\b"
        matches = list(re.finditer(unit_pattern, expr_part))
        if not matches:
            return None

        rates = cls._get_try_rates(finance_manager)
        unit_map = {
            "dolar": "USD", "usd": "USD",
            "euro": "EUR", "eur": "EUR",
            "sterlin": "GBP", "gbp": "GBP",
            "gram altın": "ALTIN", "altın": "ALTIN",
            "tl": "TRY", "türk lirası": "TRY", "lira": "TRY",
        }

        total_try = 0.0
        breakdown_parts = []
        for idx, m in enumerate(matches):
            sign_str = m.group(1) or "+"
            val = float(m.group(2).replace(",", "."))
            raw_unit = re.sub(r"\s+", " ", m.group(3)).strip()
            code = unit_map.get(raw_unit, "TRY")
            try_val = val * rates[code]
            if sign_str == "-" and idx > 0:
                total_try -= try_val
                breakdown_parts.append(f"- {val:g} {code}")
            else:
                total_try += try_val
                breakdown_parts.append((f"+ {val:g} {code}" if idx > 0 else f"{val:g} {code}"))

        # Yüzde / KDV uygulama (örn: "- %18 kdv", "+ %20", "yüzde 15 eksiği/fazlası")
        pct_m = re.search(r"([+\-])?\s*(?:%|yüzde\s*)(\d+(?:[.,]\d+)?)\s*(?:kdv|vergi|indirim|ek|fazlası|eksiği)?", expr_part)
        if pct_m:
            pct_val = float(pct_m.group(2).replace(",", ".")) / 100.0
            is_minus = (pct_m.group(1) == "-") or ("indirim" in expr_part) or ("eksiğ" in expr_part)
            if is_minus:
                total_try *= (1.0 - pct_val)
                breakdown_parts.append(f"- %{pct_m.group(2)}")
            else:
                total_try *= (1.0 + pct_val)
                breakdown_parts.append(f"+ %{pct_m.group(2)}")

        target_code = cls._detect_target_currency(low)
        result_val = total_try / rates[target_code]
        unit_labels = {"TRY": "TL", "USD": "Dolar", "EUR": "Euro", "GBP": "Sterlin", "ALTIN": "gram Altın"}
        formatted = f"{result_val:,.2f}".replace(",", " ")
        reply = f"Hesap sonucu: {' '.join(breakdown_parts)} yaklaşık {formatted} {unit_labels.get(target_code, target_code)} ediyor efendim."
        return {
            "value": round(result_val, 2),
            "currency": target_code,
            "total_try": round(total_try, 2),
            "reply": reply,
        }


# =========================================================================
# #20 SEÇİLİ METİN ANLIK ÇEVİRİ BALONU
# =========================================================================

class SelectionTranslatorBubble:
    """Seçili/panodaki metni anında çevirip HUD üzerinde anlık çeviri balonu yayınlar."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._latest_bubble: Optional[Dict[str, Any]] = None

    def translate_clipboard_or_selection(self, translator: Any, target_lang: str = "tr", sample_text: str = "") -> Dict[str, Any]:
        """Panodan veya doğrudan verilen metni çevirir ve HUD balonu durumunu günceller."""
        text = (sample_text or "").strip()
        if not text:
            try:
                from tools.vision_and_clipboard import get_clipboard_text
                text = (get_clipboard_text() or "").strip()
            except Exception:
                text = ""

        if not text:
            return {
                "active": False,
                "source": "",
                "translation": "",
                "message": "Çevrilecek seçili veya kopyalanmış bir metin bulunamadı efendim.",
            }

        translated = ""
        try:
            if translator is not None:
                translated = translator.translate(text[:600], target_lang=target_lang)
        except Exception:
            translated = text

        payload = {
            "active": True,
            "source": text[:200],
            "translation": translated[:400],
            "target_lang": target_lang,
            "ts": time.time(),
            "message": f"Anlık Çeviri ({target_lang.upper()}): {translated}",
        }
        with self._lock:
            self._latest_bubble = payload
        return dict(payload)

    def dismiss(self) -> None:
        with self._lock:
            self._latest_bubble = None

    def get_latest_bubble(self) -> Optional[Dict[str, Any]]:
        with self._lock:
            if not self._latest_bubble:
                return None
            # Balon 15 saniye sonra otomatik sönümlenir
            if (time.time() - float(self._latest_bubble.get("ts", 0))) > 15.0:
                self._latest_bubble = None
                return None
            return dict(self._latest_bubble)


# =========================================================================
# #25 SES & PERSONA İNCE AYAR STÜDYOSU
# =========================================================================

class VoiceAndPersonaStudio:
    """Kullanıcının hitap biçimi, espri/ciddiyet dengesi, mikrofon hassasiyeti ve bas/tiz ince ayarlarını saklar."""

    _DEFAULTS: Dict[str, Any] = {
        "user_title": "efendim",
        "humor_level": 25,          # 0 (ciddi) .. 100 (esprili)
        "bass_boost_db": 0.0,       # -4.0 .. +6.0 dB
        "treble_clarity_db": 0.0,   # -4.0 .. +4.0 dB
        "mic_sensitivity": 1.0,     # 0.5 .. 2.0 (1.0 = standart)
    }

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._cache: Optional[Dict[str, Any]] = None

    def get_settings(self) -> Dict[str, Any]:
        with self._lock:
            if self._cache is not None:
                return dict(self._cache)
            path = get_data_file_path("studio_tuning.json")
            data = dict(self._DEFAULTS)
            if path.exists():
                try:
                    loaded = json.loads(path.read_text(encoding="utf-8"))
                    if isinstance(loaded, dict):
                        data.update({k: loaded[k] for k in self._DEFAULTS if k in loaded})
                except Exception:
                    pass
            self._cache = data
            return dict(data)

    def update_settings(self, updates: Dict[str, Any]) -> Dict[str, Any]:
        cur = self.get_settings()
        if "user_title" in updates and str(updates["user_title"]).strip():
            cur["user_title"] = str(updates["user_title"]).strip()[:24]
        if "humor_level" in updates:
            cur["humor_level"] = max(0, min(100, int(updates["humor_level"])))
        if "bass_boost_db" in updates:
            cur["bass_boost_db"] = round(max(-4.0, min(6.0, float(updates["bass_boost_db"]))), 1)
        if "treble_clarity_db" in updates:
            cur["treble_clarity_db"] = round(max(-4.0, min(4.0, float(updates["treble_clarity_db"]))), 1)
        if "mic_sensitivity" in updates:
            cur["mic_sensitivity"] = round(max(0.5, min(2.0, float(updates["mic_sensitivity"]))), 2)

        with self._lock:
            self._cache = cur
            path = get_data_file_path("studio_tuning.json")
            path.write_text(json.dumps(cur, ensure_ascii=False, indent=2), encoding="utf-8")
        return dict(cur)

    def apply_user_title(self, text: str) -> str:
        """Yanıtlardaki hitap kelimesini kullanıcının stüdyoda seçtiği hitapla değiştirir."""
        if not text:
            return text
        title = self.get_settings().get("user_title", "efendim")
        if title.lower() == "efendim":
            return text
        out = re.sub(r"\befendim\b", title.lower(), text)
        out = re.sub(r"\bEfendim\b", title[:1].upper() + title[1:], out)
        return out


selection_translator = SelectionTranslatorBubble()
voice_persona_studio = VoiceAndPersonaStudio()
