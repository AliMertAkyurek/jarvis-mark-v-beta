"""
J.A.R.V.I.S. // Yabancı Dil Telaffuz & Konuşma Koçu (tools/pronunciation_coach.py)
Özellik #14: Kullanıcının İngilizce veya yabancı dildeki cümlesini gramer, vurgu
ve Türkçe okunuş/telaffuz ipuçlarıyla analiz eder.
"""

import os
import re
from typing import Any, Dict, List
from core.logger import logger

_PHONETIC_HINTS: Dict[str, str] = {
    "through": "/θruː/ — dil ucunu dişlere hafif değdirerek peltek 't' ile 'tru' (ğ okunmaz)",
    "thought": "/θɔːt/ — peltek 't' + uzun 'o' sesiyle 'toot'",
    "though": "/ðoʊ/ — yumuşak peltek 'd' ile 'doğv' gibi, sonu kısa",
    "comfortable": "/ˈkʌmftərbəl/ — dört hece değil, 'KAMF-tır-bıl' şeklinde okunur",
    "wednesday": "/ˈwenzdeɪ/ — ortadaki 'd' düşer, 'VENZ-dey' okunur",
    "schedule": "/ˈskedʒuːl/ — Amerikan: 'SKEC-uıl', İngiliz: 'ŞEC-yuıl'",
    "entrepreneur": "/ˌɒntrəprəˈnɜːr/ — 'ontrıpırnör' vurgusu sondadır",
    "necessary": "/ˈnesəseri/ — vurgu ilk hecede: 'NES-ı-seri'",
    "architecture": "/ˈɑːrkɪtektʃər/ — 'ch' sesi 'k' olarak: 'AR-ki-tek-çır'",
    "colonel": "/ˈkɜːrnəl/ — 'l' düşer ve 'KÖR-nıl' şeklinde okunur",
    "world": "/wɜːrld/ — dudakları yuvarlayıp 'vörld' (w sert v değildir)",
    "focus": "/ˈfoʊkəs/ — 'FOW-kıs'",
}


class PronunciationCoach:
    """Yabancı dil cümlelerini telaffuz, vurgu ve doğallık açısından değerlendirir."""

    def analyze_phrase(self, phrase: str, llm_client: Any = None) -> str:
        """Verilen cümleyi telaffuz ve gramer açısından analiz edip Türkçe rehberlik döner."""
        clean = str(phrase or "").strip(" :-\"'")
        if not clean:
            return (
                "Telaffuz koçu için kontrol etmemi istediğiniz yabancı cümleyi yazabilir veya "
                "söyleyebilirsiniz efendim (örnek: 'telaffuzumu kontrol et: I thought it was comfortable')."
            )

        words = re.findall(r"[A-Za-z']+", clean.lower())
        matched_hints: List[str] = [
            f"• **{w}**: {_PHONETIC_HINTS[w]}" for w in dict.fromkeys(words) if w in _PHONETIC_HINTS
        ]

        if os.environ.get("JARVIS_TEST_MODE") != "1" and llm_client and getattr(llm_client, "is_configured", lambda: False)():
            try:
                prompt = (
                    "Sen bir İngilizce/yabancı dil telaffuz ve konuşma koçusun. "
                    "Kullanıcının şu cümlesini incele ve KISA, pratik Türkçe yanıt ver:\n"
                    f"Cümle: \"{clean}\"\n"
                    "1) Gramer veya doğal ifade düzeltmesi gerekiyorsa belirt (iyiyse onayla).\n"
                    "2) Telaffuzu zor 2-3 kelimenin Türkçe anlaşılır vurgu/okunuş ipucunu yaz.\n"
                    "3) Kısa bir akıcılık puanı (ör. 88/100) ver."
                )
                reply = llm_client.chat(prompt)
                if reply and str(reply).strip():
                    logger.info({"chars": len(clean)}, "Pronunciation analyzed via LLM")
                    return str(reply).strip()
            except Exception as err:
                logger.warning({"error": str(err)}, "LLM pronunciation coach fallback")

        logger.info({"words": len(words), "hints": len(matched_hints)}, "Pronunciation analyzed offline")
        notes: List[str] = []
        if re.search(r"\bi\s+am\s+agree\b", clean.lower()):
            notes.append("Gramer Notu: 'I am agree' yerine doğrudan 'I agree' kullanılmalıdır.")
        if re.search(r"\bmore\s+better\b", clean.lower()):
            notes.append("Gramer Notu: 'more better' yerine sadece 'much better' kullanın.")

        parts = [f"Telaffuz Koçu Analizi (\"{clean}\"):"]
        if notes:
            parts.extend(notes)
        else:
            parts.append("• Cümle yapısı genel olarak anlaşılır ve doğru görünüyor.")
        if matched_hints:
            parts.append("• Kritik Telaffuz İpuçları:")
            parts.extend(matched_hints[:4])
        else:
            parts.append("• Akıcılık İpucu: Kelime sonlarındaki ünsüzleri yutmadan, içerik kelimelerine (fiil ve isimlere) hafif vurgu vererek okuyun.")
        return "\n".join(parts)


pronunciation_coach = PronunciationCoach()
