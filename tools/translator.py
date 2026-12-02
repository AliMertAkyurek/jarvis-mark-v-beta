"""
Ek Özellik 14: Anlık Sesli Tercüman (tools/translator.py)
Neden: "İngilizceye çevir: bugün hava çok güzel" dediğinde cümleyi çevirip hem ekrana yazar
hem de mümkünse hedef dilin yerel sesiyle telaffuz ettirir.

Çeviri kaynağı önceliği:
1. Gemini (API anahtarı tanımlıysa) -> en doğal çeviri
2. MyMemory ücretsiz çeviri API'si (anahtarsız yedek) -> Gemini kotası dolsa bile çalışır
"""

from typing import Dict, Tuple, Optional
import requests
from core.logger import logger

# Türkçe dil adı -> (ISO kodu, okunabilir ad)
LANGUAGE_MAP: Dict[str, Tuple[str, str]] = {
    "ingilizce": ("en", "İngilizce"),
    "almanca": ("de", "Almanca"),
    "fransızca": ("fr", "Fransızca"),
    "ispanyolca": ("es", "İspanyolca"),
    "italyanca": ("it", "İtalyanca"),
    "rusça": ("ru", "Rusça"),
    "arapça": ("ar", "Arapça"),
    "japonca": ("ja", "Japonca"),
    "çince": ("zh", "Çince"),
    "korece": ("ko", "Korece"),
    "portekizce": ("pt", "Portekizce"),
    "felemenkçe": ("nl", "Felemenkçe"),
    "hollandaca": ("nl", "Felemenkçe"),
    "yunanca": ("el", "Yunanca"),
    "farsça": ("fa", "Farsça"),
    "türkçe": ("tr", "Türkçe"),
}


class Translator:
    """Metni hedef dile çevirir; sonucu ve hedef dil kodunu döner."""

    def __init__(self, llm_client=None):
        self.llm = llm_client
        # Son çeviri, HUD'un hedef dilde seslendirebilmesi için saklanır
        self.last_translation: Optional[Dict[str, str]] = None

    @staticmethod
    def resolve_language(lang_hint: str) -> Tuple[str, str]:
        """'ingilizceye', 'almanca', 'en' gibi ifadeleri (kod, ad) çiftine çevirir."""
        low = (lang_hint or "").lower().strip()
        for key, value in LANGUAGE_MAP.items():
            # 'ingilizceye', 'ingilizce'ye' gibi Türkçe ekleri tolere et
            if low.startswith(key[:-1]) or low == value[0]:
                return value
        return ("en", "İngilizce")

    def _translate_with_llm(self, text: str, lang_name: str) -> str:
        if not self.llm or not self.llm.is_configured():
            return ""
        messages = [
            {
                "role": "system",
                "content": (
                    f"Sen profesyonel bir tercümansın. Kullanıcının metnini {lang_name} diline çevir. "
                    "Sadece çeviriyi yaz; açıklama, tırnak veya ek metin ekleme."
                ),
            },
            {"role": "user", "content": text},
        ]
        result = (self.llm.chat(messages, format_json=False) or "").strip()
        if result.startswith("HATA:"):
            logger.warning({"reason": result[:120]}, "LLM translation failed, falling back")
            return ""
        return result.strip('"').strip()

    @staticmethod
    def _translate_with_mymemory(text: str, lang_code: str) -> str:
        try:
            resp = requests.get(
                "https://api.mymemory.translated.net/get",
                params={"q": text[:480], "langpair": f"tr|{lang_code}"},
                timeout=8,
            )
            if resp.status_code == 200:
                return (resp.json().get("responseData", {}).get("translatedText") or "").strip()
            logger.warning({"status_code": resp.status_code}, "MyMemory translation http error")
        except Exception as e:
            logger.error({"error": str(e)}, "MyMemory translation request failed")
        return ""

    def translate(self, text: str, target_lang: str = "ingilizce", llm_client=None) -> str:
        if llm_client:
            self.llm = llm_client
        clean_text = (text or "").strip(" :\"'")
        if not clean_text:
            return "Çevrilecek metni belirtmediniz efendim. Örnek: 'İngilizceye çevir: günaydın'."

        lang_code, lang_name = self.resolve_language(target_lang)
        translated = self._translate_with_llm(clean_text, lang_name) or \
            self._translate_with_mymemory(clean_text, lang_code)

        if not translated:
            self.last_translation = None
            return "Çeviri servisine şu an ulaşılamadı efendim. İnternet bağlantınızı kontrol edin."

        self.last_translation = {"text": translated, "lang": lang_code}
        logger.info({"target_lang": lang_code, "chars": len(clean_text)}, "Text translated")
        return f"{lang_name} çevirisi efendim: {translated}"
