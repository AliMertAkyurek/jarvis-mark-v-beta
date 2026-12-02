"""
Ek Özellik 8: Sesli Not Defteri ve Günlük (tools/journal_manager.py)
Neden: Kullanıcının "Not al: yarın sunum revize edilecek" diyerek tarih/saat damgalı
notlar kaydetmesini, bunları aramasını ve Markdown dosyası olarak dışa aktarmasını sağlar.
Not: Uzun süreli hafızadan (Özellik 16) farkı; hafıza kullanıcı hakkındaki kalıcı bilgileri
LLM bağlamına ekler, not defteri ise günlük/geçici notları kronolojik olarak tutar.
"""

import datetime
from typing import List, Dict, Any, Optional
from core.logger import logger
from tools.json_store import JsonStore, DATA_DIR

EXPORT_DIR = DATA_DIR / "exports"


class JournalManager:
    """Tarih damgalı notları kaydeder, listeler, arar ve dışa aktarır."""

    def __init__(self):
        self.store = JsonStore("journal_notes.json", list)

    def add_note(self, text: str, tags: Optional[List[str]] = None) -> str:
        clean_text = (text or "").strip(" :.-")
        if len(clean_text) < 2:
            return "Not içeriği boş görünüyor efendim. Örnek: 'Not al: yarın sunum revize edilecek'."

        notes: List[Dict[str, Any]] = self.store.load()
        now = datetime.datetime.now()
        next_id = (max((n.get("id", 0) for n in notes), default=0)) + 1
        record: Dict[str, Any] = {
            "id": next_id,
            "text": clean_text,
            "date": now.strftime("%Y-%m-%d"),
            "time": now.strftime("%H:%M"),
        }
        if tags:
            record["tags"] = tags
        notes.append(record)
        self.store.save(notes)
        logger.info({"note_id": next_id}, "Journal note saved")
        return f"Notunuz kaydedildi efendim (#{next_id}, {now.strftime('%H:%M')}): '{clean_text}'."

    def list_notes(self, date_filter: Any = "hepsi", limit: int = 10) -> str:
        if isinstance(date_filter, int):
            limit = date_filter
            date_filter = "hepsi"
        notes: List[Dict[str, Any]] = self.store.load()
        if not notes:
            return "Not defterinizde henüz kayıtlı not bulunmuyor efendim."

        flt = str(date_filter or "hepsi").lower().strip()
        today = datetime.date.today()
        if flt in ("bugün", "bugun"):
            target = today.isoformat()
            selected = [n for n in notes if n.get("date") == target]
            label = "Bugünkü"
        elif flt in ("dün", "dun"):
            target = (today - datetime.timedelta(days=1)).isoformat()
            selected = [n for n in notes if n.get("date") == target]
            label = "Dünkü"
        else:
            selected = notes
            label = "Son"

        if not selected:
            return f"{label} tarihe ait not bulunamadı efendim."

        recent = selected[-limit:]
        lines = [f"#{n['id']} [{n['date']} {n['time']}] {n['text']}" for n in recent]
        return f"{label} {len(recent)} notunuz efendim: " + "; ".join(lines) + "."

    def search_notes(self, query: str) -> str:
        q = (query or "").strip().lower()
        if not q:
            return "Aranacak kelimeyi belirtmediniz efendim."
        matches = [n for n in self.store.load() if q in n.get("text", "").lower()]
        if not matches:
            return f"Notlarınızda '{query}' geçen bir kayıt bulunamadı efendim."
        lines = [f"#{n['id']} [{n['date']}] {n['text']}" for n in matches[-8:]]
        return f"'{query}' geçen {len(matches)} not bulundu efendim: " + "; ".join(lines) + "."

    def delete_note(self, note_id: Any) -> str:
        notes = self.store.load()
        try:
            target_id = int(str(note_id).strip().lstrip("#"))
        except ValueError:
            return "Silinecek notun numarasını belirtmelisiniz efendim (örn: '3 numaralı notu sil')."
        kept = [n for n in notes if n.get("id") != target_id]
        if len(kept) == len(notes):
            return f"#{target_id} numaralı not bulunamadı efendim."
        self.store.save(kept)
        logger.info({"note_id": target_id}, "Journal note deleted")
        return f"#{target_id} numaralı not silindi efendim."

    def export_markdown(self) -> str:
        """Tüm notları güne göre gruplayarak data/exports/notlar_YYYYMMDD.md dosyasına yazar."""
        notes = self.store.load()
        if not notes:
            return "Dışa aktarılacak not bulunmuyor efendim."

        EXPORT_DIR.mkdir(parents=True, exist_ok=True)
        out_path = EXPORT_DIR / f"notlar_{datetime.date.today().strftime('%Y%m%d')}.md"

        grouped: Dict[str, List[Dict[str, Any]]] = {}
        for n in notes:
            grouped.setdefault(n.get("date", "?"), []).append(n)

        lines = ["# Jarvis Not Defteri", ""]
        for day in sorted(grouped.keys()):
            lines.append(f"## {day}")
            for n in grouped[day]:
                lines.append(f"- **{n.get('time', '')}** {n.get('text', '')}")
            lines.append("")
        out_path.write_text("\n".join(lines), encoding="utf-8")
        logger.info({"file": str(out_path), "count": len(notes)}, "Journal exported to markdown")
        return f"{len(notes)} not Markdown olarak dışa aktarıldı efendim: {out_path}"
