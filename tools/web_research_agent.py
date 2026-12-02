"""
Özellik 9, 10, 11 ve 12: İnternet, Medya, Canlı Döviz/Altın/Kripto, Haber ve Wikipedia Araştırma Ajanı
(tools/web_research_agent.py)
Neden ayrı bir modül: Dış web servisleri, RSS beslemeleri, finans API'leri ve
ansiklopedik araştırma işlemlerini tek bir modülde toplamak için (SRP).
"""

import os
import re
import webbrowser
import xml.etree.ElementTree as ET
from urllib.parse import quote
import requests
from core.logger import logger


class WebResearchAgent:
    """
    Özellik 9 : YouTube & Web Otomatik Arama ve Oynatma (play_or_search_web)
    Özellik 10: Canlı Döviz, Altın ve Kripto Takibi (get_market_rates)
    Özellik 11: Güncel Haber Brifingi - RSS (get_news_briefing)
    Özellik 12: Wikipedia & Canlı Web Araştırma Agent'ı (research_topic)
    """

    HEADERS = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) JarvisAssistant/3.0"
    }

    # --- ÖZELLİK 9: YOUTUBE & TARAYICIDA OTOMATİK ARAMA VE OYNATMA ---
    def play_or_search_web(self, query: str, platform: str = "google") -> str:
        """
        YouTube'da doğrudan ilk eşleşen videoyu bulup oynatır veya Google'da arama sayfası açar.
        """
        clean_q = query.strip()
        if not clean_q:
            return "Aranacak ifade belirtilmedi efendim."

        plat = (platform or "google").lower().strip()
        encoded_q = quote(clean_q)
        is_test = os.environ.get("JARVIS_TEST_MODE") == "1"

        if "youtube" in plat or "video" in plat:
            search_url = f"https://www.youtube.com/results?search_query={encoded_q}"
            target_url = search_url

            # İlk videoyu doğrudan açmak için videoId'yi çekmeyi dene
            if not is_test:
                try:
                    resp = requests.get(search_url, headers=self.HEADERS, timeout=5)
                    if resp.status_code == 200:
                        match = re.search(r'"videoId":"([a-zA-Z0-9_-]{11})"', resp.text)
                        if match:
                            video_id = match.group(1)
                            target_url = f"https://www.youtube.com/watch?v={video_id}"
                except Exception:
                    pass
                webbrowser.open(target_url)

            logger.info({"platform": "youtube", "query": clean_q}, "YouTube media search opened")
            return f"YouTube üzerinde '{clean_q}' araması başlatıldı ve video açıldı efendim."

        # Google Web Araması
        google_url = f"https://www.google.com/search?q={encoded_q}"
        if not is_test:
            webbrowser.open(google_url)

        logger.info({"platform": "google", "query": clean_q}, "Google web search opened")
        return f"Google üzerinde '{clean_q}' araması tarayıcınızda açıldı efendim."

    # --- ÖZELLİK 10: CANLI DÖVİZ, ALTIN VE KRİPTO TAKİBİ ---
    def get_market_rates(self) -> str:
        """
        Anlık Dolar (USD), Euro (EUR), Gram Altın ve Bitcoin (BTC) verilerini canlı API'lerden çeker.
        """
        try:
            fx_res = requests.get("https://open.er-api.com/v6/latest/USD", timeout=6)
            usd_try = 0.0
            eur_try = 0.0
            gbp_try = 0.0

            if fx_res.status_code == 200:
                rates = fx_res.json().get("rates", {})
                usd_try = float(rates.get("TRY", 0.0))
                eur_usd = float(rates.get("EUR", 1.0))
                gbp_usd = float(rates.get("GBP", 1.0))
                if usd_try > 0 and eur_usd > 0:
                    eur_try = usd_try / eur_usd
                if usd_try > 0 and gbp_usd > 0:
                    gbp_try = usd_try / gbp_usd

            btc_usd = 0
            gram_gold_try = 0
            try:
                cg_res = requests.get(
                    "https://api.coingecko.com/api/v3/simple/price",
                    params={"ids": "bitcoin,pax-gold", "vs_currencies": "usd,try"},
                    timeout=5,
                )
                if cg_res.status_code == 200:
                    cg_data = cg_res.json()
                    btc_usd = round(cg_data.get("bitcoin", {}).get("usd", 0))
                    ounce_try = float(cg_data.get("pax-gold", {}).get("try", 0.0))
                    if ounce_try > 0:
                        # 1 troy ons = 31.1035 gram
                        gram_gold_try = round(ounce_try / 31.1035)
            except Exception:
                pass

            if usd_try <= 0:
                return "Piyasa servislerine şu an ulaşılamıyor efendim, lütfen biraz sonra tekrar deneyin."

            parts = [
                f"Dolar {usd_try:.2f} TL".replace(".", ","),
                f"Euro {eur_try:.2f} TL".replace(".", ","),
                f"Sterlin {gbp_try:.2f} TL".replace(".", ","),
            ]
            if gram_gold_try > 0:
                parts.append(f"Gram Altın yaklaşık {gram_gold_try} TL")
            if btc_usd > 0:
                parts.append(f"Bitcoin {btc_usd} Dolar")

            logger.info({"usd_try": round(usd_try, 2)}, "Live market rates fetched")
            return "Canlı piyasa verileri efendim: " + ", ".join(parts) + "."
        except Exception as e:
            logger.error({"error": str(e)}, "Failed to fetch market rates")
            return f"Döviz ve piyasa bilgileri alınırken hata oluştu: {str(e)}"

    # --- ÖZELLİK 11: GÜNCEL HABER BRİFİNGİ (RSS) ---
    def get_news_briefing(self, category: str = "gündem", limit: int = 5) -> str:
        """
        Google Haberler Türkiye RSS beslemesinden son dakika başlıklarını çeker ve özetler.
        """
        cat = (category or "gündem").lower().strip()
        if any(w in cat for w in ["teknoloji", "bilim", "yapay zeka", "tech"]):
            rss_url = "https://news.google.com/rss/search?q=teknoloji+OR+bilim&hl=tr&gl=TR&ceid=TR:tr"
            label = "Teknoloji ve Bilim"
        elif any(w in cat for w in ["ekonomi", "finans", "borsa"]):
            rss_url = "https://news.google.com/rss/search?q=ekonomi+OR+piyasa&hl=tr&gl=TR&ceid=TR:tr"
            label = "Ekonomi"
        else:
            rss_url = "https://news.google.com/rss?hl=tr&gl=TR&ceid=TR:tr"
            label = "Türkiye Gündemi"

        try:
            resp = requests.get(rss_url, headers=self.HEADERS, timeout=6)
            if resp.status_code != 200:
                return "Haber bülteni servisine şu an ulaşılamıyor efendim."

            root = ET.fromstring(resp.content)
            headlines = []
            for item in root.findall(".//item")[:limit]:
                title_el = item.find("title")
                if title_el is not None and title_el.text:
                    # Sondaki "- Kaynak Adı" kısmını sadeleştir
                    clean_title = title_el.text.split(" - ")[0].strip()
                    headlines.append(clean_title)

            if not headlines:
                return f"{label} kategorisinde güncel başlık bulunamadı efendim."

            logger.info({"category": label, "count": len(headlines)}, "News briefing fetched")
            numbered = [f"{idx + 1}) {h}" for idx, h in enumerate(headlines)]
            return f"Güncel {label} haber başlıkları efendim: " + " | ".join(numbered)
        except Exception as e:
            logger.error({"error": str(e)}, "Failed to fetch RSS news briefing")
            return f"Haber brifingi alınırken hata oluştu: {str(e)}"

    # --- ÖZELLİK 12: WIKIPEDIA & CANLI WEB ARAŞTIRMA AGENT'I ---
    def research_topic(self, topic: str) -> str:
        """
        Türkçe Wikipedia API üzerinden sorulan kavramı/kişiyi/konuyu araştırır ve özetler.
        """
        clean_topic = topic.strip()
        if not clean_topic:
            return "Araştırılacak konu belirtilmedi efendim."

        try:
            # 1. Wikipedia'da en uygun makale başlığını bul
            search_res = requests.get(
                "https://tr.wikipedia.org/w/api.php",
                params={
                    "action": "query",
                    "list": "search",
                    "srsearch": clean_topic,
                    "format": "json",
                    "srlimit": 1,
                },
                headers=self.HEADERS,
                timeout=6,
            )
            if search_res.status_code != 200:
                return f"'{clean_topic}' konusu araştırılırken Wikipedia servisine ulaşılamadı."

            search_items = search_res.json().get("query", {}).get("search", [])
            if not search_items:
                return f"Wikipedia üzerinde '{clean_topic}' hakkında doğrudan bir madde bulunamadı efendim."

            page_title = search_items[0].get("title", clean_topic)
            encoded_title = quote(page_title.replace(" ", "_"))

            # 2. Makale özetini çek
            sum_res = requests.get(
                f"https://tr.wikipedia.org/api/rest_v1/page/summary/{encoded_title}",
                headers=self.HEADERS,
                timeout=6,
            )
            if sum_res.status_code == 200:
                extract = (sum_res.json().get("extract") or "").strip()
                if extract:
                    # İlk 3 cümleyi al ki sesli okunuşu akıcı olsun
                    sentences = re.split(r"(?<=[.!?])\s+", extract)
                    short_summary = " ".join(sentences[:3])
                    logger.info({"topic": page_title}, "Wikipedia topic researched")
                    return f"{page_title} hakkında araştırma özeti efendim: {short_summary}"

            return f"'{page_title}' maddesi bulundu ancak özet metni alınamadı efendim."
        except Exception as e:
            logger.error({"topic": clean_topic, "error": str(e)}, "Wikipedia research failed")
            return f"Araştırma yapılırken bağlantı hatası oluştu: {str(e)}"
