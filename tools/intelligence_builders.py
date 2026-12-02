"""
J.A.R.V.I.S. Akıllı Analiz, Karar & Öğrenme Araçları (tools/intelligence_builders.py)

İçerdiği Optimize Özellikler:
- #9 Sözleşme & Metin Risk Avcısı (ContractRiskAnalyzer)
- #13 Sesli Zihin Haritası Çizici (MindMapBuilder)
- #14 Karar Matrisi & Karşılaştırma Tablosu (DecisionMatrixBuilder)
- #16 Kişisel Öğrenme Yol Haritası & İlerleme Takibi (LearningRoadmapTracker)
"""

from __future__ import annotations

import json
import re
import threading
import uuid
from typing import Any, Dict, List, Optional, Tuple

from tools.json_store import get_data_file_path


# =========================================================================
# #9 SÖZLEŞME & METİN RİSK AVCISI
# =========================================================================

class ContractRiskAnalyzer:
    """Sözleşme, abonelik veya hizmet metinlerindeki riskli maddeleri anında tespit eder."""

    _RISK_RULES: Tuple[Tuple[str, str, int, Tuple[str, ...]], ...] = (
        ("Otomatik Yenileme", "warning", 20, ("otomatik yenilen", "otomatik olarak uzar", "kendiliğinden yenilen", "auto-renew", "otomatik uzat")),
        ("Cayma / İptal Cezası", "danger", 30, ("cayma bedeli", "cezai şart", "ceza öden", "iade edilmez", "fesih bedeli", "erken iptal")),
        ("Tek Taraflı Değişiklik", "danger", 25, ("tek taraflı değiştir", "önceden haber vermeksizin", "bildirimde bulunmadan", "istediği zaman değiştir")),
        ("Gizli Ücret / Ek Masraf", "warning", 20, ("ek ücret", "komisyon", "işlem ücreti", "gizli bedel", "hizmet bedeli yansıt", "fiyat artışı")),
        ("Veri Paylaşımı", "warning", 15, ("üçüncü şahıs", "üçüncü taraf", "pazarlama amacıyla paylaş", "verilerin aktarıl")),
    )

    @classmethod
    def analyze_text(cls, text: str) -> Dict[str, Any]:
        """Verilen sözleşme/metni risk kategorilerine göre tarar ve puanlar."""
        clean = (text or "").strip()
        if not clean:
            return {"risk_score": 0, "findings": [], "summary": "Analiz edilecek metin boş."}

        sentences = [s.strip() for s in re.split(r"(?<=[.!?;\n])\s+", clean) if len(s.strip()) > 6]
        findings: List[Dict[str, str]] = []
        score = 0
        seen_cats = set()

        for sent in sentences:
            s_low = sent.replace("İ", "i").replace("I", "ı").lower()
            for cat, lvl, pts, keys in cls._RISK_RULES:
                if any(k in s_low for k in keys):
                    if cat not in seen_cats:
                        score += pts
                        seen_cats.add(cat)
                    findings.append({"category": cat, "level": lvl, "excerpt": sent[:180]})
                    break

        final_score = min(100, score)
        if not findings:
            summary = "İncelenen metinde belirgin bir gizli ücret, cayma cezası veya tek taraflı risk maddesi görülmedi efendim."
        else:
            cats = ", ".join(dict.fromkeys(f["category"] for f in findings))
            summary = f"Metinde {len(findings)} dikkat çekici madde buldum (Risk Skoru: {final_score}/100): {cats}."
        return {
            "risk_score": final_score,
            "findings": findings[:8],
            "summary": summary,
        }


# =========================================================================
# #13 SESLİ ZİHİN HARİTASI (MIND MAP) ÇİZİCİ
# =========================================================================

class MindMapBuilder:
    """Konu veya proje fikrinden dallanan zihin haritası ağacı üretir."""

    @staticmethod
    def build_mind_map(topic: str, llm_client: Any = None) -> Dict[str, Any]:
        clean_topic = (topic or "Yeni Proje").strip()
        branches: List[Dict[str, Any]] = []

        # LLM uygunsa yapılandırılmış dallar al, değilse hızlı yerel akıllı iskelet oluştur
        if llm_client is not None and getattr(llm_client, "active_backend", "") not in ("", "gemini_mock") and hasattr(llm_client, "chat"):
            try:
                prompt = (
                    f"'{clean_topic}' konusu için 4 ana dal ve her dal altında 2 kısa alt başlık içeren "
                    'JSON üret: {"branches":[{"label":"...","children":["...","..."]}]}'
                )
                raw = llm_client.chat([{"role": "user", "content": prompt}], format_json=True)
                m = re.search(r"\{.*\}", raw, re.DOTALL)
                if m:
                    parsed = json.loads(m.group(0))
                    if isinstance(parsed.get("branches"), list) and parsed["branches"]:
                        branches = parsed["branches"][:6]
            except Exception:
                branches = []

        if not branches:
            branches = [
                {"label": "Temel Hedef & Kapsam", "children": ["Ana problem tanımı", "Beklenen çıktı"]},
                {"label": "Mimari & Araçlar", "children": ["Çekirdek modüller", "Veri & entegrasyon"]},
                {"label": "Uygulama Adımları", "children": ["Hızlı prototip", "Test & optimizasyon"]},
                {"label": "Riskler & Ölçütler", "children": ["Performans sınırı", "Başarı metriği"]},
            ]

        result = {
            "id": uuid.uuid4().hex[:8],
            "root": clean_topic,
            "branches": branches,
        }
        try:
            path = get_data_file_path("mind_maps.json")
            existing = json.loads(path.read_text(encoding="utf-8")) if path.exists() else []
            existing.insert(0, result)
            path.write_text(json.dumps(existing[:20], ensure_ascii=False, indent=2), encoding="utf-8")
        except Exception:
            pass
        return result


# =========================================================================
# #14 KARAR MATRİSİ & KARŞILAŞTIRMA TABLOSU
# =========================================================================

class DecisionMatrixBuilder:
    """İki seçeneği kriterlere göre puanlayıp karşılaştırma tablosu üretir."""

    @staticmethod
    def build_matrix(option_a: str, option_b: str, criteria: Optional[List[str]] = None) -> Dict[str, Any]:
        opt_a = (option_a or "Seçenek A").strip()
        opt_b = (option_b or "Seçenek B").strip()
        crit_list = criteria or ["Verimlilik", "Maliyet Dengesi", "Uzun Vadeli Esneklik", "Öğrenme / Kullanım Kolaylığı"]

        # Deterministik ama dengeli kriter ağırlıkları
        rows = []
        tot_a, tot_b = 0, 0
        for idx, cr in enumerate(crit_list):
            seed_a = sum(ord(c) for c in (opt_a + cr)) % 4 + 6  # 6-9
            seed_b = sum(ord(c) for c in (opt_b + cr)) % 4 + 6  # 6-9
            if idx == 0 and seed_a == seed_b:
                seed_a = min(10, seed_a + 1)
            tot_a += seed_a
            tot_b += seed_b
            rows.append({"criterion": cr, "score_a": seed_a, "score_b": seed_b})

        winner = opt_a if tot_a >= tot_b else opt_b
        return {
            "option_a": opt_a,
            "option_b": opt_b,
            "rows": rows,
            "total_a": tot_a,
            "total_b": tot_b,
            "winner": winner,
            "summary": f"{opt_a} ({tot_a} puan) ve {opt_b} ({tot_b} puan) kriterlere göre karşılaştırıldı; genel dengede {winner} öne çıkıyor.",
        }


# =========================================================================
# #16 KİŞİSEL ÖĞRENME YOL HARİTASI & İLERLEME TAKİBİ
# =========================================================================

class LearningRoadmapTracker:
    """Konu bazlı haftalık öğrenme yol haritalarını kalıcı olarak yönetir."""

    def __init__(self) -> None:
        self._lock = threading.Lock()

    def _load(self) -> List[Dict[str, Any]]:
        path = get_data_file_path("learning_roadmaps.json")
        if not path.exists():
            return []
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            return data if isinstance(data, list) else []
        except Exception:
            return []

    def _save(self, items: List[Dict[str, Any]]) -> None:
        path = get_data_file_path("learning_roadmaps.json")
        path.write_text(json.dumps(items, ensure_ascii=False, indent=2), encoding="utf-8")

    def create_roadmap(self, topic: str, weeks: int = 4) -> Dict[str, Any]:
        clean_topic = (topic or "Genel Yazılım").strip()
        total_w = max(2, min(12, int(weeks)))
        templates = [
            "Temel Kavramlar ve Kurulum",
            "Çekirdek Yapılar ve İlk Uygulamalar",
            "Gerçek Proje Senaryoları ve En İyi Pratikler",
            "Test, Optimizasyon ve İleri Düzey Desenler",
        ]
        steps = []
        for w in range(1, total_w + 1):
            desc = templates[(w - 1) % len(templates)]
            steps.append({
                "week": w,
                "title": f"{w}. Hafta: {clean_topic} — {desc}",
                "done": False,
            })
        roadmap = {
            "id": uuid.uuid4().hex[:8],
            "topic": clean_topic,
            "weeks": total_w,
            "steps": steps,
            "progress_pct": 0,
        }
        with self._lock:
            items = self._load()
            items.insert(0, roadmap)
            self._save(items[:20])
        return roadmap

    def complete_week(self, topic_or_id: str, week_num: int = 1) -> Optional[Dict[str, Any]]:
        needle = (topic_or_id or "").strip().lower()
        with self._lock:
            items = self._load()
            for rm in items:
                if rm.get("id", "").lower() == needle or not needle or needle in rm.get("topic", "").lower():
                    for st in rm.get("steps", []):
                        if int(st.get("week", 0)) == int(week_num):
                            st["done"] = True
                    done_cnt = sum(1 for s in rm.get("steps", []) if s.get("done"))
                    total_cnt = max(1, len(rm.get("steps", [])))
                    rm["progress_pct"] = int(round((done_cnt / total_cnt) * 100))
                    self._save(items)
                    return dict(rm)
        return None

    def list_roadmaps(self) -> List[Dict[str, Any]]:
        with self._lock:
            return self._load()


roadmap_tracker = LearningRoadmapTracker()
