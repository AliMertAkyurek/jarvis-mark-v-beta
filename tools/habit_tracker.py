"""
Ek Özellik 9: Akıllı Hedef ve Alışkanlık Takipçisi (tools/habit_tracker.py)
Neden: Kullanıcının günlük su, kitap, spor, kodlama gibi hedeflerini sesle takip etmesini sağlar.
Örnek: "2 bardak su içtim", "20 sayfa kitap okudum", "Bugünkü hedeflerim ne durumda?"
"""

import re
import datetime
from typing import Dict, Any, Optional, List
from core.logger import logger
from tools.json_store import JsonStore


def _default_habits() -> Dict[str, Any]:
    """İlk kurulumda örnek hedefler. 'aliases' sesli komutta alışkanlığı tanımak için kullanılır."""
    return {
        "su": {"target": 8, "unit": "bardak", "aliases": ["su", "suyu", "suyumu"], "log": {}},
        "kitap": {"target": 20, "unit": "sayfa", "aliases": ["kitap", "sayfa"], "log": {}},
        "spor": {"target": 30, "unit": "dakika", "aliases": ["spor", "egzersiz", "antrenman", "yürüyüş"], "log": {}},
        "kodlama": {"target": 60, "unit": "dakika", "aliases": ["kodlama", "kod yazdım", "kod"], "log": {}},
    }


class HabitTracker:
    """Günlük hedefleri, ilerleme kayıtlarını ve yüzdelik raporu yönetir."""

    def __init__(self):
        self.store = JsonStore("habits.json", _default_habits)

    @staticmethod
    def _today() -> str:
        return datetime.date.today().isoformat()

    def find_habit_in_text(self, low_text: str) -> Optional[str]:
        """
        Metinde geçen alışkanlığı tam kelime eşleşmesiyle bulur.
        Neden tam kelime: 'su' alışkanlığı 'sunum' kelimesiyle yanlışlıkla eşleşmesin.
        """
        habits = self.store.load()
        for name, info in habits.items():
            for alias in info.get("aliases", [name]):
                if re.search(rf"(?<![a-zçğıöşü]){re.escape(alias)}(?![a-zçğıöşü])", low_text):
                    return name
        return None

    def add_habit(self, name: str, target: float, unit: str = "adet") -> str:
        clean_name = (name or "").strip().lower()
        if len(clean_name) < 2:
            return "Alışkanlık adı belirtilmedi efendim."
        try:
            target_val = float(target)
        except (TypeError, ValueError):
            return "Günlük hedef miktarı sayı olmalı efendim."
        if target_val <= 0:
            return "Günlük hedef sıfırdan büyük olmalı efendim."

        habits = self.store.load()
        existing_log = habits.get(clean_name, {}).get("log", {})
        habits[clean_name] = {
            "target": target_val,
            "unit": (unit or "adet").strip(),
            "aliases": [clean_name, clean_name.split()[0]],
            "log": existing_log,
        }
        self.store.save(habits)
        logger.info({"habit": clean_name, "target": target_val}, "Habit saved")
        return f"'{clean_name}' alışkanlığı eklendi efendim. Günlük hedef: {self._fmt(target_val)} {unit}."

    def log_progress(self, name: str, amount: float) -> str:
        habits = self.store.load()
        key = (name or "").strip().lower()
        if key not in habits:
            return f"'{name}' adında bir alışkanlık bulunamadı efendim."
        try:
            amount_val = float(amount)
        except (TypeError, ValueError):
            return "İlerleme miktarı sayı olmalı efendim."

        habit = habits[key]
        today = self._today()
        habit.setdefault("log", {})
        habit["log"][today] = habit["log"].get(today, 0) + amount_val
        self.store.save(habits)

        done = habit["log"][today]
        target = habit.get("target", 1)
        pct = min(100, round(done / target * 100))
        logger.info({"habit": key, "amount": amount_val, "percent": pct}, "Habit progress logged")
        suffix = " Tebrikler, bugünkü hedefi tamamladınız! 🎯" if done >= target else ""
        return (
            f"'{key}' ilerlemesi kaydedildi efendim: bugün {self._fmt(done)} / "
            f"{self._fmt(target)} {habit.get('unit', '')} (yüzde {pct}).{suffix}"
        )

    def get_status(self) -> str:
        habits = self.store.load()
        if not habits:
            return "Tanımlı bir alışkanlık hedefiniz bulunmuyor efendim."
        today = self._today()
        parts: List[str] = []
        completed = 0
        for name, info in habits.items():
            done = info.get("log", {}).get(today, 0)
            target = info.get("target", 1)
            pct = min(100, round(done / target * 100))
            if done >= target:
                completed += 1
            parts.append(f"{name}: {self._fmt(done)}/{self._fmt(target)} {info.get('unit', '')} (%{pct})")
        return (
            f"Bugünkü hedef durumunuz efendim ({completed}/{len(habits)} tamamlandı): "
            + "; ".join(parts) + "."
        )

    def remove_habit(self, name: str) -> str:
        habits = self.store.load()
        key = (name or "").strip().lower()
        if key not in habits:
            return f"'{name}' adında bir alışkanlık bulunamadı efendim."
        del habits[key]
        self.store.save(habits)
        logger.info({"habit": key}, "Habit removed")
        return f"'{key}' alışkanlığı ve geçmiş kayıtları silindi efendim."

    @staticmethod
    def _fmt(value: float) -> str:
        """8.0 -> '8', 2.5 -> '2,5' (Türkçe okunuş için)."""
        return str(int(value)) if float(value).is_integer() else f"{value:.1f}".replace(".", ",")

    # Takma ad
    get_status_report = get_status
