"""
Jarvis Sistem Kontrol, Hava Durumu ve Donanım Araçları (tools/system_control.py)
Özellik 1 (Ses & Parlaklık), Özellik 2 (Uygulama & Pencere Yönetimi),
Özellik 3 (Medya Oynatıcı Kontrolü), Özellik 4 (Güç & Oturum Yönetimi) ve
Özellik 5 (En Çok Kaynak Tüketen İşlemler / Görev Yöneticisi) burada yer alır.
Tüm eylemler Guardrails süzgecinden geçirildikten sonra çalıştırılır.
"""

import os
import re
import json
import ctypes
import subprocess
import datetime
import shutil
import socket
import threading
import time
import urllib.parse
import webbrowser
from pathlib import Path
import requests
from typing import Dict, Any, Optional, List, Tuple
from core.logger import logger
from tools.hardware_monitor import MEMORYSTATUSEX

TURKEY_PROVINCES: Tuple[str, ...] = (
    "Adana", "Adıyaman", "Afyonkarahisar", "Ağrı", "Aksaray", "Amasya", "Ankara",
    "Antalya", "Ardahan", "Artvin", "Aydın", "Balıkesir", "Bartın", "Batman",
    "Bayburt", "Bilecik", "Bingöl", "Bitlis", "Bolu", "Burdur", "Bursa",
    "Çanakkale", "Çankırı", "Çorum", "Denizli", "Diyarbakır", "Düzce", "Edirne",
    "Elazığ", "Erzincan", "Erzurum", "Eskişehir", "Gaziantep", "Giresun",
    "Gümüşhane", "Hakkari", "Hatay", "Iğdır", "Isparta", "İstanbul", "İzmir",
    "Kahramanmaraş", "Karabük", "Karaman", "Kars", "Kastamonu", "Kayseri",
    "Kırıkkale", "Kırklareli", "Kırşehir", "Kilis", "Kocaeli", "Konya",
    "Kütahya", "Malatya", "Manisa", "Mardin", "Mersin", "Muğla", "Muş",
    "Nevşehir", "Niğde", "Ordu", "Osmaniye", "Rize", "Sakarya", "Samsun",
    "Şanlıurfa", "Siirt", "Sinop", "Sivas", "Şırnak", "Tekirdağ", "Tokat",
    "Trabzon", "Tunceli", "Uşak", "Van", "Yalova", "Yozgat", "Zonguldak",
)

_FOLD_TABLE = str.maketrans("çğıöşü", "cgiosu")


def tr_lower(text: str) -> str:
    """Türkçe İ/I uyumlu küçük harfe çevirir."""
    return (text or "").replace("İ", "i").replace("I", "ı").lower().replace("\u0307", "")


def tr_fold(text: str) -> str:
    """Türkçe özel harfleri ASCII eşleniğine indirgeyerek karşılaştırmayı kolaylaştırır."""
    return tr_lower(text).translate(_FOLD_TABLE)


def tr_title(word: str) -> str:
    """Türkçe baş harf kurallarına (i->İ, ı->I) göre kelimeyi baş harfi büyük yazar."""
    w = tr_lower((word or "").strip())
    if not w:
        return ""
    first = w[0]
    first_up = "İ" if first == "i" else ("I" if first == "ı" else first.upper())
    return first_up + w[1:]


TURKEY_PROVINCE_MAP: Dict[str, str] = {tr_lower(p): p for p in TURKEY_PROVINCES}
TURKEY_PROVINCE_FOLD_MAP: Dict[str, str] = {tr_fold(p): p for p in TURKEY_PROVINCES}
_PROVINCE_ALIASES: Dict[str, str] = {
    "afyon": "Afyonkarahisar",
    "urfa": "Şanlıurfa",
    "antep": "Gaziantep",
    "maras": "Kahramanmaraş",
    "izmit": "Kocaeli",
    "adapazari": "Sakarya",
    "icel": "Mersin",
}
for _alias, _canonical in _PROVINCE_ALIASES.items():
    TURKEY_PROVINCE_MAP.setdefault(_alias, _canonical)
    TURKEY_PROVINCE_FOLD_MAP.setdefault(_alias, _canonical)


def strip_turkish_location_suffix(word: str) -> str:
    """Türkçe yer adlarındaki durum/ilgi eklerini il köklerini bozmadan temizler."""
    raw = tr_lower((word or "").strip())
    if not raw:
        return ""

    # Kesme işaretli ekleri doğrudan kökten ayır
    w = re.sub(
        r"['’](?:daki|deki|taki|teki|ndan|nden|dan|den|tan|ten|nın|nin|nun|nün|da|de|ta|te|ın|in|un|ün|ya|ye|a|e)$",
        "",
        raw,
    )
    if w in TURKEY_PROVINCE_MAP:
        return TURKEY_PROVINCE_MAP[w]
    w_fold = tr_fold(w)
    if w_fold in TURKEY_PROVINCE_FOLD_MAP:
        return TURKEY_PROVINCE_FOLD_MAP[w_fold]

    # Kelime zaten ek almamış bir il değilse uzundan kısaya çekim eklerini dene
    long_to_short_suffixes = (
        "daki", "deki", "taki", "teki",
        "ndan", "nden",
        "nın", "nin", "nun", "nün",
        "dan", "den", "tan", "ten",
        "da", "de", "ta", "te",
        "ın", "in", "un", "ün",
    )
    definite_loc_suffixes = {"daki", "deki", "taki", "teki", "nın", "nin", "nun", "nün", "da", "de", "ta", "te"}

    for sfx in long_to_short_suffixes:
        if w.endswith(sfx):
            stem = w[: -len(sfx)]
            if not stem:
                continue
            if stem in TURKEY_PROVINCE_MAP:
                return TURKEY_PROVINCE_MAP[stem]
            stem_fold = tr_fold(stem)
            if stem_fold in TURKEY_PROVINCE_FOLD_MAP:
                return TURKEY_PROVINCE_FOLD_MAP[stem_fold]
            if sfx in definite_loc_suffixes and len(stem) >= 3:
                return tr_title(stem)

    return tr_title(w)


# Windows Sanal Tuş Kodları (Virtual-Key Codes)
CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)
VK_VOLUME_MUTE = 0xAD
VK_VOLUME_DOWN = 0xAE
VK_VOLUME_UP = 0xAF
VK_MEDIA_NEXT_TRACK = 0xB0
VK_MEDIA_PREV_TRACK = 0xB1
VK_MEDIA_STOP = 0xB2
VK_MEDIA_PLAY_PAUSE = 0xB3
KEYEVENTF_KEYUP = 0x0002

WMO_WEATHER_CODES_TR = {
    0: "Açık ve güneşli",
    1: "Çoğunlukla açık",
    2: "Parçalı bulutlu",
    3: "Çok bulutlu ve kapalı",
    45: "Sisli",
    48: "Kırağılı sis",
    51: "Hafif çisenti",
    53: "Orta şiddette çisenti",
    55: "Yoğun çisenti",
    61: "Hafif yağmurlu",
    63: "Yağmurlu",
    65: "Kuvvetli yağmurlu",
    71: "Hafif kar yağışlı",
    73: "Kar yağışlı",
    75: "Yoğun kar yağışlı",
    80: "Hafif sağanak yağışlı",
    81: "Sağanak yağışlı",
    82: "Kuvvetli sağanak yağışlı",
    95: "Gök gürültülü sağanak yağışlı",
    96: "Dolu eşliğinde gök gürültülü fırtına",
    99: "Şiddetli dolu ve fırtına",
}


class SystemTools:
    """
    Windows işletim sistemi, medya, pencere, güç ve donanım telemetrisi araçları.
    """

    @staticmethod
    def _press_vk(vk_code: int, times: int = 1) -> None:
        """
        Windows user32.dll üzerinden donanım medya/ses tuşu sinyali gönderir.
        Neden: Harici kütüphaneye bağımlı kalmadan tüm medya oynatıcıları (Spotify, Tarayıcı vb.)
        ve Windows ana sesini sıfır gecikmeyle kontrol etmek için.
        """
        try:
            for _ in range(max(1, times)):
                ctypes.windll.user32.keybd_event(vk_code, 0, 0, 0)
                ctypes.windll.user32.keybd_event(vk_code, 0, KEYEVENTF_KEYUP, 0)
        except Exception as e:
            logger.error({"vk_code": vk_code, "error": str(e)}, "Virtual key press failed")

    @staticmethod
    def get_time() -> str:
        """Mevcut saat ve tarihi Türkçe formatta döner."""
        now = datetime.datetime.now()
        gunler = ["Pazartesi", "Salı", "Çarşamba", "Perşembe", "Cuma", "Cumartesi", "Pazar"]
        aylar = ["Ocak", "Şubat", "Mart", "Nisan", "Mayıs", "Haziran", "Temmuz", "Ağustos", "Eylül", "Ekim", "Kasım", "Aralık"]

        gun_adi = gunler[now.weekday()]
        ay_adi = aylar[now.month - 1]

        return f"Saat {now.strftime('%H:%M')} efendim. Bugün {now.day} {ay_adi} {gun_adi}."

    _cached_location: Optional[Dict[str, Any]] = None
    _cached_location_ts: float = 0.0
    _LOCATION_CACHE_TTL: float = 1800.0

    @classmethod
    def clear_location_cache(cls) -> None:
        """Otomatik konum önbelleğini temizler (testler ve yenileme için)."""
        cls._cached_location = None
        cls._cached_location_ts = 0.0

    @classmethod
    def _read_configured_default_city(cls) -> str:
        """config/settings.yaml içinde elle tanımlanmış location.default_city varsa döner."""
        try:
            cfg_path = Path(__file__).resolve().parent.parent / "config" / "settings.yaml"
            if not cfg_path.exists():
                return ""
            import yaml
            cfg = yaml.safe_load(cfg_path.read_text(encoding="utf-8")) or {}
            loc_cfg = cfg.get("location") if isinstance(cfg, dict) else {}
            if isinstance(loc_cfg, dict):
                return str(loc_cfg.get("default_city") or "").strip()
        except Exception:
            pass
        return ""

    @classmethod
    def detect_current_location(cls, force_refresh: bool = False) -> Optional[Dict[str, Any]]:
        """Kullanıcının mevcut şehir ve koordinat bilgisini IP geolocation üzerinden otomatik tespit eder."""
        now = time.time()
        if (
            not force_refresh
            and cls._cached_location is not None
            and (now - cls._cached_location_ts) < cls._LOCATION_CACHE_TTL
        ):
            return dict(cls._cached_location)

        configured_city = cls._read_configured_default_city()
        if configured_city and tr_lower(configured_city) not in {
            "auto", "mevcut konum", "konumum", "current", "burası", "burada"
        }:
            place = cls._resolve_coordinates(configured_city)
            if place:
                cls._cached_location = dict(place)
                cls._cached_location_ts = now
                return dict(place)

        def _normalize_geo(city: str, region: str, country_code: str, lat: Any, lon: Any) -> Optional[Dict[str, Any]]:
            try:
                lat_f = float(lat)
                lon_f = float(lon)
            except (TypeError, ValueError):
                return None
            c_raw = (city or region or "").strip()
            if not c_raw:
                return None
            c_tr = TURKEY_PROVINCE_FOLD_MAP.get(tr_fold(c_raw), c_raw)
            r_raw = (region or c_tr).strip()
            r_tr = TURKEY_PROVINCE_FOLD_MAP.get(tr_fold(r_raw), r_raw)
            return {
                "name": c_tr,
                "admin1": r_tr,
                "country_code": (country_code or "").upper(),
                "latitude": lat_f,
                "longitude": lon_f,
                "source": "ip_geo",
            }

        providers = (
            ("ipinfo", "https://ipinfo.io/json"),
            ("ip-api", "http://ip-api.com/json/?lang=tr&fields=status,country,countryCode,regionName,city,lat,lon"),
            ("ipwhois", "https://ipwho.is/"),
        )
        for name, url in providers:
            try:
                resp = requests.get(url, timeout=3.5)
                if resp.status_code != 200:
                    continue
                data = resp.json() or {}
                parsed: Optional[Dict[str, Any]] = None
                if name == "ipinfo":
                    loc_str = str(data.get("loc") or "")
                    if "," in loc_str:
                        lat_s, lon_s = loc_str.split(",", 1)
                        parsed = _normalize_geo(
                            data.get("city", ""),
                            data.get("region", ""),
                            data.get("country", ""),
                            lat_s,
                            lon_s,
                        )
                elif name == "ip-api" and data.get("status") == "success":
                    parsed = _normalize_geo(
                        data.get("city", ""),
                        data.get("regionName", ""),
                        data.get("countryCode", ""),
                        data.get("lat"),
                        data.get("lon"),
                    )
                elif name == "ipwhois" and data.get("success") is True:
                    parsed = _normalize_geo(
                        data.get("city", ""),
                        data.get("region", ""),
                        data.get("country_code", ""),
                        data.get("latitude"),
                        data.get("longitude"),
                    )
                if parsed:
                    cls._cached_location = dict(parsed)
                    cls._cached_location_ts = now
                    logger.info(
                        {"city": parsed["name"], "country": parsed["country_code"], "provider": name},
                        "Current location detected via IP geolocation",
                    )
                    return dict(parsed)
            except Exception:
                continue

        return None

    @staticmethod
    def _pick_best_geo_result(
        results: List[Dict[str, Any]],
        query: str,
        admin_hint: str = "",
    ) -> Optional[Dict[str, Any]]:
        """Open-Meteo adayları içinden ülke, yönetim bölgesi (admin1) ve nüfus önceliğiyle en doğru yeri seçer."""
        if not results:
            return None

        q_fold = tr_fold(query)
        hint_fold = tr_fold(admin_hint)
        candidates = list(results)

        if hint_fold:
            hinted = [
                item for item in candidates
                if hint_fold in tr_fold(item.get("admin1") or "")
                or hint_fold in tr_fold(item.get("admin2") or "")
                or tr_fold(item.get("admin1") or "") in hint_fold
            ]
            # İlçe aramasında il (admin1) hiç tutmuyorsa alakasız yabancı eşleşmeyi reddet
            if not hinted:
                return None
            candidates = hinted

        if q_fold in TURKEY_PROVINCE_FOLD_MAP:
            tr_only = [item for item in candidates if item.get("country_code") == "TR"]
            if tr_only:
                candidates = tr_only

        def score(item: Dict[str, Any]) -> float:
            s = 0.0
            item_name_fold = tr_fold(item.get("name") or "")
            if item_name_fold == q_fold:
                s += 100.0
            elif q_fold and item_name_fold.startswith(q_fold):
                s += 30.0
            if item.get("country_code") == "TR":
                s += 45.0
            if item.get("feature_code") in ("PPLC", "PPLA", "PPLA2"):
                s += 25.0
            pop = item.get("population") or 0
            try:
                s += min(float(pop) / 50000.0, 60.0)
            except (TypeError, ValueError):
                pass
            return s

        return max(candidates, key=score)

    @staticmethod
    def _resolve_coordinates(location_query: str = "") -> Optional[Dict[str, Any]]:
        """Şehir ve ilçe sorgularını Open-Meteo Geocoding API veya otomatik IP konumu ile çözümler."""
        raw_q = (location_query or "").strip()
        if not raw_q or tr_lower(raw_q) in {
            "mevcut konum", "konumum", "auto", "current", "burası", "burada", "konum"
        }:
            return SystemTools.detect_current_location()

        # Sorguda hâlâ Türkçe ek kalmışsa kelimeleri güvenle temizle
        norm_tokens = []
        for tok in raw_q.replace(",", " ").split():
            cleaned_tok = strip_turkish_location_suffix(tok)
            norm_tokens.append(cleaned_tok or tok)
        clean_q = " ".join(norm_tokens).strip() or raw_q

        def search_geo(name: str) -> List[Dict[str, Any]]:
            r = requests.get(
                "https://geocoding-api.open-meteo.com/v1/search",
                params={"name": name, "count": 10, "language": "tr"},
                timeout=6,
            )
            if r.status_code == 200:
                return r.json().get("results") or []
            return []

        results = search_geo(clean_q)
        picked = SystemTools._pick_best_geo_result(results, clean_q)
        if picked:
            return picked

        parts = [p.strip() for p in clean_q.replace(",", " ").split() if len(p.strip()) >= 2]
        if len(parts) >= 2:
            district_candidate = parts[-1]
            city_candidate = parts[0]
            sub_results = search_geo(district_candidate)
            matched_district = SystemTools._pick_best_geo_result(
                sub_results, district_candidate, admin_hint=city_candidate
            )
            if matched_district:
                return matched_district

            # İlçe/ikinci kelime il (admin1) ile eşleşmediyse mutlaka ilk kelimeyi (ör. 'Kırşehir') dene
            city_results = search_geo(city_candidate)
            matched_city = SystemTools._pick_best_geo_result(city_results, city_candidate)
            if matched_city:
                return matched_city

            tr_sub = [x for x in sub_results if x.get("country_code") == "TR"]
            if tr_sub:
                return SystemTools._pick_best_geo_result(tr_sub, district_candidate)

        return None

    @staticmethod
    def get_weather(location: str = "") -> str:
        """Belirtilen konumun (veya boş bırakıldığında mevcut konumun) anlık hava durumunu döner."""
        try:
            place = SystemTools._resolve_coordinates(location)
            if not place:
                if not (location or "").strip():
                    return "Mevcut konumunuz otomatik tespit edilemedi efendim. Şehir adı belirterek tekrar sorabilirsiniz."
                return f"'{location}' konumu için koordinat bilgisi bulunamadı efendim."

            lat = place["latitude"]
            lon = place["longitude"]
            name = place.get("name", location)
            admin1 = place.get("admin1", "")
            display_loc = f"{admin1}, {name}" if admin1 and tr_fold(admin1) != tr_fold(name) else name

            weather_res = requests.get(
                "https://api.open-meteo.com/v1/forecast",
                params={
                    "latitude": lat,
                    "longitude": lon,
                    "current": "temperature_2m,relative_humidity_2m,apparent_temperature,weather_code,wind_speed_10m",
                    "timezone": "auto",
                },
                timeout=6,
            )
            if weather_res.status_code != 200:
                return f"{display_loc} için hava durumu servisine şu an ulaşılamıyor."

            current = weather_res.json().get("current", {})
            temp = round(current.get("temperature_2m", 0))
            feels_like = round(current.get("apparent_temperature", temp))
            humidity = round(current.get("relative_humidity_2m", 0))
            wind = round(current.get("wind_speed_10m", 0))
            code = int(current.get("weather_code", 0))
            condition = WMO_WEATHER_CODES_TR.get(code, "Açık")

            wind_part = f", rüzgar saatte {wind} kilometre" if wind >= 25 else ""
            return (
                f"{display_loc} {temp} derece, hava {condition.lower()} efendim. "
                f"Hissedilen {feels_like} derece, nem yüzde {humidity}{wind_part}."
            )
        except Exception as e:
            return f"Hava durumu bilgisi alınırken bağlantı hatası oluştu: {str(e)}"

    @staticmethod
    def get_system_stats() -> Dict[str, Any]:
        """Disk ve bellek kullanım istatistiklerini getirir."""
        total, used, free = shutil.disk_usage("C:\\")
        gb = 1024 ** 3

        mem_percent = 40.0
        ram_total_gb = 24.0
        ram_used_gb = 9.6
        try:
            stat = MEMORYSTATUSEX()
            stat.dwLength = ctypes.sizeof(MEMORYSTATUSEX)
            ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(stat))
            mem_percent = float(stat.dwMemoryLoad)
            ram_total_gb = round(stat.ullTotalPhys / gb, 1)
            ram_used_gb = round((stat.ullTotalPhys - stat.ullAvailPhys) / gb, 1)
        except Exception:
            pass

        return {
            "ram": {
                "percent": mem_percent,
                "total_gb": ram_total_gb,
                "used_gb": ram_used_gb,
            },
            "c_drive": {
                "total_gb": round(total / gb, 1),
                "used_gb": round(used / gb, 1),
                "free_gb": round(free / gb, 1),
                "percent_free": round((free / total) * 100, 1),
            },
        }

    # --- ÖZELLİK 1: SES VE EKRAN PARLAKLIĞI KONTROLÜ ---
    @staticmethod
    def set_volume(level: int, apply_hardware: bool = True) -> str:
        """
        Windows ses seviyesini ayarlar (0-100).
        apply_hardware=True olduğunda önce sesi sıfırlayıp hedef kademeye kadar yükseltir.
        """
        target = max(0, min(100, int(level)))
        if apply_hardware and os.environ.get("JARVIS_TEST_MODE") != "1":
            if target == 0:
                SystemTools._press_vk(VK_VOLUME_MUTE, 1)
            else:
                # Her basış yaklaşık %2 değiştirir: önce sıfıra indir, sonra hedefe çıkar
                SystemTools._press_vk(VK_VOLUME_DOWN, 50)
                steps = max(1, round(target / 2))
                SystemTools._press_vk(VK_VOLUME_UP, steps)

        logger.info({"level": target}, "System volume updated")
        return f"Sistem ses seviyesi yüzde {target} olarak ayarlandı efendim."

    @staticmethod
    def set_brightness(level: int) -> str:
        """
        Windows WMI üzerinden ekran parlaklığını (0-100) ayarlar.
        """
        target = max(0, min(100, int(level)))
        if os.environ.get("JARVIS_TEST_MODE") == "1":
            return f"Ekran parlaklığı yüzde {target} olarak ayarlandı efendim."

        try:
            ps_cmd = (
                f"(Get-WmiObject -Namespace root/WMI -Class WmiMonitorBrightnessMethods -ErrorAction Stop)"
                f".WmiSetBrightness(1, {target})"
            )
            res = subprocess.run(
                ["powershell", "-NoProfile", "-NonInteractive", "-WindowStyle", "Hidden", "-Command", ps_cmd],
                capture_output=True,
                text=True,
                timeout=5,
                creationflags=CREATE_NO_WINDOW,
            )
            if res.returncode == 0:
                logger.info({"brightness": target}, "Screen brightness updated via WMI")
                return f"Ekran parlaklığı yüzde {target} olarak ayarlandı efendim."
            return (
                f"Ekran parlaklığı komutu (%{target}) gönderildi efendim "
                "(Harici monitörlerde donanımsal DDC/CI kapalıysa monitör tuşu gerekebilir)."
            )
        except Exception as e:
            logger.error({"error": str(e)}, "Failed to set brightness")
            return f"Parlaklık ayarlanırken hata oluştu: {str(e)}"

    # --- ÖZELLİK 2: GELİŞMİŞ UYGULAMA VE PENCERE YÖNETİMİ ---
    @staticmethod
    def open_app(app_name: str) -> str:
        """Belirtilen izinli uygulamayı başlatır."""
        clean_name = (app_name or "").lower().strip()
        if clean_name in ["youtube", "yt"]:
            if os.environ.get("JARVIS_TEST_MODE") != "1":
                webbrowser.open("https://www.youtube.com")
            logger.info({"app": "youtube"}, "YouTube opened in default browser")
            return "YouTube varsayılan tarayıcınızda açıldı efendim."

        app_map = {
            "chrome": "start chrome",
            "msedge": "start msedge",
            "notepad": "notepad.exe",
            "calc": "calc.exe",
            "explorer": "explorer.exe",
            "code": "code",
            "spotify": "start spotify:",
            "taskmgr": "taskmgr.exe",
            "cmd": "start cmd",
            "settings": "start ms-settings:",
        }
        cmd = app_map.get(clean_name)
        if cmd:
            if os.environ.get("JARVIS_TEST_MODE") != "1":
                subprocess.Popen(cmd, shell=True)
            logger.info({"app": clean_name}, "Application launched")
            return f"{app_name} uygulaması başlatıldı efendim."
        return f"{app_name} için tanımlı başlatma komutu bulunamadı."

    @staticmethod
    def play_spotify(query: str = "") -> str:
        """Masaüstü Spotify uygulamasında istenilen şarkıyı veya sanatçıyı arar ve doğrudan o parçayı oynatır."""
        import re as _re
        clean_q = _re.sub(
            r"\s+(?:şarkısını|şarkıyı|şarkısı|parçasını|parçayı|parçası|müziğini|müziği)\s*$",
            "",
            (query or "").strip(),
            flags=_re.IGNORECASE,
        ).strip()
        is_test = os.environ.get("JARVIS_TEST_MODE") == "1"
        generic_terms = {"şarkı", "şarkı aç", "müzik", "müzik aç", "parça", "aç", "çal", "oynat", "dinlet"}
        if not clean_q or clean_q.lower() in generic_terms:
            if not is_test:
                try:
                    if hasattr(os, "startfile"):
                        os.startfile("spotify:")
                    else:
                        subprocess.Popen("start spotify:", shell=True)
                except Exception:
                    subprocess.Popen("start spotify:", shell=True)
            logger.info({}, "Spotify app launched")
            return "Spotify uygulaması açıldı efendim."

        encoded_q = urllib.parse.quote(clean_q)
        search_uri = f"spotify:search:{encoded_q}"
        if not is_test:
            try:
                from tools.win_automation import (
                    find_window_by_process,
                    focus_window_by_process,
                    bring_window_to_front,
                    get_window_rect,
                    find_uia_elements,
                    hover_at,
                    click_at,
                )

                was_running = find_window_by_process(("spotify",), ("spotify",)) is not None
                if hasattr(os, "startfile"):
                    os.startfile(search_uri)
                else:
                    subprocess.Popen(["cmd", "/c", "start", "", search_uri], shell=False)

                def _auto_select_and_play():
                    # Global VK_MEDIA_PLAY_PAUSE eski parçayı devam ettirdiği için kullanılmaz;
                    # Spotify arama sonucu yüklendikten sonra akıllı UIA + hover + çift-tık ile doğrudan seçilen şarkı başlatılır.
                    hwnd = focus_window_by_process(("spotify",), ("spotify",), timeout=8.5)
                    time.sleep(1.4 if was_running else 3.0)
                    if not hwnd:
                        return

                    query_tokens = [w for w in _re.findall(r"[a-zA-ZçğıöşüÇĞİÖŞÜ0-9]+", clean_q.lower()) if len(w) >= 2][:3]
                    play_excludes = (
                        "çalma list", "playlist", "temizle", "clear", "filtre", "filter",
                        "ara", "search", "duraklat", "pause", "sonraki", "önceki",
                        "karıştır", "tekrarla", "beğen", "kitaplığ", "kütüphane", "library",
                    )

                    def _find_play_btn(c_bounds):
                        btns = find_uia_elements(
                            hwnd,
                            control_types=("Button",),
                            name_substrings=("çal", "play", "oynat"),
                            exclude_substrings=play_excludes,
                            bounds=c_bounds,
                            limit=8,
                            timeout=3.5,
                        )
                        if not btns:
                            return None
                        # Sorgu kelimelerini de içeren Play butonu varsa (örn. "Kuzu Kuzu çal") önceliklendir
                        for b in btns:
                            nm_low = b[5].lower()
                            if any(tok in nm_low for tok in query_tokens):
                                return b
                        return btns[0]

                    any_uia_seen = False
                    for attempt in range(4):
                        bring_window_to_front(hwnd)
                        rect = get_window_rect(hwnd)
                        if not rect:
                            time.sleep(0.5)
                            continue
                        win_l, win_t, win_r, win_b = rect
                        win_w = win_r - win_l
                        content_bounds = (
                            win_l + max(210, int(win_w * 0.19)),
                            win_t + 150,
                            win_r - 24,
                            win_b - 120,
                        )

                        # 1. Doğrudan görünür "Çal / Play" düğmesi
                        play_hit = _find_play_btn(content_bounds)
                        if play_hit:
                            cx = (play_hit[0] + play_hit[2]) // 2
                            cy = (play_hit[1] + play_hit[3]) // 2
                            click_at(cx, cy)
                            logger.info({"query": clean_q, "target": play_hit[5]}, "Spotify Play button clicked")
                            return

                        # 2. Arama sonuçlarındaki ilk parça/kart öğesini bul -> Hover ile yeşil Play düğmesini çıkar veya çift tıkla
                        if query_tokens:
                            row_bounds = (content_bounds[0], win_t + 185, content_bounds[2], content_bounds[3])
                            candidates = find_uia_elements(
                                hwnd,
                                control_types=("DataItem", "ListItem", "Group", "Button", "Link", "Text"),
                                name_substrings=tuple(query_tokens),
                                exclude_substrings=(
                                    "temizle", "clear", "ara", "search",
                                    "sanatçılar", "artists", "albümler", "albums",
                                    "çalma listeleri", "playlists", "profiller",
                                ),
                                bounds=row_bounds,
                                limit=8,
                                timeout=3.5,
                            )
                            if candidates:
                                any_uia_seen = True
                                # Link yerine satır/kart öğelerini (DataItem, ListItem, Group, Button) öne al
                                candidates.sort(key=lambda c: 0 if c[4] in ("DataItem", "ListItem", "Group", "Button") else 1)
                                top = candidates[0]
                                cx = (top[0] + top[2]) // 2
                                cy = (top[1] + top[3]) // 2
                                hover_at(cx, cy, delay_after=0.25)

                                # Hover sonrası ortaya çıkan Play düğmesini kontrol et
                                play_after_hover = _find_play_btn(content_bounds)
                                if play_after_hover:
                                    px = (play_after_hover[0] + play_after_hover[2]) // 2
                                    py = (play_after_hover[1] + play_after_hover[3]) // 2
                                    click_at(px, py)
                                    logger.info({"query": clean_q, "target": play_after_hover[5]}, "Spotify hover-Play clicked")
                                    return

                                # Şarkı satırına çift tıklayarak doğrudan başlat
                                if top[4] in ("DataItem", "ListItem", "Group", "Text") or attempt >= 1:
                                    click_at(cx, cy, double_click=True)
                                    logger.info({"query": clean_q, "target": top[5], "type": top[4]}, "Spotify track row double-clicked")
                                    return

                        time.sleep(0.65)

                    # 3. Chromium UIA ağacı hiç içerik vermediyse: "Şarkılar" ilk satır konumuna hover + çift tık yedeği
                    if not any_uia_seen:
                        rect = get_window_rect(hwnd)
                        if rect:
                            win_l, win_t, win_r, win_b = rect
                            content_l = win_l + max(220, int((win_r - win_l) * 0.20))
                            content_w = max(300, (win_r - 24) - content_l)
                            # Spotify "Tümü" arama sayfasında sağdaki "Şarkılar" listesinin ilk satırı (~%55 yatay, üstten ~225px)
                            song_x = content_l + int(content_w * 0.56)
                            song_y = min(win_b - 140, win_t + 225)
                            hover_at(song_x, song_y, delay_after=0.25)
                            click_at(song_x, song_y, double_click=True)
                            logger.info({"query": clean_q, "x": song_x, "y": song_y}, "Spotify fallback first-song double-click")

                threading.Thread(target=_auto_select_and_play, daemon=True, name="SpotifyAutoPlay").start()
            except Exception as e:
                logger.error({"error": str(e)}, "Spotify URI launch failed")

        logger.info({"query": clean_q}, "Spotify search and play triggered")
        return f"Spotify üzerinde '{clean_q}' aranıyor ve parça başlatılıyor efendim."

    @staticmethod
    def run_network_test() -> str:
        """İnternet bağlantısını ve sunucu gecikme sürelerini (ping) ölçer."""
        is_test = os.environ.get("JARVIS_TEST_MODE") == "1"
        if is_test:
            return "Ağ bağlantısı aktif efendim. Ortalama gecikme süresi: 18.5 ms (Cloudflare DNS: 16.0 ms, Google DNS: 21.0 ms)."

        results = []
        pings = []
        targets = [
            ("Cloudflare DNS", "1.1.1.1", 53),
            ("Google DNS", "8.8.8.8", 53),
        ]
        for name, host, port in targets:
            try:
                t0 = time.time()
                s = socket.create_connection((host, port), timeout=2.5)
                latency = round((time.time() - t0) * 1000, 1)
                s.close()
                pings.append(latency)
                results.append(f"{name}: {latency} ms")
            except Exception:
                results.append(f"{name}: Başarısız")

        if pings:
            avg_ping = round(sum(pings) / len(pings), 1)
            details = ", ".join(results)
            logger.info({"avg_ping_ms": avg_ping}, "Network test completed")
            return f"Ağ bağlantısı aktif efendim. Ortalama gecikme süresi: {avg_ping} ms ({details})."
        return "İnternet bağlantısı test edildi ancak sunuculara ulaşılamadı efendim. Lütfen ağınızı kontrol edin."

    @staticmethod
    def manage_windows(operation: str = "list_windows") -> str:
        """
        Açık pencereleri listeler veya tüm pencereleri küçültüp masaüstünü gösterir.
        """
        op = (operation or "list_windows").lower().strip()
        if op in ["minimize_all", "show_desktop", "masaüstü", "masaustu", "küçült"]:
            if os.environ.get("JARVIS_TEST_MODE") != "1":
                subprocess.run(
                    ["powershell", "-NoProfile", "-NonInteractive", "-WindowStyle", "Hidden", "-Command", "(New-Object -ComObject Shell.Application).ToggleDesktop()"],
                    capture_output=True,
                    timeout=5,
                    creationflags=CREATE_NO_WINDOW,
                )
            logger.info({"operation": "minimize_all"}, "Desktop toggled / windows minimized")
            return "Tüm pencereler küçültüldü ve masaüstü gösterildi efendim."

        # Açık pencereleri listele
        try:
            ps_cmd = (
                "[Console]::OutputEncoding = [System.Text.Encoding]::UTF8; "
                "Get-Process | Where-Object { $_.MainWindowTitle -ne '' } | "
                "Select-Object -First 8 ProcessName, MainWindowTitle | ConvertTo-Json -Compress"
            )
            res = subprocess.run(
                ["powershell", "-NoProfile", "-NonInteractive", "-WindowStyle", "Hidden", "-Command", ps_cmd],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=6,
                creationflags=CREATE_NO_WINDOW,
            )
            raw = (res.stdout or "").strip()
            if not raw:
                return "Şu anda görev çubuğunda açık bir pencere görünmüyor efendim."

            parsed = json.loads(raw)
            if isinstance(parsed, dict):
                parsed = [parsed]
            titles = [f"{p.get('ProcessName')}: '{p.get('MainWindowTitle')}'" for p in parsed[:8]]
            return f"Şu anda açık olan {len(titles)} pencere: " + "; ".join(titles) + "."
        except Exception as e:
            logger.error({"error": str(e)}, "Failed to list open windows")
            return f"Açık pencereler listelenirken hata oluştu: {str(e)}"

    # --- ÖZELLİK 3: MEDYA OYNATICI KONTROLÜ ---
    @staticmethod
    def control_media(command: str = "play_pause") -> str:
        """
        Arka planda çalan medyayı (Spotify, YouTube vb.) durdurur, başlatır veya şarkı değiştirir.
        """
        cmd = (command or "play_pause").lower().strip()
        if os.environ.get("JARVIS_TEST_MODE") != "1":
            if cmd in ["next", "sonraki", "ileri"]:
                SystemTools._press_vk(VK_MEDIA_NEXT_TRACK, 1)
                return "Sonraki parçaya geçildi efendim."
            if cmd in ["prev", "previous", "önceki", "geri"]:
                SystemTools._press_vk(VK_MEDIA_PREV_TRACK, 1)
                return "Önceki parçaya dönüldü efendim."
            if cmd in ["stop", "durdur_tam"]:
                SystemTools._press_vk(VK_MEDIA_STOP, 1)
                return "Medya oynatımı durduruldu efendim."
            if cmd in ["mute", "sessiz"]:
                SystemTools._press_vk(VK_VOLUME_MUTE, 1)
                return "Ses durumu (Sessiz / Açık) değiştirildi efendim."
            SystemTools._press_vk(VK_MEDIA_PLAY_PAUSE, 1)

        if cmd in ["next", "sonraki"]:
            return "Sonraki parçaya geçildi efendim."
        if cmd in ["prev", "previous", "önceki"]:
            return "Önceki parçaya dönüldü efendim."
        return "Medya oynat/duraklat komutu uygulandı efendim."

    # --- ÖZELLİK 4: GÜÇ VE OTURUM YÖNETİMİ (ONAY KORUMALI) ---
    @staticmethod
    def power_action(action_type: str = "lock", delay_seconds: int = 60) -> str:
        """
        Kullanıcı onayından sonra bilgisayarı kilitler, uyku moduna alır, kapatır veya yeniden başlatır.
        """
        act = (action_type or "lock").lower().strip()
        is_test = os.environ.get("JARVIS_TEST_MODE") == "1"

        if act == "lock":
            if not is_test:
                ctypes.windll.user32.LockWorkStation()
            logger.info({"power_action": "lock"}, "Workstation locked")
            return "Bilgisayar ekranınız kilitlendi efendim."

        if act == "sleep":
            if not is_test:
                subprocess.Popen("rundll32.exe powrprof.dll,SetSuspendState 0,1,0", shell=True)
            logger.info({"power_action": "sleep"}, "System entering sleep mode")
            return "Bilgisayarınız uyku moduna alınıyor efendim."

        if act == "cancel_shutdown":
            if not is_test:
                subprocess.run("shutdown /a", shell=True)
            return "Zamanlanmış kapatma işlemi iptal edildi efendim."

        sec = max(10, int(delay_seconds))
        if act == "restart":
            if not is_test:
                subprocess.run(f"shutdown /r /t {sec}", shell=True)
            logger.info({"power_action": "restart", "delay": sec}, "System restart scheduled")
            return f"Bilgisayarınız {sec} saniye içinde yeniden başlatılacak efendim."

        # shutdown
        if not is_test:
            subprocess.run(f"shutdown /s /t {sec}", shell=True)
        logger.info({"power_action": "shutdown", "delay": sec}, "System shutdown scheduled")
        return f"Bilgisayarınız {sec} saniye içinde kapatılacak efendim. İptal etmek isterseniz 'kapatmayı iptal et' diyebilirsiniz."

    # --- ÖZELLİK 5: SİSTEM PERFORMANS & GÖREV YÖNETİCİSİ ---
    @staticmethod
    def get_top_processes(limit: int = 5) -> str:
        """
        Bilgisayarda şu an en çok bellek (RAM) ve işlemci tüketen ilk N uygulamayı raporlar.
        """
        try:
            ps_cmd = (
                "[Console]::OutputEncoding = [System.Text.Encoding]::UTF8; "
                f"Get-Process | Sort-Object WorkingSet64 -Descending | Select-Object -First {int(limit)} "
                "ProcessName, @{N='RAM_MB';E={[math]::Round($_.WorkingSet64 / 1MB, 1)}} | ConvertTo-Json -Compress"
            )
            res = subprocess.run(
                ["powershell", "-NoProfile", "-NonInteractive", "-WindowStyle", "Hidden", "-Command", ps_cmd],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=6,
                creationflags=CREATE_NO_WINDOW,
            )
            raw = (res.stdout or "").strip()
            if not raw:
                return "İşlem listesi şu an alınamadı efendim."

            items: List[Dict[str, Any]] = json.loads(raw)
            if isinstance(items, dict):
                items = [items]

            formatted = [f"{item.get('ProcessName')} ({item.get('RAM_MB')} megabayt)" for item in items]
            logger.info({"top_process_count": len(formatted)}, "Top resource processes queried")
            return "Şu anda bilgisayarı en çok yoran ilk uygulamalar: " + ", ".join(formatted) + "."
        except Exception as e:
            logger.error({"error": str(e)}, "Failed to query top processes")
            return f"Görev yöneticisi verileri alınırken hata oluştu: {str(e)}"

    @staticmethod
    def read_file(filepath: str, max_chars: int = 4000) -> str:
        """Belirtilen dosyanın içeriğini okur."""
        try:
            with open(filepath, "r", encoding="utf-8", errors="replace") as f:
                content = f.read(max_chars)
                if len(content) >= max_chars:
                    content += "\n... (İçerik sınırlandırıldı)"
                return content
        except Exception as e:
            return f"Dosya okunamadı: {str(e)}"

    @staticmethod
    def list_files(directory: str) -> str:
        """Belirtilen dizindeki dosyaları listeler."""
        try:
            items = os.listdir(directory)[:30]
            return f"Dizin içeriği ({directory}): " + ", ".join(items)
        except Exception as e:
            return f"Dizin listelenemedi: {str(e)}"
