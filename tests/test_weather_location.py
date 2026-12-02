import os
import sys
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

os.environ["JARVIS_TEST_MODE"] = "1"
ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from core.agent import JarvisAgent
from tools.system_control import SystemTools, strip_turkish_location_suffix


class TestWeatherAndLocation(unittest.TestCase):
    """Otomatik IP konum tespiti, Türkçe şehir ayrıştırma ve Open-Meteo eşleşme testleri."""

    def setUp(self):
        SystemTools.clear_location_cache()
        self.agent = JarvisAgent()

    def tearDown(self):
        SystemTools.clear_location_cache()

    def test_01_auto_location_queries_return_empty_location(self):
        """Şehir belirtilmeyen veya konum zamiri içeren sorgular otomatik konum ('') dönmeli."""
        queries = [
            "hava durumu nasıl",
            "şu anki hava durumu nasıl",
            "şuan ki hava durumu nasıl",
            "bugünkü hava durumu nasıl",
            "hava durumu nasıl ki",
            "burada hava durumu nasıl",
            "dışarıda hava nasıl",
            "konumumda hava durumu",
            "hey jarvis hava durumu nasıl",
            "hey friday kaç derece",
        ]
        for q in queries:
            res = self.agent._fast_detect_intent(q)
            self.assertIsNotNone(res, f"Sorgu algılanmadı: {q}")
            self.assertEqual(res.get("action"), "get_weather", f"Yanlış eylem ({q}): {res}")
            self.assertEqual(res.get("params", {}).get("location"), "", f"Konum boş olmalıydı ({q}): {res}")

    def test_02_kirsehir_and_suffix_variants(self):
        """Kırşehir ve ek/yazım bozulması içeren sorgular tam olarak 'Kırşehir' dönmeli."""
        queries = [
            "kırşehirde hava durumu nasıl",
            "Kırşehir'de hava durumu nasıl",
            "kırşehirdeki hava durumu",
            "kırşehirde hava durum nasıl",
            "kırşehir'in hava durumu",
            "kırşehir kaç derece",
        ]
        for q in queries:
            res = self.agent._fast_detect_intent(q)
            self.assertIsNotNone(res, f"Sorgu algılanmadı: {q}")
            self.assertEqual(res.get("action"), "get_weather")
            self.assertEqual(
                res.get("params", {}).get("location"),
                "Kırşehir",
                f"Kırşehir yerine yanlış konum ({q}): {res}",
            )

    def test_03_turkish_provinces_not_mutilated_by_suffix_stripping(self):
        """Sonu da/de/in/ın gibi ek harfleriyle biten iller kırpılmamalı."""
        cases = {
            "Niğde": "Niğde",
            "Niğde'de": "Niğde",
            "Niğdede": "Niğde",
            "Isparta": "Isparta",
            "Ispartada": "Isparta",
            "Mersin": "Mersin",
            "Mersinde": "Mersin",
            "Mardin": "Mardin",
            "Mardinde": "Mardin",
            "Aydın": "Aydın",
            "Aydında": "Aydın",
            "Samsun": "Samsun",
            "Samsunda": "Samsun",
            "Giresun": "Giresun",
            "Giresunda": "Giresun",
            "Bartın": "Bartın",
            "Artvin": "Artvin",
        }
        for raw, expected in cases.items():
            self.assertEqual(
                strip_turkish_location_suffix(raw),
                expected,
                f"İl adı bozuldu: {raw}",
            )

    def test_04_district_and_world_city_parsing(self):
        """İl+ilçe ve dünya şehirleri doğru ayrıştırılmalı."""
        cases = {
            "istanbul kadıköyde hava nasıl": "İstanbul Kadıköy",
            "kırşehir kamanda hava durumu": "Kırşehir Kaman",
            "londrada hava nasıl": "Londra",
            "new york hava durumu": "New York",
        }
        for q, expected in cases.items():
            res = self.agent._fast_detect_intent(q)
            self.assertIsNotNone(res)
            self.assertEqual(res.get("action"), "get_weather")
            self.assertEqual(res.get("params", {}).get("location"), expected, f"Sorgu: {q}")

    @patch("tools.system_control.requests.get")
    def test_05_resolve_coordinates_rejects_foreign_stray_word_kano_bug(self, mock_get):
        """'Kırşehir Durum' aramasında 'Durum' için Kano Devleti dönse bile reddedilip Kırşehir seçilmeli."""

        def fake_get(url, params=None, timeout=6):
            resp = MagicMock()
            resp.status_code = 200
            name = (params or {}).get("name", "")
            if name == "Kırşehir Durum":
                resp.json.return_value = {"results": []}
            elif name == "Durum":
                resp.json.return_value = {
                    "results": [
                        {"name": "Durum", "admin1": "Kano Devleti", "country_code": "NG", "latitude": 12.1, "longitude": 8.2},
                    ]
                }
            elif name == "Kırşehir":
                resp.json.return_value = {
                    "results": [
                        {
                            "name": "Kırşehir",
                            "admin1": "Kırşehir",
                            "country_code": "TR",
                            "feature_code": "PPLA",
                            "population": 130000,
                            "latitude": 39.1458,
                            "longitude": 34.1639,
                        }
                    ]
                }
            else:
                resp.json.return_value = {"results": []}
            return resp

        mock_get.side_effect = fake_get
        place = SystemTools._resolve_coordinates("Kırşehir Durum")
        self.assertIsNotNone(place)
        self.assertEqual(place.get("name"), "Kırşehir")
        self.assertEqual(place.get("country_code"), "TR")

    @patch("tools.system_control.requests.get")
    def test_06_resolve_coordinates_matches_correct_district_admin(self, mock_get):
        """'İstanbul Kadıköy' aramasında Yalova/Aydın değil admin1='İstanbul' olan Kadıköy seçilmeli."""

        def fake_get(url, params=None, timeout=6):
            resp = MagicMock()
            resp.status_code = 200
            name = (params or {}).get("name", "")
            if name == "İstanbul Kadıköy":
                resp.json.return_value = {"results": []}
            elif name == "Kadıköy":
                resp.json.return_value = {
                    "results": [
                        {"name": "Kadıköy", "admin1": "Yalova", "country_code": "TR", "population": 2741, "latitude": 40.6, "longitude": 29.2},
                        {"name": "Kadıköy", "admin1": "Aydın", "country_code": "TR", "population": 1752, "latitude": 37.8, "longitude": 27.8},
                        {"name": "Kadıköy", "admin1": "İstanbul", "country_code": "TR", "population": 480000, "latitude": 40.99, "longitude": 29.02},
                    ]
                }
            else:
                resp.json.return_value = {"results": []}
            return resp

        mock_get.side_effect = fake_get
        place = SystemTools._resolve_coordinates("İstanbul Kadıköy")
        self.assertIsNotNone(place)
        self.assertEqual(place.get("name"), "Kadıköy")
        self.assertEqual(place.get("admin1"), "İstanbul")

    @patch("tools.system_control.requests.get")
    def test_07_detect_current_location_fallback_and_cache(self, mock_get):
        """ipinfo başarısız olunca ip-api.com'a düşmeli, Türkçe ili normalize etmeli ve önbellekten dönmeli."""

        def fake_get(url, params=None, timeout=3.5):
            if "ipinfo.io" in url:
                raise ConnectionError("ipinfo timeout")
            resp = MagicMock()
            resp.status_code = 200
            resp.json.return_value = {
                "status": "success",
                "country": "Türkiye",
                "countryCode": "TR",
                "regionName": "Kirsehir",
                "city": "Kirsehir",
                "lat": 39.1458,
                "lon": 34.1639,
            }
            return resp

        mock_get.side_effect = fake_get
        first = SystemTools.detect_current_location(force_refresh=True)
        self.assertIsNotNone(first)
        self.assertEqual(first["name"], "Kırşehir")
        self.assertEqual(first["country_code"], "TR")
        calls_after_first = mock_get.call_count

        second = SystemTools.detect_current_location()
        self.assertIsNotNone(second)
        self.assertEqual(second["name"], "Kırşehir")
        self.assertEqual(mock_get.call_count, calls_after_first)


if __name__ == "__main__":
    unittest.main()
