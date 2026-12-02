"""
J.A.R.V.I.S. // Sesli Senaryo Zincirleyici — Özel IFTTT Kuralları (tools/rule_chainer.py)
Özellik #9: Kullanıcının "X deyince A ve B'yi yap" şeklinde özel sesli tetikleyiciler
tanımlayıp tek komutla birden fazla sistem/HUD eylemini art arda çalıştırmasını sağlar.
"""

import json
import os
import re
import threading
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional
from core.logger import logger

BASE_DIR = Path(__file__).resolve().parent.parent
RULES_FILE = BASE_DIR / "data" / "ifttt_rules.json"

_ADD_RULE_RE = re.compile(
    r"(?:yeni\s+kural\s+ekle|kural\s+ekle|senaryo\s+ekle)\s*[:\-]?\s*(.+?)\s+(?:deyince|dediğimde|olunca)\s+(.+)",
    re.IGNORECASE,
)


def _normalize_tr(text: str) -> str:
    return (
        str(text or "")
        .replace("İ", "i")
        .replace("I", "ı")
        .lower()
        .replace("i\u0307", "i")
        .strip(" .,!?\"'")
    )


class RuleChainer:
    """Özel sesli IFTTT kurallarını yöneten thread-safe sınıf."""

    def __init__(self, rules_path: Optional[Path] = None) -> None:
        self._lock = threading.Lock()
        self._rules_path = rules_path or RULES_FILE
        self._rules: List[Dict[str, Any]] = []
        self._load()

    def _is_test_mode(self) -> bool:
        return os.environ.get("JARVIS_TEST_MODE") == "1"

    def _load(self) -> None:
        if self._is_test_mode():
            self._rules = [
                {
                    "id": "demo-evden",
                    "trigger": "evden çıkıyorum",
                    "actions": ["müziği durdur", "ekranı kilitle"],
                }
            ]
            return
        try:
            if self._rules_path.exists():
                data = json.loads(self._rules_path.read_text(encoding="utf-8"))
                if isinstance(data, list):
                    self._rules = data
                    return
        except Exception as err:
            logger.warning({"error": str(err)}, "Failed to load IFTTT rules")
        self._rules = []

    def _save(self) -> None:
        if self._is_test_mode():
            return
        try:
            self._rules_path.parent.mkdir(parents=True, exist_ok=True)
            self._rules_path.write_text(
                json.dumps(self._rules, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
        except Exception as err:
            logger.error({"error": str(err)}, "Failed to save IFTTT rules")

    def parse_rule_definition(self, text: str) -> Optional[Dict[str, Any]]:
        """Doğal Türkçe kural tanımlamasını (tetikleyici + eylem listesi) ayrıştırır."""
        m = _ADD_RULE_RE.search(str(text or "").strip())
        if not m:
            return None
        trigger = _normalize_tr(m.group(1))
        raw_actions = m.group(2).strip()
        steps = [
            s.strip(" .,;")
            for s in re.split(r"\s*(?:,|\bve\b|\bsorasında\b|\bardından\b|\bsonra\b)\s*", raw_actions, flags=re.IGNORECASE)
            if s and s.strip(" .,;")
        ]
        if not trigger or not steps:
            return None
        return {"trigger": trigger, "actions": steps}

    def add_rule(self, trigger: str, actions: List[str]) -> Dict[str, Any]:
        """Yeni bir sesli zincir kuralı ekler (aynı tetikleyici varsa günceller)."""
        norm_trig = _normalize_tr(trigger)
        clean_actions = [str(a).strip() for a in actions if str(a).strip()]
        if not norm_trig or not clean_actions:
            raise ValueError("Tetikleyici ve en az bir eylem gereklidir.")

        with self._lock:
            for r in self._rules:
                if r.get("trigger") == norm_trig:
                    r["actions"] = clean_actions
                    self._save()
                    logger.info({"rule_id": r["id"]}, "IFTTT rule updated")
                    return dict(r)
            new_rule = {
                "id": uuid.uuid4().hex[:8],
                "trigger": norm_trig,
                "actions": clean_actions,
            }
            self._rules.append(new_rule)
            self._save()
        logger.info({"rule_id": new_rule["id"]}, "IFTTT rule created")
        return dict(new_rule)

    def delete_rule(self, rule_id: str) -> bool:
        """Belirtilen ID'ye sahip kuralı siler."""
        with self._lock:
            before = len(self._rules)
            self._rules = [r for r in self._rules if r.get("id") != str(rule_id)]
            changed = len(self._rules) < before
            if changed:
                self._save()
        return changed

    def list_rules(self) -> List[Dict[str, Any]]:
        """Tanımlı tüm özel kuralları döner."""
        with self._lock:
            return [dict(r) for r in self._rules]

    def match_trigger(self, user_text: str) -> Optional[Dict[str, Any]]:
        """Kullanıcı komutu kayıtlı bir kural tetikleyicisiyle eşleşirse kuralı döner."""
        norm = _normalize_tr(user_text)
        if not norm:
            return None
        with self._lock:
            for r in self._rules:
                trig = _normalize_tr(r.get("trigger", ""))
                if trig and norm == trig:
                    return dict(r)
        return None


rule_chainer = RuleChainer()
