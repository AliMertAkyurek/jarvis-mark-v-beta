"""
Özellik 14: Sesli Sınav (Quiz) & Mülakat Hazırlık Koçu (tools/quiz_coach.py)
Neden: Kullanıcının belirlediği konuda (Python, Fizik, Matematik, İngilizce vb.)
interaktif çok adımlı soru-cevap sınavı yapar, yanıtları değerlendirir ve puanlar.
"""

from __future__ import annotations

import json
import re
from typing import Any, Dict, List, Optional

from core.logger import logger

FALLBACK_QUESTIONS: Dict[str, List[Dict[str, str]]] = {
    "python": [
        {
            "question": "Python'da listeler (list) ile demetler (tuple) arasındaki temel fark nedir?",
            "answer": "değiştirilebilirlik (listeler mutable, demetler immutable'dır)",
            "keywords": ["mutable", "immutable", "değiştirilebilir", "değiştirilemez"],
        },
        {
            "question": "Python'da bir fonksiyonu üreteç (generator) yapan anahtar kelime nedir?",
            "answer": "yield",
            "keywords": ["yield"],
        },
        {
            "question": "Python'da bellek yönetimini otomatik yapan mekanizmanın adı nedir?",
            "answer": "Garbage Collector (Çöp Toplayıcı)",
            "keywords": ["garbage", "çöp", "collector", "referans"],
        },
    ],
    "fizik": [
        {
            "question": "Newton'un ikinci hareket yasasının temel formülü nedir?",
            "answer": "F = m * a",
            "keywords": ["f=ma", "f = ma", "f=m*a", "kuvvet kütle ivme"],
        },
        {
            "question": "Işığın boşluktaki yaklaşık yayılma hızı saniyede kaç kilometredir?",
            "answer": "300.000 km/s",
            "keywords": ["300000", "300.000", "300 bin", "3*10^8", "3x10^8"],
        },
    ],
    "matematik": [
        {
            "question": "f(x) = x^2 fonksiyonunun x'e göre türevi nedir?",
            "answer": "2x",
            "keywords": ["2x", "2*x"],
        },
        {
            "question": "Bir dik üçgende hipotenüs uzunluğunu veren teoremin adı nedir?",
            "answer": "Pisagor Teoremi",
            "keywords": ["pisagor", "pythagor"],
        },
    ],
    "genel": [
        {
            "question": "Yapay zekada LLM kısaltmasının açılımı nedir?",
            "answer": "Large Language Model (Büyük Dil Modeli)",
            "keywords": ["large language", "büyük dil"],
        },
        {
            "question": "Bilgisayar biliminde ikili (binary) sistem hangi iki rakamdan oluşur?",
            "answer": "0 ve 1",
            "keywords": ["0 ve 1", "0 ile 1", "0, 1", "sıfır ve bir"],
        },
    ],
}


class QuizCoach:
    """Çok adımlı sesli ve yazılı sınav koçu."""

    def __init__(self):
        self.active_session: Optional[Dict[str, Any]] = None

    def _select_fallback_questions(self, topic: str, count: int) -> List[Dict[str, str]]:
        clean = (topic or "").lower()
        pool: List[Dict[str, str]] = []
        if any(k in clean for k in ("python", "yazılım", "kod", "programlama")):
            pool = FALLBACK_QUESTIONS["python"]
        elif any(k in clean for k in ("fizik", "kuvvet", "hareket")):
            pool = FALLBACK_QUESTIONS["fizik"]
        elif any(k in clean for k in ("matematik", "türev", "integral", "cebir")):
            pool = FALLBACK_QUESTIONS["matematik"]
        else:
            pool = FALLBACK_QUESTIONS["genel"]

        return pool[:count] if len(pool) >= count else pool

    def start_quiz(
        self,
        topic: str = "Python ve Yazılım",
        num_questions: int = 3,
        llm_client=None,
    ) -> str:
        """Yeni bir sınav oturumu başlatır ve ilk soruyu sorar."""
        clean_topic = topic.strip() or "Genel Kültür ve Teknoloji"
        count = max(1, min(10, int(num_questions)))

        questions: List[Dict[str, Any]] = []

        # LLM desteği varsa dinamik soru üret (test modunda değilken)
        if llm_client and getattr(llm_client, "is_configured", lambda: False)():
            try:
                prompt = (
                    f"'{clean_topic}' konusunda {count} adet mülakat/sınav sorusu hazırla. "
                    f"Yalnızca şu JSON formatında dizi döndür:\n"
                    f'[{{"question": "Soru metni?", "answer": "Kısa net cevap", "keywords": ["anahtar1", "anahtar2"]}}]'
                )
                res = llm_client.chat([{"role": "user", "content": prompt}], format_json=True)
                match = re.search(r"\[.*\]", res, re.DOTALL)
                if match:
                    parsed = json.loads(match.group(0))
                    if isinstance(parsed, list) and len(parsed) > 0:
                        questions = parsed[:count]
            except Exception as e:
                logger.debug({"error": str(e)}, "Dynamic quiz generation fallback used")

        if not questions:
            questions = self._select_fallback_questions(clean_topic, count)

        self.active_session = {
            "topic": clean_topic,
            "questions": questions,
            "current_index": 0,
            "score": 0,
            "total": len(questions),
        }

        first_q = questions[0].get("question", "")
        return f"'{clean_topic}' sınavınız başladı efendim. Soru 1/{len(questions)}: {first_q}"

    def evaluate_answer(self, user_answer: str, llm_client=None) -> str:
        """Kullanıcının verdiği cevabı puanlar ve sonraki soruya geçer."""
        if not self.active_session:
            return "Şu anda aktif bir sınav oturumu bulunmuyor efendim."

        sess = self.active_session
        idx = sess["current_index"]
        questions = sess["questions"]
        q_item = questions[idx]

        clean_ans = (user_answer or "").lower().strip()
        keywords = q_item.get("keywords", [])
        correct_ans = q_item.get("answer", "")

        is_correct = any(k.lower() in clean_ans for k in keywords) if keywords else False

        if not is_correct and llm_client and len(clean_ans) > 2:
            try:
                # LLM anlamsal doğruluk kontrolü
                eval_p = (
                    f"Soru: {q_item.get('question')}\n"
                    f"Doğru Cevap: {correct_ans}\n"
                    f"Öğrencinin Cevabı: {user_answer}\n"
                    f"Cevap doğru mu veya kabul edilebilir mi? Yalnızca 'DOĞRU' veya 'YANLIŞ' yaz."
                )
                eval_res = llm_client.chat([{"role": "user", "content": eval_p}], format_json=False)
                if "DOĞRU" in eval_res.upper():
                    is_correct = True
            except Exception:
                pass

        if is_correct:
            sess["score"] += 1
            feedback = "Tebrikler, cevabınız doğru!"
        else:
            feedback = f"Maalesef bu cevap doğru değil. Doğru yanıt: {correct_ans}."

        sess["current_index"] += 1

        # Sınav bitti mi?
        if sess["current_index"] >= sess["total"]:
            total = sess["total"]
            score = sess["score"]
            self.active_session = None
            return f"{feedback} Sınav tamamlandı efendim. Toplam sonucunuz: {total} soruda {score} doğru."

        # Sıradaki soru
        next_idx = sess["current_index"]
        next_q = questions[next_idx].get("question", "")
        return f"{feedback} Soru {next_idx + 1}/{sess['total']}: {next_q}"

    def stop_quiz(self) -> str:
        """Aktif sınavı sonlandırır."""
        if not self.active_session:
            return "Aktif bir sınav bulunmuyor efendim."

        score = self.active_session.get("score", 0)
        self.active_session = None
        return f"Sınav oturumu sonlandırıldı efendim. Skorunuz: {score} doğru."


quiz_coach = QuizCoach()
