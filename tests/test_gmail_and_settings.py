import json
import os
import unittest
from email.message import EmailMessage
from pathlib import Path
from unittest.mock import patch

os.environ["JARVIS_TEST_MODE"] = "1"

from core.agent import JarvisAgent
from core.guardrails import Guardrails
from tools.gmail_agent import GmailAgent


class _DummyLLM:
    active_backend = "gemini_mock"
    model = "gemini-3-flash-preview"

    def is_configured(self):
        return True

    def get_key_preview(self):
        return "AIza***"

    def chat(self, *args, **kwargs):
        return '{"action": "none", "params": {}, "reply": "Tamam."}'


class _FakeIMAP:
    def __init__(self, *args, **kwargs):
        self.fetch_flags = []

    def login(self, addr, pw):
        return ("OK", [b"Logged in"])

    def select(self, box):
        return ("OK", [b"1"])

    def search(self, charset, criteria):
        return ("OK", [b"1"])

    def fetch(self, msg_id, parts):
        self.fetch_flags.append(parts)
        msg = EmailMessage()
        msg["From"] = "GitHub <noreply@github.com>"
        msg["Subject"] = "Guvenlik Uyarisi"
        msg.set_content("Yeni bir giris algilandi https://example.com/detay lutfen kontrol edin.")
        return ("OK", [(b"1 (BODY[] {128})", msg.as_bytes())])

    def logout(self):
        return ("BYE", [])


class TestGmailAndSettings(unittest.TestCase):
    """Gmail BODY.PEEK okuma, içerik özeti, doğal komutlar ve Ayarlar sekmesi testleri."""

    def setUp(self):
        self.agent = JarvisAgent(guardrails=Guardrails(), llm=_DummyLLM())

    def test_gmail_natural_intents(self):
        d1 = self.agent._fast_detect_intent("gmaillerimi oku")
        self.assertEqual(d1.get("action"), "read_emails")
        self.assertFalse(d1["params"]["include_read"])

        d2 = self.agent._fast_detect_intent("son 3 mailimi özetle")
        self.assertEqual(d2.get("action"), "read_emails")
        self.assertEqual(d2["params"]["limit"], 3)
        self.assertTrue(d2["params"]["include_read"])

        d3 = self.agent._fast_detect_intent("github'dan gelen mailleri oku")
        self.assertEqual(d3.get("action"), "read_emails")
        self.assertEqual(d3["params"]["sender"].lower(), "github")
        self.assertTrue(d3["params"]["include_read"])

    def test_gmail_body_peek_and_snippet_extraction(self):
        fake_imap = _FakeIMAP()
        gm = GmailAgent()
        with patch.dict(os.environ, {"GMAIL_ADDRESS": "user@gmail.com", "GMAIL_APP_PASSWORD": "abcd efgh ijkl mnop"}):
            with patch("tools.gmail_agent.imaplib.IMAP4_SSL", return_value=fake_imap):
                out = gm.read_unread_emails(limit=5)
        self.assertEqual(fake_imap.fetch_flags, ["(BODY.PEEK[])"])
        self.assertIn("GitHub", out)
        self.assertIn("Guvenlik Uyarisi", out)
        self.assertIn("Yeni bir giris algilandi", out)
        self.assertNotIn("https://example.com", out)

    def test_gmail_verify_credentials_validation(self):
        ok_bad, _ = GmailAgent.verify_credentials("gecersiz", "abcd efgh ijkl mnop")
        self.assertFalse(ok_bad)
        ok_short, _ = GmailAgent.verify_credentials("user@gmail.com", "kisa")
        self.assertFalse(ok_short)
        ok_good, _ = GmailAgent.verify_credentials("user@gmail.com", "abcd efgh ijkl mnop")
        self.assertTrue(ok_good)

    def test_ui_settings_tabs_and_gmail_inputs_present(self):
        html = (Path(__file__).resolve().parent.parent / "ui" / "index.html").read_text(encoding="utf-8")
        for needle in (
            'data-settings-tab="ai"',
            'data-settings-tab="voice"',
            'data-settings-tab="integrations"',
            'data-settings-tab="automation"',
            'id="setGmailAddress"',
            'id="setGmailAppPassword"',
        ):
            self.assertIn(needle, html)


if __name__ == "__main__":
    unittest.main()
