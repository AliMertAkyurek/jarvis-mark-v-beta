"""
J.A.R.V.I.S. // HUD Kayan Bilgi & RSS Haber Şeridi (tools/rss_ticker.py)
Özellik #15: Teknoloji, bilim ve gündem RSS akışlarını arka planda önbelleğe alır,
Mark VII HUD alt şeridinde kaydırır ve sesli okuma desteği sunar.
"""

import os
import threading
import time
import urllib.request
import xml.etree.ElementTree as ET
from typing import Any, Dict, List, Optional
from core.logger import logger

DEFAULT_FEEDS = [
    ("Bilim & Teknoloji", "https://www.trthaber.com/bilim_teknoloji_articles.rss"),
    ("HackerNews", "https://hnrss.org/frontpage?count=6"),
]

_FALLBACK_ITEMS: List[Dict[str, str]] = [
    {"source": "STARK LABS", "title": "J.A.R.V.I.S. Mark VII Nöral Çekirdek ve HUD Sistemleri Aktif"},
    {"source": "BİLİM", "title": "Kuantum ve Yapay Zeka Donanımlarında Yeni Verimlilik Rekorları"},
    {"source": "TEKNOLOJİ", "title": "Yerel Ses İşleme ve Multimodal Ekran Vizyonu Gerçek Zamanlı Modda"},
]


def parse_rss_xml(xml_bytes: bytes, source_name: str = "RSS", limit: int = 8) -> List[Dict[str, str]]:
    """RSS 2.0 veya Atom XML verisinden başlık listesini ayrıştırır."""
    items: List[Dict[str, str]] = []
    root = ET.fromstring(xml_bytes)

    # RSS 2.0 <channel>/<item>
    for item in root.findall(".//item")[:limit]:
        title_el = item.find("title")
        link_el = item.find("link")
        title = (title_el.text or "").strip() if title_el is not None else ""
        link = (link_el.text or "").strip() if link_el is not None else ""
        if title:
            items.append({"source": source_name, "title": title, "link": link})

    # Atom <entry> yedeği
    if not items:
        for entry in root.findall(".//{http://www.w3.org/2005/Atom}entry")[:limit]:
            title_el = entry.find("{http://www.w3.org/2005/Atom}title")
            title = (title_el.text or "").strip() if title_el is not None else ""
            if title:
                items.append({"source": source_name, "title": title, "link": ""})

    return items


class RssTicker:
    """Önbellekli ve kilitlenmeyen (non-blocking) HUD haber akışı yöneticisi."""

    def __init__(self, cache_ttl_sec: float = 300.0) -> None:
        self._lock = threading.Lock()
        self._ttl = cache_ttl_sec
        self._last_fetch_ts = 0.0
        self._fetching = False
        self._items: List[Dict[str, str]] = list(_FALLBACK_ITEMS)

    def _refresh_worker(self) -> None:
        collected: List[Dict[str, str]] = []
        for src_name, url in DEFAULT_FEEDS:
            try:
                req = urllib.request.Request(
                    url,
                    headers={"User-Agent": "Mozilla/5.0 (JarvisMarkVII HUD Ticker)"},
                )
                with urllib.request.urlopen(req, timeout=4.0) as resp:
                    raw = resp.read()
                collected.extend(parse_rss_xml(raw, src_name, limit=5))
            except Exception as err:
                logger.debug({"source": src_name, "error": str(err)}, "RSS fetch skipped")
        with self._lock:
            if collected:
                self._items = collected
            self._last_fetch_ts = time.time()
            self._fetching = False

    def get_items(self, force_refresh: bool = False) -> List[Dict[str, str]]:
        """HUD için güncel haber şeridi öğelerini döner; süresi dolmuşsa arka planda yeniler."""
        if os.environ.get("JARVIS_TEST_MODE") == "1":
            return list(_FALLBACK_ITEMS)

        now = time.time()
        should_spawn = False
        with self._lock:
            if force_refresh or ((now - self._last_fetch_ts) >= self._ttl and not self._fetching):
                self._fetching = True
                should_spawn = True
            current = list(self._items)

        if should_spawn:
            if force_refresh:
                self._refresh_worker()
                with self._lock:
                    return list(self._items)
            threading.Thread(target=self._refresh_worker, daemon=True).start()

        return current

    def describe_latest_headlines(self, limit: int = 3) -> str:
        """Sesli okuma için en güncel başlıkları kısa Türkçe özet olarak döner."""
        should_force = self._last_fetch_ts == 0.0 and os.environ.get("JARVIS_TEST_MODE") != "1"
        items = self.get_items(force_refresh=should_force)[:max(1, limit)]
        titles = [str(it.get("title", "")).strip().rstrip(".!?") for it in items if str(it.get("title", "")).strip()]
        if not titles:
            return "Şu anda haber akışında okunacak başlık bulunmuyor efendim."
        return "Son gündem başlıkları efendim. " + ". ".join(titles) + "."


rss_ticker = RssTicker()
