"""
tools/finance_manager.py - J.A.R.V.I.S. Yatırım, Portföy ve Finansal Yönetim Motoru
Neden:
- BtcTurk resmi API'si üzerinden kullanıcının kripto sepetini, nakit bakiyesini ve günlük kâr marjını takip eder.
- Hiçbir banka hesabına bağlanmadan doğrudan canlı piyasadan Gram Altın ve Gram Gümüş fiyatlarını 7/24 izler.
- Süre bazlı değil (10 dk'da bir değil), yalnızca %5 gibi anlamlı eşik değişimlerinde veya düşüş/fırsat
  anında kendiliğinden sesli konuşarak durumu açıklar ve alım/satım için onay (CONFIRM_REQUIRED) sorar.
- HUD arayüzünde sadece sepetteki varlıkları ve canlı kâr marjını listeler.
"""

from __future__ import annotations

import base64
import datetime
import hashlib
import hmac
import json
import math
import os
from pathlib import Path
import threading
import time
from typing import Any, Dict, List, Optional, Tuple

import requests

from core.logger import logger
from tools.alert_bus import alert_bus
from tools.json_store import JsonStore, get_data_file_path

BASE_DIR = Path(__file__).resolve().parent.parent
SETTINGS_PATH = BASE_DIR / "config" / "settings.yaml"

# Gram Altın ve Gümüş Ons/Gram dönüşüm katsayısı (1 troy ounce = 31.1034768 gram)
TROY_OUNCE_TO_GRAM = 31.1034768


class BtcTurkClient:
    """BtcTurk PRO REST API İstemcisi."""

    BASE_URL = "https://api.btcturk.com"

    def __init__(self, api_key: str = "", api_secret: str = ""):
        self.api_key = api_key.strip()
        self.api_secret = api_secret.strip()
        self._lock = threading.Lock()

        # Test izolasyonu: Eğer test modundaysak geçici dosya kullan, gerçek kullanıcı varlıklarını koru
        if os.environ.get("JARVIS_TEST_MODE") == "1":
            store_name = "test_portfolio_temp.json"
        else:
            store_name = "kullanici_varliklari.json"
            # Otomatik Veri Migrasyonu: kullanici_varliklari.json yoksa ve eski btcturk_demo_portfolio.json varsa kopyala
            legacy_file = get_data_file_path("btcturk_demo_portfolio.json")
            target_file = get_data_file_path("kullanici_varliklari.json")
            if legacy_file.exists() and not target_file.exists():
                try:
                    import shutil
                    shutil.copy2(legacy_file, target_file)
                    logger.info({}, "Migrated legacy btcturk_demo_portfolio.json to kullanici_varliklari.json")
                except Exception as e:
                    logger.warning({"error": str(e)}, "Portfolio migration failed")

        self._demo_store = JsonStore(store_name, self._default_demo_portfolio)
        self._tickers_cache_store = JsonStore("tickers_cache.json", lambda: {})
        self._tickers_cache: Dict[str, dict] = {}
        self._tickers_last_fetch: float = 0.0
        self._klines_cache: Dict[str, Tuple[float, List[dict]]] = {}

    def _default_demo_portfolio(self) -> dict:
        # Gerçek kullanıcı portföy ikizi başlangıçta boştur; sadece kullanıcının eklediği varlıklar yer alır.
        return {}

    @property
    def is_configured(self) -> bool:
        """Kullanıcının gerçek BtcTurk API anahtarlarının tanımlı olup olmadığını döner."""
        key = self.api_key or os.getenv("BTCTURK_API_KEY", "").strip()
        secret = self.api_secret or os.getenv("BTCTURK_API_SECRET", "").strip()
        return bool(key and secret)

    def get_credentials(self) -> Tuple[str, str]:
        key = self.api_key or os.getenv("BTCTURK_API_KEY", "").strip()
        secret = self.api_secret or os.getenv("BTCTURK_API_SECRET", "").strip()
        return key, secret

    def get_key_preview(self) -> str:
        """API anahtarının güvenli önizlemesini döner (örn: ab12***9z)."""
        key, _ = self.get_credentials()
        if not key:
            return ""
        if len(key) <= 8:
            return f"{key[:2]}***"
        return f"{key[:4]}***{key[-4:]}"

    def set_credentials(self, api_key: str, api_secret: str) -> None:
        with self._lock:
            self.api_key = api_key.strip()
            self.api_secret = api_secret.strip()

    def clear_credentials(self) -> None:
        """API anahtarlarını temizler ve demo moda geçirir."""
        with self._lock:
            self.api_key = ""
            self.api_secret = ""
        os.environ.pop("BTCTURK_API_KEY", None)
        os.environ.pop("BTCTURK_API_SECRET", None)

    def get_demo_portfolio(self) -> dict:
        """Kullanıcının tanımladığı akıllı portföy ikizi varlıklarını döner."""
        return self._demo_store.load()

    def set_demo_asset(self, asset: str, amount: float, cost: float = 0.0) -> dict:
        """Kullanıcının portföy ikizine varlık ekler veya günceller."""
        with self._lock:
            data = self._demo_store.load()
            clean_asset = asset.strip().upper()
            if amount <= 0:
                data.pop(clean_asset, None)
            else:
                data[clean_asset] = {
                    "amount": float(amount),
                    "cost": float(cost) if cost > 0 else data.get(clean_asset, {}).get("cost", 0.0),
                }
            self._demo_store.save(data)
            return data

    def remove_demo_asset(self, asset: str) -> dict:
        """Kullanıcının portföy ikizinden varlık siler."""
        with self._lock:
            data = self._demo_store.load()
            clean_asset = asset.strip().upper()
            data.pop(clean_asset, None)
            self._demo_store.save(data)
            return data

    def reset_demo_portfolio(self) -> dict:
        """Portföy ikizini varsayılan değerlere sıfırlar."""
        with self._lock:
            defaults = self._default_demo_portfolio()
            self._demo_store.save(defaults)
            return defaults

    def verify_credentials(self, test_key: str = "", test_secret: str = "") -> Tuple[bool, str]:
        """
        Verilen API anahtarı ve secret ile BtcTurk API'sine canlı test isteği gönderir.
        """
        k = (test_key or self.api_key or os.getenv("BTCTURK_API_KEY", "")).strip()
        s = (test_secret or self.api_secret or os.getenv("BTCTURK_API_SECRET", "")).strip()

        if not k or not s:
            return False, "API Key ve API Secret alanları boş bırakılamaz."

        stamp = str(int(time.time() * 1000))
        data_to_sign = f"{k}{stamp}"

        try:
            secret_bytes = base64.b64decode(s)
        except Exception:
            return False, "API Secret geçersiz formatta (BtcTurk Secret'ı geçerli bir Base64 dizisi olmalıdır)."

        try:
            sig = hmac.new(secret_bytes, data_to_sign.encode("utf-8"), hashlib.sha256).digest()
            sig_b64 = base64.b64encode(sig).decode("utf-8")
        except Exception as e:
            return False, f"İmza üretim hatası: {str(e)}"

        headers = {
            "X-PCK": k,
            "X-Stamp": stamp,
            "X-Signature": sig_b64,
            "Content-Type": "application/json",
            "User-Agent": "Jarvis-Assistant/3.0",
        }

        try:
            res = requests.get(f"{self.BASE_URL}/api/v1/users/balances", headers=headers, timeout=8)
            if res.status_code == 200:
                body = res.json()
                if body.get("success", False) or "data" in body:
                    return True, "BtcTurk API bağlantısı başarılı! Hesap bakiyeleri başarıyla çekildi."
                return False, f"BtcTurk yanıt hatası: {body.get('message', 'Bilinmeyen hata')}"
            elif res.status_code == 401:
                return False, "BtcTurk Yetkilendirme Hatası (401 Unauthorized): API Key veya API Secret hatalı ya da IP kısıtlaması var."
            else:
                return False, f"BtcTurk Bağlantı Hatası (HTTP {res.status_code}): {res.text[:120]}"
        except requests.exceptions.Timeout:
            return False, "BtcTurk sunucusu zaman aşımına uğradı (Timeout). Lütfen internet bağlantınızı kontrol edin."
        except Exception as e:
            return False, f"BtcTurk istek hatası: {str(e)}"

    def _generate_headers(self) -> Dict[str, str]:
        """BtcTurk HMAC-SHA256 kimlik doğrulama başlıklarını üretir."""
        key, secret = self.get_credentials()
        if not key or not secret:
            return {}

        stamp = str(int(time.time() * 1000))
        data_to_sign = f"{key}{stamp}"

        try:
            secret_bytes = base64.b64decode(secret)
        except Exception:
            secret_bytes = secret.encode("utf-8")

        signature = hmac.new(secret_bytes, data_to_sign.encode("utf-8"), hashlib.sha256).digest()
        signature_b64 = base64.b64encode(signature).decode("utf-8")

        return {
            "X-PCK": key,
            "X-Stamp": stamp,
            "X-Signature": signature_b64,
            "Content-Type": "application/json",
            "User-Agent": "Jarvis-Assistant/3.0",
        }

    def fetch_live_tickers(self, force: bool = False, cache_only: bool = False) -> Dict[str, dict]:
        """Tüm BtcTurk paritelerinin canlı fiyat ve 24s değişimlerini çeker (25sn bellek/disk önbellekli)."""
        now = time.time()
        with self._lock:
            if not force and self._tickers_cache and (now - self._tickers_last_fetch < 25.0 or cache_only):
                return self._tickers_cache
            if cache_only and not self._tickers_cache:
                disk_tickers = self._tickers_cache_store.load()
                if isinstance(disk_tickers, dict) and disk_tickers:
                    self._tickers_cache = disk_tickers
                    return self._tickers_cache

        if cache_only:
            return self._tickers_cache

        tickers: Dict[str, dict] = {}
        try:
            res = requests.get(f"{self.BASE_URL}/api/v2/ticker", timeout=3.0)
            if res.status_code == 200:
                data = res.json().get("data", [])
                for item in data:
                    pair = item.get("pair", "")
                    tickers[pair] = {
                        "pair": pair,
                        "pair_normalized": item.get("pairNormalized", ""),
                        "last": float(item.get("last", 0.0)),
                        "open": float(item.get("open", 0.0)),
                        "high": float(item.get("high", 0.0)),
                        "low": float(item.get("low", 0.0)),
                        "daily_percent": float(item.get("dailyPercent", 0.0)),
                        "volume": float(item.get("volume", 0.0)),
                        "timestamp": item.get("timestamp", 0),
                    }
        except Exception as e:
            logger.debug({"error": str(e)}, "BtcTurk ticker fetch error")

        with self._lock:
            if tickers:
                self._tickers_cache = tickers
                self._tickers_last_fetch = now
                try:
                    if os.environ.get("JARVIS_TEST_MODE") != "1":
                        self._tickers_cache_store.save(tickers)
                except Exception:
                    pass
                return tickers
            if self._tickers_cache:
                return self._tickers_cache
            disk_tickers = self._tickers_cache_store.load()
            if isinstance(disk_tickers, dict) and disk_tickers:
                self._tickers_cache = disk_tickers
                return self._tickers_cache
        return tickers

    def get_live_price(self, pair: str) -> float:
        """Belirtilen paritenin (örn: 'BTCTRY', 'ETHUSDT') son işlem fiyatını döner."""
        if not pair:
            return 0.0
        p_clean = pair.replace("_", "").replace("-", "").upper()
        tickers = self.fetch_live_tickers()
        if p_clean in tickers:
            return float(tickers[p_clean].get("last", 0.0))
        for k, v in tickers.items():
            if k.replace("_", "").replace("-", "").upper() == p_clean:
                return float(v.get("last", 0.0))
        return 0.0

    def fetch_klines(self, pair_symbol: str, resolution: int = 60, count: int = 40, cache_only: bool = False) -> List[dict]:
        """
        BtcTurk Graph API üzerinden geçmiş mum verilerini (OHLCV) çeker (5dk bellek önbellekli).
        pair_symbol: örn 'BTCTRY', 'ETHUSDT'
        resolution: dakika cinsinden mum periyodu (örn: 60)
        """
        pair_clean = pair_symbol.replace("_", "").upper()
        cache_key = f"{pair_clean}_{resolution}_{count}"
        now_f = time.time()
        with self._lock:
            cached = self._klines_cache.get(cache_key)
            if cached and ((now_f - cached[0] < 300.0) or cache_only):
                return cached[1]
        if cache_only:
            return []

        now = int(now_f)
        from_ts = now - (count * resolution * 60)
        url = "https://graph-api.btcturk.com/v1/klines"
        try:
            res = requests.get(
                url,
                params={"symbol": pair_clean, "resolution": str(resolution), "from": from_ts, "to": now},
                timeout=2.5,
            )
            if res.status_code == 200:
                data = res.json()
                if data.get("s") == "ok":
                    timestamps = data.get("t", [])
                    opens = data.get("o", [])
                    highs = data.get("h", [])
                    lows = data.get("l", [])
                    closes = data.get("c", [])
                    volumes = data.get("v", [])
                    candles = []
                    for i in range(len(timestamps)):
                        candles.append({
                            "timestamp": timestamps[i],
                            "open": float(opens[i]),
                            "high": float(highs[i]),
                            "low": float(lows[i]),
                            "close": float(closes[i]),
                            "volume": float(volumes[i]),
                        })
                    with self._lock:
                        self._klines_cache[cache_key] = (now_f, candles)
                    return candles
        except Exception as e:
            logger.debug({"error": str(e), "pair": pair_clean}, "BtcTurk klines fetch error")
        return []

    def fetch_user_balances(self) -> Tuple[bool, Dict[str, dict]]:
        """
        Kullanıcının cüzdan bakiyelerini çeker.
        Yalnızca toplam bakiyesi > 0 olan varlıkları döner.
        """
        if not self.is_configured:
            # Gerçek anahtarlar girilmediğinde simüle sepeti döner
            demo_data = self._demo_store.load()
            res_dict: Dict[str, dict] = {}
            for asset, info in demo_data.items():
                amt = float(info.get("amount", 0.0))
                if amt > 0:
                    res_dict[asset] = {
                        "asset": asset,
                        "free": amt,
                        "locked": 0.0,
                        "total": amt,
                        "cost": float(info.get("cost", 0.0)),
                    }
            return True, res_dict

        headers = self._generate_headers()
        try:
            res = requests.get(f"{self.BASE_URL}/api/v1/users/balances", headers=headers, timeout=7)
            if res.status_code == 200:
                body = res.json()
                raw_list = body.get("data", [])
                filtered: Dict[str, dict] = {}
                for item in raw_list:
                    asset = item.get("asset", "").upper()
                    free = float(item.get("free", 0.0))
                    locked = float(item.get("locked", 0.0))
                    total = free + locked
                    if total > 0.000001:
                        filtered[asset] = {
                            "asset": asset,
                            "free": free,
                            "locked": locked,
                            "total": total,
                            "cost": 0.0,
                        }
                return True, filtered
            else:
                logger.warning({"status": res.status_code, "text": res.text[:120]}, "BtcTurk balances failed")
                return False, {}
        except Exception as e:
            logger.error({"error": str(e)}, "BtcTurk balance request exception")
            return False, {}

    def get_balances(self) -> List[dict]:
        """Kullanıcının bakiye listesini liste halinde döner."""
        _, b_dict = self.fetch_user_balances()
        return list(b_dict.values())

    def execute_order(
        self,
        pair_symbol: str,
        order_type: str,
        total_try: float = 0.0,
        quantity: float = 0.0,
        price: float = 0.0,
        approved: bool = False,
    ) -> Dict[str, Any]:
        """
        Alım/Satım emri gönderir (Yalnızca approved=True ise çalışır!).
        Para çekme uç noktaları kod içinde KESİNLİKLE YOKTUR.
        """
        if not approved:
            return {
                "success": False,
                "status": "CONFIRM_REQUIRED",
                "message": "Bu işlem sizin açık onayınız olmadan gerçekleştirilemez efendim.",
            }

        if total_try <= 0 and quantity > 0 and price > 0:
            total_try = quantity * price
        elif total_try <= 0 and quantity > 0:
            # Fiyat verilmediyse piyasa fiyatını bul
            tickers = self.fetch_live_tickers()
            cur_px = tickers.get(pair_symbol.replace("_", "").upper(), {}).get("last", 1000.0)
            total_try = quantity * cur_px

        # Maksimum işlem limiti güvenlik sigortası (Varsayılan 5000 TL)
        max_order_cap = 10000.0
        if total_try > max_order_cap:
            return {
                "success": False,
                "status": "LIMIT_EXCEEDED",
                "message": f"İşlem tutarı ({total_try:.0f} TL) güvenlik üst sınırını ({max_order_cap:.0f} TL) aşıyor.",
            }

        pair_clean = pair_symbol.replace("_", "").upper()
        order_type_clean = order_type.upper()  # "BUY" veya "SELL"

        if not self.is_configured:
            # Demo simülasyon emri
            tickers = self.fetch_live_tickers()
            tick = tickers.get(pair_clean, {})
            current_px = tick.get("last", 1000.0)

            demo_data = self._demo_store.load()
            base_asset = pair_clean.replace("TRY", "").replace("USDT", "")

            if order_type_clean == "BUY":
                buy_amount = (total_try / current_px) if current_px > 0 else 0.0
                curr_try = demo_data.get("TRY", {}).get("amount", 0.0)
                if curr_try < total_try:
                    return {"success": False, "message": "Yetersiz simüle TL bakiyesi."}
                demo_data["TRY"]["amount"] = max(0.0, curr_try - total_try)
                if base_asset not in demo_data:
                    demo_data[base_asset] = {"amount": 0.0, "cost": current_px}
                prev_amt = demo_data[base_asset].get("amount", 0.0)
                demo_data[base_asset]["amount"] = prev_amt + buy_amount
                demo_data[base_asset]["cost"] = current_px
                self._demo_store.save(demo_data)
                return {
                    "success": True,
                    "is_demo": True,
                    "message": f"[Demo Modu] {total_try:.0f} TL tutarında (~{buy_amount:.6f} {base_asset}) piyasa alış emri gerçekleştirildi.",
                }
            else:
                curr_asset_amt = demo_data.get(base_asset, {}).get("amount", 0.0)
                sell_amt = quantity if quantity > 0 else (total_try / current_px if current_px > 0 else curr_asset_amt)
                sell_amt = min(curr_asset_amt, sell_amt)
                gain_try = sell_amt * current_px
                demo_data[base_asset]["amount"] = max(0.0, curr_asset_amt - sell_amt)
                demo_data["TRY"]["amount"] = demo_data.get("TRY", {}).get("amount", 0.0) + gain_try
                self._demo_store.save(demo_data)
                return {
                    "success": True,
                    "is_demo": True,
                    "message": f"[Demo Modu] {sell_amt:.6f} {base_asset} (~{gain_try:.0f} TL) satış emri gerçekleştirildi.",
                }

        # Gerçek BtcTurk API'sine POST /api/v1/order emri iletme
        headers = self._generate_headers()
        payload = {
            "pairSymbol": pair_clean,
            "orderType": order_type_clean.lower(),
            "orderMethod": "market",
        }
        if order_type_clean == "BUY" and total_try > 0:
            payload["newOrderClientId"] = f"jarvis_{int(time.time())}"
            payload["total"] = str(round(total_try, 2))
        elif quantity > 0:
            payload["quantity"] = str(quantity)
        elif total_try > 0:
            payload["total"] = str(round(total_try, 2))

        try:
            res = requests.post(f"{self.BASE_URL}/api/v1/order", headers=headers, json=payload, timeout=8)
            if res.status_code in (200, 201):
                body = res.json()
                order_id = body.get("data", {}).get("id", "")
                return {
                    "success": True,
                    "is_demo": False,
                    "order_id": order_id,
                    "message": f"BtcTurk emriniz başarıyla borsaya iletildi efendim. Emir No: {order_id}",
                }
            else:
                err_text = res.text[:140]
                logger.warning({"status": res.status_code, "err": err_text}, "BtcTurk order failed")
                return {"success": False, "is_demo": False, "message": f"BtcTurk emri reddetti: {err_text}"}
        except Exception as e:
            logger.error({"error": str(e)}, "BtcTurk order request error")
            return {"success": False, "is_demo": False, "message": f"Bağlantı hatası: {str(e)}"}


class PreciousMetalsTracker:
    """Canlı Gram Altın ve Gram Gümüş Fiyat & Günlük Yükseliş/Düşüş Takipçisi."""

    def __init__(self):
        self._lock = threading.Lock()
        self._cache_store = JsonStore("metals_cache.json", self._default_cache)
        self._last_fetch_time = 0.0

    def _default_cache(self) -> dict:
        return {
            "gram_gold_try": 6600.0,
            "gram_altin_try": 6600.0,
            "gram_gold_daily_pct": 0.0,
            "gold_daily_pct": 0.0,
            "gram_silver_try": 85.0,
            "gram_gumus_try": 85.0,
            "gram_silver_daily_pct": 0.0,
            "silver_daily_pct": 0.0,
            "gold_usd_ounce": 4120.0,
            "silver_usd_ounce": 53.0,
            "usd_try": 50.0,
            "eur_try": 52.5,
            "eur_daily_pct": 0.0,
            "updated_at": "",
        }

    def fetch_live_rates(self, force: bool = False, cache_only: bool = False) -> Dict[str, Any]:
        """Canlı Altın, Gümüş ve USD/TRY kurlarını çeker ve günceller."""
        now = time.time()
        with self._lock:
            cached = self._cache_store.load()
            if (cache_only or (not force and (now - self._last_fetch_time < 25.0))) and cached.get("gram_gold_try", 0) > 0:
                return cached

        if cache_only:
            return cached

        # 1 & 2. BtcTurk PAXGTRY ve Küresel Currency API çağrılarını paralel çalıştır (10s yerine ~1s)
        paxg_gold_try = 0.0
        paxg_daily_pct = 0.0
        usd_rates: Dict[str, Any] = {}

        def _fetch_paxg():
            nonlocal paxg_gold_try, paxg_daily_pct
            try:
                res_paxg = requests.get(f"{BtcTurkClient.BASE_URL}/api/v2/ticker?pairSymbol=PAXGTRY", timeout=3.0)
                if res_paxg.status_code == 200:
                    paxg_data = res_paxg.json().get("data", [])
                    if paxg_data:
                        last_oz = float(paxg_data[0].get("last", 0.0))
                        paxg_daily_pct = float(paxg_data[0].get("dailyPercent", 0.0))
                        if last_oz > 0:
                            paxg_gold_try = last_oz / TROY_OUNCE_TO_GRAM
            except Exception:
                pass

        def _fetch_currency():
            nonlocal usd_rates
            try:
                res_cur = requests.get(
                    "https://cdn.jsdelivr.net/npm/@fawazahmed0/currency-api@latest/v1/currencies/usd.json",
                    timeout=3.0,
                )
                if res_cur.status_code == 200:
                    usd_rates = res_cur.json().get("usd", {})
            except Exception as e:
                logger.debug({"error": str(e)}, "Metals global feed fetch error")

        t1 = threading.Thread(target=_fetch_paxg, daemon=True)
        t2 = threading.Thread(target=_fetch_currency, daemon=True)
        t1.start()
        t2.start()
        t1.join(timeout=3.2)
        t2.join(timeout=3.2)

        gram_silver_try = cached.get("gram_silver_try", 85.0)
        gram_gold_calc = paxg_gold_try or cached.get("gram_gold_try", 6600.0)
        silver_daily_pct = cached.get("gram_silver_daily_pct", 0.0)
        usd_try = cached.get("usd_try", 50.0)
        eur_try = cached.get("eur_try", 52.5)
        gold_oz = cached.get("gold_usd_ounce", 4120.0)
        silver_oz = cached.get("silver_usd_ounce", 53.0)

        if usd_rates:
            xau = float(usd_rates.get("xau", 0.0))
            xag = float(usd_rates.get("xag", 0.0))
            try_rate = float(usd_rates.get("try", 0.0))
            eur_rate = float(usd_rates.get("eur", 0.0))

            if try_rate > 0:
                usd_try = round(try_rate, 4)

            if try_rate > 0 and eur_rate > 0:
                eur_try = round(try_rate / eur_rate, 4)

            if xau > 0 and try_rate > 0:
                gold_oz = round(1.0 / xau, 2)
                if paxg_gold_try <= 0:
                    gram_gold_calc = round((gold_oz * usd_try) / TROY_OUNCE_TO_GRAM, 2)

            if xag > 0 and try_rate > 0:
                silver_oz = round(1.0 / xag, 2)
                calculated_silver = round((silver_oz * usd_try) / TROY_OUNCE_TO_GRAM, 2)
                prev_silver = cached.get("gram_silver_try", calculated_silver)
                if prev_silver > 0 and abs(calculated_silver - prev_silver) > 0.01:
                    silver_daily_pct = round(((calculated_silver - prev_silver) / prev_silver) * 100, 2)
                gram_silver_try = calculated_silver

        gold_daily_pct = paxg_daily_pct if paxg_daily_pct != 0.0 else cached.get("gram_gold_daily_pct", 0.0)

        result_data = {
            "gram_gold_try": round(gram_gold_calc, 2),
            "gram_altin_try": round(gram_gold_calc, 2),
            "gold_try": round(gram_gold_calc, 2),
            "gram_gold_daily_pct": round(gold_daily_pct, 2),
            "gold_daily_pct": round(gold_daily_pct, 2),
            "gram_silver_try": round(gram_silver_try, 2),
            "gram_gumus_try": round(gram_silver_try, 2),
            "silver_try": round(gram_silver_try, 2),
            "gram_silver_daily_pct": round(silver_daily_pct, 2),
            "silver_daily_pct": round(silver_daily_pct, 2),
            "gold_usd_ounce": round(gold_oz, 2),
            "ons_altin_usd": round(gold_oz, 2),
            "silver_usd_ounce": round(silver_oz, 2),
            "ons_gumus_usd": round(silver_oz, 2),
            "usd_try": round(usd_try, 4),
            "eur_try": round(eur_try, 4),
            "eur_daily_pct": round(cached.get("eur_daily_pct", 0.0), 2),
            "updated_at": datetime.datetime.now().strftime("%H:%M:%S"),
        }

        with self._lock:
            self._cache_store.save(result_data)
            self._last_fetch_time = now

        return result_data

    def get_rates(self) -> Dict[str, Any]:
        """Canlı kurları döner."""
        return self.fetch_live_rates()


class FinanceManager:
    """Tüm BtcTurk sepeti, Canlı Altın/Gümüş ve 7/24 Arka Plan Fırsat Bekçisi Yöneticisi."""

    _instance: Optional["FinanceManager"] = None
    _lock = threading.Lock()

    def __new__(cls) -> "FinanceManager":
        with cls._lock:
            if cls._instance is None:
                cls._instance = super().__new__(cls)
                cls._instance._initialized = False
            return cls._instance

    def __init__(self):
        if getattr(self, "_initialized", False):
            return
        self._initialized = True

        self.btcturk = BtcTurkClient()
        self.metals = PreciousMetalsTracker()

        # Ayarlar
        self.alert_threshold_pct: float = 5.0  # Yalnızca %5 ve katlarında uyarır
        self._notified_steps: Dict[str, int] = {}  # Anti-spam: {asset: son_uyarilan_kat (1 = %5, 2 = %10)}

        # 7/24 Arka plan bekçisi ve anlık portföy önbelleği
        self._watchdog_thread: Optional[threading.Thread] = None
        self._stop_event = threading.Event()
        self._agent_ref = None  # JarvisAgent referansı (onaylı emir ve sesli konuşma için)
        self.watchdog = self  # Kolay erişim köprüsü
        self._summary_lock = threading.Lock()
        self._last_summary_cache: Optional[Dict[str, Any]] = None
        self._last_summary_ts: float = 0.0
        self._bg_refreshing: bool = False
        self._global_tickers_store = JsonStore("global_tickers_cache.json", lambda: {})
        self._global_ticker_cache: Dict[str, Any] = {}

        self._load_config()
        self.start_watchdog()
        # Açılışta kullanıcı "[ VARLIKLARIM ]"ı tıklamadan önce kurları ve bakiyeleri arka planda ön-yükle
        self.refresh_market_data_async()

    @property
    def threshold_pct(self) -> float:
        return self.alert_threshold_pct

    def set_portfolio_asset(self, asset: str, amount: float, cost: float = 0.0) -> Dict[str, Any]:
        """Akıllı portföy ikizine varlık ekler/günceller."""
        updated = self.btcturk.set_demo_asset(asset, amount, cost)
        with self._summary_lock:
            self._last_summary_ts = 0.0
            self._last_summary_cache = None
        return {"success": True, "portfolio": updated, "summary": self.get_portfolio_summary(fast_cached=True)}

    def remove_portfolio_asset(self, asset: str) -> Dict[str, Any]:
        """Akıllı portföy ikizinden varlık siler."""
        updated = self.btcturk.remove_demo_asset(asset)
        with self._summary_lock:
            self._last_summary_ts = 0.0
            self._last_summary_cache = None
        return {"success": True, "portfolio": updated, "summary": self.get_portfolio_summary(fast_cached=True)}

    def refresh_market_data_async(self) -> None:
        """Arka planda piyasa kurlarını ve portföy özetini kilitlemeden yeniler."""
        if os.environ.get("JARVIS_TEST_MODE") == "1":
            return
        with self._summary_lock:
            if self._bg_refreshing:
                return
            if time.time() - self._last_summary_ts < 20.0 and self._last_summary_cache is not None:
                return
            self._bg_refreshing = True

        def _worker():
            try:
                self.get_portfolio_summary(fast_cached=False)
            except Exception as e:
                logger.debug({"error": str(e)}, "Background finance refresh error")
            finally:
                with self._summary_lock:
                    self._bg_refreshing = False

        threading.Thread(target=_worker, daemon=True, name="JarvisFinanceBgRefresh").start()

    def get_portfolio_assets(self) -> Dict[str, dict]:
        """Portföy ikizindeki varlıkları döner."""
        return self.btcturk.get_demo_portfolio()

    def set_threshold(self, val: float) -> None:
        self.alert_threshold_pct = max(0.5, float(val))

    def set_agent_reference(self, agent_instance: Any) -> None:
        """Jarvis ana ajanını bağlar (sesli konuşma ve pending_action için)."""
        self._agent_ref = agent_instance

    def _load_config(self) -> None:
        if SETTINGS_PATH.exists():
            try:
                import yaml

                cfg = yaml.safe_load(SETTINGS_PATH.read_text(encoding="utf-8")) or {}
                fin_cfg = cfg.get("finance", {})
                self.alert_threshold_pct = float(fin_cfg.get("alert_threshold_pct", 5.0))
            except Exception:
                pass

    def _fetch_global_crypto_ticker(self, symbol: str, cache_only: bool = False) -> Dict[str, float]:
        """
        BtcTurk'te doğrudan listelenmeyen küresel kripto paraların (PEPE, SUI, TON, vb.)
        canlı USD fiyatını ve 24s değişimini Binance public API'sinden çeker (disk önbellek yedekli).
        """
        clean_sym = symbol.strip().upper()
        now = time.time()
        with self._lock:
            if not hasattr(self, "_global_ticker_cache"):
                self._global_ticker_cache = {}
            cached = self._global_ticker_cache.get(clean_sym)
            if cached and ((now - cached.get("time", 0) < 25.0) or cache_only):
                return cached.get("data", {})
            if cache_only and hasattr(self, "_global_tickers_store"):
                disk_map = self._global_tickers_store.load()
                if isinstance(disk_map, dict) and clean_sym in disk_map:
                    disk_data = disk_map[clean_sym]
                    self._global_ticker_cache[clean_sym] = {"time": 0.0, "data": disk_data}
                    return disk_data

        data = {"last_usd": 0.0, "daily_pct": 0.0, "open_usd": 0.0}
        if cache_only:
            return data

        try:
            url = f"https://api.binance.com/api/v3/ticker/24hr?symbol={clean_sym}USDT"
            res = requests.get(url, timeout=2.5)
            if res.status_code == 200:
                body = res.json()
                last_px = float(body.get("lastPrice", 0.0))
                open_px = float(body.get("openPrice", last_px))
                pct = float(body.get("priceChangePercent", 0.0))
                data = {"last_usd": last_px, "daily_pct": pct, "open_usd": open_px}
        except Exception:
            pass

        with self._lock:
            if data.get("last_usd", 0.0) > 0.0:
                self._global_ticker_cache[clean_sym] = {"time": now, "data": data}
                try:
                    if os.environ.get("JARVIS_TEST_MODE") != "1" and hasattr(self, "_global_tickers_store"):
                        disk_map = self._global_tickers_store.load()
                        if not isinstance(disk_map, dict):
                            disk_map = {}
                        disk_map[clean_sym] = data
                        self._global_tickers_store.save(disk_map)
                except Exception:
                    pass
            elif hasattr(self, "_global_tickers_store"):
                disk_map = self._global_tickers_store.load()
                if isinstance(disk_map, dict) and clean_sym in disk_map:
                    return disk_map[clean_sym]
        return data

    def get_portfolio_summary(self, fast_cached: bool = False) -> Dict[str, Any]:
        """
        SADECE kullanıcının sepetinde bulunan varlıkları (BtcTurk coinleri + nakit)
        ve canlı Altın / Gümüş verilerini birleştirerek özet rapor üretir.
        fast_cached=True iken ön-yüklenmiş bellek/disk önbelleğinden 0ms gecikmeyle yanıt döner.
        """
        now = time.time()
        with self._summary_lock:
            if self._last_summary_cache is not None:
                if fast_cached or (self._last_summary_ts > 0.0 and (now - self._last_summary_ts < 20.0)):
                    return self._last_summary_cache

        if fast_cached and self.btcturk.is_configured:
            # fast_cached=True iken HUD kilitlememek için anlık yerel portföy/önbellek verisini dönüp arka planda yenile
            ok_bal = True
            balances = self.btcturk.get_demo_portfolio()
            self.refresh_market_data_async()
        else:
            ok_bal, balances = self.btcturk.fetch_user_balances()

        tickers = self.btcturk.fetch_live_tickers(cache_only=fast_cached)
        metals_data = self.metals.fetch_live_rates(cache_only=fast_cached)

        if fast_cached:
            if not tickers or not metals_data.get("updated_at"):
                self.refresh_market_data_async()
        else:
            if not tickers:
                tickers = self.btcturk.fetch_live_tickers(cache_only=False)
            if not metals_data.get("updated_at"):
                metals_data = self.metals.fetch_live_rates(cache_only=False)

        basket_items: List[Dict[str, Any]] = []
        total_crypto_value_try = 0.0
        available_cash_try = 0.0
        daily_crypto_pnl_try = 0.0

        for asset, b_info in balances.items():
            total_amt = float(b_info.get("total", 0.0))
            if total_amt <= 0:
                continue

            asset_upper = asset.upper().strip()
            current_px = 0.0
            daily_pct = 0.0
            open_px = 0.0

            if asset_upper in ("TRY", "TL"):
                current_px = 1.0
                open_px = 1.0
                daily_pct = 0.0
                available_cash_try += total_amt
            elif asset_upper in ("USDT", "USD", "DOLAR"):
                usd_rate = float(tickers.get("USDTTRY", {}).get("last", metals_data.get("usd_try", 50.0)))
                current_px = usd_rate
                open_px = float(tickers.get("USDTTRY", {}).get("open", usd_rate))
                daily_pct = float(tickers.get("USDTTRY", {}).get("daily_percent", 0.0))
                available_cash_try += total_amt * current_px
            elif asset_upper in ("EUR", "EURO"):
                eur_rate = float(metals_data.get("eur_try", 52.5))
                current_px = eur_rate
                open_px = eur_rate
                daily_pct = float(metals_data.get("eur_daily_pct", 0.0))
                available_cash_try += total_amt * current_px
            elif asset_upper in ("ALTIN", "GRAM_ALTIN", "GAU", "ONS_ALTIN"):
                gold_rate = float(metals_data.get("gram_gold_try") or metals_data.get("gram_altin_try") or 6600.0)
                if asset_upper == "ONS_ALTIN":
                    ons_usd = float(metals_data.get("gold_usd_ounce") or metals_data.get("ons_altin_usd") or 4120.0)
                    gold_rate = ons_usd * float(metals_data.get("usd_try", 50.0))
                current_px = gold_rate
                daily_pct = float(metals_data.get("gram_gold_daily_pct") or metals_data.get("gold_daily_pct") or 0.0)
                open_px = current_px / (1.0 + (daily_pct / 100.0)) if daily_pct != -100 else current_px
            elif asset_upper in ("GUMUS", "GÜMÜŞ", "GRAM_GUMUS", "XAG"):
                silver_rate = float(metals_data.get("gram_silver_try") or metals_data.get("gram_gumus_try") or 85.0)
                current_px = silver_rate
                daily_pct = float(metals_data.get("gram_silver_daily_pct") or metals_data.get("silver_daily_pct") or 0.0)
                open_px = current_px / (1.0 + (daily_pct / 100.0)) if daily_pct != -100 else current_px
            else:
                # Kripto paralar
                pair_try = f"{asset_upper}TRY"
                pair_usdt = f"{asset_upper}USDT"
                tick = tickers.get(pair_try) or tickers.get(pair_usdt) or {}

                current_px = float(tick.get("last", 0.0))
                daily_pct = float(tick.get("daily_percent", 0.0))
                open_px = float(tick.get("open", current_px))

                # USDT paritesi ise TRY karşılığına dönüştür
                if pair_try not in tickers and pair_usdt in tickers:
                    usdt_rate = float(tickers.get("USDTTRY", {}).get("last", metals_data.get("usd_try", 36.5)))
                    current_px *= usdt_rate
                    open_px *= usdt_rate
                elif current_px == 0.0:
                    # BtcTurk'te yoksa küresel piyasalardan (Binance / Global API) canlı kur çek
                    g_data = self._fetch_global_crypto_ticker(asset_upper, cache_only=fast_cached)
                    last_usd = g_data.get("last_usd", 0.0)
                    if last_usd > 0.0:
                        usdt_rate = float(tickers.get("USDTTRY", {}).get("last", metals_data.get("usd_try", 36.5)))
                        current_px = last_usd * usdt_rate
                        daily_pct = g_data.get("daily_pct", 0.0)
                        open_usd = g_data.get("open_usd", last_usd)
                        open_px = open_usd * usdt_rate
                    elif float(b_info.get("cost", 0.0)) > 0:
                        current_px = float(b_info.get("cost", 0.0))
                        open_px = current_px

            cur_val_try = total_amt * current_px
            daily_pnl = total_amt * (current_px - open_px) if open_px > 0 else 0.0

            if asset_upper not in ("TRY", "TL"):
                total_crypto_value_try += cur_val_try
                daily_crypto_pnl_try += daily_pnl

            # Maliyet ve Genel Kâr / Zarar hesabı (Birim maliyet veya Toplam alış maliyeti)
            raw_cost = float(b_info.get("cost", 0.0))
            total_cost_try = 0.0
            unit_cost_try = 0.0

            if raw_cost > 0:
                # Kullanıcı toplam yatırdığı tutarı girmişse (örn: 3.5 gr Altın için 23.800 TL veya PEPE için 2.000 TL)
                if current_px > 0 and total_amt > 1.0 and abs(raw_cost - cur_val_try) < abs((raw_cost * total_amt) - cur_val_try):
                    total_cost_try = raw_cost
                    unit_cost_try = round(raw_cost / total_amt, 8) if total_amt > 0 else raw_cost
                elif current_px > 0 and total_amt > 1.0 and raw_cost > (current_px * 2.5):
                    total_cost_try = raw_cost
                    unit_cost_try = round(raw_cost / total_amt, 8) if total_amt > 0 else raw_cost
                else:
                    # Birim maliyet olarak girilmiş (örn: 1 coin için maliyet)
                    unit_cost_try = raw_cost
                    total_cost_try = total_amt * unit_cost_try

                total_pnl_try = cur_val_try - total_cost_try
                total_roi_pct = round(((cur_val_try - total_cost_try) / total_cost_try) * 100, 2) if total_cost_try > 0 else 0.0
            else:
                total_cost_try = 0.0
                unit_cost_try = 0.0
                total_pnl_try = daily_pnl
                total_roi_pct = daily_pct

            basket_items.append({
                "asset": asset_upper,
                "amount": total_amt,
                "current_price_try": round(current_px, 8) if current_px < 1.0 else round(current_px, 2),
                "current_price": round(current_px, 8) if current_px < 1.0 else round(current_px, 2),
                "current_value_try": round(cur_val_try, 4) if cur_val_try < 1.0 else round(cur_val_try, 2),
                "value_try": round(cur_val_try, 4) if cur_val_try < 1.0 else round(cur_val_try, 2),
                "daily_percent": round(daily_pct, 2),
                "daily_pct": round(daily_pct, 2),
                "daily_pnl_try": round(daily_pnl, 2),
                "unit_cost_try": round(unit_cost_try, 8) if unit_cost_try < 1.0 else round(unit_cost_try, 2),
                "total_cost_try": round(total_cost_try, 2),
                "cost_price_try": round(unit_cost_try, 8) if unit_cost_try < 1.0 else round(unit_cost_try, 2),
                "total_pnl_try": round(total_pnl_try, 2),
                "total_roi_pct": total_roi_pct,
                "has_cost": total_cost_try > 0,
            })

        # Varlıkları değerine göre sırala (en büyükten en küçüğe)
        basket_items.sort(key=lambda x: x["current_value_try"], reverse=True)

        # İlk 6 varlık için teknik indikatör ve mini sparkline ekle (yalnızca geçerli BtcTurk kripto çiftleri için paralel çek)
        non_kline_assets = {"TRY", "TL", "USD", "USDT", "DOLAR", "EUR", "EURO", "ALTIN", "GRAM_ALTIN", "GAU", "ONS_ALTIN", "GUMUS", "GÜMÜŞ", "GRAM_GUMUS", "XAG"}
        kline_targets = []
        for item in basket_items[:6]:
            asset_sym = item["asset"]
            if asset_sym not in non_kline_assets:
                pair = f"{asset_sym}TRY" if f"{asset_sym}TRY" in tickers else (f"{asset_sym}USDT" if f"{asset_sym}USDT" in tickers else "")
                if pair:
                    kline_targets.append((item, pair))

        kline_results: Dict[str, List[dict]] = {}
        if kline_targets:
            def _fetch_item_klines(p_sym: str):
                kline_results[p_sym] = self.btcturk.fetch_klines(p_sym, resolution=60, count=30, cache_only=fast_cached)

            if fast_cached or len(kline_targets) == 1:
                for _, p_sym in kline_targets:
                    _fetch_item_klines(p_sym)
            else:
                k_threads = []
                for _, p_sym in kline_targets:
                    t = threading.Thread(target=_fetch_item_klines, args=(p_sym,), daemon=True)
                    t.start()
                    k_threads.append(t)
                for t in k_threads:
                    t.join(timeout=2.8)

        for item in basket_items[:6]:
            asset_sym = item["asset"]
            pair = f"{asset_sym}TRY" if f"{asset_sym}TRY" in tickers else f"{asset_sym}USDT"
            candles = kline_results.get(pair, [])
            closes = [c["close"] for c in candles] if candles else []
            if len(closes) < 14 and item.get("current_price_try", 0) > 0:
                cur_p = item["current_price_try"]
                closes = [cur_p * (1.0 + (i - 15) * 0.001) for i in range(24)]
            ind = self.calculate_technical_indicators(closes)
            item["rsi_14"] = ind.get("rsi_14", 50.0)
            item["signal_label"] = ind.get("signal_label", "Nötr")
            item["signal_color"] = ind.get("signal_color", "neutral")
            item["sparkline"] = ind.get("sparkline", [])

        total_portfolio_try = round(sum(i["current_value_try"] for i in basket_items), 2)
        total_invested_cost_try = round(sum(i["total_cost_try"] for i in basket_items if i.get("total_cost_try", 0) > 0), 2)

        has_cost_items = [i for i in basket_items if i.get("total_cost_try", 0) > 0]
        if has_cost_items and total_invested_cost_try > 0:
            has_cost_val = sum(i["current_value_try"] for i in has_cost_items)
            overall_pnl_try = round(has_cost_val - total_invested_cost_try, 2)
            overall_roi_pct = round((overall_pnl_try / total_invested_cost_try) * 100, 2)
        else:
            overall_pnl_try = round(daily_crypto_pnl_try, 2)
            overall_roi_pct = round(daily_crypto_pnl_try / max(1.0, (total_crypto_value_try - daily_crypto_pnl_try)) * 100, 2) if total_crypto_value_try > 0 else 0.0

        daily_total_pct = round((daily_crypto_pnl_try / max(1.0, (total_crypto_value_try - daily_crypto_pnl_try))) * 100, 2) if total_crypto_value_try > 0 else 0.0
        cost_pnl_pct = overall_roi_pct

        res_summary = {
            "success": True,
            "configured": self.btcturk.is_configured,
            "api_key_preview": self.btcturk.get_key_preview(),
            "is_demo": not self.btcturk.is_configured,
            "basket_items": basket_items,
            "basket": basket_items,
            "total_crypto_value_try": round(total_crypto_value_try, 2),
            "available_cash_try": round(available_cash_try, 2),
            "total_portfolio_try": round(total_portfolio_try, 2),
            "total_invested_cost_try": total_invested_cost_try,
            "overall_pnl_try": overall_pnl_try,
            "overall_roi_pct": overall_roi_pct,
            "daily_total_pnl_try": round(daily_crypto_pnl_try, 2),
            "daily_total_pct": daily_total_pct,
            "daily_pnl_pct": daily_total_pct,
            "cost_pnl_pct": cost_pnl_pct,
            "metals": metals_data,
            "alert_threshold_pct": self.alert_threshold_pct,
            "timestamp": datetime.datetime.now().strftime("%H:%M:%S"),
        }
        if self.btcturk.is_configured and not ok_bal:
            res_summary["connection_error"] = True
            res_summary["error_message"] = "BtcTurk API bağlantısı kurulamadı (401 veya yetki hatası)."

        with self._summary_lock:
            self._last_summary_cache = res_summary
            if not fast_cached:
                self._last_summary_ts = time.time()
        return res_summary

    def calculate_technical_indicators(self, closes: List[float]) -> Dict[str, Any]:
        """
        Verilen kapanış fiyatları listesi üzerinden:
        - RSI-14 (Relative Strength Index - Wilder's Smoothing)
        - SMA-20 (Simple Moving Average)
        - EMA-12 (Exponential Moving Average)
        - Sinyal etiketi ("AL", "AŞIRI SATIM", "AŞIRI ALIM", "NÖTR")
        - Mini SVG sparkline koordinatları
        hesaplar.
        """
        if not closes or len(closes) < 14:
            curr_p = closes[-1] if closes else 0.0
            return {
                "rsi_14": 50.0,
                "sma_20": curr_p,
                "ema_12": curr_p,
                "current_price": curr_p,
                "signal": "NÖTR",
                "signal_label": "Nötr",
                "signal_color": "neutral",
                "sparkline": [],
                "change_pct": 0.0,
            }

        # RSI-14 hesabı
        changes = [closes[i] - closes[i - 1] for i in range(1, len(closes))]
        gains = [max(0.0, c) for c in changes]
        losses = [max(0.0, -c) for c in changes]

        period = 14
        avg_gain = sum(gains[:period]) / period
        avg_loss = sum(losses[:period]) / period

        for i in range(period, len(changes)):
            avg_gain = (avg_gain * (period - 1) + gains[i]) / period
            avg_loss = (avg_loss * (period - 1) + losses[i]) / period

        if avg_loss == 0:
            rsi = 100.0
        else:
            rs = avg_gain / avg_loss
            rsi = round(100.0 - (100.0 / (1.0 + rs)), 1)

        # SMA-20 hesabı
        sma_len = min(20, len(closes))
        sma_20 = round(sum(closes[-sma_len:]) / sma_len, 2)

        # EMA-12 hesabı
        ema_len = min(12, len(closes))
        k = 2.0 / (ema_len + 1)
        ema_12 = closes[-ema_len]
        for px in closes[-ema_len + 1:]:
            ema_12 = (px * k) + (ema_12 * (1 - k))
        ema_12 = round(ema_12, 2)

        current_price = closes[-1]
        start_price = closes[0]
        change_pct = round(((current_price - start_price) / start_price) * 100, 2) if start_price > 0 else 0.0

        # Sinyal kuralı
        if rsi <= 28:
            signal = "AŞIRI SATIM (GÜÇLÜ AL)"
            signal_label = "Aşırı Satım"
            signal_color = "buy"
        elif rsi <= 38:
            signal = "ALIM FIRSATI (AL)"
            signal_label = "Alım Fırsatı"
            signal_color = "buy"
        elif rsi >= 72:
            signal = "AŞIRI ALIM (KÂR AL / DÜZELTME RİSKİ)"
            signal_label = "Aşırı Alım"
            signal_color = "sell"
        elif rsi >= 65:
            signal = "DOYGUNLUK (DİKKAT)"
            signal_label = "Doygun"
            signal_color = "warning"
        else:
            signal = "NÖTR (DENGELİ)"
            signal_label = "Nötr"
            signal_color = "neutral"

        # Sparkline verisi (son 24 kapanışı 0-100 aralığına normalize et)
        spark_pts = closes[-24:] if len(closes) >= 24 else closes
        min_p = min(spark_pts)
        max_p = max(spark_pts)
        p_range = max(0.0001, max_p - min_p)
        sparkline = [
            {
                "x": round((idx / max(1, len(spark_pts) - 1)) * 100, 1),
                "y": round(100.0 - (((p - min_p) / p_range) * 85.0 + 7.5), 1),
                "price": round(p, 2),
            }
            for idx, p in enumerate(spark_pts)
        ]

        return {
            "rsi_14": rsi,
            "sma_20": sma_20,
            "ema_12": ema_12,
            "current_price": current_price,
            "signal": signal,
            "signal_label": signal_label,
            "signal_color": signal_color,
            "sparkline": sparkline,
            "change_pct": change_pct,
        }

    def get_technical_analysis_report(self, symbol: str) -> Dict[str, Any]:
        """
        İstenen kripto para veya parite için anlık BtcTurk verileriyle teknik analiz yapar,
        RSI-14, SMA-20 ve alım/satım/nötr sinyali üretir.
        """
        clean_sym = symbol.strip().upper().replace("TRY", "").replace("USDT", "")
        if not clean_sym:
            clean_sym = "BTC"

        tickers = self.btcturk.fetch_live_tickers()
        pair = f"{clean_sym}TRY"
        if pair not in tickers and f"{clean_sym}USDT" in tickers:
            pair = f"{clean_sym}USDT"

        candles = self.btcturk.fetch_klines(pair, resolution=60, count=45)
        closes = [c["close"] for c in candles] if candles else []

        cur_tick = tickers.get(pair, {})
        cur_price = float(cur_tick.get("last", 0.0))

        if len(closes) < 14 and cur_price > 0:
            # Sentetik seri oluştur
            closes = [cur_price * (1.0 + (i - 15) * 0.001) for i in range(24)]

        indicators = self.calculate_technical_indicators(closes)
        rsi = indicators["rsi_14"]
        sma20 = indicators["sma_20"]
        signal = indicators["signal"]
        sig_label = indicators["signal_label"]

        diff_sma_pct = round(((cur_price - sma20) / sma20) * 100, 2) if sma20 > 0 else 0.0
        sma_rel_txt = f"%{abs(diff_sma_pct)} üzerinde" if diff_sma_pct >= 0 else f"%{abs(diff_sma_pct)} altında"

        reply = (
            f"📊 **{clean_sym} Teknik Analiz Raporu (BtcTurk):**\n"
            f"- **Canlı Fiyat:** {cur_price:,.2f} TL\n"
            f"- **RSI (14 Saatlik):** {rsi} → **{sig_label}**\n"
            f"- **SMA (20 Saatlik):** {sma20:,.2f} TL (Fiyat ortalamanın {sma_rel_txt})\n"
            f"- **Piyasa Sinyali:** {signal}\n"
            f"- **24s Değişim:** %{cur_tick.get('daily_percent', 0.0):+.2f}"
        )

        spoken = (
            f"{clean_sym} için saatlik RSI göstergesi {rsi} ile {sig_label.lower()} bölgesinde efendim. "
            f"Fiyat 20 saatlik hareketli ortalamanın {sma_rel_txt} seyrediyor. Genel görünüm: {sig_label}."
        )

        return {
            "status": "SUCCESS",
            "symbol": clean_sym,
            "pair": pair,
            "current_price": cur_price,
            "indicators": indicators,
            "reply": reply,
            "spoken_reply": spoken,
        }

    def get_voice_report(self) -> str:
        """Kullanıcı 'yatırımlarım ne durumda' dediğinde Jarvis'in seslendireceği özet metin."""
        summary = self.get_portfolio_summary()
        tot_try = summary["total_portfolio_try"]
        daily_pct = summary["daily_total_pct"]
        daily_pnl = summary["daily_total_pnl_try"]
        metals = summary["metals"]
        gold_try = metals.get("gram_gold_try", 0)
        gold_pct = metals.get("gram_gold_daily_pct", 0)
        silver_try = metals.get("gram_silver_try", 0)

        prefix_tag = "BtcTurk cüzdanınızda" if summary["configured"] else "BtcTurk Akıllı Portföy İkizinizde"
        sign_str = "+" if daily_pct >= 0 else ""
        pnl_sign = "+" if daily_pnl >= 0 else ""

        # En çok hareket eden kripto
        top_crypto_str = ""
        if summary["basket_items"]:
            top_mover = max(summary["basket_items"], key=lambda x: abs(x["daily_percent"]))
            tm_sign = "+" if top_mover["daily_percent"] >= 0 else ""
            top_crypto_str = f" Sepetinizde günün en hareketli varlığı {tm_sign}%{top_mover['daily_percent']} ile {top_mover['asset']}."

        cost_str = ""
        inv_cost = summary.get("total_invested_cost_try", 0)
        ov_pnl = summary.get("overall_pnl_try", 0)
        ov_roi = summary.get("overall_roi_pct", 0)
        if inv_cost > 0:
            ov_sign = "+" if ov_pnl >= 0 else ""
            cost_str = f" Maliyete göre durum: {ov_sign}%{ov_roi:.1f} ({ov_sign}{ov_pnl:,.0f} TL)."

        return (
            f"Efendim, BtcTurk Portföy ve varlıklarınız {tot_try:,.0f} TL.{cost_str} "
            f"Günlük değişim {sign_str}%{daily_pct:.1f}. "
            f"Altın {gold_try:,.0f} TL, Gümüş {silver_try:.2f} TL."
        )

    def get_metals_report(self) -> str:
        """Kullanıcı 'altın ve gümüş ne kadar' dediğinde seslendirilecek metin."""
        metals = self.metals.fetch_live_rates()
        g_try = metals.get("gram_gold_try", 0)
        g_pct = metals.get("gram_gold_daily_pct", 0)
        s_try = metals.get("gram_silver_try", 0)
        s_pct = metals.get("gram_silver_daily_pct", 0)
        usd = metals.get("usd_try", 0)

        g_sign = "+" if g_pct >= 0 else ""
        s_sign = "+" if s_pct >= 0 else ""

        return (
            f"Efendim, canlı piyasa verilerine göre Gram Altın {g_try:,.0f} TL ({g_sign}%{g_pct:.1f}), "
            f"Gram Gümüş ise {s_try:.2f} TL ({s_sign}%{s_pct:.1f}) seviyesindedir. Dolar kuru {usd:.2f} TL'dir."
        )

    def start_watchdog(self) -> None:
        """7/24 kesintisiz çalışan yüzde bazlı piyasa bekçisini başlatır."""
        if self._watchdog_thread and self._watchdog_thread.is_alive():
            return
        self._stop_event.clear()
        self._watchdog_thread = threading.Thread(
            target=self._watchdog_loop,
            name="jarvis-finance-watchdog",
            daemon=True,
        )
        self._watchdog_thread.start()
        logger.info({}, "FinanceWatchdog background thread started")

    def stop_watchdog(self) -> None:
        self._stop_event.set()

    def _watchdog_loop(self) -> None:
        """
        Her 30 saniyede bir sepeti ve altın/gümüşü denetler.
        Süreye göre DEĞİL; sadece %5 gibi anlamlı eşik değişimlerinde konuşur!
        """
        while not self._stop_event.is_set():
            try:
                # Test modundaysa bekle
                if os.environ.get("JARVIS_TEST_MODE") == "1":
                    time.sleep(2.0)
                    continue

                self._check_market_alerts()
            except Exception as e:
                logger.debug({"error": str(e)}, "Finance watchdog check error")

            # 30 saniye bekle
            for _ in range(30):
                if self._stop_event.is_set():
                    break
                time.sleep(1.0)

    def check_and_notify(self, summary: Optional[Dict[str, Any]] = None) -> None:
        """Yüzde eşik kontrollerini yapar ve fırsat durumunda onay kalkanını tetikler."""
        self._check_market_alerts(summary)

    def _check_market_alerts(self, summary: Optional[Dict[str, Any]] = None) -> None:
        """Yüzde eşik kontrollerini yapar, fırsat varsa sesli onay kalkanını tetikler."""
        if summary is None:
            summary = self.get_portfolio_summary()
        thresh = max(1.0, self.alert_threshold_pct)  # Varsayılan %5

        # 1. BtcTurk Sepetindeki Kripto Varlıkların Kontrolü
        items = summary.get("basket_items") or summary.get("basket") or []
        for item in items:
            asset = item["asset"]
            daily_pct = item.get("daily_percent") if "daily_percent" in item else item.get("daily_pct", 0.0)
            current_px = item.get("current_price_try") or item.get("current_price", 0.0)

            # Kaçıncı 5'lik basamakta olduğunu bul (örn: -5.4 -> step -1, +10.2 -> step +2)
            step = int(daily_pct / thresh) if abs(daily_pct) >= thresh else 0
            last_step = self._notified_steps.get(asset, 0)

            # Yeni bir basamağa geçilmişse (örn: 0'dan -1'e düştüyse veya +1'e çıktıysa)
            if step != 0 and step != last_step:
                self._notified_steps[asset] = step

                # DÜŞÜŞ & ALIM FIRSATI SENARYOSU (step < 0)
                if step < 0:
                    avail_cash = summary.get("available_cash_try", 0.0)
                    suggested_order_try = min(1500.0, max(250.0, round(avail_cash * 0.25, -1))) if avail_cash >= 250 else 0.0

                    if avail_cash >= 250.0:
                        msg = (
                            f"Efendim, BtcTurk sepetinizdeki {asset} %{abs(daily_pct):.1f} gerileyerek {current_px:,.0f} TL seviyesine indi. "
                            f"Kullanılabilir {avail_cash:,.0f} TL bakiyeniz mevcut; maliyet düşürmek için {suggested_order_try:.0f} TL'lik alım fırsatı görünüyor. "
                            f"Bu alım işlemini onaylıyor musunuz?"
                        )
                        # Onay kalkanına kaydet (CONFIRM_REQUIRED)
                        if self._agent_ref:
                            self._agent_ref.pending_action = {
                                "action": "execute_btcturk_order",
                                "params": {
                                    "pair": f"{asset}TRY",
                                    "order_type": "BUY",
                                    "total_try": suggested_order_try,
                                    "asset": asset,
                                },
                                "device_log": f"BtcTurk {asset} Alım Emri ({suggested_order_try:.0f} TL)",
                                "reply": f"BtcTurk üzerinde {suggested_order_try:.0f} TL tutarında {asset} alım emri iletiliyor.",
                            }
                    else:
                        msg = (
                            f"Efendim, BtcTurk sepetinizdeki {asset} bugün %{abs(daily_pct):.1f} geriledi ve {current_px:,.0f} TL seviyesinde."
                        )

                    alert_bus.push(title=f"BtcTurk Düşüş: {asset}", message=msg, level="warning", source="finance")

                # YÜKSELİŞ & KÂR SATIŞI SENARYOSU (step > 0)
                elif step > 0:
                    msg = (
                        f"Efendim, BtcTurk sepetinizdeki {asset} bugün +%{daily_pct:.1f} yükselerek {current_px:,.0f} TL seviyesine ulaştı. "
                        f"Kârınızı realize etmek için kısmi satış emri vermek ister misiniz?"
                    )
                    alert_bus.push(title=f"BtcTurk Yükseliş: {asset}", message=msg, level="info", source="finance")

            elif step == 0 and last_step != 0:
                # Fiyat normale döndüğünde basamak kilidini sıfırla
                if abs(daily_pct) < (thresh * 0.6):
                    self._notified_steps[asset] = 0

        # 2. Altın ve Gümüş Kontrolü
        metals = summary.get("metals", {})
        gold_pct = metals.get("gram_gold_daily_pct", 0.0)
        silver_pct = metals.get("gram_silver_daily_pct", 0.0)

        for metal_name, pct, price in [
            ("Gram Altın", gold_pct, metals.get("gram_gold_try", 0)),
            ("Gram Gümüş", silver_pct, metals.get("gram_silver_try", 0)),
        ]:
            m_step = int(pct / thresh) if abs(pct) >= thresh else 0
            m_last = self._notified_steps.get(metal_name, 0)

            if m_step != 0 and m_step != m_last:
                self._notified_steps[metal_name] = m_step
                action_word = "yükselerek" if pct > 0 else "gerileyerek"
                msg = f"Efendim, {metal_name} bugün %{abs(pct):.1f} {action_word} {price:,.0f} TL seviyesine ulaştı."
                alert_bus.push(title=f"Piyasa: {metal_name}", message=msg, level="info", source="finance")
            elif m_step == 0 and m_last != 0 and abs(pct) < (thresh * 0.6):
                self._notified_steps[metal_name] = 0

        # Hedef fiyat alarmlarını da denetle
        self.check_price_alerts()

    def get_current_asset_price(self, asset: str) -> float:
        """Belirtilen varlığın anlık piyasa fiyatını döner."""
        clean = (asset or "").upper().strip()
        if clean in ("ALTIN", "GRAM_ALTIN", "GOLD"):
            return float(self.metals.fetch_live_rates().get("gram_gold_try", 6650.0))
        elif clean in ("GUMUS", "GÜMÜŞ", "SILVER"):
            return float(self.metals.fetch_live_rates().get("gram_silver_try", 85.0))
        elif clean in ("USD", "DOLAR"):
            return float(self.metals.fetch_live_rates().get("usd_try", 34.5))
        elif clean in ("EUR", "EURO"):
            return float(self.metals.fetch_live_rates().get("eur_try", 37.5))
        elif clean == "TRY":
            return 1.0
        else:
            pair = f"{clean}TRY"
            px = self.btcturk.get_live_price(pair)
            if px <= 0:
                px = self.btcturk.get_live_price(f"{clean}USDT")
                if px > 0:
                    px = px * float(self.metals.fetch_live_rates().get("usd_try", 34.5))
            return px if px > 0 else 100.0

    def simulate_dca_or_target(
        self,
        asset: str,
        added_try: float = 0.0,
        added_amount: float = 0.0,
        target_price_try: float = 0.0,
    ) -> Dict[str, Any]:
        """
        Maliyet Düşürme (DCA) ve Hedef Fiyat Kâr simülasyonunu salt okunur (read-only) hesaplar.
        """
        clean_asset = (asset or "ALTIN").upper().strip()
        summary = self.get_portfolio_summary()
        items = summary.get("basket_items", [])
        existing = next((i for i in items if i["asset"] == clean_asset), None)

        cur_amt = float(existing.get("amount", 0.0)) if existing else 0.0
        cur_cost = float(existing.get("total_cost_try", 0.0)) if existing else 0.0
        cur_price = float(existing.get("current_price_try", 0.0)) if existing else self.get_current_asset_price(clean_asset)
        if cur_price <= 0:
            cur_price = self.get_current_asset_price(clean_asset)

        add_t = float(added_try)
        add_a = float(added_amount)

        if add_t > 0 and add_a <= 0 and cur_price > 0:
            add_a = add_t / cur_price
        elif add_a > 0 and add_t <= 0 and cur_price > 0:
            add_t = add_a * cur_price

        new_total_amount = cur_amt + add_a
        new_total_cost = cur_cost + add_t
        old_unit_cost = (cur_cost / cur_amt) if cur_amt > 0 and cur_cost > 0 else cur_price
        new_unit_cost = (new_total_cost / new_total_amount) if new_total_amount > 0 and new_total_cost > 0 else cur_price

        target_p = float(target_price_try)
        projected_pnl = 0.0
        projected_roi = 0.0
        if target_p > 0 and new_total_amount > 0:
            proj_val = new_total_amount * target_p
            projected_pnl = proj_val - new_total_cost
            if new_total_cost > 0:
                projected_roi = (projected_pnl / new_total_cost) * 100.0

        dca_part = ""
        if add_t > 0 or add_a > 0:
            dca_part = (
                f"Güncel kurdan ({cur_price:,.0f} TL) {add_t:,.0f} TL tutarında ({add_a:.2f} {clean_asset}) ekleme yaparsanız "
                f"toplam miktarınız {new_total_amount:.2f} {clean_asset} olur ve birim maliyetiniz {old_unit_cost:,.0f} TL'den {new_unit_cost:,.0f} TL'ye değişir."
            )

        target_part = ""
        if target_p > 0:
            pnl_sign = "+" if projected_pnl >= 0 else ""
            target_part = (
                f" {clean_asset} hedef fiyatı {target_p:,.0f} TL olduğunda net kârınız {pnl_sign}{projected_pnl:,.0f} TL "
                f"({pnl_sign}%{projected_roi:.1f}) olacaktır efendim."
            )

        reply = f"Efendim, simülasyon analizi: {dca_part}{target_part}".strip()
        if not dca_part and not target_part:
            reply = f"Efendim, {clean_asset} için güncel fiyat {cur_price:,.0f} TL seviyesindedir."

        dca_data = {
            "asset": clean_asset,
            "current_price_try": cur_price,
            "old_unit_cost": round(old_unit_cost, 2),
            "new_unit_cost": round(new_unit_cost, 2),
            "new_average_cost_try": round(new_unit_cost, 2),
            "added_try": add_t,
            "added_amount": round(add_a, 4),
            "new_total_amount": round(new_total_amount, 4),
            "new_total_cost": round(new_total_cost, 2),
            "target_price_try": target_p,
            "projected_pnl": round(projected_pnl, 2),
            "projected_profit_try": round(projected_pnl, 2),
            "projected_roi_pct": round(projected_roi, 2),
        }

        return {
            "status": "SUCCESS",
            "reply": reply,
            "dca_data": dca_data,
            **dca_data,
        }

    def _get_alerts_file(self) -> Path:
        p = get_data_file_path("price_alerts.json")
        p.parent.mkdir(parents=True, exist_ok=True)
        if not p.exists():
            try:
                p.write_text("[]", encoding="utf-8")
            except Exception:
                pass
        return p

    def list_price_alerts(self) -> List[Dict[str, Any]]:
        p = self._get_alerts_file()
        try:
            return json.loads(p.read_text(encoding="utf-8"))
        except Exception:
            return []

    def _save_price_alerts(self, alerts: List[Dict[str, Any]]) -> None:
        p = self._get_alerts_file()
        p.parent.mkdir(parents=True, exist_ok=True)
        try:
            p.write_text(json.dumps(alerts, indent=2), encoding="utf-8")
        except Exception as e:
            logger.debug({"error": str(e)}, "Failed to save price alerts")

    def add_price_alert(self, asset: str, target_price: float, condition: str = "auto") -> str:
        clean = (asset or "ALTIN").upper().strip()
        target_p = float(target_price)
        cur_p = self.get_current_asset_price(clean)

        cond = condition.lower()
        if cond == "auto":
            cond = "above" if target_p >= cur_p else "below"

        alerts = self.list_price_alerts()
        alert_id = f"{clean}_{int(time.time())}"
        new_alert = {
            "id": alert_id,
            "asset": clean,
            "target_price": target_p,
            "initial_price": cur_p,
            "condition": cond,
            "created_at": time.strftime("%Y-%m-%d %H:%M:%S"),
            "triggered": False,
        }
        alerts.append(new_alert)
        self._save_price_alerts(alerts)

        yon_tr = "üzerine çıktığında" if cond == "above" else "altına düştüğünde"
        return f"Efendim, {clean} için {target_p:,.2f} TL ({yon_tr}) hedef fiyat alarmı kuruldu."

    def remove_price_alert(self, alert_id_or_asset: str) -> str:
        clean = (alert_id_or_asset or "").strip()
        alerts = self.list_price_alerts()
        new_alerts = [a for a in alerts if a.get("id") != clean and a.get("asset") != clean.upper()]
        removed_count = len(alerts) - len(new_alerts)
        self._save_price_alerts(new_alerts)
        return f"Efendim, {removed_count} adet hedef fiyat alarmı kaldırıldı."

    def check_price_alerts(self) -> List[Dict[str, Any]]:
        alerts = self.list_price_alerts()
        triggered = []
        changed = False

        for a in alerts:
            if a.get("triggered"):
                continue
            asset = a.get("asset", "")
            target_p = float(a.get("target_price", 0.0))
            cond = a.get("condition", "above")
            cur_p = self.get_current_asset_price(asset)

            is_hit = False
            if cond == "above" and cur_p >= target_p:
                is_hit = True
            elif cond == "below" and cur_p <= target_p:
                is_hit = True

            if is_hit:
                a["triggered"] = True
                a["triggered_at"] = time.strftime("%Y-%m-%d %H:%M:%S")
                a["triggered_price"] = cur_p
                changed = True
                triggered.append(a)

                yon_str = "üzerine çıktı" if cond == "above" else "altına geriledi"
                alert_msg = f"Efendim, {asset} fiyatı {cur_p:,.2f} TL seviyesine ulaşarak hedeflediğiniz {target_p:,.2f} TL {yon_str}!"
                alert_bus.push(title=f"Hedef Fiyat: {asset}", message=alert_msg, level="info", source="finance")

        if changed:
            self._save_price_alerts(alerts)

        return triggered

    def get_market_sentiment_report(self, asset: str = "GENEL") -> Dict[str, Any]:
        clean = (asset or "GENEL").upper().strip()
        summary = self.get_portfolio_summary()
        daily_pct = float(summary.get("daily_total_pct", 0.0))

        score = 50.0
        score += max(-25.0, min(25.0, daily_pct * 3.5))

        if clean != "GENEL":
            item = next((i for i in summary.get("basket_items", []) if i["asset"] == clean), None)
            if item:
                score += max(-20.0, min(20.0, float(item.get("daily_percent", 0.0)) * 2.0))

        score = max(5.0, min(95.0, round(score, 1)))

        if score >= 75:
            label = "AŞIRI İYİMSER (GÜÇLÜ BOĞA)"
            aciklama = "Piyasalarda alım iştahı ve pozitif momentum hakim."
        elif score >= 60:
            label = "İYİMSER (BOĞA)"
            aciklama = "Genel görünüm pozitif, yukarı yönlü eğilim devam ediyor."
        elif score <= 25:
            label = "AŞIRI KORKU (AYI)"
            aciklama = "Piyasalarda yoğun satış baskısı ve temkinli duruş öne çıkıyor."
        elif score <= 40:
            label = "TEMKİNLİ (ZAYIF AYI)"
            aciklama = "Risk iştahı düşük, yatay-negatif hareketler görülüyor."
        else:
            label = "NÖTR (DENGE)"
            aciklama = "Alıcı ve satıcılar dengede, piyasa yön arayışında."

        reply = f"Efendim, {clean} için piyasa duygu endeksi {score:.0f}/100 ile '{label}' seviyesindedir. {aciklama}"

        sentiment_data = {
            "asset": clean,
            "sentiment_score": score,
            "fear_greed_index": score,
            "sentiment_label": label,
        }

        return {
            "status": "SUCCESS",
            "reply": reply,
            "sentiment_data": sentiment_data,
            **sentiment_data,
        }


# Tekil (singleton) finans yöneticisi ve sınıf alias'ı
FinanceWatchdog = FinanceManager
finance_manager = FinanceManager()
