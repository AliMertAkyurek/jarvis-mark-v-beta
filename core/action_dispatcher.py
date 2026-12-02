"""J.A.R.V.I.S. Merkezi Eylem Dağıtıcı (Action Dispatcher).

`JarvisAgent._execute_action` içindeki tüm araç çalıştırma mantığını etki alanlarına
bölerek yönetilebilir, test edilebilir ve DRY ilkesine uygun hale getirir.
"""

import os
import re
from typing import Any, Callable, Dict, Optional, Tuple

from core.guardrails import ActionStatus
from core.logger import logger

_PORTFOLIO_UNIT_MAP: Dict[str, str] = {
    "TRY": "TL nakit",
    "ALTIN": "gram Altın",
    "GUMUS": "gram Gümüş",
    "USD": "Dolar",
    "EUR": "Euro",
}


def _exec_system_and_media(agent: Any, action_name: str, params: Dict[str, Any]) -> Optional[str]:
    """Sistem durumu, medya, güç yönetimi, monitör, ses mikseri ve dosya eylemleri."""
    # Temel Sistem & Saat & Hava Durumu
    if action_name == "get_time":
        return agent.tools.get_time()
    if action_name == "get_weather":
        return agent.tools.get_weather(params.get("location", ""))
    if action_name == "get_system_stats":
        stats = agent.tools.get_system_stats()
        c = stats.get("c_drive", {})
        r = stats.get("ram", {})
        return (
            f"Bellek Kullanımı yüzde {r.get('percent')} ({r.get('used_gb')} / {r.get('total_gb')} gigabayt). "
            f"C sürücüsü boş alan {c.get('free_gb')} gigabayt."
        )

    # Ses ve Parlaklık Kontrolü
    if action_name == "set_volume":
        return agent.tools.set_volume(params.get("level", 50))
    if action_name == "set_brightness":
        return agent.tools.set_brightness(params.get("level", 70))

    # Uygulama & Pencere Yönetimi
    if action_name == "open_app":
        return agent.tools.open_app(params.get("app_name", ""))
    if action_name == "play_spotify":
        return agent.tools.play_spotify(params.get("query", ""))
    if action_name == "network_ping_test":
        return agent.tools.run_network_test()
    if action_name == "manage_windows":
        return agent.tools.manage_windows(params.get("operation", "list_windows"))

    # #9 Özel Sesli IFTTT Kural Zincirleyici
    if action_name == "add_ifttt_rule":
        from tools.rule_chainer import rule_chainer
        created = rule_chainer.add_rule(params.get("trigger", ""), params.get("actions", []))
        steps_txt = " ➔ ".join(created["actions"])
        return f"Özel kural kaydedildi efendim: '{created['trigger']}' dediğinizde sırasıyla [{steps_txt}] çalıştırılacak."
    if action_name == "list_ifttt_rules":
        from tools.rule_chainer import rule_chainer
        rules = rule_chainer.list_rules()
        if not rules:
            return "Henüz tanımlanmış özel bir sesli kuralınız yok efendim."
        summary = " | ".join(f"'{r['trigger']}' -> {', '.join(r['actions'])}" for r in rules[:6])
        return f"Tanımlı {len(rules)} özel kuralınız var: {summary}."
    if action_name == "run_ifttt_rule":
        rule = params.get("rule", {})
        actions = rule.get("actions", []) or []
        from core.intent_router import detect_fast_intent
        outputs = []
        setattr(agent, "_running_ifttt_rule", True)
        try:
            for step in actions:
                dec = detect_fast_intent(agent, step)
                if dec and dec.get("action") and dec.get("action") != "none":
                    out = dispatch_action(agent, dec["action"], dec.get("params", {}))
                    outputs.append(str(out))
                elif dec and dec.get("reply"):
                    outputs.append(str(dec["reply"]))
        finally:
            setattr(agent, "_running_ifttt_rule", False)
        return f"'{rule.get('trigger', '')}' senaryosu çalıştırıldı: " + (" | ".join(outputs) if outputs else "tamamlandı.")

    # #12 Sirkadiyen Ekran Işığı & Tema Otomasyonu
    if action_name == "toggle_circadian":
        from tools.circadian_manager import circadian_manager
        st = circadian_manager.set_enabled(bool(params.get("enabled", True)), agent=agent)
        if st.get("enabled"):
            return f"Sirkadiyen otomasyon açıldı efendim. Şu anki faz: {st['label']} (%{st['brightness']} parlaklık, {st['theme']} tema)."
        return "Sirkadiyen ekran ışığı otomasyonu kapatıldı efendim."
    if action_name == "get_circadian_status":
        from tools.circadian_manager import circadian_manager
        st = circadian_manager.get_status()
        dur = "aktif" if st.get("enabled") else "kapalı"
        return f"Sirkadiyen otomasyon {dur}. Şu anki faz: {st['label']} (%{st['brightness']} parlaklık, {st['theme']} tema)."

    # #14 Yabancı Dil Telaffuz & Konuşma Koçu
    if action_name == "analyze_pronunciation":
        from tools.pronunciation_coach import pronunciation_coach
        return pronunciation_coach.analyze_phrase(params.get("phrase", ""), llm_client=getattr(agent, "llm", None))

    # #15 HUD Kayan Bilgi & RSS Şeridi
    if action_name == "read_news_ticker":
        from tools.rss_ticker import rss_ticker
        if params.get("refresh"):
            rss_ticker.get_items(force_refresh=True)
        return rss_ticker.describe_latest_headlines(limit=3)

    # #24 Bildirim Çekmecesi & "Rahatsız Etme" Zamanlayıcısı
    if action_name == "enable_dnd":
        from tools.notification_center import notification_center
        mins = params.get("duration_minutes")
        snap = notification_center.enable_dnd(duration_minutes=mins)
        if mins and snap.get("dnd_until_str"):
            return f"Rahatsız Etme modu saat {snap['dnd_until_str']} itibarına kadar ({mins} dk) aktif efendim."
        return "Rahatsız Etme modu aktif efendim."
    if action_name == "disable_dnd":
        from tools.notification_center import notification_center
        snap = notification_center.disable_dnd()
        unread = snap.get("unread_count", 0)
        if unread > 0:
            return f"Rahatsız Etme kapatıldı efendim, {unread} okunmamış bildirim var."
        return "Rahatsız Etme kapatıldı efendim."
    if action_name == "read_notifications":
        from tools.notification_center import notification_center
        snap = notification_center.get_snapshot(limit=5)
        items = snap.get("items", [])
        if not items:
            return "Bildirim çekmeceniz şu anda boş efendim."
        unread = snap.get("unread_count", 0)
        head = " | ".join(f"{it['title']}: {it['message']}" for it in items[:3])
        return f"Çekmecede {unread} okunmamış olmak üzere toplam {snap.get('total_count', len(items))} bildirim var. Son kayıtlar: {head}."
    if action_name == "clear_notifications":
        from tools.notification_center import notification_center
        notification_center.clear_all()
        return "Bildirim çekmecesindeki tüm kayıtlar temizlendi efendim."

    # #21 Adaptif Konuşma Hızı & Uzunluk
    if action_name == "toggle_adaptive_speech":
        from tools.adaptive_speech import adaptive_speech
        st = adaptive_speech.set_enabled(bool(params.get("enabled", True)))
        if st.get("enabled"):
            return f"Duruma göre adaptif konuşma modu açıldı efendim. Aktif profil: {st.get('mode_label', 'Dengeli')}."
        return "Adaptif konuşma hızı kapatıldı efendim, standart sabit hız kullanılacak."
    if action_name == "get_adaptive_speech_status":
        from tools.adaptive_speech import adaptive_speech
        st = adaptive_speech.get_status()
        dur = "aktif" if st.get("enabled") else "kapalı"
        return f"Adaptif konuşma {dur} efendim. Şu anki profil: {st.get('mode_label')} (hız x{st.get('speed_multiplier')}, en fazla {st.get('max_sentences')} cümle)."

    # Medya Oynatıcı Kontrolü & Çalan Şarkı Tanıma (#20)
    if action_name == "control_media":
        return agent.tools.control_media(params.get("command", "play_pause"))
    if action_name == "get_now_playing":
        from tools.media_inspector import media_inspector
        return media_inspector.describe_now_playing()
    if action_name == "toggle_pip_mode":
        from tools.window_manager import window_manager
        enabled = bool(params.get("enabled", True))
        window_manager.set_mini_widget_mode(enabled)
        return "HUD Mini-Widget (PiP) modu aktif edildi efendim." if enabled else "Tam ekran HUD moduna dönüldü efendim."

    # Güç ve Oturum Yönetimi
    if action_name == "lock_pc":
        return agent.tools.power_action("lock")
    if action_name == "sleep_pc":
        return agent.tools.power_action("sleep")
    if action_name == "shutdown_pc":
        return agent.tools.power_action("shutdown", int(params.get("delay_seconds", 60)))
    if action_name == "restart_pc":
        return agent.tools.power_action("restart", int(params.get("delay_seconds", 60)))
    if action_name == "cancel_shutdown":
        return agent.tools.power_action("cancel_shutdown")

    # Sistem Performans & Görev Yöneticisi
    if action_name == "get_top_processes":
        return agent.tools.get_top_processes(int(params.get("limit", 5)))

    # Uygulama Bazlı Ses Mikseri
    if action_name == "list_app_volumes":
        return agent.app_volume_mixer.list_app_volumes()
    if action_name == "set_app_volume":
        return agent.app_volume_mixer.set_app_volume(
            params.get("app_name", ""),
            int(params.get("volume", 50)),
        )
    if action_name == "mute_app":
        return agent.app_volume_mixer.mute_app(
            params.get("app_name", ""),
            bool(params.get("mute", True)),
        )

    # Çift / Çoklu Monitör Yöneticisi
    if action_name == "list_monitors":
        return agent.multi_monitor_manager.list_monitors().get("message", "")
    if action_name == "move_window_to_monitor":
        return agent.multi_monitor_manager.move_window_to_monitor(
            target_monitor_index=int(params.get("monitor", 2)),
            window_title=params.get("window_title"),
        ).get("message", "")

    # Matrix Dijital Yağmur & Mini Widget & Başlangıç Yöneticisi
    if action_name == "set_matrix_mode":
        agent.matrix_mode = bool(params.get("enabled", True))
        state_str = "aktif edildi" if agent.matrix_mode else "kapatıldı"
        return f"Matrix dijital yağmur modu {state_str} efendim."
    if action_name == "toggle_mini_widget":
        en = params.get("enabled")
        if en is None:
            agent.window_manager.toggle_mini_widget()
        else:
            agent.window_manager.set_mini_widget_mode(bool(en))
        st = "aktif edildi" if agent.window_manager.is_mini_widget else "tam ekran HUD moduna dönüldü"
        return f"Holografik Mini Ark Reaktörü Widget modu {st} efendim."
    if action_name == "set_startup":
        if bool(params.get("enabled", True)):
            return agent.startup_manager.enable_startup().get("message", "")
        return agent.startup_manager.disable_startup().get("message", "")
    if action_name == "get_startup_status":
        return agent.startup_manager.get_status_report()

    # Dosya Okuma / Listeleme / Yazma & Klasör Düzenleme
    if action_name == "read_file":
        return agent.tools.read_file(params.get("path", ""))
    if action_name == "list_files":
        return agent.tools.list_files(params.get("path", "."))
    if action_name == "write_file":
        filepath = params.get("path", "")
        content = params.get("content", "")
        with open(filepath, "w", encoding="utf-8") as f:
            f.write(content)
        return f"Dosya başarıyla yazıldı: {filepath}"
    if action_name == "organize_folder":
        return agent.folder_organizer.organize_folder(params.get("folder", "Downloads"))

    return None


def _exec_finance_and_budget(agent: Any, action_name: str, params: Dict[str, Any]) -> Optional[str]:
    """Döviz, kripto, portföy ikizi, DCA simülasyonu, fiyat alarmları ve bütçe işlemleri."""
    if action_name == "get_market_rates":
        return agent.web_research.get_market_rates()
    if action_name == "get_finance_summary":
        return agent.finance_manager.get_voice_report()
    if action_name == "set_portfolio_asset":
        asset = params.get("asset", "").upper()
        amt = float(params.get("amount", 0.0))
        cost = float(params.get("cost", 0.0))
        agent.finance_manager.set_portfolio_asset(asset, amt, cost)
        unit = _PORTFOLIO_UNIT_MAP.get(asset, asset)
        cost_text = f" ({cost:,.0f} TL alış maliyeti ile)" if cost > 0 else ""
        return f"Efendim, {amt} {unit}{cost_text} portföyünüze kaydedildi."
    if action_name == "set_portfolio_assets_batch":
        assets_list = params.get("assets", [])
        saved_strs = []
        for asset, amt in assets_list:
            agent.finance_manager.set_portfolio_asset(asset, float(amt))
            amt_str = f"{amt:,.0f}" if amt >= 10 else f"{amt}"
            unit = _PORTFOLIO_UNIT_MAP.get(asset, asset)
            saved_strs.append(f"{amt_str} {unit}")
        return f"Efendim, {', '.join(saved_strs)} portföyünüze kaydedildi."
    if action_name == "remove_portfolio_asset":
        asset = params.get("asset", "").upper()
        agent.finance_manager.remove_portfolio_asset(asset)
        return f"Efendim, {asset} Akıllı Portföy İkizinizden kaldırıldı."
    if action_name == "get_metals_rates":
        return agent.finance_manager.get_metals_report()
    if action_name == "execute_btcturk_order":
        res = agent.finance_manager.btcturk.execute_order(
            pair_symbol=params.get("pair", "BTCTRY"),
            order_type=params.get("order_type", "BUY"),
            total_try=float(params.get("total_try", 0.0)),
            quantity=float(params.get("quantity", 0.0)),
            price=float(params.get("price", 0.0)),
            approved=True,
        )
        return res.get("message", "BtcTurk işlemi tamamlandı.")
    if action_name == "get_technical_analysis":
        sym = str(params.get("symbol", "BTC"))
        res_dict = agent.finance_manager.get_technical_analysis_report(sym)
        return res_dict.get("reply", "Teknik analiz raporu üretilemedi efendim.")
    if action_name == "simulate_dca_or_target":
        return agent.finance_manager.simulate_dca_or_target(
            str(params.get("asset", "ALTIN")),
            added_try=float(params.get("added_try", 0.0)),
            added_amount=float(params.get("added_amount", 0.0)),
            target_price_try=float(params.get("target_price_try", 0.0)),
        ).get("reply", "")
    if action_name == "add_price_alert":
        return agent.finance_manager.add_price_alert(
            str(params.get("asset", "ALTIN")),
            target_price=float(params.get("target_price", 0.0)),
            condition=str(params.get("condition", "auto")),
        )
    if action_name == "list_price_alerts":
        alerts = agent.finance_manager.list_price_alerts()
        if not alerts:
            return "Kayıtlı aktif bir fiyat alarmı bulunmuyor efendim."
        lines = [f"{a['asset']}: {a['target_price']:,.2f} TL ({a['condition']})" for a in alerts[:5]]
        return f"Aktif fiyat alarmlarınız: {', '.join(lines)} efendim."
    if action_name == "remove_price_alert":
        return agent.finance_manager.remove_price_alert(str(params.get("alert_id_or_asset", "")))
    if action_name == "get_market_sentiment":
        return agent.finance_manager.get_market_sentiment_report(str(params.get("asset", "GENEL"))).get("reply", "")

    # Akıllı Bütçe, Gelir ve Harcama Takipçisi
    if action_name == "add_expense":
        raw_txt = str(params.get("raw_text", "")).strip()
        if raw_txt:
            parsed_res = agent.expense_tracker.parse_and_record_budget_text(raw_txt)
            if parsed_res:
                return parsed_res
        return agent.expense_tracker.add_expense(
            float(params.get("amount", 0.0)),
            params.get("category", "diğer"),
            params.get("note", ""),
            entry_type=params.get("type", "gider"),
        )
    if action_name == "get_expense_summary":
        return agent.expense_tracker.get_summary(params.get("period", "bu_ay"))
    if action_name == "list_expenses":
        items = agent.expense_tracker.list_expenses(int(params.get("limit", 10)))
        if not items:
            return "Kayıtlı harcama bulunmuyor efendim."
        lines = [f"• #{e['id']} [{e['date']}] {e['amount']} TL ({e['category']}) - {e.get('note', '')}" for e in items]
        return "Son Harcamalar:\n" + "\n".join(lines)
    if action_name == "delete_expense":
        return agent.expense_tracker.delete_expense(int(params.get("expense_id", 0)))

    return None


def _exec_productivity_and_memory(agent: Any, action_name: str, params: Dict[str, Any]) -> Optional[str]:
    """Hafıza, hatırlatıcı, pomodoro, günlük, alışkanlık, odak engelleyici, git, proje süresi ve konsey."""
    # Uzun Süreli Kişisel Hafıza
    if action_name == "save_memory":
        mem_res = agent.memory_manager.remember(
            fact=params.get("fact", ""),
            category=params.get("category", "kişisel"),
        )
        agent._refresh_system_prompt()
        return mem_res
    if action_name == "recall_memory":
        return agent.memory_manager.recall(params.get("query", ""))
    if action_name == "forget_memory":
        mem_res = agent.memory_manager.forget(params.get("query_or_id", ""))
        agent._refresh_system_prompt()
        return mem_res

    # Çoklu Paralel Sayaç (#16)
    if action_name == "set_multi_timers":
        from tools.multi_timer import multi_timer_manager
        items = params.get("timers", []) or []
        created = [
            multi_timer_manager.create_timer(int(it.get("seconds", 60)), str(it.get("label", "Sayaç")))
            for it in items
        ]
        if not created:
            return "Kurulacak geçerli bir sayaç süresi algılanamadı efendim."
        summary = ", ".join(f"{c['label']} ({c['total_sec']} sn)" for c in created)
        return f"{len(created)} paralel sayaç başlatıldı efendim: {summary}."

    # Zamanlayıcı, Saatlik Alarm ve Hatırlatıcı
    if action_name == "set_reminder":
        return agent.reminder_manager.set_reminder(
            text=params.get("text", "Alarm / Zamanlayıcı"),
            duration_seconds=int(params.get("duration_seconds", 60)),
        )
    if action_name == "set_alarm_at_time":
        return agent.reminder_manager.set_alarm_at_time(
            target_time_str=str(params.get("target_time", "")),
            text=params.get("text", "Saatlik Alarm"),
            period_hint=params.get("period_hint", ""),
        )
    if action_name == "cancel_reminders":
        return agent.reminder_manager.cancel_all_reminders()
    if action_name == "list_reminders":
        return agent.reminder_manager.list_active_reminders()

    # Makro, HUD Tema & Özel Kısayollar
    if action_name == "run_macro":
        return agent.macro_runner.run_scenario(
            scenario_name=params.get("scenario", "gunaydin"),
            location=params.get("location", ""),
        )
    if action_name == "set_hud_theme":
        return agent.customization_manager.set_theme(params.get("theme", "classic"))
    if action_name == "set_voice_character":
        from voice.tts import TTSEngine, JARVIS_VOICE_PROFILES
        from voice.audio_bridge import audio_bridge
        norm_voice = TTSEngine.normalize_voice_name(params.get("voice", "jarvis-local-piper"))
        target_theme = TTSEngine.get_theme_for_voice(norm_voice)
        audio_bridge.tts_engine.voice_name = norm_voice
        agent.customization_manager.set_theme(target_theme)
        # Ayarı gerçek çalışma modunda config/settings.yaml içinde kalıcı hale getir
        if os.environ.get("JARVIS_TEST_MODE") != "1":
            try:
                import yaml
                from pathlib import Path
                cfg_path = Path(__file__).resolve().parent.parent / "config" / "settings.yaml"
                cfg = {}
                if cfg_path.exists():
                    cfg = yaml.safe_load(cfg_path.read_text(encoding="utf-8")) or {}
                cfg.setdefault("voice", {}).setdefault("tts", {})["voice_name"] = norm_voice
                cfg.setdefault("ui", {})["theme"] = target_theme
                cfg_path.write_text(yaml.safe_dump(cfg, allow_unicode=True, sort_keys=False), encoding="utf-8")
            except Exception:
                pass
        color_tr = {"classic": "mavi", "stealth": "yeşil", "ultron": "kırmızı"}.get(target_theme, target_theme)
        char_label = JARVIS_VOICE_PROFILES.get(norm_voice, {}).get("label", norm_voice).split("—")[0].strip()
        return f"Ses karakteri {char_label} olarak değiştirildi ve HUD arayüzü {color_tr} temaya geçirildi efendim."
    if action_name == "add_custom_shortcut":
        return agent.customization_manager.add_shortcut(
            trigger=params.get("trigger", ""),
            actions_input=params.get("actions", []),
        )
    if action_name == "remove_custom_shortcut":
        return agent.customization_manager.remove_shortcut(params.get("trigger", ""))
    if action_name == "list_custom_shortcuts":
        return agent.customization_manager.list_shortcuts()
    if action_name == "run_custom_shortcut":
        sub_actions = params.get("actions", [])
        if not isinstance(sub_actions, list) or not sub_actions:
            return "Özel kısayol içinde çalıştırılacak alt komut bulunamadı efendim."
        outputs = []
        for sub_cmd in sub_actions:
            sub_dec = agent._fast_detect_intent(str(sub_cmd))
            if sub_dec and sub_dec.get("action") not in ("none", "run_custom_shortcut"):
                sub_act = sub_dec["action"]
                sub_prm = sub_dec.get("params", {}) or {}
                st, _ = agent.guardrails.evaluate(sub_act, sub_prm)
                if st == ActionStatus.ALLOWED:
                    res_txt = agent._execute_action(sub_act, sub_prm)
                    if res_txt:
                        outputs.append(res_txt)
        if outputs:
            return f"'{params.get('trigger', 'Özel kısayol')}' senaryosu tamamlandı efendim: " + " ".join(outputs)
        return f"'{params.get('trigger', 'Özel kısayol')}' komutu işlendi efendim."

    # Pomodoro & Odak Engelleyici
    if action_name == "start_pomodoro":
        return agent.pomodoro_coach.start_pomodoro(
            duration_minutes=int(params.get("duration_minutes", 25)),
            task_name=params.get("task_name", "Odaklanma Seansı"),
        )
    if action_name == "start_break":
        return agent.pomodoro_coach.start_break(duration_minutes=int(params.get("duration_minutes", 5)))
    if action_name == "stop_pomodoro":
        return agent.pomodoro_coach.stop_pomodoro()
    if action_name == "get_pomodoro_status":
        return agent.pomodoro_coach.get_status()
    if action_name == "start_focus_blocker":
        return agent.focus_blocker.start_monitoring()
    if action_name == "stop_focus_blocker":
        return agent.focus_blocker.stop_monitoring()
    if action_name == "get_focus_status":
        return agent.focus_blocker.get_status()
    if action_name == "close_distracting_apps":
        return agent.focus_blocker.close_distracting_apps()

    # Günlük, Karalama Bandı & Alışkanlıklar
    if action_name == "add_journal_note":
        return agent.journal_manager.add_note(params.get("content", ""), params.get("tags"))
    if action_name == "list_journal_notes":
        return agent.journal_manager.list_notes(int(params.get("limit", 10)))
    if action_name == "search_journal_notes":
        return agent.journal_manager.search_notes(params.get("query", ""))
    if action_name == "export_journal":
        return agent.journal_manager.export_markdown()
    if action_name == "delete_journal_note":
        return agent.journal_manager.delete_note(int(params.get("note_id", 0)))
    if action_name == "log_habit":
        return agent.habit_tracker.log_progress(params.get("habit_name", ""), int(params.get("amount", 1)))
    if action_name == "get_habit_status":
        return agent.habit_tracker.get_status_report()
    if action_name == "add_habit":
        return agent.habit_tracker.add_habit(
            params.get("name", ""),
            int(params.get("target", 1)),
            params.get("unit", "adet"),
        )
    if action_name == "add_scratchpad_note":
        return agent.scratchpad_manager.add_note(params.get("text", "")).get("message", "")
    if action_name == "list_scratchpad_notes":
        return agent.scratchpad_manager.get_summary_speech()
    if action_name == "delete_scratchpad_note":
        return agent.scratchpad_manager.delete_note(int(params.get("note_id", 0))).get("message", "")
    if action_name == "clear_scratchpad_notes":
        return agent.scratchpad_manager.clear_all().get("message", "")

    # Git, Proje Kronometresi, Toplantı & Karar/Birim/Kişilik/Konsey/Gün Sonu
    if action_name == "get_git_status":
        return agent.git_assistant.get_status(params.get("repo_path"))
    if action_name == "get_git_commits":
        return agent.git_assistant.get_recent_commits(int(params.get("limit", 5)), params.get("repo_path"))
    if action_name == "get_git_diff":
        return agent.git_assistant.get_diff_summary(params.get("repo_path"))
    if action_name == "start_project_timer":
        return agent.project_time_tracker.start_project(
            params.get("project", "Genel Çalışma"),
            params.get("notes", ""),
        ).get("message", "")
    if action_name == "stop_project_timer":
        return agent.project_time_tracker.stop_project(params.get("notes", "")).get("message", "")
    if action_name == "get_project_time_status":
        if params.get("type") == "active":
            return agent.project_time_tracker.get_active_status().get("message", "")
        return agent.project_time_tracker.get_summary_report(params.get("period", "today"))
    if action_name == "get_next_meeting_countdown":
        return agent.meeting_countdown.get_summary_speech()
    if action_name == "flip_coin":
        return agent.decision_maker.flip_coin().get("message", "")
    if action_name == "pick_decision_option":
        return agent.decision_maker.pick_random_option(params.get("options", [])).get("message", "")
    if action_name == "analyze_decision":
        return agent.decision_maker.analyze_decision(
            params.get("option_a", ""),
            params.get("option_b", ""),
            params.get("context", ""),
            llm_client=agent.llm,
        ).get("message", "")
    if action_name == "convert_unit":
        q = params.get("query", "")
        if q:
            return agent.unit_converter.parse_and_convert(q).get("message", "")
        return agent.unit_converter.convert(
            float(params.get("value", 0)),
            str(params.get("from_unit", "")),
            str(params.get("to_unit", "")),
        ).get("message", "")
    if action_name == "set_persona_mode":
        res = agent.proactive_advisor.set_persona(str(params.get("mode", "centilmen")).lower())
        agent._refresh_system_prompt()
        return res
    if action_name == "get_persona_mode":
        return agent.proactive_advisor.get_persona_status()
    if action_name == "toggle_proactive":
        return agent.proactive_advisor.toggle_proactive(bool(params.get("enabled", True)))
    if action_name == "convene_agent_council":
        import os as _os
        topic = str(params.get("topic", ""))
        bridge = None
        if _os.environ.get("JARVIS_TEST_MODE") != "1":
            try:
                from voice.audio_bridge import audio_bridge
                if getattr(audio_bridge, "tts_enabled", False):
                    bridge = audio_bridge
            except Exception:
                pass
        council_res = agent.agent_council.convene_council(topic, llm_client=agent.llm, audio_bridge=bridge)
        dialogue_txt = council_res.get("formatted_dialogue", "") or council_res.get("spoken_reply", "")
        setattr(agent, "_last_wave7_extra", {
            "skip_tts": bool(bridge is not None),
            "council_reply": dialogue_txt,
            "council_data": council_res,
        })
        return dialogue_txt
    if action_name == "get_daily_debrief":
        return agent.daily_debrief_scorer.get_daily_debrief().get("spoken_reply", "")

    return None


def _exec_vision_web_and_comms(agent: Any, action_name: str, params: Dict[str, Any]) -> Optional[str]:
    """Ekran/kamera/pano vizyonu, GUI otomasyonu, web, haber, e-posta, mesajlaşma, takvim ve çeviri."""
    if action_name == "analyze_screen":
        return agent.vision_clipboard.analyze_screen(params.get("prompt", ""), llm_client=agent.llm)
    if action_name == "analyze_webcam":
        live_sentry_frame = (
            agent.sentry_mode.get_latest_frame_base64() if agent.sentry_mode.is_active() else ""
        )
        return agent.vision_clipboard.analyze_webcam(
            user_prompt=params.get("prompt", ""),
            llm_client=agent.llm,
            frame_base64=params.get("frame_base64", "") or live_sentry_frame,
        )
    if action_name == "analyze_clipboard":
        return agent.vision_clipboard.process_clipboard(
            instruction=params.get("instruction", "Özetle ve açıkla"),
            llm_client=agent.llm,
        )
    if action_name in ["play_or_search_web", "search_web"]:
        return agent.web_research.play_or_search_web(
            query=params.get("query", ""),
            platform=params.get("platform", "google"),
        )
    if action_name == "get_news_briefing":
        return agent.web_research.get_news_briefing(params.get("category", "gündem"))
    if action_name == "research_topic":
        return agent.web_research.research_topic(params.get("topic", ""))

    # Gmail & Takvim & Mesajlaşma & Belge
    if action_name == "read_emails":
        return agent.gmail_agent.read_unread_emails(
            limit=int(params.get("limit", 5)),
            include_read=bool(params.get("include_read", False)),
            sender_filter=str(params.get("sender", "")),
        )
    if action_name == "draft_email":
        return agent.gmail_agent.save_draft(
            params.get("to", "Belirtilmedi"),
            params.get("subject", "Konusuz"),
            params.get("body", ""),
        )
    if action_name in ["send_email", "reply_email"]:
        return agent.gmail_agent.send_email(
            params.get("to", "Belirtilmedi"),
            params.get("subject", "Jarvis Yanıtı"),
            params.get("body", ""),
        )
    if action_name == "send_telegram":
        return agent.messaging_agent.send_telegram_message(params.get("message", ""))
    if action_name == "send_whatsapp":
        return agent.messaging_agent.send_whatsapp_message(
            phone=params.get("phone", ""),
            message=params.get("message", ""),
            recipient=params.get("recipient", ""),
        )
    if action_name == "send_telegram_document":
        return agent.messaging_agent.send_telegram_document(
            str(params.get("file_path", "latest_download")),
            caption=str(params.get("caption", "")),
        )
    if action_name == "send_screen_to_telegram":
        return agent.messaging_agent.send_screenshot_to_telegram(
            agent.vision_clipboard,
            caption=str(params.get("caption", "🖥️ J.A.R.V.I.S. Anlık Masaüstü Ekran Görüntüsü")),
        )
    if action_name == "add_calendar_event":
        return agent.calendar_agent.add_event(
            title=params.get("title", "Toplantı"),
            date_str=params.get("date", "bugün"),
            time_str=params.get("time", "09:00"),
            notes=params.get("notes", ""),
        )
    if action_name == "list_calendar_events":
        return agent.calendar_agent.list_events(params.get("date_filter", "all"))
    if action_name == "delete_calendar_event":
        return agent.calendar_agent.delete_event(params.get("title_or_id", ""))
    if action_name == "summarize_document":
        doc_target = params.get("path") or params.get("document") or ""
        return agent.document_reader.summarize_document(doc_target, llm_client=agent.llm)

    # Çeviri, GUI, El Hareketi & Nesne/PCB Tarayıcı
    if action_name == "translate_text":
        return agent.translator.translate(
            params.get("text", ""),
            params.get("target_lang", "en"),
            llm_client=agent.llm,
        )
    if action_name == "start_live_translation":
        return agent.live_translator.start_live_translation(
            target_lang=str(params.get("target_lang", "tr")),
            translator_tool=agent.translator,
            llm_client=agent.llm,
        ).get("message", "")
    if action_name == "stop_live_translation":
        return agent.live_translator.stop_live_translation().get("message", "")
    if action_name == "gui_click_target":
        return agent.gui_agent.click_target(
            str(params.get("target", "")),
            vision_clipboard=agent.vision_clipboard,
            llm_client=agent.llm,
            double_click=bool(params.get("double_click", False)),
        )
    if action_name == "gui_click_and_type":
        return agent.gui_agent.click_and_type(
            str(params.get("target", "")),
            text_to_type=str(params.get("text", "")),
            vision_clipboard=agent.vision_clipboard,
            llm_client=agent.llm,
        )
    if action_name == "start_vision":
        from tools.vision_controller import vision_controller
        _, msg = vision_controller.start_vision_mode()
        return msg
    if action_name == "stop_vision":
        from tools.vision_controller import vision_controller
        _, msg = vision_controller.stop_vision_mode()
        return msg
    if action_name == "scan_camera_object":
        res = agent.object_pcb_scanner.scan_camera_object(
            mode=str(params.get("mode", "auto")),
            custom_prompt=str(params.get("prompt", "")),
            llm_client=agent.llm,
        )
        return res.get("spoken_reply") or res.get("details", "")

    return None


def _exec_academic_and_security(agent: Any, action_name: str, params: Dict[str, Any]) -> Optional[str]:
    """STEM matematik, sınav koçu/stratejisti, yüz tanıma, nöbetçi modu, donanım ve ağ radarı."""
    # STEM Matematik & Ekran Soru Çözücü
    if action_name == "solve_math":
        res_dict = agent.stem_solver.solve_math_expression(str(params.get("query", "")))
        return res_dict.get("reply", "Matematiksel çözümleme yapılamadı efendim.")
    if action_name == "solve_screen_problem":
        res_dict = agent.stem_solver.solve_screen_problem(
            agent.vision_clipboard, agent.llm, str(params.get("instruction", ""))
        )
        return res_dict.get("reply", "Ekrandaki soru çözümlenemedi efendim.")

    # Sesli Sınav ve Mülakat Koçu
    if action_name == "start_quiz":
        return agent.quiz_coach.start_quiz(
            topic=str(params.get("topic", "Genel Kültür ve Teknoloji")),
            num_questions=int(params.get("num_questions", 3)),
            llm_client=agent.llm,
        )
    if action_name == "evaluate_quiz_answer":
        return agent.quiz_coach.evaluate_answer(str(params.get("answer", "")), llm_client=agent.llm)
    if action_name == "stop_quiz":
        return agent.quiz_coach.stop_quiz()

    # Sınav Geri Sayım & Otomatik Çalışma Stratejisti
    if action_name == "add_exam":
        raw = str(params.get("raw_text", ""))
        title = str(params.get("title", ""))
        date_str = str(params.get("exam_date", ""))
        topics = params.get("topics", "")
        if raw:
            return agent.exam_strategist.add_exams_batch(raw).get("spoken_reply", "")
        if not date_str:
            date_str = "10 gün sonra"
        return agent.exam_strategist.add_exam(
            title=title or "Akademik Sınav", exam_date=date_str, topics=topics
        ).get("spoken_reply", "")
    if action_name == "list_exams":
        return agent.exam_strategist.list_upcoming_exams().get("spoken_reply", "")
    if action_name == "get_study_plan":
        return agent.exam_strategist.generate_daily_study_plan().get("spoken_reply", "")
    if action_name == "complete_exam_topic":
        raw = str(params.get("raw_text", ""))
        title = str(params.get("exam_title", ""))
        topic = str(params.get("topic_name", ""))
        if not topic and raw:
            t = re.sub(
                r"\b(sınav konusunu tamamla|sınav konusunu bitirdim|konuyu tamamla|konuyu bitirdim|tamamlandı)\b",
                "",
                raw,
                flags=re.IGNORECASE,
            )
            topic = t.strip(" :,-") or "Konu"
        return agent.exam_strategist.mark_topic_completed(title or "", topic or "").get("spoken_reply", "")
    if action_name == "delete_exam":
        raw = str(params.get("raw_text", ""))
        title = str(params.get("exam_title", ""))
        if not title and raw:
            t = re.sub(r"\b(sınavı sil|sınav kaydını sil|vizeyi sil|finali sil|sil)\b", "", raw, flags=re.IGNORECASE)
            title = t.strip(" :,-")
        return agent.exam_strategist.remove_exam(title or "").get("spoken_reply", "")

    # Biyometrik Yüz Tanıma & Otomatik Güvenlik Bekçisi
    if action_name == "register_user_face":
        res = agent.face_guard.register_user_face()
        return res.get("message", "") if hasattr(res, "get") else str(res)
    if action_name == "start_face_guard":
        res = agent.face_guard.start_guard(absence_timeout_sec=int(params.get("absence_timeout_sec", 120)))
        return res.get("message", "") if hasattr(res, "get") else str(res)
    if action_name == "stop_face_guard":
        res = agent.face_guard.stop_guard()
        return res.get("message", "") if hasattr(res, "get") else str(res)
    if action_name == "get_face_guard_status":
        st = agent.face_guard.get_status()
        act = "aktif" if st.get("running") else "kapalı"
        reg = "kayıtlı" if st.get("enrolled") else "kayıtlı değil"
        return f"Yüz koruma sistemi {act}, biyometriniz {reg} efendim."

    # Nöbetçi Modu (Hareket Algılama), Donanım Güvenliği & Ağ Radarı
    if action_name == "start_sentry":
        return agent.sentry_mode.start_sentry()
    if action_name == "stop_sentry":
        return agent.sentry_mode.stop_sentry()
    if action_name == "get_sentry_status":
        st = agent.sentry_mode.get_status()
        act_str = "Aktif (Gözetliyor)" if st.get("active") else "Pasif (Kapalı)"
        return (
            f"Nöbetçi Modu: {act_str}. Toplam algılanan hareket: {st.get('trigger_count')}. "
            f"Son tespit: {st.get('last_trigger') or 'Henüz yok'}."
        )
    if action_name == "check_hardware_snooping":
        return agent.snooping_detector.check_hardware_snooping().get("message", "")
    if action_name == "scan_network_radar":
        return agent.network_radar.get_voice_report()
    if action_name == "trust_network_devices":
        return agent.network_radar.trust_all_devices()

    return None


def _exec_wave7_pack(agent: Any, action_name: str, params: Dict[str, Any]) -> Optional[str]:
    """Wave 7 — 10 yeni optimize özellik eylemlerini yürütür."""
    if action_name == "evening_shutdown_routine":
        from tools.automation_and_mail_watchers import run_evening_shutdown_routine
        return run_evening_shutdown_routine(agent)

    if action_name == "check_priority_emails":
        from tools.automation_and_mail_watchers import gmail_priority_watcher
        hits = gmail_priority_watcher.poll_if_due(force=True)
        if not hits:
            st = gmail_priority_watcher.get_status()
            if st["recent_count"] > 0:
                top = st["recent"][0]
                return f"Yeni kritik mail yok efendim. En son önemli mail: {top['sender']} -> {top['subject']}."
            return "Şu anda acil veya öncelikli yeni bir e-posta görünmüyor efendim."
        summary = " | ".join(f"{h['sender']}: {h['subject']}" for h in hits[:3])
        return f"{len(hits)} adet önemli e-posta tespit ettim efendim: {summary}."

    if action_name == "toggle_mail_watcher":
        from tools.automation_and_mail_watchers import gmail_priority_watcher
        st = gmail_priority_watcher.set_enabled(bool(params.get("enabled", True)))
        return "Gmail önemli mail nöbetçisi aktifleştirildi efendim." if st["enabled"] else "Gmail önemli mail nöbetçisi duraklatıldı efendim."

    if action_name == "add_recurring_task":
        from tools.automation_and_mail_watchers import recurring_scheduler
        entry = recurring_scheduler.add_schedule(
            str(params.get("raw_text", "")),
            command=str(params.get("command", "")),
            hour=int(params.get("hour", 9)),
            minute=int(params.get("minute", 0)),
            weekday=params.get("weekday"),
        )
        return f"Tekrarlayan görev kuruldu efendim: {entry['day_label']} saat {entry['time_str']} için '{entry['command']}'."

    if action_name == "list_recurring_tasks":
        from tools.automation_and_mail_watchers import recurring_scheduler
        items = recurring_scheduler.list_schedules()
        if not items:
            return "Henüz tanımlanmış tekrarlayan bir zamanlı göreviniz yok efendim."
        txt = " | ".join(f"{it['day_label']} {it['time_str']} -> {it['command']}" for it in items[:5])
        return f"Kayıtlı {len(items)} tekrarlayan göreviniz var: {txt}."

    if action_name == "remove_recurring_task":
        from tools.automation_and_mail_watchers import recurring_scheduler
        ok = recurring_scheduler.remove_schedule(str(params.get("target", "")))
        return "Belirtilen tekrarlayan görev kaldırıldı efendim." if ok else "Eşleşen bir tekrarlayan görev bulunamadı efendim."

    if action_name == "multi_currency_calc":
        from tools.desktop_utilities import MultiCurrencyCalculator
        res = MultiCurrencyCalculator.evaluate_expression(
            str(params.get("expr", "")),
            finance_manager=getattr(agent, "finance_manager", None),
        )
        return res["reply"] if res else "Çoklu döviz ifadesi hesaplanamadı efendim."

    if action_name == "analyze_contract_risk":
        from tools.intelligence_builders import ContractRiskAnalyzer
        target_txt = str(params.get("text", "")).strip()
        if not target_txt:
            try:
                from tools.vision_and_clipboard import get_clipboard_text
                target_txt = (get_clipboard_text() or "").strip()
            except Exception:
                target_txt = ""
        if not target_txt:
            return "Analiz için metin verin veya sözleşme metnini panoya kopyalayıp tekrar söyleyin efendim."
        rep = ContractRiskAnalyzer.analyze_text(target_txt)
        setattr(agent, "_last_wave7_extra", {"risk_report": rep})
        return rep["summary"]

    if action_name == "create_mind_map":
        from tools.intelligence_builders import MindMapBuilder
        mm = MindMapBuilder.build_mind_map(str(params.get("topic", "Proje")), llm_client=getattr(agent, "llm", None))
        setattr(agent, "_last_wave7_extra", {"mind_map": mm})
        branch_names = ", ".join(b.get("label", "") for b in mm.get("branches", [])[:4])
        return f"'{mm['root']}' konusu için {len(mm['branches'])} ana dallı zihin haritası oluşturuldu ({branch_names})."

    if action_name == "build_decision_matrix":
        from tools.intelligence_builders import DecisionMatrixBuilder
        dm = DecisionMatrixBuilder.build_matrix(
            str(params.get("option_a", "Seçenek A")),
            str(params.get("option_b", "Seçenek B")),
        )
        setattr(agent, "_last_wave7_extra", {"decision_matrix": dm})
        return dm["summary"]

    if action_name == "create_learning_roadmap":
        from tools.intelligence_builders import roadmap_tracker
        rm = roadmap_tracker.create_roadmap(str(params.get("topic", "Yazılım")), weeks=int(params.get("weeks", 4)))
        setattr(agent, "_last_wave7_extra", {"roadmap": rm})
        return f"'{rm['topic']}' için {rm['weeks']} haftalık öğrenme yol haritası oluşturuldu ve panele eklendi efendim."

    if action_name == "complete_roadmap_step":
        from tools.intelligence_builders import roadmap_tracker
        rm = roadmap_tracker.complete_week(str(params.get("topic", "")), week_num=int(params.get("week", 1)))
        if not rm:
            return "Güncellenecek aktif bir öğrenme yol haritası bulunamadı efendim."
        setattr(agent, "_last_wave7_extra", {"roadmap": rm})
        return f"'{rm['topic']}' yol haritasında ilerleme %{rm['progress_pct']} olarak güncellendi efendim."

    if action_name == "list_learning_roadmaps":
        from tools.intelligence_builders import roadmap_tracker
        items = roadmap_tracker.list_roadmaps()
        if not items:
            return "Henüz kayıtlı bir öğrenme yol haritanız bulunmuyor efendim."
        top = items[0]
        setattr(agent, "_last_wave7_extra", {"roadmap": top})
        return f"Toplam {len(items)} yol haritanız var. Güncel: {top['topic']} (%{top['progress_pct']} tamamlandı)."

    if action_name == "translate_selection_bubble":
        from tools.desktop_utilities import selection_translator
        res = selection_translator.translate_clipboard_or_selection(
            getattr(agent, "translator", None),
            target_lang=str(params.get("target_lang", "tr")),
        )
        return res["message"]

    if action_name == "update_studio_tuning":
        from tools.desktop_utilities import voice_persona_studio
        cur = voice_persona_studio.get_settings()
        upd: Dict[str, Any] = {}
        if "user_title" in params:
            upd["user_title"] = params["user_title"]
        if "bass_delta" in params:
            upd["bass_boost_db"] = float(cur.get("bass_boost_db", 0.0)) + float(params["bass_delta"])
        if "mic_delta" in params:
            upd["mic_sensitivity"] = float(cur.get("mic_sensitivity", 1.0)) + float(params["mic_delta"])
        new_st = voice_persona_studio.update_settings(upd)
        return f"Stüdyo ayarları güncellendi (Hitap: {new_st['user_title']}, Bas: {new_st['bass_boost_db']} dB, Mikrofon: x{new_st['mic_sensitivity']})."

    return None


def _exec_wave8_pack(agent: Any, action_name: str, params: Dict[str, Any]) -> Optional[str]:
    """Wave 8 (#3, #5, #6, #7, #8, #9) özelliklerinin eylem dağıtıcısı."""
    if action_name == "start_meeting_scribe":
        from tools.meeting_scribe import meeting_scribe
        from voice.audio_bridge import audio_bridge
        st = meeting_scribe.start_session(
            title=str(params.get("title", "Ders / Toplantı")),
            source=str(params.get("source", "auto")),
            audio_bridge=audio_bridge,
        )
        return f"'{st['title']}' oturumu kaydedilip yazıya dökülmeye başlandı efendim. Bitirmek istediğinizde 'toplantıyı özetle' diyebilirsiniz."

    if action_name == "stop_meeting_scribe":
        from tools.meeting_scribe import meeting_scribe
        res = meeting_scribe.stop_and_summarize(
            llm_client=getattr(agent, "llm", None),
            reminder_manager=getattr(agent, "reminder_manager", None),
            scratchpad_manager=getattr(agent, "scratchpad_manager", None),
        )
        setattr(agent, "_last_wave7_extra", {"meeting_summary": res})
        actions_cnt = len(res.get("action_items", []))
        extra_note = f" {actions_cnt} görev notlara eklendi." if actions_cnt else ""
        return f"{res.get('summary', 'Oturum özetlendi.')}{extra_note}"

    if action_name == "list_meeting_notes":
        from tools.meeting_scribe import meeting_scribe
        items = meeting_scribe.list_sessions(limit=5)
        if not items:
            return "Henüz kaydedilmiş bir ders veya toplantı özeti bulunmuyor efendim."
        txt = " | ".join(f"{it['title']} ({it['date']}, {it['segment_count']} parça)" for it in items[:4])
        return f"Son ders ve toplantı kayıtlarınız efendim: {txt}."

    if action_name == "toggle_barge_in":
        from voice.audio_bridge import audio_bridge
        en = bool(params.get("enabled", not audio_bridge.barge_in_enabled))
        audio_bridge.barge_in_enabled = en
        return f"Konuşurken söz kesme (Barge-In) özelliği {'etkinleştirildi' if en else 'kapatıldı'} efendim."

    if action_name == "toggle_voice_security":
        from tools.voice_security import voice_security_guard
        en = bool(params.get("enabled", not voice_security_guard.is_enabled()))
        voice_security_guard.set_enabled(en)
        return (
            "Sesli ve parolalı kimlik kilidi aktif edildi efendim. Hassas işlemlerde güvenlik parolanız istenecektir."
            if en
            else "Sesli ve parolalı kimlik kilidi devre dışı bırakıldı efendim."
        )

    if action_name == "set_security_passphrase":
        from tools.voice_security import voice_security_guard
        phrase = str(params.get("passphrase", "")).strip()
        if not phrase:
            return "Geçerli bir güvenlik parolası belirtmelisiniz efendim."
        voice_security_guard.set_passphrase(phrase)
        return "Güvenlik kilidi parolanız güncellendi efendim."

    if action_name == "get_voice_security_status":
        from tools.voice_security import voice_security_guard
        st = voice_security_guard.get_status()
        durum = "AÇIK" if st.get("enabled") else "KAPALI"
        vp = "Kayıtlı" if st.get("has_voiceprint") else "Kayıtsız"
        return f"Kimlik kilidi durumu: {durum}. Ses izi: {vp}. Korunan eylem sayısı: {len(st.get('protected_actions', []))}."

    if action_name == "activate_workspace_profile":
        from tools.workspace_orchestrator import workspace_orchestrator
        res = workspace_orchestrator.activate_profile(str(params.get("profile", "")), agent=agent)
        if res.get("profile"):
            setattr(agent, "_last_wave7_extra", {"workspace_profile": res["profile"]})
        return res.get("message", "Çalışma alanı profili uygulandı efendim.")

    if action_name == "list_workspace_profiles":
        from tools.workspace_orchestrator import workspace_orchestrator
        profs = workspace_orchestrator.list_profiles()
        names = ", ".join(p.get("label", p.get("key", "")) for p in profs)
        return f"Kullanılabilir çalışma alanı profilleri: {names}."

    if action_name == "send_telegram_control_panel":
        return agent.messaging_agent.send_telegram_control_panel()

    if action_name == "get_screen_time_report":
        from tools.screen_time_tracker import screen_time_tracker
        rep = screen_time_tracker.get_daily_summary()
        setattr(agent, "_last_wave7_extra", {"screen_time_report": rep})
        return rep.get("spoken_reply") or rep.get("formatted_summary", "Ekran süresi verisi alınamadı.")

    if action_name == "add_web_watch":
        from tools.web_price_watcher import web_price_watcher
        entry = web_price_watcher.add_watch(
            url=str(params.get("url", "")),
            label=str(params.get("label", "")),
            target_price=params.get("target_price"),
            keyword=str(params.get("keyword", "")),
        )
        setattr(agent, "_last_wave7_extra", {"web_watches": web_price_watcher.list_watches()})
        target_info = f" (Hedef fiyat: {entry['target_price']})" if entry.get("target_price") is not None else ""
        return f"Web/Fiyat takibi başlatıldı efendim: {entry['label']}{target_info}."

    if action_name == "list_web_watches":
        from tools.web_price_watcher import web_price_watcher
        items = web_price_watcher.list_watches()
        setattr(agent, "_last_wave7_extra", {"web_watches": items})
        if not items:
            return "Henüz kayıtlı bir fiyat veya web sayfası takibiniz yok efendim."
        txt = " | ".join(f"{it['label']} ({it['mode']})" for it in items[:5])
        return f"Toplam {len(items)} aktif web/fiyat takibiniz var: {txt}."

    if action_name == "remove_web_watch":
        from tools.web_price_watcher import web_price_watcher
        ok = web_price_watcher.remove_watch(str(params.get("target", "")))
        setattr(agent, "_last_wave7_extra", {"web_watches": web_price_watcher.list_watches()})
        return "Belirtilen web/fiyat takibi kaldırıldı efendim." if ok else "Eşleşen web takibi bulunamadı efendim."

    if action_name == "check_web_watches":
        from tools.web_price_watcher import web_price_watcher
        hits = web_price_watcher.poll_if_due(force=True, messaging_agent=getattr(agent, "messaging_agent", None))
        items = web_price_watcher.list_watches()
        setattr(agent, "_last_wave7_extra", {"web_watches": items})
        if not items:
            return "Kontrol edilecek kayıtlı web veya fiyat takibiniz bulunmuyor efendim."
        if not hits:
            return f"{len(items)} takip adresi kontrol edildi, henüz hedef fiyat veya değişiklik tetiklenmedi efendim."
        txt = "; ".join(f"{h.get('label')}: {h.get('trigger_reason')}" for h in hits[:3])
        return f"{len(hits)} takipte değişiklik tespit edildi efendim: {txt}."

    return None


_DOMAIN_EXECUTORS: Tuple[Callable[[Any, str, Dict[str, Any]], Optional[str]], ...] = (
    _exec_wave7_pack,
    _exec_wave8_pack,
    _exec_system_and_media,
    _exec_finance_and_budget,
    _exec_productivity_and_memory,
    _exec_vision_web_and_comms,
    _exec_academic_and_security,
)


def dispatch_action(agent: Any, action_name: str, params: Dict[str, Any]) -> str:
    """Verilen eylemi ilgili etki alanı yürütücüsüne yönlendirir."""
    try:
        for executor in _DOMAIN_EXECUTORS:
            result = executor(agent, action_name, params)
            if result is not None:
                return result
        return f"{action_name} komutu kayda alındı."
    except Exception as e:
        logger.error({"action": action_name, "error": str(e)}, "Action execution failed")
        return f"Eylem çalıştırılırken hata oluştu: {str(e)}"
