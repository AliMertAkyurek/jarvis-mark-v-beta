"""
Akıllı Karar Verici & Kura / Çark Asistanı (tools/decision_maker.py)
SOLID Prensipleri:
- Single Responsibility: Kullanıcının seçenekler arasında seçim yapmasına, kura çekmesine
  ve iki seçenek arasında mantıksal artı/eksi analizi yapmasına odaklanır.
- Open/Closed: Yeni analiz kriterleri veya karar şablonları eklenebilir.

Neden:
- Kullanıcının "karar ver: pizza mı köfte mi?", "yazı tura at", "seçeneklerden birini seç: A, B, C"
  gibi gündelik veya analitik karar sorularını hızlı ve eğlenceli şekilde yanıtlar.
"""

import random
from typing import List, Dict, Any, Optional
from core.logger import logger


class DecisionMaker:
    """Kullanıcının karar vermesine yardımcı olan, kura çeken ve artı/eksi analizi yapan sınıf."""

    def __init__(self):
        pass

    def flip_coin(self) -> Dict[str, Any]:
        """Adil bir yazı-tura atışı yapar."""
        outcome = random.choice(["Yazı", "Tura"])
        msg = f"Parayı havaya attım efendim... Sonuç: **{outcome}**!"
        logger.info({"outcome": outcome}, "Coin flipped")
        return {
            "success": True,
            "type": "coin_flip",
            "result": outcome,
            "message": msg,
        }

    def pick_random_option(self, options: List[str]) -> Dict[str, Any]:
        """Verilen seçenek listesinden rastgele ve adil bir kura çeker."""
        clean_opts = [opt.strip() for opt in options if opt and opt.strip()]
        if not clean_opts:
            return {
                "success": False,
                "message": "Efendim, seçim yapabilmem için en az bir seçenek belirtmelisiniz.",
            }

        if len(clean_opts) == 1:
            return {
                "success": True,
                "type": "pick_option",
                "choice": clean_opts[0],
                "message": f"Efendim, sadece tek bir seçenek var: **{clean_opts[0]}**.",
            }

        chosen = random.choice(clean_opts)
        msg = f"Seçenekler arasından kurayı çektim efendim. Kazanan: **{chosen}**!"
        logger.info({"options": clean_opts, "chosen": chosen}, "Option picked")
        return {
            "success": True,
            "type": "pick_option",
            "options": clean_opts,
            "choice": chosen,
            "message": msg,
        }

    def pick_random_number(self, min_val: int = 1, max_val: int = 100) -> Dict[str, Any]:
        """Belirtilen aralıkta rastgele bir tam sayı seçer."""
        if min_val > max_val:
            min_val, max_val = max_val, min_val

        val = random.randint(min_val, max_val)
        msg = f"{min_val} ile {max_val} arasında seçtiğim rastgele sayı: **{val}**."
        return {
            "success": True,
            "type": "random_number",
            "min": min_val,
            "max": max_val,
            "value": val,
            "message": msg,
        }

    def analyze_decision(
        self,
        option_a: str,
        option_b: str,
        context: str = "",
        llm_client: Optional[Any] = None,
    ) -> Dict[str, Any]:
        """İki seçenek arasında artı/eksi analizi yaparak mantıksal bir öneri sunar."""
        opt_a = option_a.strip()
        opt_b = option_b.strip()

        if not opt_a or not opt_b:
            return {
                "success": False,
                "message": "Efendim, analiz yapabilmem için karşılaştırılacak iki seçenek belirtmelisiniz.",
            }

        # Eğer LLM istemcisi aktifse zeki ve bağlamsal analiz yap
        if llm_client and hasattr(llm_client, "is_configured") and llm_client.is_configured():
            prompt = (
                f"Kullanıcı iki seçenek arasında kararsız kaldı ve senden objektif, kısa ve "
                f"mantıklı bir karar analizi istiyor.\n\n"
                f"Seçenek 1: {opt_a}\n"
                f"Seçenek 2: {opt_b}\n"
                f"Ek Bağlam/Durum: {context if context else 'Belirtilmedi'}\n\n"
                f"Lütfen şu formatta yanıt ver:\n"
                f"1. **{opt_a}**: Avantajı ve olası dezavantajı (1-2 cümle)\n"
                f"2. **{opt_b}**: Avantajı ve olası dezavantajı (1-2 cümle)\n"
                f"3. **Tavsiyem**: Hangisinin hangi koşulda daha mantıklı olduğu net bir öneri (1 cümle)."
            )
            try:
                res = llm_client.chat(prompt)
                reply = res.get("reply", "")
                if reply and not reply.startswith("HATA:"):
                    return {
                        "success": True,
                        "type": "decision_analysis",
                        "option_a": opt_a,
                        "option_b": opt_b,
                        "message": reply,
                    }
            except Exception as e:
                logger.warning({"error": str(e)}, "LLM decision analysis failed, falling back to rule-based")

        # Kural bazlı yedek analiz
        lines = [
            f"Efendim, **{opt_a}** ile **{opt_b}** arasındaki değerlendirmem şu şekildedir:",
            f"• **{opt_a}**: Hızlı sonuç veya alışılmış konfor sunabilir.",
            f"• **{opt_b}**: Uzun vadeli fayda veya yeni bir deneyim sağlayabilir.",
            f"Tavsiyem: Eğer aciliyet veya pratiklik ön plandaysa **{opt_a}**, daha dengeli veya uzun soluklu bir tercih istiyorsanız **{opt_b}** seçeneğini öneririm.",
        ]
        return {
            "success": True,
            "type": "decision_analysis",
            "option_a": opt_a,
            "option_b": opt_b,
            "message": "\n".join(lines),
        }


decision_maker = DecisionMaker()
