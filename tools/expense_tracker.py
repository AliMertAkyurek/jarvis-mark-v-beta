"""
Özellik 29: Akıllı Bütçe, Gelir ve Gider Takipçisi (tools/expense_tracker.py)
Neden ayrı bir modül: Kullanıcının günlük veya aylık gelirlerini (gelecek para, maaş, burs, kazanç)
ve giderlerini (harcama, gidecek para, kira, fatura, market) sesli ya da metin olarak kaydetmesini,
net bakiyeyi (Gelir - Gider) hesaplamasını ve kategori bazında bütçe özetini çıkarmasını sağlamak için.
Veriler 'data/expenses.json' içinde JsonStore ile saklanır.
"""

import re
import datetime
from typing import List, Dict, Any, Optional, Tuple
from core.logger import logger
from tools.json_store import JsonStore

DEFAULT_EXPENSE_CATEGORIES = [
    "kira", "yemek", "market", "fatura", "ulaşım", "teknoloji",
    "eğlence", "abonelik", "eğitim", "sağlık", "borç", "taksit", "diğer"
]
DEFAULT_INCOME_CATEGORIES = [
    "maaş", "burs", "freelance", "satış", "yatırım", "harçlık", "alacak", "gelir"
]


class ExpenseTracker:
    """Kişisel bütçe, gelir (gelecek para) ve gider (harcama/gidecek para) yönetimi aracı."""

    def __init__(self):
        self._store = JsonStore("expenses.json", list)

    @staticmethod
    def parse_turkish_amount(raw_num_str: str, multiplier_word: str = "") -> Optional[float]:
        """
        Türkçe sayısal ifadeleri ('15.000', '2.500,50', '5 bin', '2 buçuk bin')
        doğru float değerine (15000.0, 2500.5, 5000.0, 2500.0) çevirir.
        """
        if not raw_num_str:
            return None
        s = raw_num_str.strip()
        try:
            # Eğer hem nokta hem virgül varsa (örn: 15.000,50) -> noktaları sil, virgülü noktaya çevir
            if "." in s and "," in s:
                s = s.replace(".", "").replace(",", ".")
            elif "." in s:
                # Noktadan sonra tam 3 basamak varsa (örn: 5.000 veya 15.000) binlik ayracıdır
                parts = s.split(".")
                if len(parts) > 1 and all(len(p) == 3 for p in parts[1:]):
                    s = "".join(parts)
            elif "," in s:
                parts = s.split(",")
                if len(parts) == 2 and len(parts[1]) == 3 and len(parts[0]) >= 1:
                    # 5,000 gibi yazıldıysa
                    s = "".join(parts)
                else:
                    s = s.replace(",", ".")

            val = float(s)
            mult = (multiplier_word or "").strip().lower()
            if "milyon" in mult:
                val *= 1_000_000
                if "buçuk" in mult or "bucuk" in mult:
                    val += 500_000
            elif "bin" in mult:
                val *= 1_000
                if "buçuk" in mult or "bucuk" in mult:
                    val += 500
            elif "buçuk" in mult or "bucuk" in mult:
                val += 0.5
            return round(val, 2)
        except Exception:
            return None

    def add_expense(
        self,
        amount: float,
        category: str = "diğer",
        note: str = "",
        entry_type: str = "gider",
    ) -> str:
        """
        Yeni bir gider (harcama/gidecek para) veya gelir (gelecek para) kaydı ekler.
        amount: Tutar (TL)
        category: Kategori (yemek, market, fatura, kira, maaş, burs vb.)
        note: İsteğe bağlı açıklama
        entry_type: 'gider' veya 'gelir'
        """
        try:
            if isinstance(amount, str):
                parsed = self.parse_turkish_amount(amount)
                val = float(parsed if parsed is not None else amount)
            else:
                val = float(amount)
            if val <= 0:
                return "Tutar sıfırdan büyük bir sayı olmalıdır efendim."
        except (ValueError, TypeError):
            return f"Geçersiz tutar: '{amount}'. Lütfen sayısal bir değer belirtin efendim."

        norm_type = "gelir" if str(entry_type).strip().lower() in ("gelir", "income", "gelen", "gelecek") else "gider"
        clean_cat = category.strip().lower() if category else ("gelir" if norm_type == "gelir" else "diğer")

        # Eğer kategori metninde açıkça gelir ifadesi varsa türü gelir yap
        if any(w in clean_cat for w in ["gelir", "maaş", "burs", "kazanç", "harçlık", "gelecek para", "gelen para"]):
            norm_type = "gelir"

        if norm_type == "gelir":
            cat_matches = [c for c in DEFAULT_INCOME_CATEGORIES if c in clean_cat]
            final_cat = cat_matches[0] if cat_matches else (clean_cat or "gelir")
        else:
            cat_matches = [c for c in DEFAULT_EXPENSE_CATEGORIES if c in clean_cat]
            final_cat = cat_matches[0] if cat_matches else (clean_cat or "diğer")

        expenses: List[Dict[str, Any]] = self._store.load()
        next_id = max([e.get("id", 0) for e in expenses], default=0) + 1

        now = datetime.datetime.now()
        record = {
            "id": next_id,
            "date": now.strftime("%Y-%m-%d"),
            "time": now.strftime("%H:%M:%S"),
            "type": norm_type,
            "amount": round(val, 2),
            "category": final_cat,
            "note": note.strip(),
        }

        expenses.append(record)
        self._store.save(expenses)

        logger.info({"id": next_id, "type": norm_type, "amount": val, "category": final_cat}, "Budget entry added")
        note_str = f" ('{note.strip()}')" if note.strip() and note.strip() != final_cat else ""
        if norm_type == "gelir":
            return (
                f"{val:.2f} TL tutarındaki gelir '{final_cat}' kategorisine başarıyla kaydedildi efendim{note_str}. "
                f"(Kayıt No: #{next_id})"
            )
        return (
            f"{val:.2f} TL tutarındaki harcama '{final_cat}' kategorisine başarıyla kaydedildi efendim{note_str}. "
            f"(Kayıt No: #{next_id})"
        )

    def add_income(self, amount: float, category: str = "gelir", note: str = "") -> str:
        """Yeni bir gelir (gelecek/gelen para) kaydı ekler."""
        return self.add_expense(amount=amount, category=category, note=note, entry_type="gelir")

    def parse_and_record_budget_text(self, text: str) -> Optional[str]:
        """
        Kullanıcının doğal dilde söylediği gelir ve gider cümlelerini (tek cümlede birden fazla
        gelir ve gider olsa bile, örn: '15 bin lira gelecek 4 bin lira kiraya gidecek')
        ayrıştırır, kaydeder ve net bütçe hesabını döner.
        """
        if not text:
            return None

        low = text.lower().strip()
        # Tutar + opsiyonel 'buçuk/bin/milyon' + opsiyonel 'tl/lira' eşleşmelerini bul
        pattern = re.compile(
            r"(\d+(?:[\.,]\d+)*)\s*((?:buçuk\s+|bucuk\s+)?(?:bin|milyon)|buçuk|bucuk)?\s*(?:tl|türk\s*lirası|lira|₺)?",
            re.IGNORECASE,
        )

        income_words = [
            "gelecek", "gelir", "geldi", "kazandım", "kazanç", "yatacak", "yattı",
            "alacağım", "aldım", "maaş", "burs", "harçlık", "eklendi", "giriş", "artı"
        ]
        expense_words = [
            "gidecek", "gider", "gitti", "harcadım", "harcama", "harcayacağım",
            "ödedim", "ödeyeceğim", "ödeme", "vereceğim", "verdim", "çıkacak", "çıktı",
            "kira", "fatura", "market", "yemek", "taksit", "borç", "kesilecek", "masraf"
        ]

        has_any_budget_context = any(w in low for w in income_words + expense_words + ["bütçe", "para"])
        if not has_any_budget_context:
            return None

        # Cümleyi virgül, 've', 'ama', 'fakat', 'sonra' veya para birimi sınırlarından alt parçalara ayır
        # Her sayı eşleşmesinin etrafındaki bağlama bakarak gelir mi gider mi olduğunu belirle
        matches = list(pattern.finditer(low))
        if not matches:
            return None

        parsed_entries: List[Tuple[str, float, str, str]] = []  # (entry_type, amount, category, raw_segment)

        for idx, m in enumerate(matches):
            raw_num = m.group(1)
            mult_word = m.group(2) or ""
            # Saat ifadelerini (örn: 14:30) veya tarihleri atla
            end_pos = m.end()
            start_pos = m.start()
            if start_pos > 0 and low[start_pos - 1] in (":", "/", "-"):
                continue
            if end_pos < len(low) and low[end_pos:end_pos + 1] == ":":
                continue

            amt = self.parse_turkish_amount(raw_num, mult_word)
            if amt is None or amt <= 0:
                continue

            # Bu sayının ait olduğu alt cümle sınırları (diğer sayının bölgesine taşmaması için seg_end ile sınırla!)
            seg_start = matches[idx - 1].end() if idx > 0 else 0
            seg_end = matches[idx + 1].start() if (idx + 1) < len(matches) else len(low)
            after_clause = low[m.end():seg_end].strip()
            before_clause = low[seg_start:m.start()].strip()
            local_ctx = f"{before_clause} {after_clause}".strip()

            # 1. Önce iki sayı arasındaki doğrudan sonraki ifadeye (after_clause) bak ('15000 lira para gelecek')
            entry_type = "gider"
            if any(w in after_clause for w in income_words) and not any(w in after_clause for w in expense_words):
                entry_type = "gelir"
            elif any(w in after_clause for w in expense_words) and not any(w in after_clause for w in income_words):
                entry_type = "gider"
            # 2. Sayıdan önceki ifadeye bak ('maaş 15000 lira', 'gelir ekle 5000 tl')
            elif any(w in before_clause for w in income_words) and not any(w in before_clause for w in expense_words):
                entry_type = "gelir"
            elif any(w in before_clause for w in expense_words) and not any(w in before_clause for w in income_words):
                entry_type = "gider"
            # 3. Cümlenin tamamında yalnızca gelir ifadesi varsa
            elif any(w in low for w in income_words) and not any(w in low for w in expense_words):
                entry_type = "gelir"
            else:
                entry_type = "gider"

            # Kategori tahmini (yalnızca bu sayının kendi alt cümlesinden)
            clause_for_cat = after_clause if after_clause else before_clause
            detected_cat = "gelir" if entry_type == "gelir" else "diğer"
            if entry_type == "gelir":
                for c in DEFAULT_INCOME_CATEGORIES:
                    if c in clause_for_cat or c in before_clause:
                        detected_cat = c
                        break
            else:
                for c in DEFAULT_EXPENSE_CATEGORIES:
                    if c in clause_for_cat or c in before_clause:
                        detected_cat = c
                        break

            seg_note = f"{m.group(0).strip()} {after_clause}".strip(" ,.;:!?")
            parsed_entries.append((entry_type, amt, detected_cat, seg_note))

        if not parsed_entries:
            return None

        added_msgs = []
        session_income = 0.0
        session_expense = 0.0

        for e_type, amt, cat, note in parsed_entries:
            self.add_expense(amount=amt, category=cat, note=note, entry_type=e_type)
            if e_type == "gelir":
                session_income += amt
                added_msgs.append(f"+{amt:.2f} TL Gelir ({cat})")
            else:
                session_expense += amt
                added_msgs.append(f"-{amt:.2f} TL Gider ({cat})")

        # Genel aylık toplamları da hesapla
        expenses: List[Dict[str, Any]] = self._store.load()
        month_prefix = datetime.date.today().strftime("%Y-%m")
        monthly = [e for e in expenses if str(e.get("date", "")).startswith(month_prefix)]
        total_inc = sum(float(e.get("amount", 0.0)) for e in monthly if e.get("type") == "gelir")
        total_exp = sum(float(e.get("amount", 0.0)) for e in monthly if e.get("type", "gider") != "gelir")
        net_balance = total_inc - total_exp

        items_str = ", ".join(added_msgs)
        if session_income > 0 and session_expense > 0:
            session_net = session_income - session_expense
            durum_str = f"geriye {session_net:.2f} TL net paranız kalıyor" if session_net >= 0 else f"{abs(session_net):.2f} TL açık oluşuyor"
            return (
                f"Bütçe kayıtlarınız işlendi efendim ({items_str}). "
                f"Bu işlemde {session_income:.2f} TL gelir ve {session_expense:.2f} TL gider üzerinden {durum_str}. "
                f"Bu ayki genel toplam geliriniz {total_inc:.2f} TL, toplam gideriniz {total_exp:.2f} TL, net bakiyeniz {net_balance:.2f} TL."
            )

        return (
            f"Bütçe kaydınız eklendi efendim: {items_str}. "
            f"Bu ayki güncel durumunuz: Toplam Gelir {total_inc:.2f} TL, Toplam Gider {total_exp:.2f} TL, "
            f"Net Kalan Bakiye {net_balance:.2f} TL."
        )

    def get_summary(self, period: str = "bu_ay") -> str:
        """
        Belirtilen döneme göre gelir, harcama (gider), net bakiye ve kategori dağılımını döner.
        period: 'bugun', 'bu_hafta', 'bu_ay', 'hepsi'
        """
        expenses: List[Dict[str, Any]] = self._store.load()
        if not expenses:
            return "Kayıtlı hiçbir gelir veya harcama kaydınız bulunmuyor efendim."

        today = datetime.date.today()
        filtered = []

        clean_period = period.strip().lower()
        if clean_period in ["bugün", "bugun"]:
            today_str = today.strftime("%Y-%m-%d")
            filtered = [e for e in expenses if e.get("date") == today_str]
            label = "Bugünkü"
        elif clean_period in ["bu_hafta", "hafta", "bu hafta"]:
            start_date = today - datetime.timedelta(days=7)
            filtered = [
                e for e in expenses
                if datetime.datetime.strptime(e.get("date", "2000-01-01"), "%Y-%m-%d").date() >= start_date
            ]
            label = "Son 7 Günlük"
        elif clean_period in ["hepsi", "tum", "tüm"]:
            filtered = expenses
            label = "Genel Toplam"
        else:
            month_prefix = today.strftime("%Y-%m")
            filtered = [e for e in expenses if str(e.get("date", "")).startswith(month_prefix)]
            label = f"{today.strftime('%Y-%m')} Ayı"

        if not filtered:
            return f"{label} bütçe kaydınız bulunmuyor efendim."

        total_income = sum(float(e.get("amount", 0.0)) for e in filtered if e.get("type") == "gelir")
        total_expense = sum(float(e.get("amount", 0.0)) for e in filtered if e.get("type", "gider") != "gelir")
        net_balance = total_income - total_expense

        cat_totals: Dict[str, float] = {}
        for e in filtered:
            if e.get("type", "gider") != "gelir":
                cat = e.get("category", "diğer")
                cat_totals[cat] = cat_totals.get(cat, 0.0) + float(e.get("amount", 0.0))

        sorted_cats = sorted(cat_totals.items(), key=lambda item: item[1], reverse=True)
        cat_breakdown = ", ".join(f"{cat}: {amt:.2f} TL" for cat, amt in sorted_cats) if sorted_cats else "Yok"

        return (
            f"📊 {label} Bütçe & Harcama Özeti:\n"
            f"• Toplam Gelir: {total_income:.2f} TL\n"
            f"• Toplam Harcama (Gider): {total_expense:.2f} TL\n"
            f"• Net Kalan Bakiye: {net_balance:.2f} TL ({len(filtered)} kayıt)\n"
            f"• Gider Dağılımı: {cat_breakdown}"
        )

    def list_expenses(self, limit: int = 10, category: Optional[str] = None) -> List[Dict[str, Any]]:
        """Son gelir/gider kayıtlarını listeler."""
        expenses: List[Dict[str, Any]] = self._store.load()
        if category:
            clean_cat = category.strip().lower()
            expenses = [e for e in expenses if e.get("category", "").lower() == clean_cat]

        return list(reversed(expenses))[:max(1, limit)]

    def delete_expense(self, expense_id: int) -> str:
        """Kayıtlı gelir/gider işlemini id numarasına göre siler."""
        expenses: List[Dict[str, Any]] = self._store.load()
        original_len = len(expenses)
        expenses = [e for e in expenses if e.get("id") != expense_id]

        if len(expenses) == original_len:
            return f"#{expense_id} numaralı bütçe kaydı bulunamadı efendim."

        self._store.save(expenses)
        logger.info({"id": expense_id}, "Expense deleted")
        return f"#{expense_id} numaralı bütçe kaydı silindi efendim."
