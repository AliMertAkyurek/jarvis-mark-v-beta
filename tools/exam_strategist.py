"""
tools/exam_strategist.py - Sınav Geri Sayım & Otomatik Çalışma Stratejisti (#28)
SOLID Prensipleri:
- Single Responsibility: Sınav takvimi, kalan gün hesaplama, konu bazlı hazırlık yüzdesi
  ve sınava kalan süreye göre günlük Pomodoro çalışma stratejisi üretimini yönetir.
- Open/Closed: Yeni sınav zorluk dereceleri veya çalışma algoritmaları eklenebilir.
"""

from __future__ import annotations

import datetime
import re
import time
from typing import Any, Dict, List, Optional, Tuple, Union

from core.logger import logger
from tools.json_store import JsonStore
from voice.tts import enforce_jarvis_plain_text


class ExamStrategist:
    """Akademik sınavları takip eder ve sınava kalan süreye göre günlük çalışma planı üretir."""

    TURKISH_MONTHS = {
        "ocak": 1,
        "şubat": 2,
        "subat": 2,
        "mart": 3,
        "nisan": 4,
        "mayıs": 5,
        "mayis": 5,
        "haziran": 6,
        "temmuz": 7,
        "ağustos": 8,
        "agustos": 8,
        "eylül": 9,
        "eylul": 9,
        "ekim": 10,
        "kasım": 11,
        "kasim": 11,
        "aralık": 12,
        "aralik": 12,
    }

    def __init__(self) -> None:
        self.store = JsonStore("exams_schedule.json", list)

    def parse_natural_date(self, date_str: str) -> Optional[datetime.date]:
        """
        Doğal Türkçe tarih ifadelerini ("10 gün sonra", "yarın", "25 kasım", "2026-11-25")
        datetime.date nesnesine çevirir.
        """
        if not date_str:
            return None

        today = datetime.date.today()
        text = date_str.lower().strip()

        if text in ("bugün", "bugun"):
            return today
        if text in ("yarın", "yarin"):
            return today + datetime.timedelta(days=1)
        if text in ("öbür gün", "obur gun"):
            return today + datetime.timedelta(days=2)

        # "X gün sonra"
        days_after_match = re.search(r"(\d+)\s+gün\s+sonra", text)
        if days_after_match:
            days = int(days_after_match.group(1))
            return today + datetime.timedelta(days=days)

        # "X hafta sonra"
        weeks_after_match = re.search(r"(\d+)\s+hafta\s+sonra", text)
        if weeks_after_match:
            weeks = int(weeks_after_match.group(1))
            return today + datetime.timedelta(days=weeks * 7)

        # ISO formatı YYYY-MM-DD
        iso_match = re.search(r"(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})", text)
        if iso_match:
            try:
                y = int(iso_match.group(1))
                m = int(iso_match.group(2))
                d = int(iso_match.group(3))
                candidate = datetime.date(y, m, d)
                if candidate < today:
                    candidate = datetime.date(today.year, m, d)
                    if candidate < today:
                        candidate = datetime.date(today.year + 1, m, d)
                return candidate
            except ValueError:
                pass

        # DD.MM.YYYY veya DD/MM/YYYY
        dmy_match = re.search(r"(\d{1,2})[-/.](\d{1,2})[-/.](\d{4})", text)
        if dmy_match:
            try:
                d = int(dmy_match.group(1))
                m = int(dmy_match.group(2))
                y = int(dmy_match.group(3))
                candidate = datetime.date(y, m, d)
                if candidate < today:
                    candidate = datetime.date(today.year, m, d)
                    if candidate < today:
                        candidate = datetime.date(today.year + 1, m, d)
                return candidate
            except ValueError:
                pass

        # "25 kasım", "10 aralık 2026"
        month_names_pattern = "|".join(self.TURKISH_MONTHS.keys())
        word_date_match = re.search(rf"(\d{{1,2}})\s+({month_names_pattern})(?:\s+(\d{{4}}))?", text)
        if word_date_match:
            try:
                d = int(word_date_match.group(1))
                m_str = word_date_match.group(2)
                m = self.TURKISH_MONTHS.get(m_str, 1)
                y_str = word_date_match.group(3)
                y = int(y_str) if y_str else today.year
                # Eğer belirtilen ay ve gün bu yıl geçmişse bir sonraki yıla devret
                candidate = datetime.date(y, m, d)
                if not y_str and candidate < today:
                    candidate = datetime.date(y + 1, m, d)
                return candidate
            except ValueError:
                pass

        return None

    def _normalize_topics(self, topics_input: Union[List[str], str]) -> List[Dict[str, Any]]:
        """Konu başlıklarını liste halinde ayrıştırıp tamamlanma bayrağıyla nesneleştirir."""
        raw_list: List[str] = []
        if isinstance(topics_input, list):
            for item in topics_input:
                if isinstance(item, str):
                    raw_list.extend(re.split(r"[,;/\n]+", item))
                elif isinstance(item, dict) and "name" in item:
                    return topics_input
        elif isinstance(topics_input, str):
            clean = re.sub(r"\bve\b|\bile\b", ",", topics_input)
            raw_list = re.split(r"[,;/\n]+", clean)

        result: List[Dict[str, Any]] = []
        for t in raw_list:
            t_clean = t.strip()
            if t_clean:
                result.append({"name": t_clean, "completed": False})
        return result

    def add_exam(
        self,
        title: str,
        exam_date: str,
        topics: Union[List[str], str] = "",
        difficulty: str = "orta",
    ) -> Dict[str, Any]:
        """Yeni bir sınav veya teslim tarihi kaydeder."""
        parsed_date = self.parse_natural_date(exam_date)
        if not parsed_date:
            return {
                "status": "error",
                "message": f"Tarih anlaşılamadı: {exam_date}. Örn: '25 Kasım' veya '10 gün sonra'.",
                "spoken_reply": "Tarihi tam çözümleyemedim efendim. Lütfen gün ve ay olarak belirtin.",
            }

        today = datetime.date.today()
        if parsed_date < today:
            parsed_date = datetime.date(today.year, parsed_date.month, parsed_date.day)
            if parsed_date < today:
                parsed_date = datetime.date(today.year + 1, parsed_date.month, parsed_date.day)
        days_left = max(0, (parsed_date - today).days)

        normalized_topics = self._normalize_topics(topics)
        exams = self.store.load()

        # Aynı isimde sınav varsa güncelle, yoksa ekle
        exam_id = f"exam_{int(time.time() * 1000)}"
        existing_idx = next((i for i, ex in enumerate(exams) if ex.get("title", "").lower() == title.lower()), None)

        record = {
            "id": exams[existing_idx]["id"] if existing_idx is not None else exam_id,
            "title": title.strip(),
            "exam_date": parsed_date.isoformat(),
            "difficulty": difficulty.lower().strip() or "orta",
            "topics": normalized_topics,
            "created_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        }

        if existing_idx is not None:
            exams[existing_idx] = record
        else:
            exams.append(record)

        self.store.save(exams)

        topic_count = len(normalized_topics)
        spoken_reply = (
            f"{title} sınavı {parsed_date.strftime('%d.%m.%Y')} tarihine kaydedildi efendim. "
            f"Sınava {days_left} gün var ve {topic_count} konu başlığı tanımlandı."
        )

        return {
            "status": "success",
            "exam": record,
            "days_left": days_left,
            "spoken_reply": spoken_reply,
        }

    def add_exams_batch(self, raw_text: str) -> Dict[str, Any]:
        """
        Kullanıcının tek bir cümlede sıralı veya virgülle verdiği birden fazla sınavı
        (Örn: '25 kasım matematik, 28 kasım fizik ve 2 aralık kimya')
        ayrıştırıp sisteme topluca kaydeder.
        """
        if not raw_text or not raw_text.strip():
            return {
                "status": "error",
                "message": "Sınav metni boş.",
                "spoken_reply": "Kaydedilecek sınav ve tarih bilgisini belirtmediniz efendim.",
            }

        text = raw_text.strip()
        # Ön ekleri ve dolgu kelimeleri temizle
        cleaned = re.sub(
            r"^(?:lütfen\s+|bana\s+|sisteme\s+|yeni\s+|bir\s+|ajandama\s+|benim\s+)*"
            r"(?:sınav(?:larımı|ları|ım)?(?:\s+ekle|\s+kaydet|\s+yaz|\s+gir|\s*:\s*|\s+şunlar)?|"
            r"vize(?:lerimi|ler|m)?(?:\s+ekle|\s+kaydet|\s+yaz|\s+gir|\s*:\s*|\s+şunlar)?|"
            r"final(?:lerimi|ler|im)?(?:\s+ekle|\s+kaydet|\s+yaz|\s+gir|\s*:\s*|\s+şunlar)?|"
            r"teslim(?:lerimi|ler|im)?(?:\s+ekle|\s+kaydet|\s+yaz|\s+gir|\s*:\s*|\s+şunlar)?|"
            r"takvimim(?:\s*:\s*)?)",
            "",
            text,
            flags=re.IGNORECASE,
        ).strip(" :,-")

        date_regex = (
            r"(\d{1,2}\s+(?:ocak|şubat|subat|mart|nisan|mayıs|mayis|haziran|temmuz|ağustos|agustos|eylül|eylul|ekim|kasım|kasim|aralık|aralik)(?:\s+\d{4})?|"
            r"\d{1,2}[-./]\d{1,2}[-./]\d{2,4}|\d{4}[-./]\d{1,2}[-./]\d{1,2}|"
            r"\d+\s+gün\s+sonra|\d+\s+hafta\s+sonra|yarın|yarin|öbür gün|obur gun|bugün|bugun)"
        )

        candidates: List[Tuple[str, str, str]] = []  # (title, date_str, topics)

        # 1. Yöntem: Virgül, noktalı virgül, yeni satır veya "ve" / "ile" ile bölme
        chunks = [c.strip() for c in re.split(r"[,;\n\r]+|\b(?:ve|ile)\b", cleaned, flags=re.IGNORECASE) if c.strip()]
        chunks_with_dates = [c for c in chunks if re.search(date_regex, c, flags=re.IGNORECASE)]

        if len(chunks_with_dates) >= 2 or (len(chunks) == 1 and len(chunks_with_dates) == 1):
            for c in chunks:
                m = re.search(date_regex, c, flags=re.IGNORECASE)
                if not m:
                    continue
                d_str = m.group(1).strip()
                t_str = c[:m.start()] + " " + c[m.end():]
                topics = ""
                if "konu" in t_str.lower():
                    parts = re.split(r"konu(?:lar|ları)?(?:\s*[:=-]|\s+)?", t_str, flags=re.IGNORECASE)
                    topics = parts[1].strip() if len(parts) > 1 else ""
                    t_str = parts[0]
                t_clean = re.sub(r"\b(sınavı|sınavım|sınav|vizesi|vizem|vize|finali|finalim|final|teslimi|teslim|tarihi|günü|şu|benim|var|olacak|yapılacak)\b", "", t_str, flags=re.IGNORECASE)
                t_clean = re.sub(r"\s+", " ", t_clean).strip(" :,-")
                if not t_clean:
                    t_clean = t_str.strip(" :,-") or "Sınav"
                candidates.append((t_clean.capitalize(), d_str, topics))

        # 2. Yöntem: Eğer parçalama ile bulunamadıysa regex ile tarih aralıklarını tara
        if not candidates:
            date_matches = list(re.finditer(date_regex, cleaned, flags=re.IGNORECASE))
            if date_matches:
                pre_first = cleaned[:date_matches[0].start()].strip(" :,-")
                is_subject_first = len(pre_first) >= 2 and not any(k in pre_first.lower() for k in ("sınav", "ekle", "tarih"))

                if is_subject_first:
                    for i, dm in enumerate(date_matches):
                        d_str = dm.group(1).strip()
                        if i == 0:
                            t_raw = cleaned[:dm.start()]
                        else:
                            t_raw = cleaned[date_matches[i-1].end():dm.start()]
                        t_clean = re.sub(r"\b(sınavı|sınavım|sınav|vizesi|vizem|vize|finali|finalim|final|teslimi|teslim|ve|ile|şu|benim|var|olacak)\b", "", t_raw, flags=re.IGNORECASE).strip(" :,-")
                        candidates.append((t_clean.capitalize() or f"Sınav {i+1}", d_str, ""))
                else:
                    for i, dm in enumerate(date_matches):
                        d_str = dm.group(1).strip()
                        if i < len(date_matches) - 1:
                            t_raw = cleaned[dm.end():date_matches[i+1].start()]
                        else:
                            t_raw = cleaned[dm.end():]
                        t_clean = re.sub(r"\b(sınavı|sınavım|sınav|vizesi|vizem|vize|finali|finalim|final|teslimi|teslim|ve|ile|şu|benim|var|olacak)\b", "", t_raw, flags=re.IGNORECASE).strip(" :,-")
                        candidates.append((t_clean.capitalize() or f"Sınav {i+1}", d_str, ""))

        if not candidates:
            return self.add_exam(title="Akademik Sınav", exam_date=cleaned)

        results = []
        summaries = []
        for title, d_str, topics in candidates:
            res = self.add_exam(title=title, exam_date=d_str, topics=topics)
            if res.get("status") == "success":
                results.append(res)
                days = res.get("days_left", 0)
                summaries.append(f"{title} ({days} gün sonra)")

        if not results:
            return {
                "status": "error",
                "message": "Hiçbir sınav tarihi çözümlenemedi.",
                "spoken_reply": "Tarihleri tam çözümleyemedim efendim. Lütfen gün ve ay olarak belirtin.",
            }

        count = len(results)
        if count == 1:
            return results[0]

        summary_str = ", ".join(summaries[:-1]) + f" ve {summaries[-1]}" if count > 1 else summaries[0]
        spoken_reply = f"{count} adet sınav ajandanıza kaydedildi efendim: {summary_str}."

        return {
            "status": "success",
            "batch_count": count,
            "exams": results,
            "spoken_reply": spoken_reply,
        }

    def list_upcoming_exams(self) -> Dict[str, Any]:
        """Gelecek sınavları kalan gün ve hazırlık yüzdesiyle listeler."""
        exams = self.store.load()
        today = datetime.date.today()

        upcoming = []
        for ex in exams:
            try:
                ex_date = datetime.date.fromisoformat(ex.get("exam_date", ""))
            except Exception:
                continue

            days_left = (ex_date - today).days
            topics = ex.get("topics", [])
            total_topics = len(topics)
            completed_topics = sum(1 for t in topics if t.get("completed"))
            progress_pct = int((completed_topics / total_topics * 100)) if total_topics > 0 else 0

            ex_copy = dict(ex)
            ex_copy["days_left"] = days_left
            ex_copy["total_topics"] = total_topics
            ex_copy["completed_topics"] = completed_topics
            ex_copy["progress_pct"] = progress_pct
            upcoming.append(ex_copy)

        upcoming.sort(key=lambda x: x["days_left"])

        if not upcoming:
            return {
                "status": "success",
                "exams": [],
                "spoken_reply": "Ajandanızda kayıtlı yaklaşan bir sınav veya akademik teslim bulunmuyor efendim.",
                "summary": "Kayıtlı sınav bulunmuyor.",
            }

        lines = []
        for ex in upcoming:
            d_str = "Bugün!" if ex["days_left"] == 0 else f"{ex['days_left']} gün kaldı"
            lines.append(f"• {ex['title']}: {ex['exam_date']} ({d_str}) — Hazırlık: %{ex['progress_pct']}")

        closest = upcoming[0]
        spoken_reply = (
            f"En yakın sınavınız {closest['days_left']} gün sonraki {closest['title']} efendim. "
            f"Hazırlık tamamlanma oranınız yüzde {closest['progress_pct']}."
        )

        return {
            "status": "success",
            "exams": upcoming,
            "spoken_reply": spoken_reply,
            "summary": "\n".join(lines),
        }

    def generate_daily_study_plan(self) -> Dict[str, Any]:
        """
        Sınava kalan gün sayısına ve bekleyen konulara göre bugünün odaklanma
        ve Pomodoro çalışma planını oluşturur.
        """
        listing = self.list_upcoming_exams()
        upcoming = [ex for ex in listing.get("exams", []) if ex.get("days_left", 0) >= 0]

        if not upcoming:
            return {
                "status": "idle",
                "plan": None,
                "spoken_reply": "Yaklaşan bir sınav kaydınız bulunmuyor efendim. Rahatça çalışabilir veya yeni bir hedef ekleyebilirsiniz.",
            }

        # En acil veya hazırlığı en düşük olan sınavı seç
        target_exam = upcoming[0]
        days_left = target_exam["days_left"]
        topics = target_exam.get("topics", [])
        uncompleted_topics = [t for t in topics if not t.get("completed")]

        # Çalışılacak konu
        focus_topic_name = uncompleted_topics[0]["name"] if uncompleted_topics else "Genel Deneme ve Tekrar"

        # Pomodoro oturum önerisi
        if days_left <= 3:
            recommended_pomodoros = 4
            focus_mins = 100
        elif days_left <= 7:
            recommended_pomodoros = 3
            focus_mins = 75
        elif days_left <= 14:
            recommended_pomodoros = 2
            focus_mins = 50
        else:
            recommended_pomodoros = 1
            focus_mins = 25

        plan_desc = (
            f"Bugünkü Strateji: {target_exam['title']} ({days_left} gün kaldı)\n"
            f"Odak Konusu: {focus_topic_name}\n"
            f"Önerilen Seans: {recommended_pomodoros} Pomodoro ({focus_mins} dakika)"
        )

        spoken_reply = (
            f"{target_exam['title']} sınavına {days_left} gün kaldı efendim. "
            f"Bugün {focus_topic_name} konusundan {recommended_pomodoros} Pomodoro, yani {focus_mins} dakika çalışmanızı öneriyorum."
        )

        return {
            "status": "success",
            "target_exam": target_exam["title"],
            "days_left": days_left,
            "focus_topic": focus_topic_name,
            "recommended_pomodoros": recommended_pomodoros,
            "focus_minutes": focus_mins,
            "plan_description": plan_desc,
            "spoken_reply": spoken_reply,
        }

    def mark_topic_completed(self, exam_title: str, topic_name: str) -> Dict[str, Any]:
        """Belirtilen sınavın bir konusunu tamamlandı olarak işaretler."""
        exams = self.store.load()
        exam_found = None
        topic_found = None

        for ex in exams:
            if exam_title.lower() in ex.get("title", "").lower():
                exam_found = ex
                for t in ex.get("topics", []):
                    if topic_name.lower() in t.get("name", "").lower():
                        t["completed"] = True
                        topic_found = t
                break

        if not exam_found:
            return {
                "status": "not_found",
                "message": f"'{exam_title}' başlıklı sınav bulunamadı.",
                "spoken_reply": f"'{exam_title}' adında bir sınav kaydı bulamadım efendim.",
            }

        if not topic_found:
            return {
                "status": "not_found",
                "message": f"'{topic_name}' konusu '{exam_found['title']}' sınavında bulunamadı.",
                "spoken_reply": f"'{topic_name}' konusunu bu sınavda bulamadım efendim.",
            }

        self.store.save(exams)

        topics = exam_found.get("topics", [])
        total = len(topics)
        done = sum(1 for t in topics if t.get("completed"))
        pct = int(done / total * 100) if total > 0 else 100

        spoken_reply = (
            f"{topic_found['name']} konusu tamamlandı olarak işaretlendi efendim. "
            f"{exam_found['title']} hazırlık seviyeniz yüzde {pct} oldu."
        )

        return {
            "status": "success",
            "exam_title": exam_found["title"],
            "topic_name": topic_found["name"],
            "progress_pct": pct,
            "spoken_reply": spoken_reply,
        }

    def remove_exam(self, exam_title: str) -> Dict[str, Any]:
        """Sınav kaydını siler."""
        exams = self.store.load()
        initial_count = len(exams)
        exams = [ex for ex in exams if exam_title.lower() not in ex.get("title", "").lower()]

        if len(exams) == initial_count:
            return {
                "status": "not_found",
                "message": f"'{exam_title}' başlıklı sınav bulunamadı.",
                "spoken_reply": f"'{exam_title}' sınavı bulunamadı efendim.",
            }

        self.store.save(exams)
        return {
            "status": "success",
            "message": f"'{exam_title}' sınavı başarıyla silindi.",
            "spoken_reply": f"{exam_title} sınav kaydı silindi efendim.",
        }

    def get_exam_summary_for_briefing(self) -> str:
        """Sabah bülteni veya durum kontrolü için kısa sınav uyarısı döner."""
        try:
            listing = self.list_upcoming_exams()
            upcoming = [ex for ex in listing.get("exams", []) if 0 <= ex.get("days_left", 999) <= 7]
            if not upcoming:
                return ""
            closest = upcoming[0]
            return f"Akademik hatırlatma: {closest['title']} sınavına {closest['days_left']} gün kaldı (Hazırlık %{closest['progress_pct']})."
        except Exception:
            return ""


exam_strategist = ExamStrategist()
