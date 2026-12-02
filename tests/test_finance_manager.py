"""
tests/test_finance_manager.py - J.A.R.V.I.S. Finans & Portföy Motoru Birim Testleri
Neden:
- BtcTurk REST API istemcisinin (HMAC-SHA256, demo portföy, bakiye, güvenli emir) doğrulanması
- Canlı Gram Altın ve Gram Gümüş fiyat takibi motorunun test edilmesi
- %5 eşik bekçisinin (tekrar konuşmama kilidi, alım fırsatı ve CONFIRM_REQUIRED entegrasyonu) doğrulanması
- Agent hızlı niyet yakalama (0ms fast intent) ve sesli onay sürecinin doğrulanması
"""

import os
os.environ["JARVIS_TEST_MODE"] = "1"
import unittest
from unittest.mock import MagicMock, patch

from core.agent import JarvisAgent
from tools.finance_manager import (
    BtcTurkClient,
    FinanceManager,
    FinanceWatchdog,
    PreciousMetalsTracker,
)


class TestBtcTurkClient(unittest.TestCase):
    def setUp(self):
        self.client = BtcTurkClient(api_key="", api_secret="")
        self.client.reset_demo_portfolio()

    @classmethod
    def tearDownClass(cls):
        # Test bitiminde geçici test dosyasını temizle (gerçek kullanıcı varlıklarına dokunulmaz)
        from tools.json_store import get_data_file_path
        temp_file = get_data_file_path("test_portfolio_temp.json")
        if temp_file.exists():
            try:
                temp_file.unlink()
            except Exception:
                pass

    def test_demo_mode_when_unconfigured(self):
        self.assertFalse(self.client.is_configured)
        self.client.set_demo_asset("BTC", 0.05)
        self.client.set_demo_asset("TRY", 1000.0)
        balances = self.client.get_balances()
        self.assertIsInstance(balances, list)
        self.assertGreater(len(balances), 0)
        assets = [b["asset"] for b in balances]
        self.assertIn("TRY", assets)
        self.assertIn("BTC", assets)

    def test_hmac_headers_generation(self):
        client = BtcTurkClient(api_key="test_key_123", api_secret="dGVzdF9zZWNyZXRfZGF0YQ==")
        headers = client._generate_headers()
        self.assertIn("X-PCK", headers)
        self.assertEqual(headers["X-PCK"], "test_key_123")
        self.assertIn("X-Stamp", headers)
        self.assertIn("X-Signature", headers)

    def test_unapproved_order_rejected(self):
        res = self.client.execute_order(
            pair_symbol="BTCTRY",
            order_type="BUY",
            quantity=0.001,
            approved=False,
        )
        self.assertFalse(res.get("success", False))
        self.assertEqual(res.get("status"), "CONFIRM_REQUIRED")

    def test_demo_order_execution(self):
        self.client.set_demo_asset("TRY", 5000.0)
        init_balances = {b["asset"]: b["free"] for b in self.client.get_balances()}
        init_try = init_balances.get("TRY", 0.0)

        # 1000 TL'lik BTC alımı simüle et
        res = self.client.execute_order(
            pair_symbol="BTCTRY",
            order_type="BUY",
            quantity=0.0002,
            price=3500000.0,
            approved=True,
        )
        self.assertTrue(res.get("success"))
        new_balances = {b["asset"]: b["free"] for b in self.client.get_balances()}
        self.assertLess(new_balances.get("TRY", 0.0), init_try)

    def test_key_preview(self):
        client = BtcTurkClient(api_key="1234567890abcdef", api_secret="dGVzdA==")
        preview = client.get_key_preview()
        self.assertEqual(preview, "1234***cdef")

    def test_verify_credentials_validation(self):
        # Boş anahtar kontrolü
        ok, msg = self.client.verify_credentials("", "")
        self.assertFalse(ok)
        self.assertIn("boş", msg.lower())

        # Geçersiz base64 secret kontrolü
        ok, msg = self.client.verify_credentials("my_key", "geçersiz_şifre!@#")
        self.assertFalse(ok)
        self.assertIn("base64", msg.lower())

    def test_set_and_remove_portfolio_asset(self):
        # Akıllı portföy ikizine yeni varlık ekleme
        self.client.set_demo_asset("AVAX", 15.0, 1200.0)
        assets = self.client.get_demo_portfolio()
        self.assertIn("AVAX", assets)
        self.assertEqual(assets["AVAX"]["amount"], 15.0)

        # Varlık silme
        self.client.remove_demo_asset("AVAX")
        assets_after = self.client.get_demo_portfolio()
        self.assertNotIn("AVAX", assets_after)

    @patch("requests.get")
    def test_verify_credentials_success(self, mock_get):
        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.json.return_value = {"success": True, "data": []}
        mock_get.return_value = mock_resp

        ok, msg = self.client.verify_credentials("test_key", "dGVzdF9zZWNyZXQ=")
        self.assertTrue(ok)
        self.assertIn("başarılı", msg.lower())

    def test_clear_credentials(self):
        client = BtcTurkClient(api_key="key", api_secret="secret")
        client.clear_credentials()
        self.assertFalse(client.is_configured)


class TestPreciousMetalsTracker(unittest.TestCase):
    def setUp(self):
        self.tracker = PreciousMetalsTracker()

    def test_get_rates_returns_valid_structure(self):
        rates = self.tracker.get_rates()
        self.assertIn("gram_gold_try", rates)
        self.assertIn("gram_silver_try", rates)
        self.assertIn("gram_gold_daily_pct", rates)
        self.assertIn("gram_silver_daily_pct", rates)
        self.assertGreater(rates["gram_gold_try"], 0)
        self.assertGreater(rates["gram_silver_try"], 0)


class TestFinanceWatchdog(unittest.TestCase):
    def setUp(self):
        self.watchdog = FinanceWatchdog()
        self.watchdog.set_threshold(5.0)
        self.watchdog._notified_steps.clear()

    def test_step_lock_prevents_duplicate_notifications(self):
        # 1. Bildirim: BTC %6 düştü (step = -1) -> Bildirilmeli
        summary_drop_6 = {
            "basket": [{"asset": "BTC", "daily_pct": -6.2, "current_price": 3800000.0}],
            "available_cash_try": 5000.0,
            "metals": {"gram_gold_daily_pct": 1.0, "gram_silver_daily_pct": 0.5},
        }

        with patch("tools.finance_manager.alert_bus.push") as mock_push:
            self.watchdog.check_and_notify(summary_drop_6)
            self.assertEqual(mock_push.call_count, 1)

        # 2. Bildirim: BTC hâlâ %6.4 düştü (step hâlâ -1) -> İkinci kez bildirilmemeli (spam engeli)
        summary_drop_6_4 = {
            "basket": [{"asset": "BTC", "daily_pct": -6.4, "current_price": 3790000.0}],
            "available_cash_try": 5000.0,
            "metals": {"gram_gold_daily_pct": 1.0, "gram_silver_daily_pct": 0.5},
        }

        with patch("tools.finance_manager.alert_bus.push") as mock_push:
            self.watchdog.check_and_notify(summary_drop_6_4)
            mock_push.assert_not_called()

        # 3. Bildirim: BTC düşüşü %11'e ulaştı (step = -2) -> Yeni basamak olduğu için bildirmeli
        summary_drop_11 = {
            "basket": [{"asset": "BTC", "daily_pct": -11.0, "current_price": 3600000.0}],
            "available_cash_try": 5000.0,
            "metals": {"gram_gold_daily_pct": 1.0, "gram_silver_daily_pct": 0.5},
        }

        with patch("tools.finance_manager.alert_bus.push") as mock_push:
            self.watchdog.check_and_notify(summary_drop_11)
            self.assertEqual(mock_push.call_count, 1)


class TestAgentFinanceIntegration(unittest.TestCase):
    def setUp(self):
        self.agent = JarvisAgent()
        self.agent.finance_manager.btcturk.reset_demo_portfolio()
        self.agent.finance_manager.btcturk.set_demo_asset("TRY", 2500.0)
        self.agent.finance_manager.btcturk.set_demo_asset("BTC", 0.01)

    @classmethod
    def tearDownClass(cls):
        from tools.json_store import get_data_file_path
        temp_file = get_data_file_path("test_portfolio_temp.json")
        if temp_file.exists():
            try:
                temp_file.unlink()
            except Exception:
                pass

    def test_fast_intent_portfolio_routing(self):
        res = self.agent.process_input("portföyümün durumu nedir")
        self.assertIn(res.get("status"), ("EXECUTED", "SUCCESS"))
        self.assertIn("BtcTurk", res.get("reply", ""))
        self.assertIn("Portföy", res.get("reply", ""))

    def test_fast_intent_metals_routing(self):
        res = self.agent.process_input("altın ve gümüş ne kadar")
        self.assertIn(res.get("status"), ("EXECUTED", "SUCCESS"))
        self.assertIn("Gram Altın", res.get("reply", ""))
        self.assertIn("Gram Gümüş", res.get("reply", ""))

    def test_drop_opportunity_requires_confirmation(self):
        # Pending action tanımla (düşüş fırsatı alım emri)
        self.agent.pending_action = {
            "action": "execute_btcturk_order",
            "params": {
                "pair": "BTCTRY",
                "order_type": "BUY",
                "total_try": 500.0,
                "asset": "BTC",
            },
            "device_log": "BtcTurk BTC Alım Emri (500 TL)",
            "reply": "BtcTurk üzerinde 500 TL tutarında BTC alım emri iletiliyor.",
        }

        # Kullanıcı onayladığında çalıştır
        confirm_res = self.agent.confirm_pending(approved=True)
        self.assertIn(confirm_res.get("status"), ("EXECUTED", "SUCCESS"))
        reply = confirm_res.get("reply", "")
        self.assertTrue("BTC" in reply or "BtcTurk" in reply or "Demo" in reply)

    def test_agent_portfolio_asset_voice_commands(self):
        # 1. Tekli varlık ekleme: "sepetime 2.5 DOT ekle"
        res_add = self.agent.process_input("sepetime 2.5 DOT ekle")
        self.assertIn(res_add.get("status"), ("EXECUTED", "SUCCESS"))
        self.assertIn("DOT", res_add.get("reply", ""))
        self.assertIn("DOT", self.agent.finance_manager.get_portfolio_assets())

        # 2. Çoklu doğal dil varlık tanımlama: "elimde 0.02 btc, 0.4 eth ve 3500 tl nakit var"
        res_multi = self.agent.process_input("elimde 0.02 btc, 0.4 eth ve 3500 tl nakit var")
        self.assertIn(res_multi.get("status"), ("EXECUTED", "SUCCESS"))
        self.assertIn("BTC", res_multi.get("reply", ""))
        self.assertIn("ETH", res_multi.get("reply", ""))
        self.assertIn("TL", res_multi.get("reply", ""))
        portfolio = self.agent.finance_manager.get_portfolio_assets()
        self.assertEqual(portfolio["BTC"]["amount"], 0.02)
        self.assertEqual(portfolio["ETH"]["amount"], 0.4)
        self.assertEqual(portfolio["TRY"]["amount"], 3500.0)

        # 3. Varlık çıkarma: "sepetimden DOT çıkar"
        res_del = self.agent.process_input("sepetimden DOT çıkar")
        self.assertIn(res_del.get("status"), ("EXECUTED", "SUCCESS"))
        self.assertNotIn("DOT", self.agent.finance_manager.get_portfolio_assets())

    def test_fast_cached_portfolio_summary_zero_latency(self):
        """Varlıklarım açılışında önbellekli özet çağrısı 10sn beklemeden milisaniyeler içinde dönmeli."""
        import time as _t
        self.agent.finance_manager.set_portfolio_asset("ALTIN", 3.5, 23800.0)
        # Önce bir warm cache oluşturulduğunu doğrula
        t0 = _t.perf_counter()
        fast_sum = self.agent.finance_manager.get_portfolio_summary(fast_cached=True)
        elapsed = _t.perf_counter() - t0
        self.assertTrue(fast_sum.get("success"))
        self.assertLess(elapsed, 0.5)
        self.assertTrue(any(i.get("asset") == "ALTIN" for i in fast_sum.get("basket_items", [])))


if __name__ == "__main__":
    unittest.main()
