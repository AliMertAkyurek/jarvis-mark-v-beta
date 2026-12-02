"""
J.A.R.V.I.S. 8 Hata Çözümü ve İyileştirme Yol Haritası Doğrulama Testleri (tests/test_jarvis_improvements.py)
"""

import os
import re
import unittest
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
os.environ["JARVIS_TEST_MODE"] = "1"


class TestJarvisImprovements(unittest.TestCase):
    """8 Kritik Hata Çözümü ve İyileştirmeyi Doğrulayan Test Grubu."""

    def setUp(self):
        from core.agent import JarvisAgent
        self.agent = JarvisAgent()
        self.agent.proactive_advisor.set_persona_mode("centilmen")

    def test_1_top_bar_centered_and_clean_badges(self):
        """1. ONLINE rozetinin ortalandığını ve gereksiz simgelerin silindiğini doğrular."""
        html = (BASE_DIR / "ui" / "index.html").read_text(encoding="utf-8")
        # Online pill ortalanmış olmalı
        self.assertIn("absolute left-1/2 -translate-x-1/2", html)
        self.assertIn("ONLINE // GEMINI CL", html)
        # Sağ üstteki gereksiz eski rozetler silinmiş olmalı
        self.assertNotIn("AATRII", html)
        self.assertNotIn("WARLAF", html)
        self.assertNotIn("lblWakeWordStatus", html)

    def test_2_pomodoro_live_timer_sync(self):
        """2. Pomodoro kalan süresinin saatin yanındaki rozetle senkronize çalıştığını doğrular."""
        live_data = self.agent.pomodoro_coach.get_live_data()
        self.assertIn("active", live_data)
        self.assertIn("remaining_seconds", live_data)
        self.assertIn("formatted_remaining", live_data)

        # ui/index.html dosyasında pomodoro rozeti olmalı
        html = (BASE_DIR / "ui" / "index.html").read_text(encoding="utf-8")
        self.assertIn("hudPomodoroBadge", html)

    def test_3_spotify_and_youtube_default_app(self):
        """3. Spotify masaüstü protokolü ve YouTube varsayılan tarayıcı yönlendirmesini test eder."""
        from tools.system_control import SystemTools
        tools = SystemTools()

        # YouTube varsayılan tarayıcı testi
        res_yt = tools.open_app("youtube")
        self.assertIn("varsayılan tarayıcınızda açıldı", res_yt)

        # Spotify direkt arama testi
        res_spot = tools.play_spotify("Tarkan Kuzu Kuzu")
        self.assertIn("Spotify üzerinde", res_spot)
        self.assertIn("Tarkan Kuzu Kuzu", res_spot)

        # Fast detect intent spotify
        dec = self.agent._fast_detect_intent("spotify'dan duman çal")
        self.assertIsNotNone(dec)
        self.assertEqual(dec.get("action"), "play_spotify")
        self.assertEqual(dec.get("params", {}).get("query"), "duman")

        dec2 = self.agent._fast_detect_intent("spotifydan şarkı aç")
        self.assertIsNotNone(dec2)
        self.assertEqual(dec2.get("action"), "play_spotify")

        dec3 = self.agent._fast_detect_intent("spotify'dan Tarkan Kuzu Kuzu şarkısını aç")
        self.assertIsNotNone(dec3)
        self.assertEqual(dec3.get("action"), "play_spotify")
        self.assertEqual(dec3.get("params", {}).get("query"), "Tarkan Kuzu Kuzu")

    def test_4_finance_metals_and_currencies_support(self):
        """4. Varlıklara Altın, Gümüş, Dolar ve Euro desteğini doğrular."""
        from tools.finance_manager import finance_manager

        # Asset code synonyms
        self.assertEqual(self.agent._get_asset_code("altın"), "ALTIN")
        self.assertEqual(self.agent._get_asset_code("gram altın"), "ALTIN")
        self.assertEqual(self.agent._get_asset_code("gümüş"), "GUMUS")
        self.assertEqual(self.agent._get_asset_code("dolar"), "USD")
        self.assertEqual(self.agent._get_asset_code("euro"), "EUR")

        # Parse multi assets
        parsed = self.agent._parse_multi_assets("elimde 10 gram altın 50 gram gümüş ve 500 dolar var")
        codes = [p[0] for p in parsed]
        self.assertIn("ALTIN", codes)
        self.assertIn("GUMUS", codes)
        self.assertIn("USD", codes)

        # Portfolio summary should include non-crypto assets
        finance_manager.set_portfolio_asset("ALTIN", 5.0)
        finance_manager.set_portfolio_asset("USD", 100.0)
        summary = finance_manager.get_portfolio_summary()
        self.assertTrue(summary.get("total_portfolio_try", 0) > 0)
        basket_assets = [item["asset"] for item in summary.get("basket_items", [])]
        self.assertIn("ALTIN", basket_assets)
        self.assertIn("USD", basket_assets)

    def test_5_message_deduplication_guard(self):
        """5. ui/index.html içinde 3.5 saniyelik çift mesaj engelleme mekanizmasını doğrular."""
        html = (BASE_DIR / "ui" / "index.html").read_text(encoding="utf-8")
        self.assertIn("recentMessages", html)
        self.assertIn("now - m.time < 3500", html)

    def test_6_network_ping_test(self):
        """6. Ağ gecikmesi ve bağlantı testi butonu komutunun çalıştığını doğrular."""
        from tools.system_control import SystemTools
        tools = SystemTools()
        res = tools.run_network_test()
        self.assertIn("Ağ bağlantısı", res)
        self.assertIn("gecikme", res)

        # Fast detect intent
        dec = self.agent._fast_detect_intent("Ağ gecikmesi ve bağlantıyı test et")
        self.assertIsNotNone(dec)
        self.assertEqual(dec.get("action"), "network_ping_test")

    def test_7_persona_switching_and_style(self):
        """7. Kişilik modunun dinamik üslup dönüşümünü doğrular (askeri -> komutanım)."""
        # Askeri moda geçiş
        res = self.agent.process_input("askeri moda geç")
        self.assertIn("komutanım", res.get("reply", "").lower())
        self.assertEqual(self.agent.proactive_advisor.persona_mode, "askeri")

        # Askeri modda selam veya genel komut yanıtında "komutanım" bulunmalı
        res2 = self.agent.process_input("nasılsın")
        self.assertIn("komutanım", res2.get("reply", "").lower())
        self.assertNotIn("efendim", res2.get("reply", "").lower())

        # Centilmen moda dönüş
        res3 = self.agent.process_input("centilmen moda geç")
        self.assertEqual(self.agent.proactive_advisor.persona_mode, "centilmen")

    def test_8_window_controls_and_mouse_drag(self):
        """8. Sadece sol tıkla taşıma, çift tıklamayla tam ekran/büyütme ve resize yapılandırmasını test eder."""
        from tools.window_manager import window_manager, WindowManager

        # toggle_maximize methodu mevcut ve çalışır olmalı
        self.assertTrue(hasattr(window_manager, "toggle_maximize"))
        
        # Mock window ile toggle_maximize
        class MockWin:
            def __init__(self):
                self.calls = []
                self.maximized = False
            def maximize(self):
                self.calls.append("maximize")
            def restore(self):
                self.calls.append("restore")
            def toggle_fullscreen(self):
                self.calls.append("toggle_fullscreen")

        wm = WindowManager()
        mock = MockWin()
        wm.set_window(mock)
        # Ilk çağrı maximize
        wm.toggle_maximize()
        # İkinci çağrı restore
        wm.toggle_maximize()
        self.assertIn("maximize", mock.calls)
        self.assertIn("restore", mock.calls)

        # ui/index.html dosyasında sadece sol tık kontrolü (e.button !== 0) ve dblclick kontrolü bulunmalı
        html = (BASE_DIR / "ui" / "index.html").read_text(encoding="utf-8")
        self.assertIn("e.button !== 0", html)
        self.assertIn("topHeaderBar.addEventListener('dblclick'", html)
        self.assertIn("toggle_maximize", html)

        # desktop_app.py dosyasında easy_drag=False ve resizable=True olmalı
        desk_code = (BASE_DIR / "desktop_app.py").read_text(encoding="utf-8")
        self.assertIn("easy_drag=False", desk_code)
        self.assertIn("resizable=True", desk_code)
        self.assertIn("enable_window_resize", desk_code)

    def test_9_pepe_and_universal_crypto_tracking(self):
        """9. PEPE ve tüm küresel coinlerin (Binance/BtcTurk) tanınmasını ve hassas fiyat takibini test eder."""
        from tools.finance_manager import finance_manager

        # PEPE ve diğer altcoin kodlarının tanınması
        self.assertEqual(self.agent._get_asset_code("pepe"), "PEPE")
        self.assertEqual(self.agent._get_asset_code("shib"), "SHIB")
        self.assertEqual(self.agent._get_asset_code("render"), "RENDER")
        self.assertEqual(self.agent._get_asset_code("sui"), "SUI")
        # Türkçe eylemler veya dolgu kelimeleri coin kodu olarak algılanmamalı
        self.assertIsNone(self.agent._get_asset_code("var"))
        self.assertIsNone(self.agent._get_asset_code("ekle"))
        self.assertIsNone(self.agent._get_asset_code("sepetim"))

        # Hızlı niyet ve çoklu varlık ayrıştırma testi
        parsed = self.agent._parse_multi_assets("sepetime 500000 pepe ekle")
        self.assertEqual(len(parsed), 1)
        self.assertEqual(parsed[0][0], "PEPE")
        self.assertEqual(parsed[0][1], 500000.0)

        # PEPE portföy ekleme ve mikro fiyat hassasiyeti (round(px, 8))
        finance_manager.set_portfolio_asset("PEPE", 1000000.0)
        summary = finance_manager.get_portfolio_summary()
        pepe_item = next((item for item in summary.get("basket_items", []) if item["asset"] == "PEPE"), None)
        self.assertIsNotNone(pepe_item, "PEPE portföy sepetinde bulunmalıdır!")
        self.assertTrue(pepe_item["current_price_try"] > 0, "PEPE birim fiyatı 0 TL'ye yuvarlanmamalı, 0'dan büyük olmalıdır!")
        self.assertTrue(pepe_item["current_value_try"] > 0, "PEPE toplam değeri 0'dan büyük olmalıdır!")

    def test_10_gold_balance_and_turkish_quantity_parsing(self):
        """Altın fiyatının 12 bin TL gibi eski/yanlış fiyata takılmadığını ve 3.5 gramın gerçek değerini (~23 bin TL) aldığını doğrula."""
        from tools.finance_manager import finance_manager
        from core.agent import JarvisAgent

        # 1. Canlı kurlarda gram_altin_try ve gram_gold_try tutarlılığı
        rates = finance_manager.metals.fetch_live_rates(force=True)
        self.assertIn("gram_gold_try", rates)
        self.assertIn("gram_altin_try", rates)
        self.assertEqual(rates["gram_gold_try"], rates["gram_altin_try"])
        self.assertGreater(rates["gram_gold_try"], 5000.0, "Canlı gram altın kuru 5000 TL'den yüksek olmalıdır!")

        # 2. 3.5 gram altın ekleme ve portföy özeti testi
        finance_manager.set_portfolio_asset("ALTIN", 3.5)
        summary = finance_manager.get_portfolio_summary()
        gold_item = next((item for item in summary.get("basket_items", []) if item["asset"] == "ALTIN"), None)
        self.assertIsNotNone(gold_item, "ALTIN portföy sepetinde bulunmalıdır!")
        # 3.5 * ~6600 TL = ~23,100 TL (12.000 TL değil!)
        self.assertGreater(gold_item["current_value_try"], 20000.0, f"3.5 gram altın değeri 20 bin TL üzerinde olmalıdır, bulunan: {gold_item['current_value_try']}")

        # 3. Doğal Türkçe miktar ayrıştırma ("3 buçuk", "3.5", "üç buçuk", "yarım", "çeyrek")
        p1 = JarvisAgent._parse_multi_assets("3.5 gram altın ekle")
        p2 = JarvisAgent._parse_multi_assets("3 buçuk gram altın")
        p3 = JarvisAgent._parse_multi_assets("üç buçuk gram altın sepetime ekle")
        p4 = JarvisAgent._parse_multi_assets("yarım gram altın")
        p5 = JarvisAgent._parse_multi_assets("çeyrek gram altın")

        self.assertEqual(p1, [("ALTIN", 3.5)])
        self.assertEqual(p2, [("ALTIN", 3.5)])
        self.assertEqual(p3, [("ALTIN", 3.5)])
        self.assertEqual(p4, [("ALTIN", 0.5)])
        self.assertEqual(p5, [("ALTIN", 0.25)])

    def test_11_cost_pnl_window_and_tray_exit(self):
        """Maliyet bazlı kâr/zarar hesabını, tam ekran geçişini ve tepsi çıkış mekanizmasını doğrula."""
        from tools.finance_manager import finance_manager
        from tools.window_manager import window_manager
        from core.agent import JarvisAgent

        # 1. 3.5 gram altın 23.800 TL maliyetle eklenip kâr/zarar hesabı kontrol edilir
        finance_manager.set_portfolio_asset("ALTIN", 3.5, 23800.0)
        summary = finance_manager.get_portfolio_summary()
        gold_item = next((i for i in summary["basket_items"] if i["asset"] == "ALTIN"), None)
        self.assertIsNotNone(gold_item)
        self.assertEqual(gold_item["total_cost_try"], 23800.0)
        self.assertTrue(gold_item["has_cost"])
        # Güncel değer ~23.100 TL olduğunda PnL ~ -700 TL (zarar) olmalıdır
        expected_pnl = gold_item["current_value_try"] - 23800.0
        self.assertAlmostEqual(gold_item["total_pnl_try"], expected_pnl, delta=1.0)
        self.assertIn("overall_pnl_try", summary)
        self.assertIn("overall_roi_pct", summary)
        self.assertIn("total_invested_cost_try", summary)

        # 2. Doğal Türkçe maliyetli cümle tespiti
        res1 = self.agent._fast_detect_intent("23800 liraya 3.5 gram altın aldım")
        self.assertIsNotNone(res1)
        self.assertEqual(res1["action"], "set_portfolio_asset")
        self.assertEqual(res1["params"]["asset"], "ALTIN")
        self.assertEqual(res1["params"]["amount"], 3.5)
        self.assertEqual(res1["params"]["cost"], 23800.0)

        # 3. Pencere tam ekran / restore durumu tespit testi
        is_max = window_manager.is_fullscreen_or_maximized()
        self.assertIsInstance(is_max, bool)

        # 4. enable_window_resize çağrısının güvenli olduğunu ve hata fırlatmadığını doğrula
        from tools.window_manager import enable_window_resize
        self.assertTrue(enable_window_resize())

    def test_12_concise_meaningful_replies_and_no_duplication(self):
        """12. Yanıtların kısa, öz, anlamlı olduğunu ve mükerrer selamlaşma/birleştirme olmadığını doğrula."""
        # 1. Günaydın makro brifingi test
        briefing = self.agent.macro_runner.run_scenario("gunaydin")
        # "Günaydın efendim" sadece 1 kez geçmeli, mükerrer olmamalı
        self.assertEqual(briefing.lower().count("günaydın efendim"), 1)
        self.assertNotIn("Hava durumu bilgisi güncelleniyor", briefing)
        # Kelime sayısı makul uzunlukta (kısa ve anlamlı) olmalı (en fazla 25 kelime)
        self.assertLess(len(briefing.split()), 25)

        # 2. Çalışma modu makrosu test
        work_mode = self.agent.macro_runner.run_scenario("calisma_modu")
        self.assertIn("Çalışma modu devrede efendim", work_mode)
        self.assertLess(len(work_mode.split()), 15)

        # 3. Portföy kayıt cevabı kısa ve doğrudan olmalı
        portfolio_res = self.agent._execute_action("set_portfolio_asset", {"asset": "ALTIN", "amount": 3.5, "cost": 23800.0})
        self.assertIn("Efendim, 3.5 gram Altın (23,800 TL alış maliyeti ile) portföyünüze kaydedildi.", portfolio_res)
        self.assertNotIn("7/24 takibe başladım", portfolio_res)

        # 4. Action çalıştırıldığında execution_result'un mükerrer LLM yanıtıyla birleşmediğini doğrula
        class MockLLM:
            def chat(self, history, format_json=True):
                return '{"action": "set_volume", "params": {"level": 50}, "reply": "Ses seviyesini yüzde 50 yapıyorum efendim."}'
        
        old_llm = self.agent.llm
        self.agent.llm = MockLLM()
        try:
            res = self.agent.process_input("sesi 50 yap")
            self.assertEqual(res.get("reply"), "Sistem ses seviyesi yüzde 50 olarak ayarlandı efendim.")
            self.assertNotIn("Ses seviyesini yüzde 50 yapıyorum", res.get("reply"))
        finally:
            self.agent.llm = old_llm

        # 5. Mükerrer selam temizleme (deduplication) testi
        dup_text = "Günaydın efendim. Günaydın efendim. Saat 10:28. Tüm sistemler hazır."
        cleaned = self.agent.proactive_advisor.apply_persona_style(dup_text)
        self.assertEqual(cleaned.lower().count("günaydın efendim"), 1)


if __name__ == "__main__":
    unittest.main()
