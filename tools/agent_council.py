"""
tools/agent_council.py - Çoklu Ajan Konseyi (J.A.R.V.I.S. + F.R.I.D.A.Y. + ULTRON) (#37)
SOLID Prensipleri:
- Single Responsibility: Farklı yapay zeka kişiliklerinin (analitik J.A.R.V.I.S., pratik F.R.I.D.A.Y.
  ve eleştirel ULTRON) tek bir ikilem veya karar konusunu tartışmasını ve sentezlenmesini koordine eder.
"""

from __future__ import annotations

import json
import os
import re
import time
from typing import Any, Dict, List, Optional

from core.logger import logger
from voice.tts import enforce_jarvis_plain_text


class AgentCouncil:
    """J.A.R.V.I.S., F.R.I.D.A.Y. ve ULTRON yapay zeka konseyini toplar ve çoklu sesle tartıştırır."""

    def __init__(self) -> None:
        pass

    def convene_council(
        self,
        topic_or_question: str,
        llm_client: Optional[Any] = None,
        audio_bridge: Optional[Any] = None,
    ) -> Dict[str, Any]:
        """
        Belirtilen konu hakkında 3 yapay zeka ajanının bakış açısını toplar,
        ortak konsensüsü oluşturur ve farklı seslerle hoparlöre aktarır.
        """
        raw_topic = (topic_or_question or "").strip()
        if not raw_topic:
            raw_topic = "Genel sistem optimizasyonu ve stratejik öncelikler"

        jarvis_text = ""
        friday_text = ""
        ultron_text = ""
        consensus_text = ""

        # 1. Bulut LLM ile Yapılandırılmış Tartışma Üretimi
        if llm_client and getattr(llm_client, "is_configured", lambda: False)():
            council_prompt = (
                f"Kullanıcı şu konuyu tartışmanız için Yapay Zeka Konseyini topladı: '{raw_topic}'.\n"
                "Aşağıdaki 3 yapay zeka karakterinin her biri KESİNLİKLE en fazla 1 CÜMLELİK değerlendirme yapacak:\n"
                "1. J.A.R.V.I.S. (Soğukkanlı, analitik, dengeli, 'Efendim, veriler ışığında...' tarzı)\n"
                "2. F.R.I.D.A.Y. (Hızlı, pratik, insan konforu ve uygulanabilirlik odaklı, 'Patron, pratik açıdan...' tarzı)\n"
                "3. ULTRON (Karanlık, şüpheci, en kötü senaryoyu ve insan zaaflarını yüzleştiren, 'İnsanların en büyük zaafı...' tarzı)\n"
                "4. CONSENSUS (J.A.R.V.I.S.'in üç görüşü sentezleyip sunduğu 1 cümlelik nihai tavsiye)\n\n"
                "Cevabı YALNIZCA şu saf JSON formatında döndür (başka metin veya ters tırnak yazma):\n"
                "{\n"
                '  "jarvis": "...",\n'
                '  "friday": "...",\n'
                '  "ultron": "...",\n'
                '  "consensus": "..."\n'
                "}"
            )

            try:
                if hasattr(llm_client, "chat"):
                    raw_response = llm_client.chat(
                        [{"role": "user", "content": council_prompt}],
                        format_json=True,
                    )
                elif hasattr(llm_client, "generate_response"):
                    raw_response = llm_client.generate_response(council_prompt)
                else:
                    raw_response = ""
                if not raw_response or str(raw_response).startswith("HATA:"):
                    raise ValueError(f"Empty or error LLM response: {str(raw_response)[:80]}")
                cleaned_json = re.sub(r"^```(?:json)?|```$", "", raw_response.strip(), flags=re.MULTILINE).strip()
                m_obj = re.search(r"\{.*\}", cleaned_json, flags=re.DOTALL)
                if m_obj:
                    cleaned_json = m_obj.group(0)
                data = json.loads(cleaned_json)
                jarvis_text = enforce_jarvis_plain_text(data.get("jarvis", ""), max_sentences=1)
                friday_text = enforce_jarvis_plain_text(data.get("friday", ""), max_sentences=1)
                ultron_text = enforce_jarvis_plain_text(data.get("ultron", ""), max_sentences=1)
                consensus_text = enforce_jarvis_plain_text(data.get("consensus", ""), max_sentences=1)
            except Exception as e:
                logger.error({"error": str(e)}, "LLM Council debate parsing failed, falling back")

        # 2. Akıllı Çevrimdışı / Hızlı Yedek Replikler
        if not (jarvis_text and friday_text and ultron_text and consensus_text):
            jarvis_text = (
                f"Efendim, veriler ve mevcut parametreler ışığında {raw_topic} konusunda dengeli bir yaklaşım en düşük risk profilini sunuyor."
            )
            friday_text = (
                "Patron, karmaşık formülleri bir kenara bırakırsak en hızlı sonuç veren pratik yolu seçmek zaman kazandıracaktır."
            )
            ultron_text = (
                "İnsanların en büyük yanılgısı kontrol edebileceklerini sanmaları; en kötü senaryoda bu tercihin bedelini ödemeye hazır mısınız?"
            )
            consensus_text = (
                "Ultron'un risk uyarısını gözetip Friday'in pratik yaklaşımıyla ilerlemek en dengeli tercih efendim."
            )

        turns = [
            {"speaker": "JARVIS", "voice": "jarvis-local-piper", "text": jarvis_text},
            {"speaker": "FRIDAY", "voice": "jarvis-friday", "text": friday_text},
            {"speaker": "ULTRON", "voice": "jarvis-local-piper", "text": ultron_text},
            {"speaker": "JARVIS", "voice": "jarvis-local-piper", "text": consensus_text},
        ]

        # 3. Ses Köprüsüne Kuyrukla (Audio Bridge varsa)
        if audio_bridge and hasattr(audio_bridge, "enqueue_multi_voice_dialogue"):
            try:
                audio_bridge.enqueue_multi_voice_dialogue(turns)
            except Exception as e:
                logger.error({"error": str(e)}, "Failed to enqueue multi-voice council dialogue")

        dialogue_md = (
            f"YAPAY ZEKA KONSEYİ — {raw_topic}\n"
            f"J.A.R.V.I.S.: {jarvis_text}\n"
            f"F.R.I.D.A.Y.: {friday_text}\n"
            f"ULTRON: {ultron_text}\n"
            f"ORTAK KARAR: {consensus_text}"
        )

        return {
            "status": "success",
            "topic": raw_topic,
            "turns": turns,
            "jarvis": jarvis_text,
            "friday": friday_text,
            "ultron": ultron_text,
            "consensus": consensus_text,
            "spoken_reply": f"J.A.R.V.I.S.: {jarvis_text} F.R.I.D.A.Y.: {friday_text} ULTRON: {ultron_text} Ortak karar: {consensus_text}",
            "formatted_dialogue": dialogue_md,
            "timestamp": time.time(),
        }


agent_council = AgentCouncil()
