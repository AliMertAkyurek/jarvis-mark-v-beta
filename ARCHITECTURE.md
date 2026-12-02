# J.A.R.V.I.S. Sistem Mimarisi (Mark VII / v5.x — Wave 7 Güncel)

Bu belge, **J.A.R.V.I.S.** (Just A Rather Very Intelligent System) masaüstü yapay zeka asistanının güncel yazılım mimarisini, katmanlar arası veri akışını, güvenlik modelini, ses/DSP ve arka plan iş parçacıklarını (threads), REST API envanterini, kalıcı veri yapılarını ve yapılan mimari optimizasyonları tanımlar.

---

## 1. Genel Mimari Özet

J.A.R.V.I.S.; **Windows masaüstü (PyWebView Mark VII HUD + Always-on-Top Mini Widget)**, **çift kuyruklu ve kesintisiz (gapless) ses boru hattı (Faster-Whisper STT + Pocket-TTS / Piper / Edge-TTS + Adaptif Hız/WSOLA + Sinematik DSP)** ve **hibrit karar motorunu (10 Aşamalı 0 ms Kural Yönlendirici + %100 Bulut LLM)** tek bir süreç içinde birleştiren modüler Python mimarisine sahiptir.

Temel tasarım ilkeleri:
- **0 ms Hızlı Yol (Fast Path) & Dallandırılmış Komutlar:** Sık kullanılan sesli/metin komutları Bulut LLM'e gitmeden `core/intent_router.py` üzerindeki 10 aşamalı yönlendirici ile anında çözülür (`"günü kapat"` / `"günün kapanışı"` / `"mesaiyi bitir"`, `"rahatsız etme"` otomatik DND, doğal Türkçe Gmail/finans/zamanlayıcı ifadeleri dahil).
- **Kod Düzeyinde Güvenlik Duvarı (Guardrails):** Her eylem yürütülmeden önce `core/guardrails.py` ve `config/policy.yaml` kurallarından geçer (`ALLOWED`, `CONFIRM_REQUIRED`, `FORBIDDEN`) ve denetim günlüğüne (`logs/audit.log`) yazılır.
- **Tembel Yükleme (Lazy Loading) & Önbellekli Başlangıç:** Ağır bilimsel bağımlılıklar (`sympy`, `matplotlib`) ve ağ/borsa/RSS sorguları uygulama açılışını bloklamaz; gerektiğinde veya arka planda yüklenir.
- **Bağlama Duyarlı Konuşma & Bildirim Yönetimi:** `AdaptiveSpeechController` komut bağlamı ve saate göre konuşma hızı/uzunluğunu ayarlar; `full_read=True` gerektiren ekran/doküman/mail analizleri kısaltılmadan tam okunur; `NotificationCenter` + `AlertBus` tüm proaktif uyarıları DND kurallarına göre HUD bildirim çekmecesinde toplar.
- **Merkezi Win32/UIA Otomasyonu:** Pencere odaklama, ekran yakalama öncesi HUD küçültme/geri getirme, tuş enjeksiyonu, UTF-16 pano yapıştırma ve UI Automation işlemleri `tools/win_automation.py` ile `tools/window_manager.py` modüllerinde tekilleştirilmiştir.

---

## 2. Sistem Bileşen Mimarisi

```mermaid
flowchart TD
    User(["Kullanici - Ses ve HUD"]) --> PyWebView["PyWebView Masaustu Penceresi - desktop_app.py"]
    User --> Mic["Mikrofon - sounddevice 16kHz"]
    CLI["CLI Modu - main.py --cli"] --> Agent["JarvisAgent - core/agent.py"]

    PyWebView -->|"HTTP GET/POST :8765 (45 API)"| Server["JarvisHUDHandler - server.py"]
    PyWebView -->|"Sistem Tepsisi"| Tray["TrayManager - tools/tray_manager.py"]
    Server --> Agent
    Server --> Bridge["MarkVIIAudioBridge - voice/audio_bridge.py"]
    Server --> Notif["NotificationCenter + AlertBus"]

    Mic -->|"VAD + Preroll + STT Queue"| Bridge
    Bridge -->|"Faster-Whisper Transkript"| Agent
    Bridge -->|"Adaptif Hiz + Gapless TTS + DSP"| Speaker(["Hoparlor"])

    Agent --> Router["10 Asamali Fast Intent Router - core/intent_router.py"]
    Agent -->|"Eslesmezse / Sohbet"| LLM["CloudLLMClient - core/llm.py"]
    Router --> Guard["Guardrails + policy.yaml - core/guardrails.py"]
    LLM --> Guard

    Guard -->|"ALLOWED / Onayli"| Disp["6 Etki Alanli Action Dispatcher - core/action_dispatcher.py"]
    Disp --> Tools["66 Uzman Modul - tools/*.py"]
    Tools --> Notif
    Tools --> WinAuto["Win32, UIA ve WindowManager"]
    Tools --> Data[("data/*.json + face_model.xml + logs/audit.log")]
```

---

## 3. Sesli ve Metin Komut Yaşam Döngüsü

```mermaid
sequenceDiagram
    participant U as Kullanici
    participant AB as AudioBridge / STT
    participant AG as JarvisAgent
    participant IR as IntentRouter
    participant LLM as CloudLLMClient
    participant GR as Guardrails
    participant AD as ActionDispatcher
    participant AS as AdaptiveSpeech + TTS/DSP

    U->>AB: "Hey Jarvis, ekranima bak" / "gunun kapanisini yap"
    AB->>AB: Wake-word / VAD + Faster-Whisper (_stt_queue)
    AB->>AG: process_input(text) / process_input_stream(text)
    AG->>IR: detect_fast_intent(text)
    alt 0 ms Kural Eslesmesi Var
        IR-->>AG: action + params + device_log
    else Kural Eslesmesi Yok
        AG->>LLM: chat(history, format_json=True)
        LLM-->>AG: JSON karar (action, params, reply)
    end
    AG->>GR: evaluate(action, params)
    alt FORBIDDEN
        GR-->>AG: Engellendi + logs/audit.log
    else CONFIRM_REQUIRED
        GR-->>AG: pending_action kaydedilir, onay beklenir
    else ALLOWED
        AG->>AD: dispatch_action(agent, action, params)
        AD-->>AG: Yurutme sonucu + full_read / zengin HUD karti
    end
    AG-->>AB: Cevap + full_read + HUD/Notification guncellemesi
    AB->>AS: speak_text(reply, full_read, is_proactive)
    AS-->>U: Gapless ses cikisi (Pocket-TTS / Piper / Edge-TTS + WSOLA + DSP)
```

---

## 4. Katman ve Modül Envanteri

### 4.1. Giriş Noktaları (Kök Dizin)
| Dosya | Satır | Sorumluluk |
| :--- | ---: | :--- |
| [main.py](main.py) | 96 | Ana başlatıcı. Varsayılan olarak `desktop_app.main()` açar; `--cli` ile terminal modunu, `--legacy-web` ile tarayıcı HUD sunucusunu başlatır. |
| [desktop_app.py](desktop_app.py) | 184 | PyWebView yerel masaüstü penceresini (`pywebview`), Windows EcoQoS kapatmayı, `ABOVE_NORMAL_PRIORITY_CLASS` önceliğini, tek-örnek (single-instance) odaklamayı ve kapanışta tepsiye gizlenmeyi yönetir. |
| [server.py](server.py) | 1462 | `ThreadingHTTPServer` (port `8765`) üzerinden HUD HTML sunumu (`/`) ve **45 REST API** uç noktasını sunar (`/api/hud_sync`, `/api/command`, `/api/chat_stream`, `/api/settings`, `/api/notifications`, `/api/adaptive_speech`, `/api/studio`, `/api/roadmaps`, `/api/selection_translate`, `/api/rules`, `/api/timers`, `/api/circadian`, `/api/ticker`, `/api/media_control`, `/api/finance/*`, `/api/exam/*`, `/api/face_guard/*`, `/api/window_control` vb.). |

### 4.2. Çekirdek Katman (`core/`)
| Dosya | Satır | Sorumluluk |
| :--- | ---: | :--- |
| [core/agent.py](core/agent.py) | 1174 | Ana orkestratör (`JarvisAgent`). Sistem istemi (`BASE_SYSTEM_PROMPT`), konuşma geçmişi, onay (`pending_action`) / slot doldurma (`pending_slot`), `is_full_read` bayrağı (`analyze_screen`, `analyze_webcam`, `analyze_clipboard`, `summarize_document`, `read_emails`), adaptif cümle sınırı ve senkron/akışlı (`process_input`, `process_input_stream`) döngüyü yönetir. |
| [core/intent_router.py](core/intent_router.py) | 1353 | **10 aşamalı** 0 ms hızlı niyet yönlendirici (`detect_fast_intent`): `_detect_priority_and_v5`, `_detect_alerts_anaphora_and_slots`, `_detect_shortcuts_themes_pomodoro_macros`, `_detect_system_media_vision_web`, `_detect_finance_research_and_comms`, `_detect_workspace_vision_and_budget`, `_detect_utilities_and_academic`, `_detect_greetings`, `_detect_custom_rules_and_coaching`, `_detect_wave7_pack`. |
| [core/action_dispatcher.py](core/action_dispatcher.py) | 937 | **6 etki alanı** yürütücüsü (`_exec_system_and_media`, `_exec_finance_and_budget`, `_exec_productivity_and_memory`, `_exec_vision_web_and_comms`, `_exec_academic_and_security`, `_exec_wave7_pack`) ile merkezi eylem dağıtıcı. |
| [core/guardrails.py](core/guardrails.py) | 123 | `config/policy.yaml` kurallarını uygulayan güvenlik katmanı; dizin/uygulama beyaz listeleri ve `logs/audit.log` denetim kaydı. |
| [core/llm.py](core/llm.py) | 407 | Google Gemini (`gemini-3-flash-preview` / `gemini-3.1-flash-lite` / `gemini-3.1-pro-preview`) ve OpenAI/Groq uyumlu %100 bulut LLM istemcisi (`CloudLLMClient`), SSE streaming, görsel analiz (`analyze_image`) ve fallback model zinciri. |
| [core/logger.py](core/logger.py) | 65 | Düşük kardinaliteli yapılandırılmış JSON/metin loglama (`logs/jarvis.log`). |

### 4.3. Ses ve DSP Katmanı (`voice/`)
| Dosya | Satır | Sorumluluk |
| :--- | ---: | :--- |
| [voice/audio_bridge.py](voice/audio_bridge.py) | 937 | `sounddevice` 16 kHz yakalama, `VoiceAndPersonaStudio` mikrofon hassasiyet çarpanı, dinamik gürültü kalibrasyonu, 384 ms preroll, bloke etmeyen `_stt_queue` + `Faster-Whisper` Türkçe uyandırma, çift kuyruklu TTS/PCM boru hattı (`text_sentence_queue` -> `pcm_playback_queue`), tek açık `sd.OutputStream` ile kesintisiz (gapless) akış, `full_read` ve `is_proactive` (DND bastırma) desteği. |
| [voice/tts.py](voice/tts.py) | 1097 | Sıralı konuşma sentezi (`Pocket-TTS`, yerel `Piper`, `Edge-TTS`), `AdaptiveSpeechController` + WSOLA hız ölçekleme (`[0.84, 1.24]`), `summarize_for_speech(..., full_read=True)` ile tam okuma modu, `enforce_jarvis_plain_text` ve Türkçe saat/kısaltma/markdown temizliği. |
| [voice/dsp_chain.py](voice/dsp_chain.py) | 271 | 3 Marvel karakterine özel sinematik DSP zinciri (120 Hz highpass, vokal boost, kompresör) ve `VoiceAndPersonaStudio` bas/tiz dB ofseti destekli önbellekli filtreleme. |
| [voice/voice_cloner.py](voice/voice_cloner.py) | 141 | XTTS / RVC ses profili ve klonlama yardımcıları (bağımlılık yoksa zarif yedek hat). |

### 4.4. Uzman Araç Modülleri (`tools/` — 66 Modül)
Uzman araçlar tek sorumluluk (SOLID) esasına göre 6 grupta düzenlenmiştir:

- **Sistem, Pencere, Medya & Otomasyon:**
  `system_control.py` (ses, parlaklık, Spotify masaüstü oynatma, güç, ağ testi), `win_automation.py` (Win32 `SendInput`, odaklama, UTF-16LE pano, `.NET UIAutomationClient`), `window_manager.py` (tam ekran HUD, `find_hud_hwnd` ve `SPI_GETWORKAREA` ile görev çubuğu hariç sağ-alt `410x124` Always-on-Top Mini Widget), `tray_manager.py`, `startup_manager.py`, `multi_monitor_manager.py`, `app_volume_mixer.py`, `hardware_monitor.py`, `gui_automation_agent.py`, `media_inspector.py` (canlı medya bilgisi/kontrolü), `circadian_manager.py` (gün saatine göre parlaklık/tema döngüsü), `rule_chainer.py` (özel sesli IFTTT senaryo zincirleyici), `automation_and_mail_watchers.py` (`GmailPriorityWatcher`, `RecurringScheduler`, dallandırılmış `run_evening_shutdown_routine`).
- **Finans, Döviz & Bütçe:**
  `finance_manager.py` (1650 satır — BtcTurk API, global/döviz/altın-gümüş kurları, maliyet bazlı kâr/zarar portföy ikizi, RSI-14/SMA-20 analiz, DCA simülatörü, fiyat alarmları, arka plan önbellekleme), `expense_tracker.py` (gelir/gider doğal dil takibi), `desktop_utilities.py` (`MultiCurrencyCalculator`, `SelectionTranslatorBubble`, `VoiceAndPersonaStudio`).
- **Görüş, Kamera & Güvenlik:**
  `vision_and_clipboard.py` (HUD penceresini `find_hud_hwnd` ile otomatik alta alıp gerçek arka pencereyi yakalayan `image/jpeg` Gemini Vision ekran analizi, çift önek koruması, webcam & pano analizi), `face_guard.py` (OpenCV LBPH yüz tanıma bekçisi), `sentry_mode.py` (hareket algılama), `camera_manager.py`, `object_pcb_scanner.py` (nesne, QR/barkod ve PCB tarayıcı), `hand_tracker.py` / `gesture_classifier.py` / `gesture_actions.py` / `vision_controller.py` / `vision_overlay.py` / `cursor_manager.py` (el hareketi kontrolü), `network_radar.py`, `snooping_detector.py`.
- **Akademik, Analiz & STEM:**
  `stem_solver.py` (tembel `sympy` yüklemeli sembolik çözücü + 2B/3B grafik verisi + ekran soru çözümü), `exam_strategist.py`, `quiz_coach.py`, `pronunciation_coach.py` (telaffuz ve konuşma koçu), `intelligence_builders.py` (`ContractRiskAnalyzer` sözleşme risk tarayıcı, `MindMapBuilder` zihin haritası, `DecisionMatrixBuilder` karar matrisi, `LearningRoadmapTracker` haftalık öğrenme yol haritası).
- **Verimlilik, Bildirim, Hafıza & İletişim:**
  `notification_center.py` (merkezi bildirim çekmecesi + `"rahatsız etme"` otomatik DND zamanlayıcısı), `adaptive_speech.py` (`Gece Sakin` `0.88x`, `Dengeli` `1.0x`, `Hızlı & Öz` `1.18x`, `Detaylı Analiz` `max_sentences: 4`), `gmail_agent.py` (`BODY.PEEK[]` ile okundu durumunu bozmadan IMAP okuma, HTML temizleme, gönderen filtresi ve canlı kimlik doğrulama), `messaging_agent.py` (WhatsApp Desktop & Telegram köprüsü), `calendar_agent.py`, `multi_timer.py` (çoklu paralel sayaçlar), `rss_ticker.py` (HUD canlı RSS haber akışı), `memory_manager.py`, `reminder_manager.py`, `pomodoro_coach.py`, `focus_blocker.py`, `journal_manager.py`, `habit_tracker.py`, `scratchpad_manager.py`, `project_time_tracker.py`, `meeting_countdown.py`, `proactive_advisor.py` (kişilik/hitap uyarlama + `max_sentences` desteği), `agent_council.py` (J.A.R.V.I.S. + F.R.I.D.A.Y. + ULTRON çoklu ajan konseyi), `daily_debrief_scorer.py`, `customization_manager.py`, `macro_runner.py`, `document_reader.py`, `folder_organizer.py`, `web_research_agent.py`, `translator.py`, `live_audio_translator.py`, `unit_converter.py`, `decision_maker.py`, `git_assistant.py`.
- **Ortak Altyapı & Paketleme:**
  `json_store.py` (atomik JSON okuma/yazma + test izolasyonu), `alert_bus.py` (arka plan uyarılarını `NotificationCenter`, HUD ve TTS'e ileten olay veriyolu), `build_exe.py` (PyInstaller `Jarvis.exe` derleyicisi).

### 4.5. Arayüz Katmanı (`ui/`)
- [ui/index.html](ui/index.html) (4366 satır):
  - **Taşmasız 3 Kolonlu Mark VII HUD:** Sol sütun (`min-h-0 lg:h-full lg:overflow-hidden`) içinde cihaz değişiklikleri, 4 sekmeli iç kaydırmalı Komut ve Uzman Ajan Merkezi (`GÜNLÜK`, `AKADEMİK`, `SİSTEM`, `FİNANS`) ve Hızlı Karalama/Notlar; orta sütunda 3 modlu 3D Holografik Reaktör + VAD/DSP ekolayzer + canlı CPU/RAM/GPU göstergeleri; sağ sütunda iletişim konsolu (`addMessage` kısa komutlarda `3500` ms, uzun sistem/ekran yanıtlarında `15000` ms yinelenme korumalı) ve zengin analiz kartları (`renderWave7RichCard`).
  - **Üst Bar & Kontroller:** Genişletilmiş `pywebview-drag-region cursor-move` sürükleme alanı, ortalı `ONLINE // GEMINI CL` kapsülü, Pomodoro rozeti, solmayan `#hudAdaptiveSpeechBadge` rozeti, `#btnDndToggle` (Rahatsız Etme), okunmamış sayaçlı `#notificationDrawer` bildirim çekmecesi.
  - **4 Sekmeli Ayarlar Modalı (`#settingsModal`):** `Yapay Zeka & Görünüm`, `Ses & Dinleme` (Ses & Kişilik Stüdyosu bas/tiz/hassasiyet/hitap kontrolleri), `Bağlantılar & Finans` (Gmail IMAP, BtcTurk, Telegram) ve `Otomasyon & Sistem`.
  - **Ek HUD Bileşenleri:** `#selectionTranslateBubble` (`Ctrl+Shift+T` anlık çeviri balonu), `#rulesModal` (özel IFTTT sesli kurallar), `#hudNewsTickerBar` (RSS kayan şerit), `#miniWidgetContainer` (sade holografik Ark Reaktörlü sağ-alt Mini Widget) ve 3 Marvel ses karakteriyle senkronize tema desteği.
  - **Mimari Not:** HTML/CSS/JS tek dosyada tutulmaktadır; bunun nedeni `pywebview` başlangıcında ekstra HTTP statik dosya isteğini sıfırlamak ve HUD bütünlüğünü doğrulayan birim testlerinin doğrudan `ui/index.html` kaynağını denetlemesidir.

---

## 5. Yapılandırma ve Güvenlik Modeli

| Dosya | Rol |
| :--- | :--- |
| [config/policy.yaml](config/policy.yaml) | `allowed_directories`, `allowed_applications` ve `actions` (`allowed`, `confirm_required`, `forbidden`) listelerini tutar (`enable_dnd`, `disable_dnd`, `evening_shutdown`, `contract_risk`, `mind_map`, `decision_matrix`, `learning_roadmap`, `currency_calc`, `selection_translate`, `studio_tune`, `recurring_schedule`, `gmail_watcher_toggle` dahil). |
| [config/settings.yaml](config/settings.yaml) | Asistan (`persona_mode`, `wake_word_enabled`, `proactive_enabled`, `auto_morning_briefing`), bulut model (`model_name`), UI (`theme`), finans (`alert_threshold_pct`) ve ses (`tts_enabled`, `dsp_mode`, `voice_name`) ayarlarını saklar. |
| `.env` | `GEMINI_API_KEY`, `GMAIL_ADDRESS`, `GMAIL_APP_PASSWORD`, `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID` ve BtcTurk API anahtarlarını saklar. |

---

## 6. Kalıcı Veri Katmanı (`data/` ve `logs/`)

Veriler harici veritabanı sunucusu olmadan taşınabilir JSON dosyalarında (`tools/json_store.py`) saklanır ve `JARVIS_TEST_MODE=1` durumunda kullanıcı verileri korunur:
- **Finans & Portföy:** `kullanici_varliklari.json`, `btcturk_demo_portfolio.json`, `price_alerts.json`, `expenses.json`, `tickers_cache.json`, `global_tickers_cache.json`, `metals_cache.json`
- **Kişisel Hafıza, Ajanda & Öğrenme:** `memory.json`, `calendar_events.json`, `reminders.json`, `journal_notes.json`, `habits.json`, `scratchpad.json`, `time_tracker.json`, `pomodoro.json`, `exams_schedule.json`, `daily_scores_history.json`, `mind_maps.json`, `learning_roadmaps.json`
- **Otomasyon, Özelleştirme & Güvenlik:** `custom_shortcuts.json`, `ifttt_rules.json`, `recurring_schedules.json`, `circadian_state.json`, `studio_tuning.json`, `focus_blocker.json`, `face_guard_config.json`, `user_face_profile.json`, `user_face_reference.jpg`, `face_model.xml`, `known_network_devices.json`, `notifications_log.json`, `email_drafts.json`
- **Denetim & Günlük:** `logs/audit.log` (Guardrails engelleme/onay kayıtları) ve `logs/jarvis.log`.

---

## 7. Eşzamanlılık ve Arka Plan İş Parçacıkları (Threading)

`server.py`, `desktop_app.py`, `voice/audio_bridge.py` ve araç katmanı birbirini kilitlemeden çalışmak için daemon iş parçacıkları kullanır:
1. **`MarkVIIMicThread` (`voice/audio_bridge.py`):** Mikrofon çerçevelerini hafif RMS eşiğiyle süzer; konuşma tamamlandığında segmenti `_stt_queue` kuyruğuna atar (Whisper çıkarımını beklemez).
2. **`MarkVIISttWorker` & `MarkVIICommandDispatch` (`voice/audio_bridge.py`):** `_stt_queue` segmentlerini metne çevirir, wake-word / devamlı dinleme kontrolü yapar ve komutu arayüzü kilitlemeden `JarvisAgent`'a iletir.
3. **`MarkVIISynthesisThread` & `MarkVIIPlaybackThread` (`voice/audio_bridge.py`):** `text_sentence_queue` -> `pcm_playback_queue` çift kuyruklu boru hattıyla cümleleri paralel sentezler ve aynı örneklem hızındaki ardışık parçaları tek açık `sd.OutputStream` üzerinden kesintisiz (gapless) çalar; mikrofon yankısını engellemek için `is_speaking()` kilidini yönetir.
4. **Sunucu İşçileri (`server.py`):** `MarkVIIAsyncCmd` (asenkron HUD komut yürütme), `PickSendFile` (Telegram dosya seçici) ve `/api/hud_sync` içindeki düşük maliyetli durum senkronizasyonu (`rss_ticker`, `notification_center`, `adaptive_speech`, `recurring_scheduler.tick_due`, `selection_translator`, `voice_persona_studio`).
5. **Proaktif & Gözlemci Döngüleri:** `FinanceManager.refresh_market_data_async()`, `GmailPriorityWatcher` (150 sn `BODY.PEEK[]`), `FaceGuard`, `SentryMode`, `FocusBlocker`, `ProactiveAdvisor`, `ReminderManager`, `PomodoroCoach`, `MultiTimerManager` ve `TrayManager` olayları `tools/alert_bus.py` üzerinden HUD + bildirim çekmecesine iletir.
6. **Windows Güç Önceliği:** `desktop_app.py`, arka plan uyanıklığının ("Hey Jarvis") Windows 11 Efficiency Mode tarafından kısılmaması için EcoQoS bayrağını kapatır ve `ABOVE_NORMAL_PRIORITY_CLASS` önceliğini atar.

---

## 8. Yapılan Mimari Sadeleştirme ve İyileştirmeler

1. **`core/agent.py` Modülerleştirme (`3302` -> `1174` satır):**
   - Eylem dağıtımı [core/action_dispatcher.py](core/action_dispatcher.py) içinde 6 etki alanı fonksiyonuna bölündü.
   - Hızlı niyet yakalama [core/intent_router.py](core/intent_router.py) içinde öncelik sırasını koruyan 10 aşamalı yönlendirici hattına taşındı.
   - `process_input` ve `process_input_stream` arasındaki ortak yürütme mantığı `_finalize_action_decision` ve `_record_none_reply` yardımcılarına tekilleştirildi.
2. **Tembel Yükleme & Merkezi Win32 Otomasyon:**
   - `tools/stem_solver.py` içindeki `sympy` tembel yükleyiciye (`_ensure_sympy()`) alındı (soğuk `import core.agent` %38.5 hızlandı).
   - `tools/gui_automation_agent.py` ve `tools/vision_and_clipboard.py` pencere/pano işlemlerinde `tools/win_automation.py` ve `tools/window_manager.py` (`find_hud_hwnd`, `minimize`, `show_and_focus`) ortak katmanını kullanır.
3. **Kesintisiz Ses Akışı, Adaptif Konuşma & Tam Okuma Hattı:**
   - Virgülden gereksiz cümle bölme ve her cümlede ses aygıtı aç/kapa gecikmesi kaldırılarak tek akışlı gapless oynatmaya geçildi.
   - `AdaptiveSpeechController` + WSOLA hız kontrolü (`[0.84, 1.24]`) ve `full_read=True` görsel/özet okuma hattı uçtan uca bağlandı.
4. **Modüler Ayarlar, Bildirim Çekmecesi & Wave 6–7 Genişlemesi:**
   - Ayarlar penceresi 4 sekmeye bölündü; Gmail IMAP canlı doğrulama + `BODY.PEEK[]` okuma, otomatik `"rahatsız etme"` (DND) bildirim çekmecesi, Ses & Kişilik Stüdyosu, IFTTT kural zincirleyici, tekrarlayan zamanlayıcı, sözleşme risk/zihin haritası/karar matrisi/öğrenme yol haritası ve anlık çeviri balonu eklendi.

---

## 9. Test Güvencesi (`tests/` — 23 Test Modülü)

Tüm çekirdek, güvenlik, ses/DSP, finans, görüş, Gmail, HUD ve Wave 6–7 özellikleri `tests/` dizinindeki **23 test dosyası** ile doğrulanır (`test_wave7_features.py`, `test_wave6_features.py`, `test_features_21_24.py`, `test_gmail_and_settings.py`, `test_mark_vii_hud.py`, `test_jarvis_improvements.py`, `test_jarvis_voice_and_dsp.py`, `test_speech_formatting.py`, `test_speech_and_persistence.py`, `test_guardrails.py`, `test_finance_manager.py`, `test_vision_and_gestures.py` vb.). Testler `JARVIS_TEST_MODE=1` ile çalıştırılarak kullanıcının canlı portföy ve donanım durumu izole edilir.

---

## 10. Yeni Özellik Ekleme Protokolü

Projeye yeni bir yetenek eklerken izlenecek standart 5 adım:
1. **Uzman Modül:** `tools/<ozellik>.py` dosyasını tek sorumluluk (SOLID) ve kalıcılık gerekiyorsa `tools/json_store.py` kullanarak oluşturun. Ağır kütüphaneleri modül tepesinde değil ilk kullanım anında yükleyin.
2. **Güvenlik Politikası:** Eylem adını [config/policy.yaml](config/policy.yaml) içinde `allowed` veya `confirm_required` bölümüne ekleyin.
3. **Niyet Yönlendirme (0 ms) + İstem:** [core/intent_router.py](core/intent_router.py) içine uygun öncelik aşamasına dallandırılmış Türkçe tetikleyicileri ekleyin ve gerekiyorsa `core/agent.py` içindeki `BASE_SYSTEM_PROMPT` eylem listesine belgeleyin.
4. **Eylem Dağıtımı & HUD:** [core/action_dispatcher.py](core/action_dispatcher.py) içinde ilgili etki alanı yürütücüsüne eylemi bağlayın; gerekiyorsa `server.py` ve `ui/index.html` üzerine API/HUD desteğini ekleyin.
5. **Doğrulama & Günlük:** `tests/` altında birim testleri yazın, test paketini (`$env:JARVIS_TEST_MODE="1"; .\.venv\Scripts\python.exe -m unittest discover -s tests -p "test_*.py" -v`) çalıştırıp `proje_gunlugu.txt` kaydını güncelleyin.
