"""
J.A.R.V.I.S. Mark VII HUD — Arayüz, Ses Köprüsü ve Sunucu Uç Noktaları Doğrulama Testi (tests/test_mark_vii_hud.py)
"""

import os
import json
import time
import unittest
from pathlib import Path
from http.server import ThreadingHTTPServer

BASE_DIR = Path(__file__).resolve().parent.parent
os.environ["JARVIS_TEST_MODE"] = "1"


class TestMarkVIIHUD(unittest.TestCase):
    """Mark VII HUD arayüz dosyaları, ses köprüsü ve sunucu entegrasyonu testleri."""

    def test_legacy_ui_removed(self):
        """Eski ui/qt arayüz dizininin ve eski planların tamamen kaldırıldığını doğrular."""
        qt_dir = BASE_DIR / "ui" / "qt"
        self.assertFalse(qt_dir.exists(), "ui/qt klasörü silinmiş olmalıdır.")
        self.assertFalse((BASE_DIR / "tests" / "test_native_ui.py").exists(), "test_native_ui.py silinmiş olmalıdır.")

    def test_ui_index_html_intact(self):
        """ui/index.html dosyasının ve Mark VII HUD tasarım öğelerinin eksiksiz olduğunu doğrular."""
        index_file = BASE_DIR / "ui" / "index.html"
        self.assertTrue(index_file.exists(), "ui/index.html mevcut olmalıdır.")
        html = index_file.read_text(encoding="utf-8")

        self.assertIn("J.A.R.V.I.S. // STARK INDUSTRIES MARK VII HUD", html)
        self.assertIn("bg-cyber-grid", html)
        self.assertIn("scanlines", html)
        self.assertIn("vignette", html)
        self.assertIn("coreVisualizerCanvas", html)
        self.assertIn("window.JarvisHUD", html)
        self.assertIn("syncWithPythonBackend", html)
        self.assertIn("ring-cw-slow", html)

    def test_audio_bridge_states_and_queues(self):
        """voice/audio_bridge.py içindeki durum geçişleri ve olay kuyruklarını test eder."""
        from voice.audio_bridge import MarkVIIAudioBridge

        bridge = MarkVIIAudioBridge()
        try:
            self.assertEqual(bridge.current_state, "STANDBY")

            bridge.set_state("LISTENING")
            self.assertEqual(bridge.current_state, "LISTENING")

            bridge.set_state("PROCESSING")
            self.assertEqual(bridge.current_state, "PROCESSING")

            bridge.set_state("SPEAKING")
            self.assertEqual(bridge.current_state, "SPEAKING")

            bridge.push_event("TEST_MOD", "Test event 1", "OK")
            bridge.push_message("USER", "Merhaba Jarvis")
            bridge.push_message("JARVIS", "Emredersiniz efendim")

            updates = bridge.get_updates_since(0, 0)
            self.assertEqual(updates["state"], "SPEAKING")
            self.assertEqual(len(updates["events"]), 1)
            self.assertEqual(updates["events"][0]["module"], "TEST_MOD")
            self.assertEqual(len(updates["messages"]), 2)
            self.assertEqual(updates["messages"][0]["sender"], "USER")
            self.assertEqual(updates["messages"][1]["sender"], "JARVIS")

            # Yeni güncellemeleri kontrol et (last_id filtresi)
            last_ev_id = updates["last_event_id"]
            last_msg_id = updates["last_msg_id"]
            empty_updates = bridge.get_updates_since(last_ev_id, last_msg_id)
            self.assertEqual(len(empty_updates["events"]), 0)
            self.assertEqual(len(empty_updates["messages"]), 0)

            # trigger_manual_listen
            bridge.trigger_manual_listen()
            self.assertEqual(bridge.current_state, "LISTENING")
            self.assertTrue(bridge.mic_enabled)

        finally:
            bridge.cleanup()

    def test_server_hud_endpoints(self):
        """server.py üzerindeki /api/hud_sync, /api/command, /api/hud_control uç noktalarını test eder."""
        import urllib.request
        from server import JarvisHUDHandler, audio_bridge

        # Test için geçici portta sunucu aç
        test_port = 8798
        server_addr = ("127.0.0.1", test_port)
        ThreadingHTTPServer.allow_reuse_address = True
        httpd = ThreadingHTTPServer(server_addr, JarvisHUDHandler)

        import threading
        t = threading.Thread(target=httpd.serve_forever, daemon=True)
        t.start()

        base_url = f"http://127.0.0.1:{test_port}"
        try:
            # 1. GET /api/hud_sync
            req = urllib.request.Request(f"{base_url}/api/hud_sync?last_event_id=0&last_msg_id=0")
            with urllib.request.urlopen(req, timeout=3) as resp:
                self.assertEqual(resp.status, 200)
                data = json.loads(resp.read().decode("utf-8"))
                self.assertIn("state", data)
                self.assertIn("telemetry", data)
                self.assertIn("cpu_percent", data["telemetry"])

            # 2. POST /api/hud_control (LISTENING -> STANDBY kapatma doğrulaması dahil)
            ctrl_payload = json.dumps({"state": "LISTENING", "subsystem": "Güvenlik", "active": True}).encode("utf-8")
            ctrl_req = urllib.request.Request(
                f"{base_url}/api/hud_control",
                data=ctrl_payload,
                headers={"Content-Type": "application/json"}
            )
            with urllib.request.urlopen(ctrl_req, timeout=3) as resp:
                self.assertEqual(resp.status, 200)
                res_data = json.loads(resp.read().decode("utf-8"))
                self.assertEqual(res_data.get("status"), "OK")

            stop_payload = json.dumps({"action": "stop_speaking", "state": "STANDBY"}).encode("utf-8")
            stop_req = urllib.request.Request(
                f"{base_url}/api/hud_control",
                data=stop_payload,
                headers={"Content-Type": "application/json"}
            )
            with urllib.request.urlopen(stop_req, timeout=3) as resp:
                self.assertEqual(resp.status, 200)
                stop_data = json.loads(resp.read().decode("utf-8"))
                self.assertTrue(stop_data.get("stopped"))
            self.assertEqual(audio_bridge.current_state, "STANDBY")
            self.assertTrue(audio_bridge._wake_word_enabled)

            # 3. POST /api/command
            cmd_payload = json.dumps({"text": "saat kaç", "skip_tts": True}).encode("utf-8")
            cmd_req = urllib.request.Request(
                f"{base_url}/api/command",
                data=cmd_payload,
                headers={"Content-Type": "application/json"}
            )
            with urllib.request.urlopen(cmd_req, timeout=3) as resp:
                self.assertEqual(resp.status, 200)
                cmd_data = json.loads(resp.read().decode("utf-8"))
                self.assertEqual(cmd_data.get("status"), "OK")

            # 4. POST /api/window_control
            win_payload = json.dumps({"action": "minimize"}).encode("utf-8")
            win_req = urllib.request.Request(
                f"{base_url}/api/window_control",
                data=win_payload,
                headers={"Content-Type": "application/json"}
            )
            with urllib.request.urlopen(win_req, timeout=3) as resp:
                self.assertEqual(resp.status, 200)
                win_data = json.loads(resp.read().decode("utf-8"))
                self.assertEqual(win_data.get("action"), "minimize")

            # 5. GET / (index.html servisi)
            idx_req = urllib.request.Request(f"{base_url}/")
            with urllib.request.urlopen(idx_req, timeout=3) as resp:
                self.assertEqual(resp.status, 200)
                content = resp.read().decode("utf-8")
                self.assertIn("MARK VII", content)

        finally:
            httpd.shutdown()
            httpd.server_close()

    def test_varliklarim_badge_and_drag_region(self):
        """ui/index.html dosyasında [ VARLIKLARIM ] butonunu ve pywebview-drag-region sınıfını test eder."""
        index_file = BASE_DIR / "ui" / "index.html"
        html = index_file.read_text(encoding="utf-8")
        self.assertIn("[ VARLIKLARIM ]", html)
        self.assertIn("// VARLIKLARIM VE CANLI PORTFÖY YÖNETİMİ", html)
        self.assertIn("+ VARLIK EKLE / GÜNCELLE", html)
        self.assertIn("pywebview-drag-region", html)
        self.assertIn("/api/window_control", html)

    def test_window_manager_actions(self):
        """tools/window_manager.py yaşam döngüsü ve eylem metodlarını test eder."""
        from tools.window_manager import WindowManager

        class MockWindow:
            def __init__(self):
                self.calls = []

            def show(self):
                self.calls.append("show")

            def restore(self):
                self.calls.append("restore")

            def minimize(self):
                self.calls.append("minimize")

            def maximize(self):
                self.calls.append("maximize")

            def toggle_fullscreen(self):
                self.calls.append("toggle_fullscreen")

            def hide(self):
                self.calls.append("hide")

            def destroy(self):
                self.calls.append("destroy")

        wm = WindowManager()
        self.assertFalse(wm.is_window_available())
        mock_win = MockWindow()
        wm.set_window(mock_win)
        self.assertTrue(wm.is_window_available())

        wm.minimize()
        self.assertIn("minimize", mock_win.calls)

        wm.toggle_fullscreen()
        self.assertTrue("toggle_fullscreen" in mock_win.calls or "maximize" in mock_win.calls)

        wm.hide()
        self.assertIn("hide", mock_win.calls)

        wm.show_and_focus()
        self.assertIn("show", mock_win.calls)
        self.assertIn("restore", mock_win.calls)

        wm.destroy()
        self.assertIn("destroy", mock_win.calls)
        self.assertFalse(wm.is_window_available())

    def test_user_assets_isolation_guarantee(self):
        """Test modunda kullanıcının kalıcı varlık dosyasına (kullanici_varliklari.json) kesinlikle dokunulmadığını doğrular."""
        user_assets_path = BASE_DIR / "data" / "kullanici_varliklari.json"
        before_content = None
        if user_assets_path.exists():
            before_content = user_assets_path.read_text(encoding="utf-8")

        from tools.finance_manager import finance_manager
        finance_manager.set_portfolio_asset("TESTCOIN", 999.0, 10.0)

        if before_content is not None:
            after_content = user_assets_path.read_text(encoding="utf-8")
            self.assertEqual(before_content, after_content, "Testler kullanıcının gerçek portföy dosyasına dokunmamalıdır!")
            self.assertNotIn("TESTCOIN", after_content)

    def test_no_browser_tab_launchers(self):
        """tools/tray_manager.py ve server.py dosyalarında harici tarayıcı veya msedge komutlarının bulunmadığını doğrular."""
        tray_file = (BASE_DIR / "tools" / "tray_manager.py").read_text(encoding="utf-8")
        server_file = (BASE_DIR / "server.py").read_text(encoding="utf-8")

        self.assertNotIn("msedge", tray_file)
        self.assertNotIn("webbrowser.open", tray_file)
        self.assertNotIn("msedge", server_file)
        self.assertNotIn("webbrowser.open", server_file)


if __name__ == "__main__":
    unittest.main()
