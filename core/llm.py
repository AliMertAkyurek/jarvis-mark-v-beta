"""
Jarvis Bulut LLM Motoru (100% Cloud AI - Google Gemini & OpenAI/Groq Uyumlu)
Yerel model (Ollama) tamamen kaldırılmıştır; yalnızca yüksek hızlı bulut modelleri kullanılır.
"""

import os
import json
import requests
from typing import Dict, List, Optional, Tuple
from pathlib import Path
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env", override=True)


class CloudLLMClient:
    """
    Sadece Bulut Yapay Zeka kullanan ana istemci.
    Google Gemini API (AIza...) ve OpenAI/Groq/OpenRouter (sk-... / gsk_...) anahtarlarını destekler.
    """

    # Eski/emekliye ayrılmış model adlarını güncel Gemini modellerine eşle
    RETIRED_MODEL_MAP = {
        "gemini-1.5-flash": "gemini-2.5-flash",
        "gemini-1.5-pro": "gemini-2.5-flash",
    }
    DEFAULT_MODEL = "gemini-2.5-flash"
    FALLBACK_MODELS = [
        "gemini-2.5-flash",
        "gemini-2.5-flash-lite",
        "gemini-2.0-flash",
        "gemini-3-flash-preview",
        "gemini-3.1-flash-lite",
        "gemini-flash-latest",
    ]

    def __init__(self, api_key: Optional[str] = None, model: str = "gemini-2.5-flash"):
        raw_key = api_key if api_key is not None else os.getenv("GEMINI_API_KEY", "")
        self.api_key = self.clean_api_key(raw_key)
        requested_model = (model or self.DEFAULT_MODEL).strip()
        self.model = self.RETIRED_MODEL_MAP.get(requested_model, requested_model)
        self.gemini_base_url = "https://generativelanguage.googleapis.com/v1beta/models"
        self._rate_limited_until: Dict[str, float] = {}

    @staticmethod
    def clean_api_key(raw_key: str) -> str:
        """
        Kullanıcının yapıştırdığı anahtardaki boşlukları, tırnakları veya 'GEMINI_API_KEY='
        önekini otomatik temizler. Sadece gerçek API anahtarını bırakır.
        """
        if not raw_key:
            return ""
        cleaned = raw_key.strip()
        # Eğer yanlışlıkla "GEMINI_API_KEY=AIza..." şeklinde yapıştırıldıysa ayıkla
        if "=" in cleaned and not cleaned.startswith("AIza"):
            parts = cleaned.split("=", 1)
            if len(parts) == 2:
                cleaned = parts[1].strip()
        # Tırnak işaretlerini temizle
        cleaned = cleaned.strip("\"'` \t\r\n")

        # Hata çıktısı (Traceback) veya çok kelimeli cümle yapıştırıldıysa reddet
        if "Traceback" in cleaned or " " in cleaned or "\n" in cleaned or len(cleaned) < 15:
            return ""

        return cleaned

    def is_configured(self) -> bool:
        return bool(self.clean_api_key(self.api_key))

    def get_key_preview(self) -> str:
        if not self.is_configured():
            return "Tanımlı Değil"
        k = self.api_key
        return f"{k[:6]}...{k[-4:]}" if len(k) > 12 else "Kayıtlı"

    @property
    def active_backend(self) -> str:
        if self.is_configured():
            return f"Bulut AI ({self.model})"
        return "Bulut AI (API Anahtarı Bekleniyor)"

    def verify_key(self) -> Tuple[bool, str]:
        """API anahtarının çalışıp çalışmadığını canlı olarak test eder."""
        if not self.is_configured():
            return False, "API anahtarı formatı geçersiz veya boş."

        test_messages = [{"role": "user", "content": "Merhaba"}]
        res = self.chat(test_messages, format_json=False)
        if res.startswith("HATA:"):
            return False, res
        return True, f"Bağlantı başarılı! Aktif model: {self.model}"

    def _call_gemini(self, model_name: str, payload: dict, timeout_sec: int = 12) -> Tuple[int, str]:
        url = f"{self.gemini_base_url}/{model_name}:generateContent?key={self.api_key}"
        res = requests.post(url, json=payload, timeout=timeout_sec)
        if res.status_code == 200:
            data = res.json()
            candidates = data.get("candidates", [])
            if candidates:
                parts = candidates[0].get("content", {}).get("parts", [])
                texts = [p.get("text", "") for p in parts if not p.get("thought", False) and p.get("text")]
                if texts:
                    return 200, "".join(texts)
                elif parts and parts[0].get("text"):
                    return 200, parts[0].get("text", "")
            return 200, ""
        return res.status_code, res.text

    def _build_payload(self, messages: List[Dict[str, str]], format_json: bool = False) -> dict:
        contents = []
        system_instruction = None

        for msg in messages:
            role = msg.get("role", "user")
            content = msg.get("content", "")

            if role == "system":
                system_instruction = {"parts": [{"text": content}]}
            elif role == "assistant":
                contents.append({"role": "model", "parts": [{"text": content}]})
            else:
                contents.append({"role": "user", "parts": [{"text": content}]})

        generation_config = {
            "temperature": 0.25,
            "maxOutputTokens": 1024,
        }
        if format_json:
            generation_config["responseMimeType"] = "application/json"

        payload = {
            "contents": contents,
            "generationConfig": generation_config,
        }
        if system_instruction:
            payload["systemInstruction"] = system_instruction
        return payload

    def _ordered_models(self) -> List[str]:
        import time as _t
        active_model = self.RETIRED_MODEL_MAP.get(self.model, self.model)
        deduped: List[str] = []
        for m in [active_model] + self.FALLBACK_MODELS:
            if m and m not in deduped:
                deduped.append(m)
        now = _t.monotonic()
        healthy = [m for m in deduped if now >= self._rate_limited_until.get(m, 0.0)]
        cooled = sorted(
            [m for m in deduped if now < self._rate_limited_until.get(m, 0.0)],
            key=lambda m: self._rate_limited_until.get(m, 0.0),
        )
        return healthy + cooled

    def chat(self, messages: List[Dict[str, str]], format_json: bool = False) -> str:
        # Her çağrıda .env'den güncel anahtarı kontrol et
        if not self.is_configured():
            load_dotenv(BASE_DIR / ".env", override=True)
            self.api_key = self.clean_api_key(os.getenv("GEMINI_API_KEY", ""))

        if not self.is_configured():
            return json.dumps({
                "action": "none",
                "params": {},
                "device_log": "",
                "reply": "Efendim, bulut yapay zeka bağlantısı için henüz API anahtarı girilmemiş. Sağ üstteki Ayarlar (çark) ikonuna tıklayarak Gemini API anahtarınızı kaydedebilirsiniz.",
            }) if format_json else "HATA: API anahtarı girilmemiş."

        payload = self._build_payload(messages, format_json)

        import time as _t
        last_err = ""

        for m in self._ordered_models():
            try:
                status_code, body = self._call_gemini(m, payload)
                if status_code == 200 and body:
                    self._rate_limited_until.pop(m, None)
                    self.model = m
                    return body
                if status_code == 429:
                    self._rate_limited_until[m] = _t.monotonic() + 25.0
                last_err = f"HTTP {status_code}: {body[:200]}"
                # Eğer API anahtarı geçersizse (400 API_KEY_INVALID / 403), diğer modelleri denemeye gerek yok
                if "API_KEY_INVALID" in body or status_code == 403:
                    break
            except Exception as e:
                last_err = str(e)

        err_msg = f"Bulut API yanıt veremedi ({last_err}). Lütfen Ayarlar menüsünden API anahtarınızı kontrol edin."
        if format_json:
            return json.dumps({
                "action": "none",
                "params": {},
                "device_log": "",
                "reply": err_msg,
            })
        return f"HATA: {err_msg}"

    def chat_stream(self, messages: List[Dict[str, str]], format_json: bool = False):
        """
        Gemini streamGenerateContent SSE akışını dinler ve gelen token parçalarını anında yield eder.
        """
        if not self.is_configured():
            load_dotenv(BASE_DIR / ".env", override=True)
            self.api_key = self.clean_api_key(os.getenv("GEMINI_API_KEY", ""))

        if not self.is_configured():
            err_json = json.dumps({
                "action": "none",
                "params": {},
                "device_log": "",
                "reply": "Efendim, bulut yapay zeka bağlantısı için henüz API anahtarı girilmemiş. Sağ üstteki Ayarlar (çark) ikonundan kaydedebilirsiniz.",
            }) if format_json else "HATA: API anahtarı girilmemiş."
            yield err_json
            return

        payload = self._build_payload(messages, format_json)
        import time as _t

        for m in self._ordered_models():
            try:
                url = f"{self.gemini_base_url}/{m}:streamGenerateContent?alt=sse&key={self.api_key}"
                res = requests.post(url, json=payload, stream=True, timeout=13)
                if res.status_code == 200:
                    self._rate_limited_until.pop(m, None)
                    self.model = m
                    for line in res.iter_lines():
                        if not line or not line.startswith(b"data: "):
                            continue
                        raw_data = line.decode("utf-8")[6:].strip()
                        try:
                            item = json.loads(raw_data)
                            cands = item.get("candidates", [])
                            if cands:
                                parts = cands[0].get("content", {}).get("parts", [])
                                for p in parts:
                                    txt = p.get("text", "")
                                    if txt:
                                        yield txt
                        except Exception:
                            continue
                    return
                if res.status_code == 429:
                    self._rate_limited_until[m] = _t.monotonic() + 25.0
                if "API_KEY_INVALID" in res.text or res.status_code == 403:
                    break
            except Exception:
                pass

        # Akış başarısız olursa normal senkron chat cevabını tek seferde yield et
        yield self.chat(messages, format_json=format_json)

    def stream_chat_sentences(self, messages: List[Dict[str, str]], format_json: bool = False):
        """
        Bölüm 4: Gerçek zamanlı akışlı (streaming) cümle kesici.
        Tokenlar akış halinde alınırken ilk '.' veya '?' görüldüğü anda
        (ondalık sayılar 3.5 hariç) o cümleyi kesip anında yield eder.
        """
        import re
        from voice.tts import enforce_jarvis_plain_text

        buffer = ""
        emitted_idx = 0
        inside_reply = not format_json

        for token in self.chat_stream(messages, format_json=format_json):
            buffer += token

            if format_json and not inside_reply:
                marker = '"reply": "'
                idx = buffer.find(marker)
                if idx != -1:
                    inside_reply = True
                    emitted_idx = idx + len(marker)
                elif len(buffer.strip()) > 10 and not buffer.strip().startswith("{"):
                    inside_reply = True
                    emitted_idx = 0

            if inside_reply:
                current_text = buffer[emitted_idx:]
                # Sonlanma kontrolü (JSON tırnak bitişi)
                if format_json and ('"\n}' in current_text or '"}' in current_text or (current_text.endswith('"') and len(current_text) > 10)):
                    clean_end = re.sub(r'["\n} ]+$', '', current_text).strip()
                    if clean_end:
                        clean_sent = enforce_jarvis_plain_text(clean_end, max_sentences=1)
                        if clean_sent:
                            yield clean_sent
                    return

                # Anlamlı cümle sonu arama (. veya ? sonrası boşluk veya yeni satır, ondalık sayı hariç)
                match = re.search(r"(?<!\d)[.?](\s+|\n+)", current_text)
                if match:
                    end_pos = match.end()
                    raw_sent = current_text[:end_pos].strip()
                    if len(raw_sent) > 2:
                        clean_sent = enforce_jarvis_plain_text(raw_sent, max_sentences=1)
                        if clean_sent:
                            yield clean_sent
                        emitted_idx += end_pos

        # Akış bittiğinde tamponda kalan metin varsa son cümle olarak gönder
        if inside_reply and emitted_idx < len(buffer):
            rem = buffer[emitted_idx:].strip()
            if format_json:
                rem = re.sub(r'["\n} ]+$', '', rem).strip()
            if rem and len(rem) > 2:
                clean_sent = enforce_jarvis_plain_text(rem, max_sentences=1)
                if clean_sent:
                    yield clean_sent

    def analyze_image(self, image_base64: str, mime_type: str = "image/png", prompt: str = "Bu görselde ne görüyorsun? Türkçe açıkla.") -> str:
        """
        Özellik 6 & 7 (Gemini Vision): Ekran görüntüsü veya kamera karesini
        Google Gemini multimodal API'sine göndererek Türkçe analiz alır.
        """
        if not self.is_configured():
            load_dotenv(BASE_DIR / ".env", override=True)
            self.api_key = self.clean_api_key(os.getenv("GEMINI_API_KEY", ""))

        if not self.is_configured():
            return (
                "Görsel yakalandı efendim ancak görüntü analizi (Gemini Vision) için "
                "sağ üstteki Ayarlar menüsünden Gemini API anahtarınızı girmeniz gerekiyor."
            )

        payload = {
            "contents": [
                {
                    "role": "user",
                    "parts": [
                        {"text": f"Sen Jarvis'sin. Kullanıcıya doğal ve net bir Türkçe ile yanıt ver: {prompt}"},
                        {
                            "inline_data": {
                                "mime_type": mime_type,
                                "data": image_base64,
                            }
                        },
                    ],
                }
            ],
            "generationConfig": {
                "temperature": 0.25,
                "maxOutputTokens": 2048,
            },
        }

        active_model = self.RETIRED_MODEL_MAP.get(self.model, self.model)
        fallback_models = [active_model] + self.FALLBACK_MODELS
        tried = []
        for m in fallback_models:
            if m in tried:
                continue
            tried.append(m)
            try:
                status_code, body = self._call_gemini(m, payload, timeout_sec=28)
                if status_code == 200 and body:
                    return body.strip()
            except Exception:
                continue

        return "Görsel kaydedildi ancak bulut görsel analiz servisinden şu an yanıt alınamadı efendim."

    def generate_with_image(self, prompt: str, image_base64: str, mime_type: str = "image/png") -> str:
        """Görsel masaüstü ajanı ve diğer araçlar için analyze_image uyumluluk metodu."""
        return self.analyze_image(image_base64=image_base64, mime_type=mime_type, prompt=prompt)

    def analyze_audio(self, audio_bytes: bytes, mime_type: str = "audio/ogg", prompt: str = "Bu ses kaydında ne söyleniyor? Sadece söylenen metni Türkçe olarak yazıya dök, ek yorum yapma.") -> str:
        """
        Telegram veya mikrofondan gelen ses kayıtlarını Gemini multimodal API ile dinleyip metne çevirir.
        """
        if not self.is_configured():
            load_dotenv(BASE_DIR / ".env", override=True)
            self.api_key = self.clean_api_key(os.getenv("GEMINI_API_KEY", ""))

        if not self.is_configured() or not audio_bytes:
            return ""

        import base64
        b64_audio = base64.b64encode(audio_bytes).decode("ascii")

        payload = {
            "contents": [
                {
                    "role": "user",
                    "parts": [
                        {"text": prompt},
                        {
                            "inline_data": {
                                "mime_type": mime_type,
                                "data": b64_audio,
                            }
                        },
                    ],
                }
            ],
            "generationConfig": {
                "temperature": 0.1,
                "maxOutputTokens": 400,
            },
        }

        active_model = self.RETIRED_MODEL_MAP.get(self.model, self.model)
        fallback_models = [active_model] + self.FALLBACK_MODELS
        for m in fallback_models:
            try:
                status_code, body = self._call_gemini(m, payload)
                if status_code == 200 and body:
                    return body.strip()
            except Exception:
                continue
        return ""


# Geriye dönük uyumluluk için takma ad
HybridLLMClient = CloudLLMClient
GeminiClient = CloudLLMClient
