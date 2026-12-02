"""
Özellik 16: Uzun Süreli Kişisel Hafıza (Memory Manager - tools/memory_manager.py)
Neden: Kullanıcının tercihlerini, adını, projelerini ve özel notlarını
oturumlar arasında unutmamak ve LLM bağlamına otomatik enjekte etmek için.
"""

import json
import datetime
import re
from pathlib import Path
from typing import List, Dict, Any, Tuple, Optional
from core.logger import logger
from tools.json_store import get_data_file_path

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"
DATA_DIR.mkdir(parents=True, exist_ok=True)


def _get_memory_file() -> Path:
    return get_data_file_path("memory.json")


class MemoryManager:
    """
    Kullanıcıya ait uzun süreli seçici bilgileri JSON tabanlı hafıza deposunda saklar,
    çakışmaları günceller ve hassas güvenlik verilerini (parola, API key) kesinlikle reddeder.
    """

    SENSITIVE_PATTERNS = [
        r"\b(?:api[_\-\s]?key\w*|secret\w*|token\w*|password\w*|parola\w*|şifre\w*|sifre\w*)\b",
        r"\b(?:kredi\s*kart\w*|banka\s*kart\w*|kart\s*şifre\w*|cvv|iban\w*|hesap\s*no\w*)\b",
        r"\b(?:private[_\-\s]?key|gizli\s*anahtar\w*)\b",
    ]

    def __init__(self):
        mem_file = _get_memory_file()
        if not mem_file.exists():
            mem_file.write_text("[]", encoding="utf-8")

    @classmethod
    def is_sensitive(cls, text: str) -> bool:
        """Parola, anahtar veya kart gibi hassas bilgileri tespit eder."""
        low = text.lower()
        return any(re.search(pat, low) for pat in cls.SENSITIVE_PATTERNS)

    @classmethod
    def detect_topic_and_category(cls, fact: str, default_cat: str = "kişisel") -> Tuple[str, str]:
        """Metinden hafıza konusu (topic) ve kategorisini belirler."""
        low = fact.lower()
        
        # 1. İsim / Hitap
        if any(k in low for k in ["adım ", "benim adım", "bana ", " adım:"]):
            return "isim", "kişisel"
            
        # 2. Şehir / Konum
        if any(k in low for k in ["yaşıyorum", "şehirde", "şehrim", "ikamet", "ilinde", "ilçesinde", "yurtta kalıyorum"]):
            return "konum", "kişisel"
            
        # 3. Meslek / Okul
        if any(k in low for k in ["öğrenciyim", "mühendisiyim", "mesleğim", "üniversite", "bölümüm", "okuyorum", "çalışıyorum"]):
            return "meslek", "kişisel"
            
        # 4. Tercihler
        if any(k in low for k in ["tercih ederim", "kısa cevap", "uzun anlat", "hitap et", "bana efendim"]):
            return "tercih", "tercih"
            
        # 5. Finans / Kripto
        if any(k in low for k in ["sui", "pepe", "btc", "eth", "kripto", "yatırım", "borsa", "altın", "gümüş"]):
            return "finans", "finans"
            
        # 6. Hedefler / Sınavlar
        if any(k in low for k in ["hedefim", "sınavım", "finalim", "vize", "projem", "tarihim"]):
            return "hedef", "hedef"

        return "genel", default_cat or "kişisel"

    def _load_memories(self) -> List[Dict[str, Any]]:
        mem_file = _get_memory_file()
        try:
            if not mem_file.exists():
                return []
            return json.loads(mem_file.read_text(encoding="utf-8"))
        except Exception:
            return []

    def _save_memories(self, memories: List[Dict[str, Any]]) -> None:
        mem_file = _get_memory_file()
        mem_file.write_text(json.dumps(memories, ensure_ascii=False, indent=2), encoding="utf-8")

    def remember(self, fact: str, category: str = "kişisel") -> str:
        """
        Yeni bir bilgiyi seçici hafızaya kaydeder veya eski konuyu günceller.
        Hassas veriler (şifre, kart vb.) kesinlikle reddedilir.
        """
        clean_fact = fact.strip()
        if not clean_fact:
            return "Hafızaya kaydedilecek bilgi boş efendim."

        # Güvenlik Kalkanı: Parola, API key veya kart bilgisi kaydetmeyi reddet
        if self.is_sensitive(clean_fact):
            return "Güvenlik Engeli: Şifreler, API anahtarları veya kart bilgileri gibi hassas veriler güvenlik politikamız gereği hafızaya kaydedilemez efendim."

        topic, auto_cat = self.detect_topic_and_category(clean_fact, category)
        chosen_cat = category if category != "kişisel" else auto_cat

        memories = self._load_memories()

        # 1. Birebir aynı bilgi varsa tekrar ekleme (DRY)
        for existing in memories:
            if existing.get("fact", "").lower() == clean_fact.lower():
                return f"Bu bilgi zaten hafızamda kayıtlı efendim: '{clean_fact}'"

        now_str = datetime.datetime.now().strftime("%Y-%m-%d %H:%M")

        # 2. Belirli bir tekil konuysa (örn: isim veya konum) eski çelişkili kaydı güncelle
        if topic in ["isim", "konum", "meslek", "tercih"]:
            for existing in memories:
                if existing.get("topic") == topic:
                    old_fact = existing.get("fact", "")
                    existing["fact"] = clean_fact
                    existing["category"] = chosen_cat
                    existing["updated_at"] = now_str
                    self._save_memories(memories)
                    logger.info({"topic": topic, "updated_fact": clean_fact}, "Personal memory updated")
                    return f"Hafızamdaki bilginizi güncelledim efendim: '{clean_fact}'."

        # 3. Yeni kayıt olarak ekle
        new_entry = {
            "id": len(memories) + 1,
            "fact": clean_fact,
            "category": chosen_cat,
            "topic": topic,
            "saved_at": now_str,
        }
        memories.append(new_entry)
        self._save_memories(memories)

        logger.info({"memory_id": new_entry["id"], "category": new_entry["category"], "topic": topic}, "Personal memory saved")
        return f"Hafızama kaydettim efendim: '{clean_fact}'. Bundan sonraki konuşmalarımızda bunu hatırlayacağım."

    def recall(self, query: str = "") -> str:
        """
        Hafızadaki bilgileri sorgular veya tümünü özetler.
        """
        memories = self._load_memories()
        if not memories:
            return "Uzun süreli hafızamda henüz kayıtlı bir kişisel not bulunmuyor efendim."

        clean_q = query.strip().lower()
        if clean_q:
            matches = [
                m for m in memories
                if clean_q in m.get("fact", "").lower()
                or clean_q in m.get("category", "").lower()
                or clean_q in m.get("topic", "").lower()
            ]
        else:
            matches = memories

        if not matches:
            return f"Hafızamda '{query}' ile ilgili bir kayıt bulamadım efendim."

        facts_list = [f"• {m['fact']}" for m in matches[-12:]]
        return "Sizin hakkınızda hatırladığım bilgiler efendim:\n" + "\n".join(facts_list)

    def forget(self, query_or_id: str) -> str:
        """
        Belirtilen konuyu veya id'yi hafızadan siler.
        """
        memories = self._load_memories()
        q = str(query_or_id).strip().lower()
        kept = []
        removed = []

        for m in memories:
            if str(m.get("id")) == q or q in m.get("fact", "").lower() or q in m.get("topic", "").lower():
                removed.append(m.get("fact", ""))
            else:
                kept.append(m)

        if not removed:
            return f"Hafızada '{query_or_id}' ile eşleşen bir kayıt bulunamadı efendim."

        self._save_memories(kept)
        logger.info({"removed_count": len(removed)}, "Personal memory forgotten")
        return f"Hafızamdan şu kayıt silindi efendim: {', '.join(removed)}."

    def clear_all(self) -> str:
        """Tüm kişisel hafızayı sıfırlar."""
        self._save_memories([])
        return "Tüm kişisel hafıza kayıtları temizlendi efendim."

    def get_all_memories(self) -> List[Dict[str, Any]]:
        """Tüm kayıtlı hafıza nesnelerini döner."""
        return self._load_memories()

    def get_context_summary(self) -> str:
        """
        LLM sistem istemine (prompt) eklenecek kısa hafıza özetini üretir.
        """
        memories = self._load_memories()
        if not memories:
            return ""
        recent_facts = [f"- [{m.get('category', 'kişisel').upper()}] {m['fact']}" for m in memories[-15:]]
        return "\nKULLANICI HAKKINDA HATIRLADIĞIN KİŞİSEL BİLGİLER VE TERCİHLER:\n" + "\n".join(recent_facts)
