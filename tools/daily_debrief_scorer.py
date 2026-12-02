"""
tools/daily_debrief_scorer.py - Stark Gün Sonu Raporu & Günlük Verimlilik Skoru (#38)
SOLID Prensipleri:
- Single Responsibility: Pomodoro odaklanma süresi, alışkanlık hedefleri, proje çalışma saati
  ve bütçe/finans disiplinini birleştirerek 0-100 Stark Verimlilik Skoru ve gün sonu karnesi üretir.
- Dependency Inversion: İlgili modüllerin veri depoları üzerinden soyut veri okur.
"""

from __future__ import annotations

import datetime
import time
from typing import Any, Dict, List, Optional

from core.logger import logger
from tools.json_store import JsonStore
from voice.tts import enforce_jarvis_plain_text


class DailyDebriefScorer:
    """Gün boyunca yapılan aktiviteleri analiz ederek 0-100 Stark Verimlilik Skoru hesaplar."""

    def __init__(self) -> None:
        self.store = JsonStore("daily_scores_history.json", dict)

    def _calculate_pomodoro_score(self, today_iso: str) -> tuple[int, int]:
        """Pomodoro odaklanma dakikalarını okur ve 0-35 puan arası skor üretir."""
        total_mins = 0
        try:
            from tools.pomodoro_coach import PomodoroCoach
            coach = PomodoroCoach()
            state = coach._load_state()
            stats = state.get("daily_stats", {})
            day_rec = stats.get(today_iso, {})
            total_mins = int(day_rec.get("total_minutes", 0))
        except Exception as e:
            logger.warning({"error": str(e)}, "Failed to read pomodoro stats for debrief")

        if total_mins >= 100:
            score = 35
        elif total_mins >= 75:
            score = 30
        elif total_mins >= 50:
            score = 24
        elif total_mins >= 25:
            score = 16
        elif total_mins > 0:
            score = 10
        else:
            score = 5  # Temel başlangıç puanı

        return score, total_mins

    def _calculate_habits_score(self, today_iso: str) -> tuple[int, int, int]:
        """Bugünkü alışkanlık tamamlama oranını okur ve 0-25 puan üretir."""
        completed = 0
        total = 0
        try:
            from tools.habit_tracker import HabitTracker
            tracker = HabitTracker()
            habits = tracker.store.load()
            if isinstance(habits, dict):
                total = len(habits)
                for h_name, h_data in habits.items():
                    logs = h_data.get("history", {})
                    day_val = logs.get(today_iso, 0)
                    target_val = h_data.get("target_val", 1)
                    if day_val >= target_val and target_val > 0:
                        completed += 1
        except Exception as e:
            logger.warning({"error": str(e)}, "Failed to read habit stats for debrief")

        if total == 0:
            return 20, 0, 0

        rate = completed / total
        score = int(5 + rate * 20)
        return min(25, max(5, score)), completed, total

    def _calculate_project_and_exam_score(self) -> tuple[int, int]:
        """Proje takip süresi ve sınav konu hazırlıklarını okuyup 0-20 puan üretir."""
        score = 12
        tracked_mins = 0
        try:
            from tools.project_time_tracker import project_time_tracker
            status = project_time_tracker.get_active_status()
            if status.get("active"):
                score += 4
        except Exception:
            pass

        try:
            from tools.exam_strategist import exam_strategist
            exams_res = exam_strategist.list_upcoming_exams()
            exams = exams_res.get("exams", [])
            if exams:
                avg_pct = sum(ex.get("progress_pct", 0) for ex in exams) / len(exams)
                score += int((avg_pct / 100.0) * 8)
        except Exception:
            pass

        return min(20, max(5, score)), tracked_mins

    def _calculate_financial_discipline_score(self) -> int:
        """Finansal bütçe ve portföy disiplininden 0-20 puan üretir."""
        score = 16
        try:
            from tools.expense_tracker import ExpenseTracker
            summary = ExpenseTracker().get_summary()
            if "Gelir" in summary and "Harcama" in summary:
                score += 2
        except Exception:
            pass
        return min(20, max(8, score))

    def calculate_score(self) -> Dict[str, Any]:
        """Tüm alt bileşenleri toplayarak güncel Stark Verimlilik Skorunu çıkarır."""
        today = datetime.date.today()
        today_iso = today.isoformat()

        pomo_score, pomo_mins = self._calculate_pomodoro_score(today_iso)
        habit_score, habit_done, habit_total = self._calculate_habits_score(today_iso)
        proj_score, proj_mins = self._calculate_project_and_exam_score()
        fin_score = self._calculate_financial_discipline_score()
        screen_summary: Dict[str, Any] = {}
        try:
            from tools.screen_time_tracker import screen_time_tracker
            screen_summary = screen_time_tracker.get_daily_summary(today_iso)
        except Exception:
            screen_summary = {}

        total = pomo_score + habit_score + proj_score + fin_score
        total = min(100, max(0, total))

        if total >= 90:
            grade = "S+"
            remark = "Kusursuz odaklanma ve yüksek disiplin"
        elif total >= 80:
            grade = "A"
            remark = "Güçlü performans ve yüksek verimlilik"
        elif total >= 65:
            grade = "B"
            remark = "Dengeli ilerleme, odaklanma artırılabilir"
        else:
            grade = "C"
            remark = "Geliştirilmesi gereken odaklanma ve disiplin"

        breakdown = {
            "pomodoro": {"score": pomo_score, "max": 35, "minutes": pomo_mins},
            "habits": {"score": habit_score, "max": 25, "completed": habit_done, "total": habit_total},
            "projects_and_exams": {"score": proj_score, "max": 20},
            "financial_discipline": {"score": fin_score, "max": 20},
            "screen_time": {
                "total_minutes": screen_summary.get("total_minutes", 0.0),
                "focus_ratio_pct": screen_summary.get("focus_ratio_pct", 0.0),
                "top_app": screen_summary.get("top_app", "-"),
            },
        }

        strengths = []
        improvements = []

        if pomo_mins >= 50:
            strengths.append(f"Toplam {pomo_mins} dakika derin odaklanma sağlandı.")
        else:
            improvements.append("Günde en az 2 Pomodoro (50 dk) seansı tamamlanmalı.")

        if habit_total > 0 and habit_done == habit_total:
            strengths.append("Tüm günlük hedefler ve alışkanlıklar eksiksiz tamamlandı.")
        elif habit_total > 0:
            improvements.append(f"{habit_total - habit_done} alışkanlık hedefi henüz tamamlanmadı.")

        history = self.store.load()
        record = {
            "date": today_iso,
            "total_score": total,
            "grade": grade,
            "remark": remark,
            "breakdown": breakdown,
            "timestamp": time.time(),
        }
        history[today_iso] = record
        self.store.save(history)

        spoken_reply = (
            f"Bugünkü verimlilik skorunuz 100 üzerinden {total} ({grade}), toplam {pomo_mins} dakika odaklandınız efendim."
        )

        screen_line = ""
        if float(screen_summary.get("total_minutes", 0.0)) > 0:
            screen_line = (
                f"• ⏱️ **Ekran Süresi:** {screen_summary['total_minutes']} dk "
                f"(Odak %{screen_summary.get('focus_ratio_pct', 0.0)}, En çok: {screen_summary.get('top_app', '-')})\n"
            )

        table_md = (
            f"**🏆 STARK GÜN SONU VERİMLİLİK KARNESİ [{grade}]**\n\n"
            f"• **Toplam Skor:** {total} / 100 ({remark})\n"
            f"• 🍅 **Pomodoro & Odaklanma:** {pomo_score}/35 ({pomo_mins} dk)\n"
            f"• 🎯 **Alışkanlıklar & Hedefler:** {habit_score}/25 ({habit_done}/{habit_total} tamamlandı)\n"
            f"• 💻 **Proje & Akademik:** {proj_score}/20\n"
            f"• 💼 **Finans & Disiplin:** {fin_score}/20\n"
            f"{screen_line}"
        )

        return {
            "status": "success",
            "date": today_iso,
            "total_score": total,
            "grade": grade,
            "remark": remark,
            "breakdown": breakdown,
            "strengths": strengths,
            "improvements": improvements,
            "spoken_reply": spoken_reply,
            "formatted_summary": table_md,
        }

    def get_daily_debrief(self) -> Dict[str, Any]:
        """Gün sonu raporunu döner."""
        return self.calculate_score()


daily_debrief_scorer = DailyDebriefScorer()
