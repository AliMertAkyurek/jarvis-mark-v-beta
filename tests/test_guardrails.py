"""
Jarvis Güvenlik Katmanı (Guardrails) Birim Testleri
"""

import sys
import os
import unittest
from pathlib import Path

os.environ["JARVIS_TEST_MODE"] = "1"

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core.guardrails import Guardrails, ActionStatus

class TestJarvisGuardrails(unittest.TestCase):
    def setUp(self):
        self.guard = Guardrails(policy_path="config/policy.yaml", audit_log_path="logs/audit_test.log")

    def test_allowed_actions(self):
        # Saat sorgulama serbest olmalı
        status, _ = self.guard.evaluate("get_time")
        self.assertEqual(status, ActionStatus.ALLOWED)

        # Sistem durumu serbest olmalı
        status, _ = self.guard.evaluate("get_system_stats")
        self.assertEqual(status, ActionStatus.ALLOWED)

    def test_forbidden_actions(self):
        # Dosya silme KESİNLİKLE yasak olmalı
        status, reason = self.guard.evaluate("delete_file", {"path": "test.txt"})
        self.assertEqual(status, ActionStatus.FORBIDDEN)
        self.assertIn("Yasaklı eylem", reason)

        # Şifre sızdırma KESİNLİKLE yasak olmalı
        status, _ = self.guard.evaluate("access_credentials")
        self.assertEqual(status, ActionStatus.FORBIDDEN)

        # Güvenlik kapatma yasak olmalı
        status, _ = self.guard.evaluate("disable_security")
        self.assertEqual(status, ActionStatus.FORBIDDEN)

    def test_confirm_required_actions(self):
        # Dosya yazma onay istemeli
        status, _ = self.guard.evaluate("write_file", {"path": str(Path.home() / "Downloads" / "test.txt")})
        self.assertEqual(status, ActionStatus.CONFIRM_REQUIRED)

        # Mail gönderme onay istemeli
        status, _ = self.guard.evaluate("send_email", {"to": "test@example.com", "body": "merhaba"})
        self.assertEqual(status, ActionStatus.CONFIRM_REQUIRED)

    def test_path_boundary_enforcement(self):
        # İzin verilmeyen kök dizindeki dosya okuma isteği (örn: C:\Windows) YASAKLANMALI
        status, reason = self.guard.evaluate("read_file", {"path": "C:\\Windows\\System32\\drivers\\etc\\hosts"})
        self.assertEqual(status, ActionStatus.FORBIDDEN)
        self.assertIn("İzin verilmeyen dizin", reason)

        # İzinli kök dizindeki okuma serbest olmalı
        allowed_path = os.path.abspath("config/policy.yaml")
        status, _ = self.guard.evaluate("read_file", {"path": allowed_path})
        self.assertEqual(status, ActionStatus.ALLOWED)

    def test_app_whitelist(self):
        # Beyaz listedeki uygulama doğrudan serbest
        status, _ = self.guard.evaluate("open_app", {"app_name": "calc"})
        self.assertEqual(status, ActionStatus.ALLOWED)

        # Beyaz listede olmayan uygulama için onay istenmeli
        status, _ = self.guard.evaluate("open_app", {"app_name": "unknown_app"})
        self.assertEqual(status, ActionStatus.CONFIRM_REQUIRED)

if __name__ == "__main__":
    unittest.main()
