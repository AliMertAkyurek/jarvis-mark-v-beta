"""
Hızlı Karalama Bandı & Yapışkan Not Yöneticisi (tools/scratchpad_manager.py)
SOLID Prensipleri:
- Single Responsibility: Geçici hızlı karalama notlarını, yapışkan not alanını ve panoya
  kopyalanabilir anlık hatırlatmaları yönetir.
- Dependency Inversion: JsonStore kalıcılık altyapısını kullanır.

Neden:
- Kullanıcının "Geçici nota yaz: Yarın Ahmet'i ara", "Karalama notlarımı oku",
  "Karalama notlarını temizle" komutlarını yönetir ve HUD arayüzünde canlı yapışkan not sunar.
"""

import datetime
from typing import List, Dict, Any
from core.logger import logger
from tools.json_store import JsonStore


def _default_scratchpad() -> List[Dict[str, Any]]:
    return []


class ScratchpadManager:
    """Hızlı karalama ve geçici yapışkan notları yöneten sınıf."""

    def __init__(self, store: Optional[JsonStore] = None):
        self.store = store or JsonStore("scratchpad.json", _default_scratchpad)

    def add_note(self, text: str) -> Dict[str, Any]:
        """Karalama bandına yeni bir geçici not ekler."""
        content = text.strip()
        if not content:
            return {"success": False, "message": "Efendim, not metni boş olamaz."}

        notes = self.store.load()
        now_str = datetime.datetime.now().strftime("%d.%m %H:%M")
        new_id = (max([n.get("id", 0) for n in notes], default=0) + 1) if notes else 1

        entry = {
            "id": new_id,
            "text": content,
            "created_at": now_str,
            "pinned": False,
        }
        notes.insert(0, entry)  # En yeni not en üstte
        self.store.save(notes)
        logger.info({"id": new_id, "text": content[:30]}, "Scratchpad note added")

        return {
            "success": True,
            "id": new_id,
            "text": content,
            "note": entry,
            "message": f"Efendim, geçici karalama notunuza eklendi: '{content}'.",
        }

    def list_notes(self) -> List[Dict[str, Any]]:
        """Kayıtlı tüm karalama notlarını döner."""
        return self.store.load()

    def delete_note(self, note_id: int) -> Dict[str, Any]:
        """Belirtilen ID'li notu siler."""
        notes = self.store.load()
        initial_len = len(notes)
        notes = [n for n in notes if n.get("id") != note_id]

        if len(notes) == initial_len:
            return {"success": False, "message": f"Efendim, #{note_id} numaralı karalama notu bulunamadı."}

        self.store.save(notes)
        return {"success": True, "message": f"Efendim, #{note_id} numaralı karalama notu silindi."}

    def clear_all(self) -> Dict[str, Any]:
        """Tüm karalama notlarını temizler."""
        self.store.save([])
        return {"success": True, "message": "Efendim, tüm karalama ve yapışkan notlar temizlendi."}

    clear_notes = clear_all

    def get_summary_speech(self) -> str:
        """Kullanıcı 'karalama notlarımı oku' dediğinde seslendirilecek özet metin."""
        notes = self.store.load()
        if not notes:
            return "Efendim, karalama bandınızda kayıtlı herhangi bir not bulunmuyor."

        lines = [f"Efendim, karalama bandınızda toplam {len(notes)} adet not bulunuyor:"]
        for idx, n in enumerate(notes[:5], 1):
            lines.append(f"{idx}. [{n.get('created_at', '')}] {n.get('text')}")

        if len(notes) > 5:
            lines.append(f"*(ve {len(notes) - 5} not daha)*")

        return "\n".join(lines)


scratchpad_manager = ScratchpadManager()
