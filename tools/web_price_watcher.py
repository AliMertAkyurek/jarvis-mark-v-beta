"""
Özellik #9: Ürün Fiyat / İndirim & Web Sayfası Değişim Takipçisi (tools/web_price_watcher.py)
SOLID Prensipleri:
- Single Responsibility: İzlenen ürün URL'lerindeki fiyat düşüşlerini (JSON-LD, meta etiketleri,
  TL/USD/EUR desenleri) ve sayfa içerik/kelime değişikliklerini periyodik olarak denetler.
- Zero Extra Dependencies: Yalnızca Python standart kütüphanesi (html.parser, re, json, hashlib)
  ve requests kullanır; harici HTML ayrıştırıcı gerektirmez.
"""

from __future__ import annotations

import datetime
import hashlib
import html as html_lib
import json
import os
import re
import threading
import time
import uuid
from html.parser import HTMLParser
from typing import Any, Dict, List, Optional, Tuple

import requests

from core.logger import logger
from tools.json_store import get_data_file_path


class _VisibleTextParser(HTMLParser):
    """Script/style etiketlerini dışlayarak sayfadaki görünür metni ve meta fiyat etiketlerini toplar."""

    def __init__(self) -> None:
        super().__init__()
        self._skip_depth = 0
        self.text_parts: List[str] = []
        self.meta_prices: List[str] = []
        self.json_ld_blocks: List[str] = []
        self._in_json_ld = False
        self._json_buf: List[str] = []

    def handle_starttag(self, tag: str, attrs: List[Tuple[str, Optional[str]]]) -> None:
        t = tag.lower()
        attr_map = {str(k).lower(): (v or "") for k, v in attrs}
        if t == "script":
            if "ld+json" in attr_map.get("type", "").lower():
                self._in_json_ld = True
                self._json_buf = []
            self._skip_depth += 1
            return
        if t in ("style", "noscript"):
            self._skip_depth += 1
            return
        if t == "meta":
            prop = (attr_map.get("property") or attr_map.get("name") or attr_map.get("itemprop") or "").lower()
            if prop in ("product:price:amount", "og:price:amount", "price"):
                if attr_map.get("content"):
                    self.meta_prices.append(attr_map["content"])
        if attr_map.get("itemprop", "").lower() == "price" and attr_map.get("content"):
            self.meta_prices.append(attr_map["content"])

    def handle_endtag(self, tag: str) -> None:
        t = tag.lower()
        if t == "script" and self._in_json_ld:
            self._in_json_ld = False
            self.json_ld_blocks.append("".join(self._json_buf))
            self._json_buf = []
        if t in ("script", "style", "noscript") and self._skip_depth > 0:
            self._skip_depth -= 1

    def handle_data(self, data: str) -> None:
        if self._in_json_ld:
            self._json_buf.append(data)
            return
        if self._skip_depth == 0 and data:
            stripped = data.strip()
            if stripped:
                self.text_parts.append(stripped)


class WebPriceWatcher:
    """Fiyat hedefleri ve web sayfası değişiklikleri için aralıklı takipçi."""

    def __init__(self, poll_interval_sec: float = 300.0) -> None:
        self._lock = threading.Lock()
        self._interval = max(60.0, float(poll_interval_sec))
        self._last_poll_ts: float = 0.0

    def _load(self) -> List[Dict[str, Any]]:
        path = get_data_file_path("web_watches.json")
        if not path.exists():
            return []
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            return data if isinstance(data, list) else []
        except Exception:
            return []

    def _save(self, items: List[Dict[str, Any]]) -> None:
        path = get_data_file_path("web_watches.json")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(items, ensure_ascii=False, indent=2), encoding="utf-8")

    @staticmethod
    def _parse_price_number(raw: Any) -> Optional[float]:
        """Türkçe (1.499,90) ve uluslararası (1,499.90 / 49.99) sayı dizelerinden float üretir."""
        if raw is None:
            return None
        if isinstance(raw, (int, float)):
            val = float(raw)
            return val if val > 0 else None
        s = str(raw).strip()
        m = re.search(r"(\d[\d.,]*\d|\d+)", s)
        if not m:
            return None
        num_str = m.group(1)
        if "," in num_str and "." in num_str:
            # Son ayırıcı ondalık ayırıcıdır
            if num_str.rfind(",") > num_str.rfind("."):
                num_str = num_str.replace(".", "").replace(",", ".")
            else:
                num_str = num_str.replace(",", "")
        elif "," in num_str:
            parts = num_str.split(",")
            if len(parts[-1]) in (1, 2):
                num_str = num_str.replace(",", ".")
            else:
                num_str = num_str.replace(",", "")
        elif "." in num_str:
            parts = num_str.split(".")
            if len(parts[-1]) == 3 and len(parts) >= 2:
                num_str = num_str.replace(".", "")
        try:
            val = float(num_str)
            return round(val, 2) if val > 0 else None
        except Exception:
            return None

    @classmethod
    def _extract_price_from_json_obj(cls, obj: Any) -> Optional[float]:
        if isinstance(obj, dict):
            for k in ("price", "lowPrice", "highPrice"):
                if k in obj:
                    p = cls._parse_price_number(obj[k])
                    if p:
                        return p
            if "offers" in obj:
                p = cls._extract_price_from_json_obj(obj["offers"])
                if p:
                    return p
            for v in obj.values():
                if isinstance(v, (dict, list)):
                    p = cls._extract_price_from_json_obj(v)
                    if p:
                        return p
        elif isinstance(obj, list):
            for it in obj:
                p = cls._extract_price_from_json_obj(it)
                if p:
                    return p
        return None

    @classmethod
    def extract_price_from_html(cls, html: str) -> Optional[float]:
        """HTML içinden JSON-LD, meta fiyat etiketi veya TL/USD/EUR metin kalıplarıyla fiyat çıkarır."""
        if not html:
            return None
        parser = _VisibleTextParser()
        try:
            parser.feed(html)
        except Exception:
            pass

        # 1. JSON-LD <script type="application/ld+json">
        for block in parser.json_ld_blocks:
            try:
                parsed = json.loads(block.strip())
                p = cls._extract_price_from_json_obj(parsed)
                if p:
                    return p
            except Exception:
                continue

        # 2. Meta etiketleri (product:price:amount / itemprop="price")
        for mp in parser.meta_prices:
            p = cls._parse_price_number(mp)
            if p:
                return p

        # 3. Görünür metinde para birimi + sayı kalıpları
        visible_text = " ".join(parser.text_parts) if parser.text_parts else re.sub(r"<[^>]+>", " ", html)
        visible_text = html_lib.unescape(visible_text)
        patterns = (
            r"(\d[\d.,]*)\s*(?:TL|₺|USD|\$|EUR|€)",
            r"(?:₺|\$|€)\s*(\d[\d.,]*)",
        )
        for pat in patterns:
            m = re.search(pat, visible_text, flags=re.IGNORECASE)
            if m:
                p = cls._parse_price_number(m.group(1))
                if p:
                    return p
        return None

    @classmethod
    def extract_clean_text_hash(cls, html: str) -> Tuple[str, str]:
        """HTML gövdesinden script/style temizlenmiş kararlı SHA-256 özeti (16 hane) döner."""
        if not html:
            return "", ""
        parser = _VisibleTextParser()
        try:
            parser.feed(html)
        except Exception:
            pass
        text = " ".join(parser.text_parts) if parser.text_parts else re.sub(r"<[^>]+>", " ", html)
        normalized = " ".join(html_lib.unescape(text).split())
        digest = hashlib.sha256(normalized.encode("utf-8", errors="ignore")).hexdigest()[:16]
        return digest, normalized[:220]

    def add_watch(
        self,
        url: str,
        label: str = "",
        target_price: Optional[float] = None,
        keyword: str = "",
        mode: str = "auto",
    ) -> Dict[str, Any]:
        """Yeni bir ürün fiyatı veya web sayfası değişim takibi kaydeder."""
        clean_url = (url or "").strip()
        if not clean_url:
            raise ValueError("Takip edilecek URL boş olamaz")
        if not clean_url.startswith(("http://", "https://")):
            clean_url = "https://" + clean_url

        eff_mode = (mode or "auto").lower().strip()
        if eff_mode == "auto":
            eff_mode = "price" if target_price is not None else "change"

        entry = {
            "id": uuid.uuid4().hex[:8],
            "url": clean_url,
            "label": (label or clean_url).strip()[:64],
            "mode": eff_mode,
            "target_price": float(target_price) if target_price is not None else None,
            "keyword": (keyword or "").strip(),
            "last_price": None,
            "last_hash": "",
            "last_checked": "",
            "triggered": False,
            "trigger_reason": "",
            "enabled": True,
        }
        with self._lock:
            items = self._load()
            items.append(entry)
            self._save(items)
        logger.info({"id": entry["id"], "mode": eff_mode, "target": target_price}, "Web watch added")
        return entry

    def list_watches(self) -> List[Dict[str, Any]]:
        with self._lock:
            return self._load()

    def remove_watch(self, target: str) -> bool:
        t_low = (target or "").strip().lower()
        with self._lock:
            items = self._load()
            kept = [
                it for it in items
                if it.get("id", "").lower() != t_low
                and t_low not in str(it.get("label", "")).lower()
                and t_low not in str(it.get("url", "")).lower()
            ]
            if len(kept) == len(items):
                return False
            self._save(kept)
            return True

    def check_single_watch(
        self,
        watch: Dict[str, Any],
        html_override: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Tek bir takip kaydını indirir (veya html_override kullanır) ve tetiklenme durumunu döner."""
        html_txt = html_override
        if html_txt is None:
            resp = requests.get(
                watch["url"],
                timeout=8,
                headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/126.0"},
            )
            resp.raise_for_status()
            html_txt = resp.text

        now_str = datetime.datetime.now().strftime("%Y-%m-%d %H:%M")
        price = self.extract_price_from_html(html_txt)
        new_hash, preview = self.extract_clean_text_hash(html_txt)
        prev_hash = str(watch.get("last_hash", "") or "")
        target_p = watch.get("target_price")
        kw = str(watch.get("keyword", "") or "").strip()

        triggered = False
        reasons: List[str] = []

        if target_p is not None and price is not None and price <= float(target_p):
            triggered = True
            reasons.append(f"Fiyat hedefe düştü ({price} <= {target_p})")

        if kw and kw.lower() in preview.lower():
            triggered = True
            reasons.append(f"Anahtar kelime yakalandı: '{kw}'")

        if prev_hash and new_hash and new_hash != prev_hash and watch.get("mode") in ("change", "auto"):
            triggered = True
            reasons.append("Sayfa içeriği değişti")

        updated = dict(watch)
        if price is not None:
            updated["last_price"] = price
        if new_hash:
            updated["last_hash"] = new_hash
        updated["last_checked"] = now_str
        updated["triggered"] = triggered
        updated["trigger_reason"] = "; ".join(reasons)

        return {
            **updated,
            "current_price": price,
            "new_hash": new_hash,
            "triggered": triggered,
            "trigger_reason": updated["trigger_reason"],
        }

    def poll_if_due(
        self,
        force: bool = False,
        messaging_agent: Any = None,
    ) -> List[Dict[str, Any]]:
        """Aralık dolduğunda takip listesini kontrol eder; tetiklenenleri bildirir."""
        if os.environ.get("JARVIS_TEST_MODE") == "1" and not force:
            return []
        now = time.time()
        with self._lock:
            if not force and (now - self._last_poll_ts) < self._interval:
                return []
            self._last_poll_ts = now
            items = self._load()

        if not items:
            return []

        triggered_list: List[Dict[str, Any]] = []
        new_items: List[Dict[str, Any]] = []
        for it in items:
            if not it.get("enabled", True):
                new_items.append(it)
                continue
            try:
                checked = self.check_single_watch(it)
                new_items.append({k: checked[k] for k in it.keys() if k in checked} | {
                    "last_price": checked.get("last_price"),
                    "last_hash": checked.get("last_hash"),
                    "last_checked": checked.get("last_checked"),
                    "triggered": checked.get("triggered"),
                    "trigger_reason": checked.get("trigger_reason"),
                })
                if checked.get("triggered"):
                    triggered_list.append(checked)
            except Exception as e:
                logger.debug({"url": it.get("url", ""), "error": str(e)}, "WebPriceWatcher check failed")
                new_items.append(it)

        with self._lock:
            self._save(new_items)

        if triggered_list:
            try:
                from tools.alert_bus import alert_bus
                for tr in triggered_list:
                    msg = f"{tr.get('label', tr.get('url'))}: {tr.get('trigger_reason')}"
                    alert_bus.push(title="Web / Fiyat Takibi", message=msg, level="warning", source="web_watcher")
                    if messaging_agent is not None and hasattr(messaging_agent, "send_telegram_message"):
                        try:
                            messaging_agent.send_telegram_message(f"🔔 Web/Fiyat Uyarısı: {msg}")
                        except Exception:
                            pass
            except Exception:
                pass

        return triggered_list


web_price_watcher = WebPriceWatcher()
