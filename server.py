"""
Jarvis v3.0 - HUD Arayüz Sunucusu (server.py)
%100 Bulut Yapay Zeka (Google Gemini) + Guardrails Güvenlik Motoru + Doğal Türkçe Ses + Canlı CPU/RAM/GPU Telemetrisi.
"""

import os
import sys
import json
import time
import socket
import yaml
import threading
import subprocess
import webbrowser
from pathlib import Path
from typing import Optional
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler

if sys.stdout is None:
    sys.stdout = open(os.devnull, "w", encoding="utf-8")
elif hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

if sys.stderr is None:
    sys.stderr = open(os.devnull, "w", encoding="utf-8")
elif hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

BASE_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(BASE_DIR))

from core.guardrails import Guardrails
from core.llm import CloudLLMClient
from core.agent import JarvisAgent
from tools.hardware_monitor import hardware_monitor
from voice.tts import TTSEngine, JARVIS_VOICE_PROFILES
from voice.audio_bridge import MarkVIIAudioBridge, audio_bridge
from tools.tray_manager import tray_manager
from tools.startup_manager import startup_manager
from tools.meeting_countdown import meeting_countdown
from tools.scratchpad_manager import scratchpad_manager
from tools.project_time_tracker import project_time_tracker
from tools.finance_manager import finance_manager

SETTINGS_PATH = BASE_DIR / "config" / "settings.yaml"


def load_app_settings() -> dict:
    """config/settings.yaml dosyasından uygulama ayarlarını okur."""
    default_cfg = {
        "assistant": {
            "name": "Jarvis",
            "language": "tr",
            "wake_word": "jarvis",
            "auto_morning_briefing": False,
        },
        "models": {
            "cloud": {
                "enabled": True,
                "provider": "gemini",
                "model_name": "gemini-3-flash-preview",
                "api_key_env_var": "GEMINI_API_KEY",
            }
        },
        "voice": {
            "tts": {
                "engine": "piper",
                "voice_name": "jarvis-local-piper",
            }
        },
        "logging": {
            "audit_log_path": "logs/audit.log",
            "system_log_path": "logs/jarvis.log",
        },
    }
    if not SETTINGS_PATH.exists():
        return default_cfg
    try:
        loaded = yaml.safe_load(SETTINGS_PATH.read_text(encoding="utf-8")) or {}
        if isinstance(loaded, dict):
            return loaded
    except Exception:
        pass
    return default_cfg


def save_app_settings(cfg: dict) -> None:
    """Kullanıcı tercihlerini (Açılışta Günaydın Modu, Ses Karakteri, Model) config/settings.yaml'a kaydeder."""
    try:
        SETTINGS_PATH.parent.mkdir(parents=True, exist_ok=True)
        with open(SETTINGS_PATH, "w", encoding="utf-8") as f:
            yaml.safe_dump(cfg, f, allow_unicode=True, sort_keys=False)
    except Exception:
        pass


app_settings = load_app_settings()
initial_voice = TTSEngine.normalize_voice_name(
    app_settings.get("voice", {}).get("tts", {}).get("voice_name", "jarvis-local-piper")
)
initial_model = (
    app_settings.get("models", {}).get("cloud", {}).get("model_name", "gemini-3-flash-preview")
)
initial_theme = app_settings.get("ui", {}).get("theme", "classic")

guardrails = Guardrails()
llm_client = CloudLLMClient(model=initial_model)
agent = JarvisAgent(guardrails=guardrails, llm=llm_client)
if initial_theme in ("classic", "ultron", "hulkbuster", "stealth"):
    agent.customization_manager.set_theme(initial_theme)

# Çift TTSEngine / Piper ONNX yüklemesini önlemek için modül tekil nesnesi (singleton) yeniden kullanılır
tts_engine = audio_bridge.tts_engine
tts_engine.voice_name = initial_voice
initial_dsp = str(app_settings.get("voice", {}).get("tts", {}).get("dsp_mode", "jarvis_cinema")).strip() or "jarvis_cinema"
audio_bridge.dsp_mode = initial_dsp
audio_bridge.tts_enabled = bool(app_settings.get("voice", {}).get("tts", {}).get("tts_enabled", True))


def _collect_rich_extra(result: Dict[str, Any]) -> Dict[str, Any]:
    """Yanıtta bulunan grafik, zihin haritası, karar matrisi, risk, yol haritası ve Wave 8 verilerini ayıklar."""
    extra: Dict[str, Any] = {}
    for key in (
        "plot_3d_data", "plot_data", "mind_map", "decision_matrix", "risk_report",
        "roadmap", "meeting_summary", "screen_time_report", "web_watches", "workspace_profile",
    ):
        if result.get(key):
            extra[key] = result[key]
    return extra


def _handle_background_voice_command(text: str) -> None:
    if not text:
        return
    cmd_gen = audio_bridge._session_gen
    audio_bridge.push_message("USER", text)
    audio_bridge.set_state("PROCESSING")
    try:
        result = agent.process_input(text)
        # Komut çalışırken kullanıcı konuşmayı/dinlemeyi durdurduysa seslendirmeyi iptal et
        if audio_bridge._session_gen != cmd_gen:
            return
        reply = result.get("reply", "")
        norm_status = _normalize_status(result.get("status", "SUCCESS"), reply)
        extra = _collect_rich_extra(result)
        audio_bridge.push_message("JARVIS", reply, extra=extra)
        is_full_read = bool(result.get("full_read"))
        spoken = result.get("spoken_reply") or TTSEngine.summarize_for_speech(reply, status=norm_status, full_read=is_full_read) or reply
        if not result.get("skip_tts"):
            audio_bridge.speak_text(spoken, status=norm_status, full_read=is_full_read)
    except Exception as e:
        audio_bridge.push_message("JARVIS", f"Bir hata oluştu efendim: {e}")
        audio_bridge.set_state("STANDBY")


audio_bridge.on_voice_command = _handle_background_voice_command
audio_bridge.has_pending_prompt_cb = lambda: bool(agent.pending_action or agent.pending_slot)


def _normalize_status(status: str, reply_text: str) -> str:
    """Yanıt metni bir hata bildiriyorsa statüyü ERROR olarak işaretler (Sağ panelde hata kutusu olarak görünmesi için)."""
    text_str = (reply_text or "").strip()
    if status in ("ERROR", "FORBIDDEN", "CONFIRM_REQUIRED"):
        return status
    if text_str.startswith("HATA:") or text_str.startswith("Hata:") or "API Hatası" in text_str:
        return "ERROR"
    return status or "SUCCESS"


# Arayüz penceresi kapatıldığında terminali de sonlandıran bekçi ve sinyal mekanizması
_last_client_ping = time.time()
_shutdown_timer: Optional[threading.Timer] = None
_shutdown_lock = threading.Lock()


def _on_client_ping() -> None:
    """İstemciden istek geldiğinde son görülme zamanını günceller ve bekleyen kapanma zamanlayıcısını iptal eder."""
    global _shutdown_timer, _last_client_ping
    _last_client_ping = time.time()
    with _shutdown_lock:
        if _shutdown_timer is not None:
            _shutdown_timer.cancel()
            _shutdown_timer = None


def schedule_server_shutdown(delay: float = 1.0) -> None:
    """Arayüz penceresi kapatıldığında sunucuyu ve terminali temiz şekilde sonlandırır."""
    global _shutdown_timer
    with _shutdown_lock:
        if _shutdown_timer is not None:
            _shutdown_timer.cancel()

        def _do_exit():
            print("\n[Jarvis] Arayüz penceresi kapatıldı. Terminal ve sunucu sonlandırılıyor. İyi günler efendim!")
            os._exit(0)

        _shutdown_timer = threading.Timer(delay, _do_exit)
        _shutdown_timer.daemon = True
        _shutdown_timer.start()


_last_net_check_time = 0.0
_cached_internet_status = True


def is_internet_available(timeout: float = 1.0) -> bool:
    """Bilgisayarda aktif internet ve bulut bağlantısı olup olmadığını sıfır gecikmeyle kontrol eder."""
    global _last_net_check_time, _cached_internet_status
    now = time.time()
    if now - _last_net_check_time < 4.0:
        return _cached_internet_status

    _last_net_check_time = now
    for host in ("1.1.1.1", "8.8.8.8"):
        try:
            s = socket.create_connection((host, 53), timeout=timeout)
            s.close()
            _cached_internet_status = True
            return True
        except OSError:
            continue

    _cached_internet_status = False
    return False


class JarvisHUDHandler(BaseHTTPRequestHandler):
    _LOCAL_HOSTS = {"127.0.0.1", "localhost", "::1"}

    def log_message(self, format, *args):
        pass

    def _is_trusted_local_request(self, is_post: bool = False) -> bool:
        """Harici web sitelerinden gelen CSRF ve DNS rebinding isteklerini engeller."""
        from urllib.parse import urlparse

        host_hdr = (self.headers.get("Host") or "").strip()
        if host_hdr:
            parsed_host = urlparse(f"http://{host_hdr}").hostname or ""
            if parsed_host.lower() not in self._LOCAL_HOSTS:
                return False

        origin = (self.headers.get("Origin") or "").strip()
        if origin:
            parsed_origin = urlparse(origin)
            origin_host = (parsed_origin.hostname or "").lower()
            if parsed_origin.scheme not in ("http", "https") or origin_host not in self._LOCAL_HOSTS:
                return False

        if is_post:
            fetch_site = (self.headers.get("Sec-Fetch-Site") or "").strip().lower()
            if fetch_site == "cross-site":
                return False

        return True

    def _send_json(self, data: dict, status_code: int = 200):
        body = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(status_code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store, no-cache, must-revalidate")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_OPTIONS(self):
        if not self._is_trusted_local_request(is_post=True):
            self._send_json({"status": "FORBIDDEN", "message": "Harici kaynak erişimi reddedildi."}, status_code=403)
            return
        self.send_response(204)
        self.end_headers()

    def do_GET(self):
        if not self._is_trusted_local_request(is_post=False):
            self._send_json({"status": "FORBIDDEN", "message": "Yalnızca yerel (localhost) erişime izin verilir."}, status_code=403)
            return
        _on_client_ping()
        if self.path == "/api/ping":
            self._send_json({"status": "PONG"})
            return

        if self.path.startswith("/api/hud_sync"):
            from urllib.parse import urlparse, parse_qs
            parsed = urlparse(self.path)
            qs = parse_qs(parsed.query)
            try:
                last_event_id = int(qs.get("last_event_id", [0])[0])
            except Exception:
                last_event_id = 0
            try:
                last_msg_id = int(qs.get("last_msg_id", [0])[0])
            except Exception:
                last_msg_id = 0
            is_bg = str(qs.get("bg", ["0"])[0]) == "1"
            from tools.window_manager import window_manager, is_fullscreen_game_running
            game_mode = is_fullscreen_game_running()
            if not is_bg and not game_mode:
                hardware_monitor.mark_hud_active()

            updates = audio_bridge.get_updates_since(last_event_id, last_msg_id)
            updates["game_mode"] = game_mode
            updates["telemetry"] = hardware_monitor.get_snapshot()
            updates["theme"] = agent.customization_manager.get_current_theme()
            updates["voice"] = tts_engine.voice_name
            if hasattr(agent, "pomodoro_coach") and hasattr(agent.pomodoro_coach, "get_live_data"):
                updates["pomodoro"] = agent.pomodoro_coach.get_live_data()
            if hasattr(agent, "live_translator"):
                lt_state = agent.live_translator.get_live_state()
                if lt_state.get("active"):
                    updates["live_translator"] = lt_state
            if hasattr(agent, "face_guard"):
                updates["face_guard"] = agent.face_guard.get_status()
            from tools.multi_timer import multi_timer_manager
            from tools.notification_center import notification_center
            for due in multi_timer_manager.pop_due_timers():
                due_msg = f"Sayaç süresi doldu: {due['label']}"
                audio_bridge.push_event("TIMER_DUE", due_msg, "WARN")
                notification_center.add_notification(
                    title="Sayaç Süresi Doldu",
                    message=due_msg,
                    level="warning",
                    source="timer",
                )
                if os.environ.get("JARVIS_TEST_MODE") != "1":
                    audio_bridge.speak_text(f"Efendim, {due['label']} sayacının süresi doldu.", is_proactive=True)
            updates["timers"] = multi_timer_manager.get_active_timers()
            from tools.media_inspector import media_inspector
            updates["media"] = media_inspector.get_status(allow_spawn=(not is_bg and not game_mode))
            updates["is_mini_widget"] = getattr(window_manager, "is_mini_widget", False)
            from tools.circadian_manager import circadian_manager
            updates["circadian"] = circadian_manager.apply_if_needed(agent=agent)
            from tools.rss_ticker import rss_ticker
            updates["ticker"] = rss_ticker.get_items()
            updates["notifications"] = notification_center.get_snapshot()
            from tools.adaptive_speech import adaptive_speech
            updates["adaptive_speech"] = adaptive_speech.get_status()
            from tools.automation_and_mail_watchers import gmail_priority_watcher, recurring_scheduler
            gmail_priority_watcher.poll_if_due()
            recurring_scheduler.tick_due(agent=agent)
            from tools.desktop_utilities import selection_translator, voice_persona_studio
            updates["translation_bubble"] = selection_translator.get_latest_bubble()
            updates["studio"] = voice_persona_studio.get_settings()
            # Wave 8 canlı durum senkronizasyonu (#3, #5, #8, #9)
            from tools.meeting_scribe import meeting_scribe
            from tools.screen_time_tracker import screen_time_tracker
            from tools.voice_security import voice_security_guard
            from tools.web_price_watcher import web_price_watcher
            updates["meeting_scribe"] = meeting_scribe.get_status()
            st_sum = screen_time_tracker.get_daily_summary()
            updates["screen_time"] = {
                "total_minutes": st_sum.get("total_minutes", 0.0),
                "top_app": st_sum.get("top_app", "-"),
                "focus_ratio_pct": st_sum.get("focus_ratio_pct", 0.0),
            }
            updates["barge_in_enabled"] = bool(audio_bridge.barge_in_enabled)
            updates["voice_security_enabled"] = bool(voice_security_guard.is_enabled())
            updates["web_watches_count"] = len(web_price_watcher.list_watches())
            if not game_mode:
                web_price_watcher.poll_if_due(messaging_agent=agent.messaging_agent)
            updates["voice"] = tts_engine.voice_name
            updates["theme"] = agent.customization_manager.get_current_theme()
            self._send_json(updates)
            return

        if self.path in ("/jarvis.ico", "/favicon.ico"):
            ico_file = BASE_DIR / "ui" / "jarvis.ico"
            if ico_file.exists():
                content = ico_file.read_bytes()
                self.send_response(200)
                self.send_header("Content-Type", "image/x-icon")
                self.send_header("Content-Length", str(len(content)))
                self.end_headers()
                self.wfile.write(content)
            else:
                self.send_error(404)
            return

        if self.path == "/" or self.path.startswith("/index.html"):
            ui_file = BASE_DIR / "ui" / "index.html"
            if ui_file.exists():
                content = ui_file.read_bytes()
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Cache-Control", "no-store, no-cache, must-revalidate")
                self.send_header("Content-Length", str(len(content)))
                self.end_headers()
                self.wfile.write(content)
            else:
                self.send_error(404, "ui/index.html bulunamadi")
            return

        if self.path.startswith("/api/status"):
            hw = hardware_monitor.get_snapshot()
            due_reminders = agent.check_due_reminders()
            current_cfg = load_app_settings()
            auto_morning = bool(
                current_cfg.get("assistant", {}).get("auto_morning_briefing", False)
            )
            tts_cfg = current_cfg.get("voice", {}).get("tts", {})
            dsp_mode = str(tts_cfg.get("dsp_mode", "jarvis_cinema")).strip() or "jarvis_cinema"
            tts_enabled = bool(tts_cfg.get("tts_enabled", True))
            wake_word_enabled = bool(current_cfg.get("assistant", {}).get("wake_word_enabled", True))
            current_theme = agent.customization_manager.get_current_theme()
            net_online = is_internet_available()
            self._send_json({
                "backend": agent.llm.active_backend,
                "api_key_configured": agent.llm.is_configured(),
                "api_key_preview": agent.llm.get_key_preview(),
                "internet_online": net_online,
                "cloud_connected": net_online and agent.llm.is_configured(),
                "model": agent.llm.model,
                "cpu_percent": hw.get("cpu_percent", 0.0),
                "ram_percent": hw.get("ram_percent", 0.0),
                "ram_used_gb": hw.get("ram_used_gb", 0.0),
                "ram_total_gb": hw.get("ram_total_gb", 0.0),
                "gpu_percent": hw.get("gpu_percent", 0.0),
                "gpu_name": hw.get("gpu_name", "GPU"),
                "gpu_temp_c": hw.get("gpu_temp_c", 0),
                "device_changes": agent.device_changes,
                "due_reminders": due_reminders,
                "voice": tts_engine.voice_name,
                "dsp_mode": dsp_mode,
                "tts_enabled": tts_enabled,
                "wake_word_enabled": wake_word_enabled,
                "auto_morning_briefing": auto_morning,
                "theme": current_theme,
                "persona_mode": agent.proactive_advisor.persona_mode if hasattr(agent, "proactive_advisor") else "centilmen",
                "proactive_enabled": agent.proactive_advisor.proactive_enabled if hasattr(agent, "proactive_advisor") else True,
                "matrix_mode": bool(getattr(agent, "matrix_mode", False)),
                "startup_enabled": bool(startup_manager.is_startup_enabled()),
                "next_meeting": meeting_countdown.get_next_meeting(),
                "active_project": project_time_tracker.get_active_status(),
                "sentry_status": agent.sentry_mode.get_status(),
                "pending_confirm": bool(agent.pending_action),
                "scratchpad_notes": scratchpad_manager.list_notes(),
                "telegram_configured": bool(os.getenv("TELEGRAM_BOT_TOKEN", "").strip()),
                "telegram_chat_id": os.getenv("TELEGRAM_CHAT_ID", "").strip(),
                "vision_active": getattr(agent, "vision_controller", None).is_active if hasattr(agent, "vision_controller") else __import__("tools.vision_controller", fromlist=["vision_controller"]).vision_controller.is_active,
                "finance": finance_manager.get_portfolio_summary(fast_cached=True),
                "btcturk_configured": finance_manager.btcturk.is_configured,
                "btcturk_preview": finance_manager.btcturk.get_key_preview(),
                "finance_alert_threshold": finance_manager.watchdog.threshold_pct,
                "pomodoro": agent.pomodoro_coach.get_live_data() if hasattr(agent, "pomodoro_coach") and hasattr(agent.pomodoro_coach, "get_live_data") else {},
                "live_translator": agent.live_translator.get_live_state() if hasattr(agent, "live_translator") else {},
                "face_guard": agent.face_guard.get_status() if hasattr(agent, "face_guard") else {},
                "price_alerts": finance_manager.list_price_alerts() if hasattr(finance_manager, "list_price_alerts") else [],
            })
            return

        if self.path == "/api/settings":
            current_cfg = load_app_settings()
            tts_cfg = current_cfg.get("voice", {}).get("tts", {})
            dsp_mode = str(tts_cfg.get("dsp_mode", "jarvis_cinema")).strip() or "jarvis_cinema"
            tts_enabled = bool(tts_cfg.get("tts_enabled", True))
            wake_word_enabled = bool(current_cfg.get("assistant", {}).get("wake_word_enabled", True))
            auto_morning = bool(current_cfg.get("assistant", {}).get("auto_morning_briefing", False))
            persona_cfg = current_cfg.get("persona", {})
            persona_mode = str(persona_cfg.get("mode") or current_cfg.get("assistant", {}).get("persona_mode") or (agent.proactive_advisor.persona_mode if hasattr(agent, "proactive_advisor") else "centilmen"))
            proactive_enabled = bool(persona_cfg.get("proactive_enabled", True) if "proactive_enabled" in persona_cfg else (agent.proactive_advisor.proactive_enabled if hasattr(agent, "proactive_advisor") else True))
            saved_model = str(current_cfg.get("models", {}).get("cloud", {}).get("model_name", agent.llm.model))
            saved_voice = str(tts_cfg.get("voice_name", tts_engine.voice_name))
            saved_theme = str(current_cfg.get("ui", {}).get("theme", agent.customization_manager.get_current_theme()))
            fin_thresh = float(current_cfg.get("finance", {}).get("alert_threshold_pct", finance_manager.watchdog.threshold_pct if hasattr(finance_manager, "watchdog") else 5.0))

            gemini_key = os.getenv("GEMINI_API_KEY", "")
            masked_key = f"{gemini_key[:6]}...{gemini_key[-4:]}" if len(gemini_key) > 10 else ("***" if gemini_key else "")
            tg_token = os.getenv("TELEGRAM_BOT_TOKEN", "")
            masked_tg = f"{tg_token[:5]}...{tg_token[-4:]}" if len(tg_token) > 9 else ("***" if tg_token else "")
            gmail_addr = os.getenv("GMAIL_ADDRESS", "").strip()
            gmail_pw = os.getenv("GMAIL_APP_PASSWORD", "").strip()
            self._send_json({
                "status": "OK",
                "api_key_configured": bool(gemini_key),
                "api_key_preview": masked_key,
                "model": saved_model,
                "voice": saved_voice,
                "theme": saved_theme,
                "dsp_mode": dsp_mode,
                "tts_enabled": tts_enabled,
                "wake_word_enabled": wake_word_enabled,
                "persona_mode": persona_mode,
                "proactive_enabled": proactive_enabled,
                "startup_enabled": startup_manager.is_startup_enabled(),
                "telegram_configured": bool(tg_token),
                "telegram_token_preview": masked_tg,
                "telegram_chat_id": os.getenv("TELEGRAM_CHAT_ID", "").strip(),
                "gmail_configured": bool(gmail_addr and gmail_pw),
                "gmail_address": gmail_addr,
                "btcturk_configured": finance_manager.btcturk.is_configured if hasattr(finance_manager, "btcturk") else False,
                "btcturk_preview": finance_manager.btcturk.get_key_preview() if hasattr(finance_manager, "btcturk") else "",
                "finance_alert_threshold": fin_thresh,
                "auto_morning_briefing": auto_morning,
            })
            return

        if self.path == "/api/startup":
            self._send_json({
                "status": "OK",
                "enabled": startup_manager.is_startup_enabled(),
                "report": startup_manager.get_status_report(),
            })
            return

        if self.path == "/api/scratchpad":
            self._send_json({
                "status": "OK",
                "notes": scratchpad_manager.list_notes(),
            })
            return

        if self.path == "/api/time_tracker":
            self._send_json({
                "status": "OK",
                "active": project_time_tracker.get_active_status(),
                "summary": project_time_tracker.get_summary_report(),
            })
            return

        if self.path == "/api/vision/status":
            from tools.vision_controller import vision_controller

            self._send_json({
                "status": "OK",
                "active": vision_controller.is_active,
            })
            return

        if self.path.startswith("/api/face_guard"):
            st = agent.face_guard.get_status() if hasattr(agent, "face_guard") else {}
            self._send_json({
                "status": "OK",
                "active": bool(st.get("running", False)),
                "face_guard": st,
            })
            return

        clean_fin_path = self.path.split("?")[0]
        if clean_fin_path in ("/api/finance/summary", "/api/finance/status"):
            force_refresh = "refresh=1" in self.path
            sum_data = finance_manager.get_portfolio_summary(fast_cached=not force_refresh)
            if not force_refresh:
                finance_manager.refresh_market_data_async()
            self._send_json({
                "status": "OK",
                "configured": finance_manager.btcturk.is_configured,
                "api_key_preview": finance_manager.btcturk.get_key_preview(),
                "threshold_pct": finance_manager.watchdog.threshold_pct,
                "portfolio_assets": finance_manager.get_portfolio_assets(),
                "summary": sum_data,
                **sum_data,
            })
            return

        if clean_fin_path == "/api/finance/portfolio":
            self._send_json({
                "status": "OK",
                "configured": finance_manager.btcturk.is_configured,
                "portfolio": finance_manager.get_portfolio_assets(),
                "summary": finance_manager.get_portfolio_summary(fast_cached=True),
            })
            return

        if self.path == "/api/finance/metals":
            self._send_json({
                "status": "OK",
                "metals": finance_manager.metals.get_rates(),
            })
            return

        if self.path.startswith("/api/exam/list") or self.path == "/api/exam":
            self._send_json(agent.exam_strategist.list_upcoming_exams())
            return

        if self.path == "/api/daily_debrief":
            self._send_json(agent.daily_debrief_scorer.get_daily_debrief())
            return

        if self.path == "/api/notifications":
            from tools.notification_center import notification_center
            self._send_json({"status": "OK", **notification_center.get_snapshot()})
            return

        if self.path == "/api/adaptive_speech":
            from tools.adaptive_speech import adaptive_speech
            self._send_json({"status": "OK", "adaptive_speech": adaptive_speech.get_status()})
            return

        if self.path == "/api/studio":
            from tools.desktop_utilities import voice_persona_studio
            self._send_json({"status": "OK", "studio": voice_persona_studio.get_settings()})
            return

        if self.path == "/api/roadmaps":
            from tools.intelligence_builders import roadmap_tracker
            self._send_json({"status": "OK", "roadmaps": roadmap_tracker.list_roadmaps()})
            return

        if self.path == "/api/meeting_scribe":
            from tools.meeting_scribe import meeting_scribe
            self._send_json({
                "status": "OK",
                "scribe": meeting_scribe.get_status(),
                "sessions": meeting_scribe.list_sessions(limit=5),
            })
            return

        if self.path == "/api/workspaces":
            from tools.workspace_orchestrator import workspace_orchestrator
            self._send_json({"status": "OK", "profiles": workspace_orchestrator.list_profiles()})
            return

        if self.path == "/api/screen_time":
            from tools.screen_time_tracker import screen_time_tracker
            self._send_json({"status": "OK", "screen_time": screen_time_tracker.get_daily_summary()})
            return

        if self.path == "/api/web_watches":
            from tools.web_price_watcher import web_price_watcher
            self._send_json({"status": "OK", "watches": web_price_watcher.list_watches()})
            return

        if self.path == "/api/voice_security":
            from tools.voice_security import voice_security_guard
            self._send_json({
                "status": "OK",
                "security": voice_security_guard.get_status(),
                "barge_in_enabled": bool(audio_bridge.barge_in_enabled),
            })
            return

        if self.path == "/api/voice/reference":
            self._send_json({"status": "OK", **tts_engine.get_jarvis_reference_info()})
            return

        self.send_error(404)

    def do_POST(self):
        if not self._is_trusted_local_request(is_post=True):
            self._send_json({"status": "FORBIDDEN", "message": "Harici kaynak POST isteği engellendi."}, status_code=403)
            return
        _on_client_ping()
        length = int(self.headers.get("Content-Length", 0))
        if length > 18 * 1024 * 1024:
            self._send_json({"status": "ERROR", "message": "Dosya boyutu 12 MB sınırını aşıyor."}, status_code=413)
            return
        raw_body = self.rfile.read(length).decode("utf-8") if length > 0 else "{}"
        try:
            payload = json.loads(raw_body)
        except Exception:
            payload = {}

        if self.path == "/api/ping":
            self._send_json({"status": "PONG"})
            return

        if self.path == "/api/command":
            user_text = str(payload.get("text", "")).strip()
            skip_tts = bool(payload.get("skip_tts", False))
            if not user_text:
                self._send_json({"status": "ERROR", "message": "Boş komut."})
                return

            audio_bridge.push_message("USER", user_text)
            audio_bridge.push_event("STT_ENGINE", f"Sesli komut çözümlendi: '{user_text}'", "OK")
            audio_bridge.set_state("PROCESSING")

            def _run_cmd_bg():
                try:
                    result = agent.process_input(user_text)
                    reply_text = result.get("reply", "")
                    norm_status = _normalize_status(result.get("status", "SUCCESS"), reply_text)
                    extra = _collect_rich_extra(result)
                    audio_bridge.push_message("JARVIS", reply_text, extra=extra)
                    is_full_read = bool(result.get("full_read"))
                    spoken_text = result.get("spoken_reply") or TTSEngine.summarize_for_speech(reply_text, status=norm_status, full_read=is_full_read) or reply_text
                    if not skip_tts and not result.get("skip_tts"):
                        audio_bridge.speak_text(spoken_text, status=norm_status, full_read=is_full_read)
                    elif skip_tts:
                        audio_bridge.set_state("STANDBY")
                except Exception as e:
                    audio_bridge.push_message("JARVIS", f"Bir hata oluştu efendim: {e}")
                    audio_bridge.set_state("STANDBY")

            threading.Thread(target=_run_cmd_bg, daemon=True, name="MarkVIIAsyncCmd").start()
            self._send_json({"status": "OK", "message": "Komut işleme alındı."})
            return

        if self.path == "/api/telegram/pick_and_send_file":
            def _pick_and_send_bg():
                try:
                    res = agent.messaging_agent.send_telegram_document("select")
                    audio_bridge.push_message("JARVIS", res)
                    audio_bridge.speak_text(res)
                except Exception as ex:
                    audio_bridge.push_message("JARVIS", f"Dosya aktarımı hatası: {ex}")
            threading.Thread(target=_pick_and_send_bg, daemon=True, name="PickSendFile").start()
            self._send_json({"status": "OK", "message": "Dosya seçici açılıyor..."})
            return

        if self.path == "/api/hud_control":
            if payload.get("action") in ("stop_speaking", "stop_listening", "cancel_listening") or payload.get("stop_speaking"):
                audio_bridge.stop_speaking()
                self._send_json({"status": "OK", "stopped": True})
                return
            if "state" in payload:
                st = str(payload["state"]).upper()
                if st == "LISTENING":
                    audio_bridge.trigger_manual_listen()
                elif st == "STANDBY":
                    audio_bridge.stop_speaking()
                else:
                    audio_bridge.set_state(st)
            if "tts_enabled" in payload:
                audio_bridge.tts_enabled = bool(payload["tts_enabled"])
            if "barge_in_enabled" in payload:
                audio_bridge.barge_in_enabled = bool(payload["barge_in_enabled"])
            if "mic_enabled" in payload:
                audio_bridge.set_mic_enabled(bool(payload["mic_enabled"]))
            if "subsystem" in payload:
                sub = str(payload["subsystem"])
                act = bool(payload.get("active", True))
                audio_bridge.push_event("SUBSYS", f"{sub} modülü {'devreye alındı' if act else 'beklemeye alındı'}.", "OK" if act else "WARN")
            self._send_json({"status": "OK"})
            return

        if self.path == "/api/timers":
            from tools.multi_timer import multi_timer_manager, parse_multi_timers
            action = str(payload.get("action", "create")).lower()
            if action == "cancel":
                ok = multi_timer_manager.cancel_timer(str(payload.get("id", "")))
                self._send_json({"status": "OK" if ok else "WARN", "timers": multi_timer_manager.get_active_timers()})
                return
            raw_text = str(payload.get("text", "")).strip()
            created = []
            if raw_text:
                for sec, lbl in parse_multi_timers(raw_text):
                    created.append(multi_timer_manager.create_timer(sec, lbl))
            elif "seconds" in payload:
                created.append(multi_timer_manager.create_timer(int(payload.get("seconds", 60)), str(payload.get("label", "Sayaç"))))
            self._send_json({"status": "OK", "created": created, "timers": multi_timer_manager.get_active_timers()})
            return

        if self.path == "/api/media_control":
            cmd = str(payload.get("command", "play_pause")).lower()
            if cmd in ("play_pause", "next", "prev", "stop"):
                res_msg = agent.tools.control_media(cmd)
            else:
                res_msg = "Bilinmeyen medya komutu."
            from tools.media_inspector import media_inspector
            self._send_json({"status": "OK", "message": res_msg, "media": media_inspector.get_status(force_refresh=True)})
            return

        if self.path == "/api/circadian":
            from tools.circadian_manager import circadian_manager
            action = str(payload.get("action", "toggle")).lower()
            if action == "status":
                st = circadian_manager.get_status()
            else:
                enabled = payload.get("enabled")
                next_val = (not circadian_manager.get_status().get("enabled")) if enabled is None else bool(enabled)
                st = circadian_manager.set_enabled(next_val, agent=agent)
            self._send_json({"status": "OK", "circadian": st})
            return

        if self.path == "/api/rules":
            from tools.rule_chainer import rule_chainer
            action = str(payload.get("action", "list")).lower()
            if action == "add":
                trig = str(payload.get("trigger", "")).strip()
                acts = payload.get("actions", [])
                if isinstance(acts, str):
                    acts = [a.strip() for a in acts.split(",") if a.strip()]
                rule = rule_chainer.add_rule(trig, acts)
                self._send_json({"status": "OK", "rule": rule, "rules": rule_chainer.list_rules()})
                return
            if action == "delete":
                ok = rule_chainer.delete_rule(str(payload.get("id", "")))
                self._send_json({"status": "OK" if ok else "WARN", "rules": rule_chainer.list_rules()})
                return
            self._send_json({"status": "OK", "rules": rule_chainer.list_rules()})
            return

        if self.path == "/api/ticker":
            from tools.rss_ticker import rss_ticker
            refresh = bool(payload.get("refresh", True))
            self._send_json({"status": "OK", "ticker": rss_ticker.get_items(force_refresh=refresh)})
            return

        if self.path == "/api/notifications":
            from tools.notification_center import notification_center
            action = str(payload.get("action", "status")).lower()
            mins = payload.get("duration_minutes")
            if action == "enable_dnd":
                snap = notification_center.enable_dnd(duration_minutes=mins)
            elif action == "disable_dnd":
                snap = notification_center.disable_dnd()
            elif action == "toggle_dnd":
                snap = notification_center.toggle_dnd(duration_minutes=mins)
            elif action == "mark_read":
                snap = notification_center.mark_all_read()
            elif action == "clear":
                snap = notification_center.clear_all()
            else:
                snap = notification_center.get_snapshot()
            self._send_json({"status": "OK", **snap})
            return

        if self.path == "/api/adaptive_speech":
            from tools.adaptive_speech import adaptive_speech
            enabled = payload.get("enabled")
            if enabled is None:
                st = adaptive_speech.set_enabled(not adaptive_speech.get_status().get("enabled", True))
            else:
                st = adaptive_speech.set_enabled(bool(enabled))
            self._send_json({"status": "OK", "adaptive_speech": st})
            return

        if self.path == "/api/studio":
            from tools.desktop_utilities import voice_persona_studio
            st = voice_persona_studio.update_settings(payload)
            self._send_json({"status": "OK", "studio": st})
            return

        if self.path == "/api/roadmaps":
            from tools.intelligence_builders import roadmap_tracker
            act = str(payload.get("action", "list")).lower()
            if act == "create":
                rm = roadmap_tracker.create_roadmap(str(payload.get("topic", "Genel")), weeks=int(payload.get("weeks", 4)))
                self._send_json({"status": "OK", "roadmap": rm, "roadmaps": roadmap_tracker.list_roadmaps()})
                return
            if act == "complete":
                rm = roadmap_tracker.complete_week(str(payload.get("id") or payload.get("topic", "")), week_num=int(payload.get("week", 1)))
                self._send_json({"status": "OK", "roadmap": rm, "roadmaps": roadmap_tracker.list_roadmaps()})
                return
            self._send_json({"status": "OK", "roadmaps": roadmap_tracker.list_roadmaps()})
            return

        if self.path == "/api/selection_translate":
            from tools.desktop_utilities import selection_translator
            if payload.get("action") == "dismiss":
                selection_translator.dismiss()
                self._send_json({"status": "OK", "bubble": None})
                return
            bubble = selection_translator.translate_clipboard_or_selection(
                agent.translator,
                target_lang=str(payload.get("target_lang", "tr")),
                sample_text=str(payload.get("text", "")),
            )
            self._send_json({"status": "OK", "bubble": bubble})
            return

        if self.path == "/api/meeting_scribe":
            from tools.meeting_scribe import meeting_scribe
            act = str(payload.get("action", "status")).lower()
            if act == "start":
                st = meeting_scribe.start_session(
                    title=str(payload.get("title", "Ders / Toplantı")),
                    source=str(payload.get("source", "auto")),
                    audio_bridge=audio_bridge,
                )
                self._send_json({"status": "OK", "scribe": st})
                return
            if act == "add_segment":
                seg = meeting_scribe.add_transcript_segment(
                    str(payload.get("text", "")),
                    speaker=str(payload.get("speaker", "Konuşmacı")),
                )
                self._send_json({"status": "OK", "segment": seg, "scribe": meeting_scribe.get_status()})
                return
            if act == "stop":
                res = meeting_scribe.stop_and_summarize(
                    llm_client=agent.llm,
                    reminder_manager=agent.reminder_manager,
                    scratchpad_manager=scratchpad_manager,
                )
                self._send_json({"status": "OK", "summary": res, "scribe": meeting_scribe.get_status()})
                return
            self._send_json({"status": "OK", "scribe": meeting_scribe.get_status(), "sessions": meeting_scribe.list_sessions(limit=5)})
            return

        if self.path == "/api/workspaces":
            from tools.workspace_orchestrator import workspace_orchestrator
            act = str(payload.get("action", "list")).lower()
            if act == "activate":
                res = workspace_orchestrator.activate_profile(str(payload.get("profile", "")), agent=agent)
                self._send_json({**res, "profiles": workspace_orchestrator.list_profiles()})
                return
            if act == "save":
                prof = workspace_orchestrator.save_profile(str(payload.get("key", "")), dict(payload.get("spec") or {}))
                self._send_json({"status": "OK", "profile": prof, "profiles": workspace_orchestrator.list_profiles()})
                return
            if act == "delete":
                ok = workspace_orchestrator.delete_profile(str(payload.get("key", "")))
                self._send_json({"status": "OK" if ok else "WARN", "profiles": workspace_orchestrator.list_profiles()})
                return
            self._send_json({"status": "OK", "profiles": workspace_orchestrator.list_profiles()})
            return

        if self.path == "/api/web_watches":
            from tools.web_price_watcher import web_price_watcher
            act = str(payload.get("action", "list")).lower()
            if act == "add":
                entry = web_price_watcher.add_watch(
                    url=str(payload.get("url", "")),
                    label=str(payload.get("label", "")),
                    target_price=payload.get("target_price"),
                    keyword=str(payload.get("keyword", "")),
                )
                self._send_json({"status": "OK", "watch": entry, "watches": web_price_watcher.list_watches()})
                return
            if act == "delete":
                ok = web_price_watcher.remove_watch(str(payload.get("id") or payload.get("target", "")))
                self._send_json({"status": "OK" if ok else "WARN", "watches": web_price_watcher.list_watches()})
                return
            if act == "check_now":
                hits = web_price_watcher.poll_if_due(force=True, messaging_agent=agent.messaging_agent)
                self._send_json({"status": "OK", "triggered": hits, "watches": web_price_watcher.list_watches()})
                return
            self._send_json({"status": "OK", "watches": web_price_watcher.list_watches()})
            return

        if self.path == "/api/voice_security":
            from tools.voice_security import voice_security_guard
            act = str(payload.get("action", "status")).lower()
            if act == "toggle":
                en = payload.get("enabled")
                next_en = (not voice_security_guard.is_enabled()) if en is None else bool(en)
                st = voice_security_guard.set_enabled(next_en)
                self._send_json({"status": "OK", "security": st})
                return
            if act == "set_passphrase":
                st = voice_security_guard.set_passphrase(str(payload.get("passphrase", "")))
                self._send_json({"status": "OK", "security": st})
                return
            self._send_json({"status": "OK", "security": voice_security_guard.get_status()})
            return

        if self.path == "/api/telegram/control_panel":
            msg = agent.messaging_agent.send_telegram_control_panel(chat_id=payload.get("chat_id"))
            self._send_json({"status": "OK", "message": msg})
            return

        if self.path == "/api/voice/reference":
            import base64
            act = str(payload.get("action", "status")).lower()
            if act == "upload":
                raw_b64 = str(payload.get("content_base64", "")).strip()
                fname = str(payload.get("filename", "custom.wav")).strip() or "custom.wav"
                if "," in raw_b64 and raw_b64.startswith("data:"):
                    raw_b64 = raw_b64.split(",", 1)[-1]
                try:
                    raw_bytes = base64.b64decode(raw_b64)
                except Exception:
                    self._send_json({"status": "ERROR", "message": "Geçersiz ses dosyası verisi."}, status_code=400)
                    return
                if len(raw_bytes) > 12 * 1024 * 1024:
                    self._send_json({"status": "ERROR", "message": "Ses dosyası 12 MB sınırını aşıyor."}, status_code=413)
                    return
                res = tts_engine.set_jarvis_reference_audio(raw_bytes, filename=fname)
                if res.get("status") == "OK":
                    agent.log_device_change(f"J.A.R.V.I.S. Referans Sesi: {fname}", "info")
                    if payload.get("preview", True) and os.environ.get("JARVIS_TEST_MODE") != "1":
                        audio_bridge.speak_text("Yeni J.A.R.V.I.S. referans sesi aktif edildi efendim.")
                self._send_json(res)
                return
            if act == "restore":
                res = tts_engine.restore_default_jarvis_reference()
                if res.get("status") == "OK":
                    agent.log_device_change("J.A.R.V.I.S. Varsayılan Referans Sesi Geri Yüklendi", "info")
                    if payload.get("preview", True) and os.environ.get("JARVIS_TEST_MODE") != "1":
                        audio_bridge.speak_text("Önceki J.A.R.V.I.S. referans sesi geri yüklendi efendim.")
                self._send_json(res)
                return
            if act == "preview":
                if os.environ.get("JARVIS_TEST_MODE") != "1":
                    audio_bridge.speak_text("J.A.R.V.I.S. yerel referans sesi test ediliyor efendim.")
                self._send_json({"status": "OK", **tts_engine.get_jarvis_reference_info()})
                return
            self._send_json({"status": "OK", **tts_engine.get_jarvis_reference_info()})
            return

        if self.path == "/api/analyze_upload":
            import base64
            import tempfile
            filename = str(payload.get("filename", "dosya.txt")).strip() or "dosya.txt"
            mime_type = str(payload.get("mime_type", "application/octet-stream")).strip().lower()
            raw_b64 = str(payload.get("content_base64", "")).strip()
            user_prompt = str(payload.get("prompt", "")).strip()
            if "," in raw_b64 and raw_b64.startswith("data:"):
                raw_b64 = raw_b64.split(",", 1)[-1]
            if not raw_b64:
                self._send_json({"status": "ERROR", "message": "Dosya içeriği boş."}, status_code=400)
                return
            try:
                file_bytes = base64.b64decode(raw_b64)
            except Exception:
                self._send_json({"status": "ERROR", "message": "Geçersiz Base64 dosya verisi."}, status_code=400)
                return
            if len(file_bytes) > 12 * 1024 * 1024:
                self._send_json({"status": "ERROR", "message": "Dosya boyutu 12 MB sınırını aşıyor."}, status_code=413)
                return

            suffix = Path(filename).suffix.lower()
            analysis = ""
            is_image = mime_type.startswith("image/") or suffix in (".png", ".jpg", ".jpeg", ".webp", ".bmp")
            try:
                if is_image:
                    img_mime = mime_type if mime_type.startswith("image/") else "image/png"
                    v_prompt = user_prompt or f"Kullanıcı HUD arayüzüne '{filename}' görselini sürükledi. Görseli, metinleri veya kodu Türkçe analiz et ve özetle."
                    if agent.llm.is_configured():
                        analysis = agent.llm.analyze_image(base64.b64encode(file_bytes).decode("ascii"), mime_type=img_mime, prompt=v_prompt)
                    else:
                        analysis = f"'{filename}' görseli alındı ({len(file_bytes)} bayt). Görsel analiz için Gemini API anahtarı gerekir efendim."
                else:
                    extracted = ""
                    if suffix in (".pdf", ".docx"):
                        with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as tf:
                            tf.write(file_bytes)
                            tmp_path = Path(tf.name)
                        try:
                            extracted = agent.document_reader.extract_text(tmp_path)
                        finally:
                            try:
                                tmp_path.unlink(missing_ok=True)
                            except Exception:
                                pass
                    else:
                        try:
                            extracted = file_bytes.decode("utf-8")
                        except UnicodeDecodeError:
                            extracted = file_bytes.decode("cp1254", errors="replace")

                    extracted = (extracted or "").strip()
                    if not extracted:
                        analysis = f"'{filename}' dosyasından metin çıkarılamadı efendim."
                    elif agent.llm.is_configured():
                        q = user_prompt or "Bu dosyanın veya kodun içeriğini Türkçe olarak net 3-4 cümlede özetle ve varsa kritik noktaları belirt."
                        analysis = agent.llm.chat(
                            [
                                {"role": "system", "content": "Sen Jarvis'sin. JSON değil düz Türkçe metin döndür."},
                                {"role": "user", "content": f"Dosya: {filename}\nİstek: {q}\n\nİçerik:\n{extracted[:6000]}"},
                            ],
                            format_json=False,
                        )
                    else:
                        preview_lines = [ln.strip() for ln in extracted.splitlines() if ln.strip()]
                        analysis = f"'{filename}' dosyası okundu ({len(extracted)} karakter, {len(preview_lines)} satır). Özet: {' '.join(preview_lines[:4])[:320]}"
            except Exception as ex:
                analysis = f"'{filename}' analiz edilirken hata oluştu: {ex}"

            audio_bridge.push_message("USER", f"[Dosya Analizi] {filename}")
            audio_bridge.push_message("JARVIS", analysis)
            agent.log_device_change(f"Sürükle-Bırak Analiz: {filename}", "success")
            if os.environ.get("JARVIS_TEST_MODE") != "1":
                audio_bridge.speak_text(analysis, full_read=True)
            self._send_json({"status": "OK", "filename": filename, "reply": analysis})
            return

        if self.path == "/api/window_control":
            action = str(payload.get("action", "show_and_focus")).lower()
            from tools.window_manager import window_manager

            if action == "minimize":
                ok = window_manager.minimize()
            elif action in ("maximize", "toggle_maximize", "toggle_fullscreen"):
                ok = window_manager.toggle_maximize()
            elif action in ("close", "hide"):
                ok = window_manager.hide()
            elif action in ("show_and_focus", "restore", "show"):
                ok = window_manager.show_and_focus()
            elif action in ("mini_widget", "toggle_mini_widget", "set_mini_widget"):
                enabled = payload.get("enabled")
                if enabled is None:
                    ok = window_manager.toggle_mini_widget()
                else:
                    ok = window_manager.set_mini_widget_mode(bool(enabled))
            else:
                ok = False
            self._send_json({"status": "OK" if ok else "WARN", "action": action, "is_mini_widget": getattr(window_manager, "is_mini_widget", False)})
            return

        if self.path == "/api/shutdown":
            schedule_server_shutdown(delay=1.0)
            self._send_json({"status": "SHUTDOWN_SCHEDULED"})
            return

        if self.path == "/api/startup":
            action = str(payload.get("action", "toggle")).lower()
            if action == "enable":
                res = startup_manager.enable_startup()
            elif action == "disable":
                res = startup_manager.disable_startup()
            else:
                res = startup_manager.toggle_startup()
            self._send_json(res)
            return

        if self.path == "/api/vision/toggle":
            from tools.vision_controller import vision_controller

            action = str(payload.get("action", "toggle")).lower()
            if action == "start":
                ok, msg = vision_controller.start_vision_mode()
            elif action == "stop":
                ok, msg = vision_controller.stop_vision_mode()
            else:
                ok, msg = vision_controller.toggle_vision_mode()

            self._send_json({
                "status": "OK" if ok else "ERROR",
                "active": vision_controller.is_active,
                "message": msg,
            })
            return

        if self.path == "/api/face_guard/register":
            res = agent.face_guard.register_user_face()
            msg = res.get("message", "") if hasattr(res, "get") else str(res)
            st_now = agent.face_guard.get_status()
            enrolled = bool(st_now.get("enrolled", False))
            agent.log_device_change(
                "Yüz Biyometrisi Kaydedildi" if enrolled else "Yüz Biyometrisi Kaydedilemedi",
                "info" if enrolled else "warn",
            )
            self._send_json({
                "status": "OK" if "kaydedildi" in msg.lower() else "WARN",
                "ok": "kaydedildi" in msg.lower(),
                "enrolled": enrolled,
                "message": msg,
                "face_guard": st_now,
            })
            return

        if self.path in ("/api/face_guard/toggle", "/api/face_guard"):
            action = str(payload.get("action", "toggle")).lower()
            st_before = agent.face_guard.get_status()
            if action == "start":
                res = agent.face_guard.start_guard()
                agent.log_device_change("Yüz Bekçisi & Otomatik Kilit Aktif", "info")
            elif action == "stop":
                res = agent.face_guard.stop_guard()
                agent.log_device_change("Yüz Bekçisi Durduruldu", "info")
            else:
                if st_before.get("running") or st_before.get("active"):
                    res = agent.face_guard.stop_guard()
                    agent.log_device_change("Yüz Bekçisi Durduruldu", "info")
                else:
                    res = agent.face_guard.start_guard()
                    agent.log_device_change("Yüz Bekçisi & Otomatik Kilit Aktif", "info")

            msg = res.get("message", "") if hasattr(res, "get") else str(res)
            st_now = agent.face_guard.get_status()
            if st_now.get("running") and not st_now.get("enrolled"):
                msg = f"{msg} (Not: Kayıtlı yüz profili bulunamadı. Lütfen 'Yüz Biyometrisi' kartından yüzünüzü kaydedin.)"
            self._send_json({
                "status": "OK",
                "ok": True,
                "active": bool(st_now.get("running", False)),
                "enrolled": bool(st_now.get("enrolled", False)),
                "message": msg,
                "face_guard": st_now,
            })
            return

        if self.path == "/api/scanner/scan":
            prompt = str(payload.get("prompt", ""))
            mode = str(payload.get("mode", "auto"))
            res = agent.object_pcb_scanner.scan_camera_object(mode=mode, custom_prompt=prompt, llm_client=agent.llm)
            self._send_json(res)
            return

        if self.path in ("/api/exam/study_plan", "/api/exam/plan"):
            res = agent.exam_strategist.generate_daily_study_plan()
            self._send_json(res)
            return

        if self.path == "/api/council/convene":
            topic = str(payload.get("topic", ""))
            res = agent.agent_council.convene_council(topic, llm_client=agent.llm, audio_bridge=audio_bridge)
            self._send_json(res)
            return

        if self.path == "/api/daily_debrief":
            res = agent.daily_debrief_scorer.get_daily_debrief()
            self._send_json(res)
            return

        if self.path == "/api/matrix":
            en_val = payload.get("enabled")
            if en_val is None:
                agent.matrix_mode = not getattr(agent, "matrix_mode", False)
            else:
                agent.matrix_mode = bool(en_val)
            self._send_json({
                "status": "OK",
                "matrix_mode": agent.matrix_mode,
            })
            return

        if self.path == "/api/scratchpad":
            action = str(payload.get("action", "add")).lower()
            if action == "add":
                res = scratchpad_manager.add_note(payload.get("text", ""))
            elif action == "delete":
                res = scratchpad_manager.delete_note(int(payload.get("note_id", 0)))
            elif action == "clear":
                res = scratchpad_manager.clear_all()
            else:
                res = {"success": False, "message": "Geçersiz işlem"}
            res["notes"] = scratchpad_manager.list_notes()
            self._send_json(res)
            return

        if self.path == "/api/time_tracker":
            action = str(payload.get("action", "status")).lower()
            if action == "start":
                res = project_time_tracker.start_project(payload.get("project", "Genel"), payload.get("notes", ""))
            elif action == "stop":
                res = project_time_tracker.stop_project(payload.get("notes", ""))
            else:
                res = project_time_tracker.get_active_status()
            res["active"] = project_time_tracker.get_active_status()
            res["summary"] = project_time_tracker.get_summary_report()
            self._send_json(res)
            return

        if self.path == "/api/finance/portfolio":
            action = str(payload.get("action", "set")).lower()
            asset = str(payload.get("asset", "")).strip().upper()
            amount = float(payload.get("amount", 0.0))
            cost = float(payload.get("cost", 0.0))

            if action in ("set", "add", "update"):
                if not asset:
                    self._send_json({"status": "ERROR", "message": "Varlık sembolü (örn: BTC, ETH, TRY) belirtilmelidir."})
                    return
                res = finance_manager.set_portfolio_asset(asset, amount, cost)
                agent.log_device_change(f"Portföy İkizi Güncellendi: {amount} {asset}", "info")
                self._send_json({"status": "OK", "ok": True, "message": f"{asset} portföyünüze kaydedildi.", **res})
                return

            elif action in ("remove", "delete"):
                if not asset:
                    self._send_json({"status": "ERROR", "message": "Silinecek varlık belirtilmelidir."})
                    return
                res = finance_manager.remove_portfolio_asset(asset)
                agent.log_device_change(f"Portföy İkizinden Silindi: {asset}", "info")
                self._send_json({"status": "OK", "ok": True, "message": f"{asset} portföyünüzden kaldırıldı.", **res})
                return

            elif action == "reset":
                finance_manager.btcturk.reset_demo_portfolio()
                agent.log_device_change("Portföy İkizi Varsayılana Sıfırlandı", "info")
                self._send_json({
                    "status": "OK",
                    "ok": True,
                    "message": "Portföy ikizi varsayılan varlıklara sıfırlandı.",
                    "portfolio": finance_manager.get_portfolio_assets(),
                    "summary": finance_manager.get_portfolio_summary(),
                })
                return

        if self.path == "/api/finance/config":
            action = str(payload.get("action", "save")).lower()
            raw_key = str(payload.get("btcturk_api_key", "")).strip()
            raw_secret = str(payload.get("btcturk_api_secret", "")).strip()
            threshold = payload.get("threshold_pct")

            if action == "reset_demo":
                finance_manager.btcturk.clear_credentials()
                agent.messaging_agent.save_env_variable("BTCTURK_API_KEY", "")
                agent.messaging_agent.save_env_variable("BTCTURK_API_SECRET", "")
                agent.log_device_change("BtcTurk Demo Moduna Geçildi", "info")
                self._send_json({
                    "status": "OK",
                    "ok": True,
                    "configured": False,
                    "api_key_preview": "",
                    "message": "BtcTurk demo portföy moduna dönüldü efendim.",
                    "summary": finance_manager.get_portfolio_summary(),
                })
                return

            if threshold is not None:
                try:
                    thresh_val = float(threshold)
                    if 0.5 <= thresh_val <= 50.0:
                        cfg = load_app_settings()
                        cfg.setdefault("finance", {})["alert_threshold_pct"] = thresh_val
                        save_app_settings(cfg)
                        finance_manager.watchdog.set_threshold(thresh_val)
                        agent.log_device_change(f"Finans Eşik Bildirimi: %{thresh_val:.1f}", "info")
                except (ValueError, TypeError):
                    pass

            if raw_key or raw_secret:
                if not raw_key or not raw_secret:
                    self._send_json({
                        "status": "ERROR",
                        "ok": False,
                        "configured": finance_manager.btcturk.is_configured,
                        "message": "BtcTurk için hem API Key (Public) hem de API Secret alanlarını doldurmalısınız.",
                    })
                    return

                # Canlı bağlantı testi
                ok, verify_msg = finance_manager.btcturk.verify_credentials(raw_key, raw_secret)
                if not ok:
                    self._send_json({
                        "status": "ERROR",
                        "ok": False,
                        "configured": False,
                        "message": verify_msg,
                    })
                    return

                agent.messaging_agent.save_env_variable("BTCTURK_API_KEY", raw_key)
                agent.messaging_agent.save_env_variable("BTCTURK_API_SECRET", raw_secret)
                finance_manager.btcturk.set_credentials(raw_key, raw_secret)
                agent.log_device_change(
                    f"BtcTurk Canlı Hesap Bağlandı ({finance_manager.btcturk.get_key_preview()})", "success"
                )
                self._send_json({
                    "status": "OK",
                    "ok": True,
                    "configured": True,
                    "api_key_preview": finance_manager.btcturk.get_key_preview(),
                    "message": f"BtcTurk canlı hesabınız ({finance_manager.btcturk.get_key_preview()}) başarıyla doğrulandı ve bağlandı efendim!",
                    "summary": finance_manager.get_portfolio_summary(),
                })
                return

            self._send_json({
                "status": "OK",
                "ok": True,
                "configured": finance_manager.btcturk.is_configured,
                "api_key_preview": finance_manager.btcturk.get_key_preview(),
                "summary": finance_manager.get_portfolio_summary(),
            })
            return

        if self.path == "/api/finance/order":
            pair = str(payload.get("pair", "")).strip().upper()
            order_type = str(payload.get("order_type", "buy")).strip().upper()
            quantity = float(payload.get("quantity", 0.0))
            price = float(payload.get("price", 0.0))
            total_try = float(payload.get("total_try", 0.0))
            approved = bool(payload.get("approved", False))

            if not approved:
                self._send_json({
                    "status": "CONFIRM_REQUIRED",
                    "success": False,
                    "message": "İşlem kullanıcı tarafından onaylanmadı (approved=false).",
                })
                return

            if total_try > 0 and price > 0 and quantity <= 0:
                quantity = total_try / price
            elif total_try > 0 and quantity <= 0:
                ticker = finance_manager.btcturk.get_ticker(pair)
                cur_px = ticker.get("last", 0.0)
                if cur_px > 0:
                    quantity = total_try / cur_px

            res = finance_manager.execute_order_safely(
                pair_symbol=pair,
                order_type=order_type,
                quantity=quantity,
                price=price,
                approved=approved,
            )
            self._send_json(res)
            return

        if self.path == "/api/chat":
            user_msg = str(payload.get("message", "")).strip()
            if not user_msg:
                self._send_json({"status": "ERROR", "reply": "Boş mesaj.", "spoken_reply": "Hata: Boş mesaj."})
                return

            result = agent.process_input(user_msg)
            reply_text = result.get("reply", "")
            norm_status = _normalize_status(result.get("status", "SUCCESS"), reply_text)
            spoken_reply = TTSEngine.summarize_for_speech(reply_text, status=norm_status)
            speech_chunks = TTSEngine.split_into_speech_chunks(spoken_reply)

            self._send_json({
                "status": norm_status,
                "action": result.get("action", "none"),
                "reply": reply_text,
                "spoken_reply": spoken_reply,
                "speech_chunks": speech_chunks,
                "device_changes": agent.device_changes,
                "sentry_status": agent.sentry_mode.get_status(),
                "theme": agent.customization_manager.get_current_theme(),
            })
            return

        if self.path == "/api/chat_stream":
            user_msg = str(payload.get("message", "")).strip()
            if not user_msg:
                self._send_json({"status": "ERROR", "reply": "Boş mesaj.", "spoken_reply": "Hata: Boş mesaj."})
                return

            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream; charset=utf-8")
            self.send_header("Cache-Control", "no-cache")
            self.send_header("Connection", "close")
            self.end_headers()
            self.close_connection = True

            try:
                for event in agent.process_input_stream(user_msg):
                    if event["type"] == "sentence":
                        sentence = event["text"]
                        speech_chunk = TTSEngine.summarize_for_speech(sentence, status="SUCCESS")
                        payload_data = {
                            "type": "sentence",
                            "text": sentence,
                            "speech_chunk": speech_chunk,
                        }
                        msg = f"data: {json.dumps(payload_data, ensure_ascii=False)}\n\n"
                        self.wfile.write(msg.encode("utf-8"))
                        self.wfile.flush()
                    elif event["type"] == "complete":
                        res = event["result"]
                        reply_text = res.get("reply", "")
                        norm_status = _normalize_status(res.get("status", "SUCCESS"), reply_text)
                        spoken_reply = TTSEngine.summarize_for_speech(reply_text, status=norm_status)
                        speech_chunks = TTSEngine.split_into_speech_chunks(spoken_reply)
                        payload_data = {
                            "type": "complete",
                            "status": norm_status,
                            "action": res.get("action", "none"),
                            "reply": reply_text,
                            "spoken_reply": spoken_reply,
                            "speech_chunks": speech_chunks,
                            "device_changes": agent.device_changes,
                            "sentry_status": agent.sentry_mode.get_status(),
                            "theme": agent.customization_manager.get_current_theme(),
                        }
                        msg = f"data: {json.dumps(payload_data, ensure_ascii=False)}\n\n"
                        self.wfile.write(msg.encode("utf-8"))
                        self.wfile.flush()
            except (BrokenPipeError, ConnectionResetError):
                pass
            except Exception as e:
                err_data = {"type": "error", "message": str(e)}
                try:
                    self.wfile.write(f"data: {json.dumps(err_data)}\n\n".encode("utf-8"))
                    self.wfile.flush()
                except Exception:
                    pass
            return

        if self.path == "/api/confirm":
            approved = bool(payload.get("approved", False))
            result = agent.confirm_pending(approved)
            reply_text = result.get("reply", "")
            norm_status = _normalize_status(result.get("status", "SUCCESS"), reply_text)
            spoken_reply = TTSEngine.summarize_for_speech(reply_text, status=norm_status)
            speech_chunks = TTSEngine.split_into_speech_chunks(spoken_reply)

            self._send_json({
                "status": norm_status,
                "reply": reply_text,
                "spoken_reply": spoken_reply,
                "speech_chunks": speech_chunks,
                "device_changes": agent.device_changes,
                "theme": agent.customization_manager.get_current_theme(),
            })
            return

        if self.path == "/api/tts":
            text = str(payload.get("text", "Sistemler çevrimiçi efendim. Emrinizdeyim.")).strip()
            status = str(payload.get("status", "SUCCESS")).strip()
            audio_b64 = tts_engine.synthesize_base64(text, status=status)
            self._send_json({
                "status": "OK" if audio_b64 else "EMPTY",
                "audio_base64": audio_b64,
            })
            return

        if self.path == "/api/settings":
            global app_settings
            app_settings = load_app_settings()
            raw_api_key = str(payload.get("api_key", "")).strip()
            raw_tg_token = str(payload.get("telegram_bot_token", "")).strip()
            raw_tg_chat_id = str(payload.get("telegram_chat_id", "")).strip()
            raw_btcturk_key = str(payload.get("btcturk_api_key", "")).strip()
            raw_btcturk_secret = str(payload.get("btcturk_api_secret", "")).strip()
            raw_gmail_address = str(payload.get("gmail_address", "")).strip()
            raw_gmail_app_pw = str(payload.get("gmail_app_password", "")).replace(" ", "").strip()
            raw_fin_thresh = payload.get("finance_alert_threshold")
            model_name = str(payload.get("model", "")).strip()
            voice_name = str(payload.get("voice", "")).strip()
            theme_name = str(payload.get("theme", "")).strip()
            dsp_mode = str(payload.get("dsp_mode", "")).strip()

            if raw_btcturk_key and raw_btcturk_secret:
                ok, verify_msg = finance_manager.btcturk.verify_credentials(raw_btcturk_key, raw_btcturk_secret)
                if not ok:
                    self._send_json({
                        "status": "ERROR",
                        "ok": False,
                        "message": verify_msg,
                    })
                    return
                agent.messaging_agent.save_env_variable("BTCTURK_API_KEY", raw_btcturk_key)
                agent.messaging_agent.save_env_variable("BTCTURK_API_SECRET", raw_btcturk_secret)
                finance_manager.btcturk.set_credentials(raw_btcturk_key, raw_btcturk_secret)
                agent.log_device_change(
                    f"BtcTurk Canlı Hesap Bağlandı ({finance_manager.btcturk.get_key_preview()})", "success"
                )

            if raw_fin_thresh is not None:
                try:
                    thresh_val = float(raw_fin_thresh)
                    if 0.5 <= thresh_val <= 50.0:
                        app_settings.setdefault("finance", {})["alert_threshold_pct"] = thresh_val
                        finance_manager.watchdog.set_threshold(thresh_val)
                except (ValueError, TypeError):
                    pass

            if raw_tg_token:
                agent.messaging_agent.save_env_variable("TELEGRAM_BOT_TOKEN", raw_tg_token)
                discovered_cid = agent.messaging_agent._try_autodiscover_chat_id(raw_tg_token)
                agent.messaging_agent.start_telegram_listener(agent)
                agent.log_device_change(
                    f"Telegram Bot Bağlandı (Chat ID: {discovered_cid or 'Mesaj Bekleniyor'})", "success"
                )

            if raw_tg_chat_id:
                agent.messaging_agent.save_env_variable("TELEGRAM_CHAT_ID", raw_tg_chat_id)

            if raw_gmail_address and raw_gmail_app_pw:
                ok_gm, msg_gm = agent.gmail_agent.verify_credentials(raw_gmail_address, raw_gmail_app_pw)
                if not ok_gm:
                    self._send_json({
                        "status": "ERROR",
                        "ok": False,
                        "message": msg_gm,
                    })
                    return
                agent.messaging_agent.save_env_variable("GMAIL_ADDRESS", raw_gmail_address)
                agent.messaging_agent.save_env_variable("GMAIL_APP_PASSWORD", raw_gmail_app_pw)
                agent.log_device_change(f"Gmail Hesabı Bağlandı ({raw_gmail_address})", "success")
            elif raw_gmail_address and raw_gmail_address != os.getenv("GMAIL_ADDRESS", "").strip():
                agent.messaging_agent.save_env_variable("GMAIL_ADDRESS", raw_gmail_address)

            if "auto_morning_briefing" in payload:
                auto_val = bool(payload.get("auto_morning_briefing"))
                app_settings.setdefault("assistant", {})["auto_morning_briefing"] = auto_val
                durum_str = "AÇIK" if auto_val else "KAPALI"
                agent.log_device_change(f"Açılışta Günaydın Modu: {durum_str}", "info")

            if "wake_word_enabled" in payload:
                wake_val = bool(payload.get("wake_word_enabled"))
                app_settings.setdefault("assistant", {})["wake_word_enabled"] = wake_val

            if "tts_enabled" in payload:
                tts_val = bool(payload.get("tts_enabled"))
                app_settings.setdefault("voice", {}).setdefault("tts", {})["tts_enabled"] = tts_val
                audio_bridge.tts_enabled = tts_val

            if dsp_mode in ("jarvis_cinema", "clean", "warm"):
                app_settings.setdefault("voice", {}).setdefault("tts", {})["dsp_mode"] = dsp_mode
                audio_bridge.dsp_mode = dsp_mode
                tts_engine._cache.clear()

            if model_name:
                model_name = CloudLLMClient.RETIRED_MODEL_MAP.get(model_name, model_name)
                agent.llm.model = model_name
                app_settings.setdefault("models", {}).setdefault("cloud", {})["model_name"] = model_name

            if voice_name:
                prev_voice = tts_engine.voice_name
                norm_voice = TTSEngine.normalize_voice_name(voice_name)
                if tts_engine.voice_name != norm_voice:
                    tts_engine.voice_name = norm_voice
                    voice_label = JARVIS_VOICE_PROFILES.get(norm_voice, {}).get("label", norm_voice)
                    agent.log_device_change(f"Ses Karakteri: {voice_label}", "info")
                app_settings.setdefault("voice", {}).setdefault("tts", {})["voice_name"] = norm_voice
                # Ses karakteri değiştiyse veya tema boş bırakıldıysa karaktere özgü HUD rengini otomatik eşitle
                auto_theme = TTSEngine.get_theme_for_voice(norm_voice)
                if not theme_name or (norm_voice != prev_voice and theme_name == agent.customization_manager.get_current_theme()):
                    theme_name = auto_theme

            if theme_name in ("classic", "ultron", "hulkbuster", "stealth"):
                app_settings.setdefault("ui", {})["theme"] = theme_name
                agent.customization_manager.set_theme(theme_name)
                agent.log_device_change(f"HUD Teması: {theme_name.upper()}", "info")

            if "persona_mode" in payload and hasattr(agent, "proactive_advisor"):
                p_mode = str(payload.get("persona_mode", "centilmen")).strip()
                agent.proactive_advisor.set_persona(p_mode)
                agent._refresh_system_prompt()
                agent.log_device_change(f"Kişilik Modu: {p_mode.upper()}", "info")
                app_settings.setdefault("persona", {})["mode"] = p_mode
                app_settings.setdefault("assistant", {})["persona_mode"] = p_mode

            if "proactive_enabled" in payload and hasattr(agent, "proactive_advisor"):
                pr_en = bool(payload.get("proactive_enabled", True))
                agent.proactive_advisor.toggle_proactive(pr_en)
                agent.log_device_change(f"Proaktif Bekçi: {'AÇIK' if pr_en else 'KAPALI'}", "info")
                app_settings.setdefault("persona", {})["proactive_enabled"] = pr_en
                app_settings.setdefault("assistant", {})["proactive_enabled"] = pr_en

            if "startup_enabled" in payload:
                st_en = bool(payload["startup_enabled"])
                if st_en != startup_manager.is_startup_enabled():
                    if st_en:
                        startup_manager.enable_startup()
                    else:
                        startup_manager.disable_startup()
                    agent.log_device_change(f"Windows Başlangıç: {'AÇIK' if st_en else 'KAPALI'}", "info")

            save_app_settings(app_settings)

            if raw_api_key:
                cleaned_key = CloudLLMClient.clean_api_key(raw_api_key)
                if not cleaned_key:
                    self._send_json({
                        "status": "ERROR",
                        "ok": False,
                        "message": "Girdiğiniz API anahtarı geçersiz (boşluk içermemeli ve en az 15 karakter olmalı). Lütfen yalnızca API anahtarınızı yapıştırın.",
                    })
                    return

                agent.messaging_agent.save_env_variable("GEMINI_API_KEY", cleaned_key)
                agent.llm.api_key = cleaned_key
                # Anahtarı canlı test et
                ok, verify_msg = agent.llm.verify_key()
                if ok:
                    agent.log_device_change(f"Bulut AI Bağlandı ({agent.llm.get_key_preview()})", "success")
                    self._send_json({
                        "status": "OK",
                        "ok": True,
                        "api_key_configured": True,
                        "api_key_preview": agent.llm.get_key_preview(),
                        "auto_morning_briefing": bool(app_settings.get("assistant", {}).get("auto_morning_briefing", False)),
                        "message": f"Bulut API anahtarınız ({agent.llm.get_key_preview()}) başarıyla doğrulandı ve kaydedildi efendim! Aktif model: {agent.llm.model}",
                    })
                else:
                    agent.log_device_change("Bulut API Anahtarı Kaydedildi (Doğrulama Uyarısı)", "warning")
                    self._send_json({
                        "status": "WARNING",
                        "ok": True,
                        "api_key_configured": True,
                        "api_key_preview": agent.llm.get_key_preview(),
                        "auto_morning_briefing": bool(app_settings.get("assistant", {}).get("auto_morning_briefing", False)),
                        "message": f"API anahtarınız ({agent.llm.get_key_preview()}) .env dosyasına kaydedildi ancak test çağrısı uyarı döndürdü: {verify_msg}",
                    })
                return

            self._send_json({
                "status": "OK",
                "ok": True,
                "api_key_configured": agent.llm.is_configured(),
                "api_key_preview": agent.llm.get_key_preview(),
                "theme": agent.customization_manager.get_current_theme(),
                "voice": tts_engine.voice_name,
                "auto_morning_briefing": bool(app_settings.get("assistant", {}).get("auto_morning_briefing", False)),
                "message": f"Ayarlar güncellendi efendim. HUD teması ({agent.customization_manager.get_current_theme()}) ve ses karakteri ({tts_engine.voice_name}) kaydedildi.",
            })
            return

        self.send_error(404)


def _free_port_if_in_use(port: int) -> None:
    """Eğer port eski bir Jarvis süreci tarafından tutuluyorsa otomatik sonlandırır."""
    # Hızlı TCP soket yoklaması (~1ms): Port zaten boşsa PowerShell/HTTP beklemesi yapma
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            s.settimeout(0.12)
            if s.connect_ex(("127.0.0.1", port)) != 0:
                return
    except Exception:
        pass

    try:
        import urllib.request
        # Önce çalışan eski sürece sistem tepsisi ve pencereyi temizce kapatması için nazik istek yolla
        try:
            req_data = b"{}"
            req = urllib.request.Request(
                f"http://127.0.0.1:{port}/api/shutdown",
                data=req_data,
                headers={"Content-Type": "application/json"},
                method="POST"
            )
            with urllib.request.urlopen(req, timeout=0.8):
                time.sleep(0.5)
        except Exception:
            pass

        ps_cmd = (
            f"Get-NetTCPConnection -LocalPort {port} -State Listen -ErrorAction SilentlyContinue "
            f"| Select-Object -ExpandProperty OwningProcess"
        )
        creation_flags = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)
        res = subprocess.run(
            ["powershell", "-NoProfile", "-NonInteractive", "-Command", ps_cmd],
            capture_output=True,
            text=True,
            timeout=3,
            creationflags=creation_flags,
        )
        my_pid = os.getpid()
        for line in (res.stdout or "").splitlines():
            line = line.strip()
            if line.isdigit():
                pid = int(line)
                if pid != my_pid and pid > 4:
                    subprocess.run(
                        ["taskkill", "/F", "/PID", str(pid)],
                        capture_output=True,
                        creationflags=creation_flags,
                    )
    except Exception:
        pass


def launch_hud(port: int = 8765, open_window: bool = True):
    _free_port_if_in_use(port)
    server_addr = ("127.0.0.1", port)
    ThreadingHTTPServer.allow_reuse_address = False
    httpd = ThreadingHTTPServer(server_addr, JarvisHUDHandler)
    url = f"http://127.0.0.1:{port}"

    print("╔═══════════════════════════════════════════════════════════════╗")
    print("║        J.A.R.V.I.S. v3.0 - %100 BULUT AI HUD ARAYÜZÜ          ║")
    print("╚═══════════════════════════════════════════════════════════════╝")
    print(f"  ► Arayüz Adresi : {url}")
    print(f"  ► Aktif Beyin   : {agent.llm.active_backend}")
    print(f"  ► Sabit Ses     : {tts_engine.voice_name} (GPU Hızlandırmalı Akıcı Sinir Ağı)")
    print("  ► Donanım İzleme: Canlı CPU, RAM ve GPU Telemetrisi Aktif")
    print("  ► Güvenlik      : Guardrails v3.0 (config/policy.yaml)")
    print("  * HUD penceresi kapatılsa dahi Jarvis sağ altta (sistem tepsisinde) çalışmaya devam eder.")
    print("  * Çıkış için sağ alttaki simgeye sağ tıklayıp 'Kapat' seçeneğini seçebilirsiniz.\n")

    # Windows Sistem Tepsisi (Tray) simgesini, Telegram ve Arka Plan Ses Köprüsünü başlat
    if os.environ.get("JARVIS_TEST_MODE") != "1":
        try:
            tray_manager.start_tray_async()
        except Exception as e:
            print(f"  ! Sistem tepsisi simgesi başlatılamadı: {e}")
        try:
            agent.messaging_agent.start_telegram_listener(agent)
        except Exception:
            pass
        try:
            audio_bridge.start_background_listener()
            print("  ► Arka Plan Dinleyici: 7/24 'Hey Jarvis' Aktif")
        except Exception as e:
            print(f"  ! Arka plan ses dinleyicisi başlatılamadı: {e}")
        try:
            from tools.screen_time_tracker import screen_time_tracker
            screen_time_tracker.start_background_tracking()
        except Exception:
            pass

    if open_window:
        from tools.window_manager import window_manager
        if not window_manager.show_and_focus():
            try:
                import webview
                ico_file = BASE_DIR / "ui" / "jarvis.ico"
                win = webview.create_window(
                    title="J.A.R.V.I.S. // STARK INDUSTRIES MARK VII HUD",
                    url=url,
                    width=1440,
                    height=900,
                    min_size=(1024, 680),
                    frameless=True,
                    easy_drag=True,
                    background_color="#02070d",
                )
                window_manager.set_window(win)
                webview.start(icon=str(ico_file) if ico_file.exists() else None, debug=False)
            except Exception as e:
                print(f"  ! Native HUD penceresi başlatılamadı: {e}")

    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\nJarvis HUD kapatılıyor. İyi günler efendim!")
        httpd.server_close()


if __name__ == "__main__":
    launch_hud()
