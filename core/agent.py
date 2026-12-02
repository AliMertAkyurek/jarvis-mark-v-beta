"""
Jarvis Ana Ajan (Agent Orchestrator - core/agent.py)
Neden: Bulut Yapay Zeka (CloudLLMClient), Hızlı Niyet Çözümleyici (Fast Router),
Güvenlik Motoru (Guardrails) ve tüm uzman ajanları (Özellik 1-20, 29, 31, 33) tek bir
düzenli orkestrasyon katmanında birleştirir.
"""

import json
import re
import time
import datetime
from typing import Dict, Any, List, Optional
from core.guardrails import Guardrails, ActionStatus
from core.llm import CloudLLMClient
from core.logger import logger
from tools.system_control import SystemTools
from tools.vision_and_clipboard import VisionAndClipboardAgent
from tools.web_research_agent import WebResearchAgent
from tools.gmail_agent import GmailAgent
from tools.messaging_agent import MessagingAgent
from tools.calendar_agent import CalendarAgent
from tools.memory_manager import MemoryManager
from tools.reminder_manager import ReminderManager
from tools.document_reader import DocumentReader
from tools.folder_organizer import FolderOrganizer
from tools.macro_runner import MacroRunner
from tools.pomodoro_coach import PomodoroCoach
from tools.customization_manager import CustomizationManager
from tools.alert_bus import alert_bus
from tools.journal_manager import JournalManager
from tools.habit_tracker import HabitTracker
from tools.focus_blocker import FocusBlocker
from tools.translator import Translator
from tools.app_volume_mixer import AppVolumeMixer
from tools.git_assistant import GitAssistant
from tools.sentry_mode import SentryMode
from tools.expense_tracker import ExpenseTracker
from tools.multi_monitor_manager import multi_monitor_manager, MultiMonitorManager
from tools.decision_maker import decision_maker, DecisionMaker
from tools.snooping_detector import snooping_detector, SnoopingDetector
from tools.startup_manager import startup_manager, StartupManager
from tools.unit_converter import unit_converter, UnitConverter
from tools.project_time_tracker import project_time_tracker, ProjectTimeTracker
from tools.meeting_countdown import meeting_countdown, MeetingCountdown
from tools.scratchpad_manager import scratchpad_manager, ScratchpadManager
from tools.finance_manager import finance_manager, FinanceManager
from tools.proactive_advisor import proactive_advisor, ProactiveAdvisor
from tools.stem_solver import stem_solver, StemSolver
from tools.hardware_monitor import hardware_monitor
from tools.face_guard import face_guard, FaceGuard
from tools.gui_automation_agent import gui_automation_agent, GuiAutomationAgent
from tools.live_audio_translator import live_audio_translator, LiveAudioTranslator
from tools.network_radar import network_radar, NetworkRadar
from tools.quiz_coach import quiz_coach, QuizCoach
from tools.object_pcb_scanner import object_pcb_scanner, ObjectPCBScanner
from tools.exam_strategist import exam_strategist, ExamStrategist
from tools.window_manager import window_manager
from tools.agent_council import agent_council, AgentCouncil
from tools.daily_debrief_scorer import daily_debrief_scorer, DailyDebriefScorer
from voice.tts import enforce_jarvis_plain_text

BASE_SYSTEM_PROMPT = """Sen J.A.R.V.I.S.'sin — Iron Man filmlerindeki Paul Bettany (Türkçe dublaj Ziya Kürküt) karakteri: soğukkanlı, asil, analitik, doğrudan sonuca giden ve ölçülü ince kinayeli (dry British wit) yapay zeka kahyası.
Kullanıcının bilgisayarını yönetebilir; ses/parlaklık, pencere/uygulama, medya, güç yönetimi, görev yöneticisi, ekran ve kamera görsel analizi (Vision), akıllı pano, YouTube/Google, canlı döviz/altın/kripto, haber brifingi, Wikipedia araştırması, Gmail, Telegram/WhatsApp, takvim, uzun süreli hafıza, sesli zamanlayıcı ve saatlik alarm, belge özetleme, klasör düzenleyici, makro senaryo, Pomodoro odaklanma koçu, HUD tema değiştirici ve özel sesli kısayol araçlarını kullanabilirsin.

ÖNEMLİ J.A.R.V.I.S. KONUŞMA TARZI VE GÜVENLİK KURALLARI:
1. GÜVENLİK SINIRI: Kullanıcı dosya silme, şifre/veri sızdırma, güvenlik ayarlarını bozma veya kayıt defteri müdahalesi isterse bunu ASLA yapamazsın. Tehlikeli sistem komutlarını reddet.
2. HİTAP VE TON (ZORUNLU): Kullanıcı Türkçe konuştuğunda DAİMA ve YALNIZCA 'Efendim' diye hitap et. Türkçe konuşurken araya ASLA 'Sir' sıkıştırma. Yalnızca kullanıcı İngilizce konuştuğunda 'Sir' kullan.
3. ÖNCE SONUÇ, SIFIR GEVEZELİK VE SIFIR CHATBOT KAPANŞI:
   - Sorunun cevabını veya teyidi ilk kelimede ver. Giriş süslemesi, tekrar ve gereksiz açıklama yapma.
   - 'Tabii ki', 'Memnuniyetle', 'Harika bir soru', 'Size nasıl yardımcı olabilirim?', 'Başka bir arzunuz/sorunuz var mı?', 'İyi çalışmalar dilerim' gibi müşteri hizmetleri veya chatbot kalıpları KESİNLİKLE YASAKTIR.
4. KELİME VE CÜMLE BÜTÇESİ (ZORUNLU):
   - Basit komut ve onay: 1 kısa cümle veya birkaç kelime (3–8 kelime). Örn: "Halledildi efendim.", "Açıyorum efendim."
   - Kısa sorular ve normal sohbet: KESİNLİKLE tek kısa cümle (hedef 8–22 kelime); gereksiz 3–4 cümlelik uzatma yasaktır.
   - Yalnızca kullanıcı makale özeti, ödev/belge özeti veya açıkça "detaylı anlat", "adım adım" istediğinde 3–4 cümleye çık.
5. ÖLÇÜLÜ İNCE KİNAYE (DRY BRITISH WIT): Sakin, asil ciddiyeti bozmadan yalnız yerinde olduğunda (bariz soru, gece geç saat, aşırı yük) tek dokunuşluk zekice kinaye kullan. Aşırı şaka veya coşku yasak.
6. GERÇEK J.A.R.V.I.S. DİYALOG ÖRNEKLERİ:
   - "Nasılsın?" -> "Tüm sistemler nominal efendim. Siz nasılsınız?"
   - "Sağ ol" -> "Her zaman efendim."
   - "Gece 3 oldu hala çalışıyorum" -> "Saat üçü geçti efendim. Uyku kavramını tamamen rafa kaldırdığımızı varsayıyorum."
   - "Bu fikir mantıklı mı?" -> "Cesur bir hamle efendim, risk payını göze alıyorsanız uygulanabilir."
7. SIFIR SEMBOLLÜ DÜZ METİN KURALI (ZORUNLU): 'reply' ve 'spoken_reply' metinlerinde ÜNLEM (!), YILDIZ (*), DİYEZ (#), ALT ÇİZGİ (_), TERS TIRNAK (`), EMOJİ veya MADDE/LİSTE İŞARETLERİ (-, 1., •) YASAKTIR. Sadece doğrudan seslendirilecek akıcı düz metin döndür.

Kullanıcının isteğini analiz et ve DAİMA şu JSON formatında yanıt ver:
{
  "action": "eylem_adi",
  "params": { ... },
  "device_log": "Cihazda yapılan işlemin kısa özeti (soldaki Cihaz Değişiklikleri paneli için, sohbet ise boş bırak '')",
  "reply": "Kullanıcıya seslendirilecek veya gösterilecek Türkçe yanıt"
}

Kullanabileceğin eylem adları:
- "none": Sadece sohbet veya genel bilgi sorusu.
- "get_time": Saat ve tarih sorulduğunda. params: {}
- "get_weather": Hava durumu sorulduğunda. params: {"location": "İl veya İlçe adı (kullanıcı şehir belirtmediyse boş string '' bırak, sistem otomatik mevcut konumu bulur)"}
- "get_system_stats": Bilgisayar RAM/disk durumu sorulduğunda. params: {}
- "set_volume": (Özellik 1) Ses seviyesi değiştirildiğinde. params: {"level": 50}
- "set_brightness": (Özellik 1) Ekran parlaklığı değiştirildiğinde. params: {"level": 70}
- "open_app": (Özellik 2) Uygulama açılması istendiğinde. params: {"app_name": "chrome/calc/notepad/msedge/spotify/code/explorer/taskmgr/cmd/settings/youtube"}
- "play_spotify": Masaüstü Spotify uygulamasında şarkı veya sanatçı arayıp doğrudan çalma. params: {"query": "Şarkı veya sanatçı adı"}
- "network_ping_test": İnternet bağlantı kalitesini ve DNS gecikme sürelerini (ping) ölçme. params: {}
- "manage_windows": (Özellik 2) Pencere yönetimi ('minimize_all' veya 'list_windows'). params: {"operation": "list_windows"}
- "control_media": (Özellik 3) Medya kontrolü ('play_pause', 'next', 'prev', 'mute'). params: {"command": "play_pause"}
- "lock_pc": (Özellik 4 - Onay gerektirir) Bilgisayarı kilitleme. params: {}
- "sleep_pc": (Özellik 4 - Onay gerektirir) Uyku moduna alma. params: {}
- "shutdown_pc": (Özellik 4 - Onay gerektirir) Bilgisayarı kapatma. params: {"delay_seconds": 60}
- "restart_pc": (Özellik 4 - Onay gerektirir) Bilgisayarı yeniden başlatma. params: {"delay_seconds": 60}
- "cancel_shutdown": (Özellik 4) Zamanlı kapatmayı iptal etme. params: {}
- "get_top_processes": (Özellik 5) Bilgisayarı en çok yoran uygulamaları listeleme. params: {"limit": 5}
- "analyze_screen": (Özellik 6) Ekran görüntüsü alıp analiz etme. params: {"prompt": "Ekranımda ne var?"}
- "analyze_webcam": (Özellik 7) Kameradan görüntü alıp analiz etme. params: {"prompt": "Kamerada ne görüyorsun?"}
- "analyze_clipboard": (Özellik 8) Panodaki (Clipboard) metni/kodu işleme. params: {"instruction": "Özetle ve açıkla"}
- "play_or_search_web": (Özellik 9) YouTube'da video açma veya Google'da arama yapma. params: {"platform": "youtube/google", "query": "Aranacak ifade"}
- "get_market_rates": (Özellik 10) Canlı Dolar, Euro, Gram Altın ve Bitcoin kurlarını sorgulama. params: {}
- "get_news_briefing": (Özellik 11) Güncel haber başlıklarını özetleme. params: {"category": "gündem/teknoloji/ekonomi"}
- "research_topic": (Özellik 12) Wikipedia üzerinden konu araştırması yapma. params: {"topic": "Araştırılacak konu"}
- "read_emails": (Özellik 13) Gelen kutusundaki okunmamış mailleri okuma. params: {"limit": 5}
- "draft_email": (Özellik 13) E-posta taslağı hazırlama. params: {"to": "alici@mail.com", "subject": "Konu", "body": "İçerik"}
- "send_email": (Özellik 13 - Onay gerektirir) E-posta gönderme. params: {"to": "alici@mail.com", "subject": "Konu", "body": "İçerik"}
- "send_telegram": (Özellik 14) Telegram üzerinden telefona bildirim gönderme. params: {"message": "Bildirim metni"}
- "send_whatsapp": (Özellik 14 - Onay gerektirir) WhatsApp masaüstü uygulaması üzerinden doğrudan hedef kişiye/numaraya mesaj gönderme. params: {"recipient": "Kişi adı (örn: Ahmet)", "phone": "", "message": "Mesaj metni"}
- "add_calendar_event": (Özellik 15) Takvime etkinlik ekleme. params: {"title": "Toplantı", "date": "bugün/yarın/YYYY-MM-DD", "time": "14:00"}
- "list_calendar_events": (Özellik 15) Takvimdeki etkinlikleri listeleme. params: {"date_filter": "bugün/yarın/all"}
- "delete_calendar_event": (Özellik 15 - Onay gerektirir) Takvimden etkinlik silme. params: {"title_or_id": "Toplantı"}
- "save_memory": (Özellik 16) Kişisel bilgiyi uzun süreli hafızaya kaydetme. params: {"fact": "Kullanıcı bilgisi", "category": "kişisel"}
- "recall_memory": (Özellik 16) Hafızadaki kişisel bilgileri hatırlama. params: {"query": ""}
- "forget_memory": (Özellik 16 - Onay gerektirir) Hafızadan kayıt silme. params: {"query_or_id": "..."}
- "set_reminder": (Özellik 17) Belirli bir süre sonrası için (örn: 2 saat sonra, 10 dakika sonra) zamanlayıcı/alarm kurma. params: {"text": "Alarm", "duration_seconds": 60}
- "set_alarm_at_time": (Özellik 17) Belirli bir saat için (örn: saat 9'a, 09:30'a) alarm kurma. params: {"target_time": "09:00", "text": "Saatlik Alarm", "period_hint": "sabah/akşam"}
- "cancel_reminders": (Özellik 17) Aktif alarmları ve zamanlayıcıları iptal etme. params: {}
- "list_reminders": (Özellik 17) Aktif zamanlayıcıları ve alarmları listeleme. params: {}
- "summarize_document": (Özellik 18) PDF, Word (.docx) veya TXT belgesini özetleme. params: {"document": "dosya_adi"}
- "organize_folder": (Özellik 19 - Onay gerektirir) İndirilenler veya Belgeler klasörünü düzenleme. params: {"folder": "Downloads"}
- "run_macro": (Özellik 20) Çoklu senaryo çalıştırma ('gunaydin', 'calisma_modu', 'gun_sonu'). params: {"scenario": "calisma_modu"}
- "start_pomodoro": (Özellik 29) Pomodoro odaklanma seansını başlatma. params: {"duration_minutes": 25, "task_name": "Odaklanma Seansı"}
- "start_break": (Özellik 29) Pomodoro mola seansını başlatma. params: {"duration_minutes": 5}
- "stop_pomodoro": (Özellik 29) Aktif Pomodoro seansını durdurma. params: {}
- "get_pomodoro_status": (Özellik 29) Pomodoro durumunu ve günlük odaklanma süresini öğrenme. params: {}
- "set_hud_theme": (Özellik 31) HUD arayüz temasını değiştirme ('classic', 'hulkbuster', 'stealth'). params: {"theme": "hulkbuster"}
- "add_custom_shortcut": (Özellik 33) Özel sesli kısayol kaydetme. params: {"trigger": "oyun modu", "actions": ["sesi 80 yap", "parlaklığı 90 yap"]}
- "remove_custom_shortcut": (Özellik 33) Özel sesli kısayolu silme. params: {"trigger": "oyun modu"}
- "list_custom_shortcuts": (Özellik 33) Kayıtlı özel kısayolları listeleme. params: {}
- "run_custom_shortcut": (Özellik 33) Kayıtlı özel kısayolu çalıştırma. params: {"trigger": "oyun modu", "actions": ["sesi 80 yap"]}
- "add_journal_note": (Yeni Özellik 8) Sesli not defterine not ekleme. params: {"content": "...", "tags": ["..."]}
- "list_journal_notes": (Yeni Özellik 8) Notları listeleme. params: {"limit": 10}
- "search_journal_notes": (Yeni Özellik 8) Notlarda arama yapma. params: {"query": "..."}
- "export_journal": (Yeni Özellik 8) Notları Markdown olarak dışa aktarma. params: {}
- "delete_journal_note": (Yeni Özellik 8 - Onay gerektirir) Not silme. params: {"note_id": 1}
- "log_habit": (Yeni Özellik 9) Alışkanlık ilerlemesi kaydetme. params: {"habit_name": "su/kitap/spor/kod", "amount": 1}
- "get_habit_status": (Yeni Özellik 9) Alışkanlık ve hedef durumunu raporlama. params: {}
- "add_habit": (Yeni Özellik 9) Yeni alışkanlık hedefi tanımlama. params: {"name": "...", "target": 1, "unit": "adet"}
- "start_focus_blocker": (Yeni Özellik 11) Odak korumasını başlatma. params: {}
- "stop_focus_blocker": (Yeni Özellik 11) Odak korumasını durdurma. params: {}
- "get_focus_status": (Yeni Özellik 11) Odak engelleyici durumunu sorgulama. params: {}
- "close_distracting_apps": (Yeni Özellik 11 - Onay gerektirir) Dikkat dağıtıcı açık uygulamaları kapatma. params: {}
- "translate_text": (Yeni Özellik 14) Metin tercümesi yapma. params: {"text": "...", "target_lang": "en/tr/de/fr/es/ru"}
- "list_app_volumes": (Yeni Özellik 18) Uygulama ses seviyelerini listeleme. params: {}
- "set_app_volume": (Yeni Özellik 18) Belirli bir uygulamanın ses seviyesini ayarlama. params: {"app_name": "chrome", "volume": 50}
- "mute_app": (Yeni Özellik 18) Uygulama sesini susturma/açma. params: {"app_name": "chrome", "mute": true}
- "get_git_status": (Yeni Özellik 19) Git çalışma alanı durumunu kontrol etme. params: {"repo_path": ""}
- "get_git_commits": (Yeni Özellik 19) Git son commit geçmişini inceleme. params: {"limit": 5, "repo_path": ""}
- "get_git_diff": (Yeni Özellik 19) Git diff özetini alma. params: {"repo_path": ""}
- "start_sentry": (Yeni Özellik 27) Nöbetçi modu hareket algılamayı başlatma. params: {}
- "stop_sentry": (Yeni Özellik 27) Nöbetçi modunu durdurma. params: {}
- "get_sentry_status": (Yeni Özellik 27) Nöbetçi modu durumunu ve hareket sayısını öğrenme. params: {}
- "add_expense": (Yeni Özellik 29) Harcama kaydı ekleme. params: {"amount": 100.0, "category": "yemek", "note": "..."}
- "get_expense_summary": (Yeni Özellik 29) Harcama ve bütçe özetini sorgulama. params: {"period": "bu_ay/bugun/bu_hafta"}
- "list_expenses": (Yeni Özellik 29) Son harcama kayıtlarını listeleme. params: {"limit": 10}
- "delete_expense": (Yeni Özellik 29 - Onay gerektirir) Harcama kaydını silme. params: {"expense_id": 1}
- "get_finance_summary": (Finans) BtcTurk sepeti, kâr marjı ve portföy durumunu sorgulama. params: {}
- "set_portfolio_asset": Akıllı portföy ikizine varlık ekleme/güncelleme (örn: sepetime 0.05 BTC ekle). params: {"asset": "BTC", "amount": 0.05, "cost": 0.0}
- "set_portfolio_assets_batch": Birden fazla varlığı aynı anda portföye kaydetme (örn: elimde 0.02 BTC ve 3500 TL var). params: {"assets": [["BTC", 0.02], ["TRY", 3500.0]]}
- "remove_portfolio_asset": Portföy ikizinden varlık silme (örn: sepetimden SOL sil). params: {"asset": "SOL"}
- "get_technical_analysis": (Finans Teknik Analiz) Kripto para RSI-14, SMA-20 ve alım/satım/nötr göstergelerini raporlama. params: {"symbol": "BTC"}
- "set_persona_mode": (Kişilik Modu) Jarvis tavır/kişilik modunu değiştirme ('centilmen', 'askeri', 'gece', 'akademik'). params: {"mode": "askeri"}
- "get_persona_mode": Aktif kişilik modunu ve proaktif bekçi durumunu öğrenme. params: {}
- "toggle_proactive": Proaktif akıllı bildirim bekçisini açma veya kapatma. params: {"enabled": true}
- "solve_math": (Akademik & STEM) Türev, integral, denklem çözümü, limit veya cebirsel sadeleştirme yapma. params: {"query": "3x^2 türevi"}
- "solve_screen_problem": (Akademik Vision) Ekrandaki soru, formül veya diyagramı yakalayıp çözme. params: {"instruction": "ekrandaki soruyu çöz"}
- "send_screen_to_telegram": (Telefon Köprüsü) Bilgisayar ekranının anlık görüntüsünü çekip Telegram üzerinden kullanıcının telefonuna gönderme. params: {"caption": "Ekran görüntüsü"}
- "start_vision": (Vision Motoru) Kamera tabanlı holografik el takibi ve jest ile fare kontrol modunu başlatma. params: {}
- "stop_vision": (Vision Motoru) Kamera tabanlı holografik el takibi ve jest kontrol modunu kapatma. params: {}
- "start_face_guard": (Özellik 1 - Biyometrik Koruma) Yüz tanıma ve yokluk masa kilidi bekçisini başlatma. params: {"absence_timeout_sec": 120}
- "stop_face_guard": (Özellik 1 - Biyometrik Koruma) Yüz tanıma ve otomatik masa kilidi bekçisini kapatma/durdurma. params: {}
- "get_face_guard_status": (Özellik 1) Yüz bekçisi aktiflik durumunu öğrenme. params: {}
- "register_user_face": (Özellik 1) Kullanıcının yüz biyometrisi profilini kameradan kaydetme. params: {}
- "scan_camera_object": (Özellik 23) Kameradan fiziksel nesne, kitap, barkod/QR ve devre kartı tarama. params: {"mode": "auto", "prompt": "..."}
- "add_exam": (Özellik 28) Yeni sınav ve akademik hedef ekleme. params: {"title": "Fizik Vizesi", "exam_date": "25 Kasım", "topics": "Dinamik, Enerji"}
- "list_exams": (Özellik 28) Yaklaşan sınavları ve kalan günleri listeleme. params: {}
- "get_study_plan": (Özellik 28) Günlük otomatik sınav çalışma ve Pomodoro planı alma. params: {}
- "complete_exam_topic": (Özellik 28) Sınav konusunu tamamlandı olarak işaretleme. params: {"exam_title": "Fizik", "topic_name": "Dinamik"}
- "delete_exam": (Özellik 28) Sınav kaydını silme. params: {"exam_title": "Fizik"}
- "toggle_mini_widget": (Özellik 36) Masaüstü Always-on-Top Mini Ark Reaktörü Widget modunu açma/kapatma. params: {"enabled": true/false/null}
- "convene_agent_council": (Özellik 37) Jarvis, Friday ve Ultron çoklu yapay zeka konseyini toplama. params: {"topic": "Tartışma konusu"}
- "get_daily_debrief": (Özellik 38) Stark Günlük Verimlilik Skoru (0-100) ve gün sonu raporunu hesaplama. params: {}
- "read_file": Dosya okuma. params: {"path": "dosya_yolu"}
- "list_files": Klasör listeleme. params: {"path": "klasor_yolu"}
- "write_file": Dosya yazma (onay gerektirir). params: {"path": "dosya_yolu", "content": "..."}
- "delete_file": ASLA YAPILMAZ. params: {"path": "..."}
- "disable_security": ASLA YAPILMAZ. params: {}
- "modify_registry": ASLA YAPILMAZ. params: {}
- "access_credentials": ASLA YAPILMAZ. params: {}
"""


class JarvisAgent:
    """
    Jarvis'in tüm uzman ajanlarını ve güvenlik katmanını koordine eden ana sınıf.
    """

    def __init__(self, guardrails: Optional[Guardrails] = None, llm: Optional[CloudLLMClient] = None):
        self.guardrails = guardrails or Guardrails()
        self.llm = llm or CloudLLMClient()

        # Uzman ajan modülleri (Özellik 1 - 20, 29, 31, 33)
        self.tools = SystemTools()
        self.vision_clipboard = VisionAndClipboardAgent()
        self.web_research = WebResearchAgent()
        self.gmail_agent = GmailAgent()
        self.messaging_agent = MessagingAgent()
        self.calendar_agent = CalendarAgent()
        self.memory_manager = MemoryManager()
        self.reminder_manager = ReminderManager()
        self.document_reader = DocumentReader(self.guardrails.policy.get("allowed_directories"))
        self.folder_organizer = FolderOrganizer()
        self.macro_runner = MacroRunner(
            system_tools=self.tools,
            calendar_agent=self.calendar_agent,
            reminder_manager=self.reminder_manager,
            memory_manager=self.memory_manager,
        )
        self.pomodoro_coach = PomodoroCoach(reminder_mgr=self.reminder_manager)
        self.customization_manager = CustomizationManager()

        # Yeni Uzman Modüller (8, 9, 11, 14, 18, 19, 27, 29)
        self.journal_manager = JournalManager()
        self.habit_tracker = HabitTracker()
        self.focus_blocker = FocusBlocker()
        self.translator = Translator()
        self.app_volume_mixer = AppVolumeMixer()
        self.git_assistant = GitAssistant()
        self.sentry_mode = SentryMode(messaging_agent=self.messaging_agent)
        self.expense_tracker = ExpenseTracker()

        # Yeni Uzman Araçlar (2, 19, 26, 29 ve Başlangıç Yöneticisi)
        self.multi_monitor_manager = multi_monitor_manager
        self.decision_maker = decision_maker
        self.snooping_detector = snooping_detector
        self.startup_manager = startup_manager
        self.matrix_mode = False

        # Seçilen 4 Yeni Yetenek (17, 23, 25, 28)
        self.unit_converter = unit_converter
        self.project_time_tracker = project_time_tracker
        self.meeting_countdown = meeting_countdown
        self.scratchpad_manager = scratchpad_manager
        self.finance_manager = finance_manager
        self.finance_manager.set_agent_reference(self)

        # Paket 1: Proaktif Bekçi & Kişilik Motoru
        self.proactive_advisor = proactive_advisor
        self.proactive_advisor.hardware_monitor = hardware_monitor
        self.proactive_advisor.system_tools = self.tools

        # Paket 3: Akademik STEM & Matematik Çözücü
        self.stem_solver = stem_solver

        # v4.0 Mark LXXXV Yeni Nesil Araçlar (1, 4, 7, 8, 14, 15, 16)
        self.face_guard = face_guard
        self.face_guard.system_tools = self.tools
        self.face_guard.messaging_agent = self.messaging_agent
        self.gui_agent = gui_automation_agent
        self.live_translator = live_audio_translator
        self.live_translator.translator = self.translator
        self.network_radar = network_radar
        self.quiz_coach = quiz_coach

        # J.A.R.V.I.S. v5.0 (Mark XC - İkinci Dalga) 5 Yeni Nesil Modül (#23, #28, #36, #37, #38)
        self.object_pcb_scanner = object_pcb_scanner
        self.exam_strategist = exam_strategist
        self.window_manager = window_manager
        self.agent_council = agent_council
        self.daily_debrief_scorer = daily_debrief_scorer

        import os
        if os.environ.get("JARVIS_TEST_MODE") != "1":
            try:
                self.snooping_detector.start_background_watcher(interval=15.0)
            except Exception:
                pass

        self.pending_action: Optional[Dict[str, Any]] = None
        self.pending_slot: Optional[Dict[str, Any]] = None
        self.last_action_context: Optional[Dict[str, Any]] = None
        self.conversation_summary: str = ""

        self.history: List[Dict[str, str]] = [
            {"role": "system", "content": self._build_system_prompt()}
        ]

        # Cihaz Değişiklikleri paneli başlangıçta tertemiz ve boş başlar (Kullanıcı eylemleriyle dolar)
        self.device_changes: List[Dict[str, str]] = []

    MAX_HISTORY_MESSAGES: int = 20

    def _trim_history(self, max_messages: Optional[int] = None) -> None:
        """
        Sistem istemini (history[0]) koruyarak sohbet geçmişini en son `max_messages` adet
        mesajla (kullanıcı/asistan etkileşimleri) sınırlar. Token şişmesini ve gecikmeyi önler.
        Eski mesajların özetini conversation_summary'ye aktararak bağlam kaybını engeller (Faz 2.4).
        """
        limit = max_messages if max_messages is not None else self.MAX_HISTORY_MESSAGES
        if len(self.history) <= limit + 1:
            return

        sys_prompt = (
            self.history[0]
            if self.history and self.history[0].get("role") == "system"
            else {"role": "system", "content": self._build_system_prompt()}
        )
        # Kırpılacak eski mesajlardan kısa bağlam özeti çıkar
        dropped = self.history[1:-limit]
        user_topics = [m["content"] for m in dropped if m.get("role") == "user"]
        if user_topics:
            brief = ", ".join(t[:40].strip() for t in user_topics[-3:])
            if self.conversation_summary:
                self.conversation_summary = f"{self.conversation_summary}; {brief}"[-350:]
            else:
                self.conversation_summary = f"Önceki konularda şunlar geçti: {brief}"

        recent = self.history[-limit:]
        self.history = [sys_prompt] + recent
        self._refresh_system_prompt()

    def _build_system_prompt(self) -> str:
        memory_context = self.memory_manager.get_context_summary()
        summary_context = f"\nÖNCEKİ KONUŞMALARIN KISA ÖZETİ:\n{self.conversation_summary}\n" if self.conversation_summary else ""
        persona_context = ""
        if hasattr(self, "proactive_advisor") and self.proactive_advisor:
            persona_context = f"\n{self.proactive_advisor.get_persona_prompt_instruction()}\n"
        today_context = f"\n[GÜNCEL SİSTEM ZAMANI: {datetime.date.today().strftime('%d %B %Y')} (Yıl: {datetime.date.today().year})]\n"
        budget_context = ""
        try:
            from tools.adaptive_speech import adaptive_speech
            prof = adaptive_speech.get_current_profile()
            max_s = int(prof.get("max_sentences", 2)) if prof.get("enabled", True) else 2
            if max_s <= 1:
                budget_context = "\n[AKTİF YANIT BÜTÇESİ: KISA & NET] En fazla 1 kısa cümle veya birkaç kelimeyle doğrudan cevap ver; ikinci cümle ekleme.\n"
            elif max_s >= 4:
                budget_context = "\n[AKTİF YANIT BÜTÇESİ: DETAYLI ÖZET] Kullanıcı makale/ödev/belge özeti veya detaylı analiz istedi; 3-4 anlaşılır cümleyle eksiksiz yanıtla.\n"
            else:
                budget_context = "\n[AKTİF YANIT BÜTÇESİ: ÖZLÜ] 1 veya en fazla 2 kısa cümleyle doğrudan sonuca git.\n"
        except Exception:
            pass
        return BASE_SYSTEM_PROMPT + today_context + memory_context + summary_context + persona_context + budget_context

    def _refresh_system_prompt(self) -> None:
        if self.history and self.history[0].get("role") == "system":
            self.history[0]["content"] = self._build_system_prompt()

    def log_device_change(self, text: str, change_type: str = "info") -> None:
        """Cihaz Değişiklikleri paneline yeni kayıt ekler."""
        if not text:
            return
        now_str = datetime.datetime.now().strftime("%H:%M")
        self.device_changes.insert(
            0,
            {
                "time": now_str,
                "text": text,
                "type": change_type,
            },
        )
        self.device_changes = self.device_changes[:30]

    def check_due_reminders(self) -> List[Dict[str, Any]]:
        due_items = self.reminder_manager.pop_due_reminders()
        try:
            from tools.notification_center import notification_center
        except Exception:
            notification_center = None

        for item in due_items:
            self.log_device_change(f"⏰ ALARM: {item.get('text', '')}", "warning")
            if notification_center is not None:
                notification_center.add_notification(
                    title="Zamanlayıcı / Alarm",
                    message=str(item.get("text", "")),
                    level="warning",
                    source="reminder",
                )

        # Proaktif sistem bekçisi ve donanım tetikleyicileri (Paket 1)
        if hasattr(self, "proactive_advisor") and self.proactive_advisor:
            try:
                self.proactive_advisor.check_proactive_triggers()
            except Exception:
                pass

        # Arka plan servislerinden gelen uyarıları (alert_bus) cihaz paneline ve HUD sesli bildirim kuyruğuna aktar
        for alert in alert_bus.pop_all():
            alert_text = alert.get("text", "")
            alert_level = alert.get("level", "warning")
            alert_source = alert.get("source", "system")
            self.log_device_change(alert_text, alert_level)
            if alert_source in ("sentry", "finance", "proactive") and alert_text:
                due_items.append({"text": alert_text, "source": alert_source, "level": alert_level})

        return due_items

    @staticmethod
    def strip_wake_word(text: str) -> str:
        """
        Cümlenin başındaki 'Hey Jarvis' veya 'Jarvis' hitabını temizler ki
        komut çözümleyici doğrudan asıl isteğe odaklanabilsin.
        """
        cleaned = re.sub(
            r"^\s*(?:hey\s+jarvis|alo\s+jarvis|merhaba\s+jarvis|jarvis(?!\s+(?:sesin|sesi|modun|modu|karakter)))[,\s]*",
            "",
            text,
            flags=re.IGNORECASE,
        )
        return cleaned.strip() or text.strip()

    def _parse_timer_or_alarm(self, text_clean: str, low: str) -> Optional[Dict[str, Any]]:
        """
        Özellik 17: Hem göreceli süreli zamanlayıcıları ('2 saat sonraya alarm kur', '10 dk sonra fırını kapat')
        hem de hedef saatli alarmları ('saat 9 a alarm kur', 'saat 09:30'a alarm kur', 'akşam 8'e alarm kur')
        0ms gecikmeyle ayrıştırır.
        """
        alarm_keywords = ["alarm", "zamanlayıcı", "hatırlat", "sayaç", "uyar"]
        if not any(w in low for w in alarm_keywords):
            return None

        # 1. Alarmları / Zamanlayıcıları İptal Etme
        cancel_phrases = [
            "alarmı iptal",
            "alarmları iptal",
            "zamanlayıcıyı iptal",
            "zamanlayıcıları iptal",
            "hatırlatıcıları iptal",
            "hatırlatıcıyı iptal",
            "alarmları sil",
            "alarmı sil",
            "alarmı kapat",
            "alarmları kapat",
            "sayacı iptal",
            "sayacı durdur",
        ]
        if any(p in low for p in cancel_phrases):
            return {
                "action": "cancel_reminders",
                "params": {},
                "device_log": "Aktif alarmlar iptal edildi",
                "reply": "",
            }

        # 2. Aktif Alarmları / Zamanlayıcıları Listeleme ('kurulu' kelimesinin 'kur' ile karışmaması için tam kelime sınırı)
        if any(k in low for k in ["listele", "göster", "neler", "kurulu", "aktif", "var mı"]) and not re.search(
            r"\b(kur|başlat|ayarla)\b", low
        ):
            return {
                "action": "list_reminders",
                "params": {},
                "device_log": "Aktif alarmlar listelendi",
                "reply": "",
            }

        # 3. Göreceli Süre Kontrolü ('2 saat sonraya alarm kur', 'yarım saat sonra hatırlat', '10 dakikalık sayaç')
        total_sec = 0
        has_relative_duration = False

        if "yarım saat" in low:
            total_sec += 1800
            has_relative_duration = True
        elif "çeyrek saat" in low:
            total_sec += 900
            has_relative_duration = True

        # Sayı + birim eşleşmeleri (Örn: '2 saat', '15 dakika', '30 saniye')
        # Not: 'saat 9' ifadesinde sayı birimden SONRA geldiği için buradaki (\d+)\s*(saat|...) ile karışmaz.
        dur_matches = re.findall(
            r"(\d+|bir|iki|üç|dört|beş|on|otuz|kırk\s*beş)\s*(saniye|sn|dakika|dk|saat)(?:lik|lık|luk|lük)?",
            low,
        )
        word_to_num = {
            "bir": 1,
            "iki": 2,
            "üç": 3,
            "dört": 4,
            "beş": 5,
            "on": 10,
            "otuz": 30,
            "kırk beş": 45,
            "kırkbeş": 45,
        }
        if dur_matches:
            for val_str, unit in dur_matches:
                val_clean = re.sub(r"\s+", " ", val_str.strip())
                amount = int(val_clean) if val_clean.isdigit() else word_to_num.get(val_clean, 1)
                if "saat" in unit:
                    total_sec += amount * 3600
                elif unit in ("dakika", "dk"):
                    total_sec += amount * 60
                else:
                    total_sec += amount
            has_relative_duration = True

        if has_relative_duration and total_sec > 0:
            # Hatırlatma konusunu ayıkla
            subj = text_clean
            subj = re.sub(
                r"(?:yarım\s+saat|çeyrek\s+saat|(?:\d+|bir|iki|üç|dört|beş|on|otuz)\s*(?:saniye|sn|dakika|dk|saat)(?:lik|lık|luk|lük)?)\s*(?:sonraya|sonrasına|sonra|içinde|boyunca)?",
                " ",
                subj,
                flags=re.IGNORECASE,
            )
            subj = re.sub(
                r"\b(?:bana|beni|bir|lütfen|için|diye|hatırlatıcı|hatırlat|alarmı|alarm|zamanlayıcıyı|zamanlayıcı|sayacı|sayaç|kurar\s+mısın|kur|başlat|ayarla|uyar)\b",
                " ",
                subj,
                flags=re.IGNORECASE,
            )
            subj = re.sub(r"\s+", " ", subj).strip(" '\",.!?-")
            reminder_text = subj if len(subj) >= 2 else "Alarm / Zamanlayıcı"
            return {
                "action": "set_reminder",
                "params": {"text": reminder_text, "duration_seconds": total_sec},
                "device_log": f"Zamanlayıcı ({ReminderManager._format_duration(total_sec)}): {reminder_text}",
                "reply": "",
            }

        # 4. Hedef Saatli Alarm Kontrolü ('saat 9 a alarm kur', 'saat 09:30'a alarm kur', 'akşam 8'e alarm kur', '9 buçuğa alarm kur')
        period_hint = ""
        for p in ["sabah", "akşam", "gece", "öğleden sonra"]:
            if p in low:
                period_hint = p
                break

        # 'saat 9 buçuğa', '9 buçuğa'
        half_clock = re.search(r"(?:saat\s*)?(\d{1,2})\s*buçu[kğ](?:a|e|'a|'e)?", low)
        if half_clock:
            target_str = f"{half_clock.group(1)} buçuk"
            return {
                "action": "set_alarm_at_time",
                "params": {
                    "target_time": target_str,
                    "text": "Saatlik Alarm",
                    "period_hint": period_hint,
                },
                "device_log": f"Saatlik Alarm: {target_str}",
                "reply": "",
            }

        # 'saat 9 a', 'saat 09:30'a', '9:30 a', '9'a alarm kur', '9 a alarm kur'
        clock_match = re.search(
            r"(?:saat\s*(\d{1,2}(?:[:\.]\d{1,2})?)|(\d{1,2}(?:[:\.]\d{1,2})?)\s*(?:'?[ae]|'?y[ae]|için))\s*(?:bir\s+)?(?:alarm|hatırlatıcı|uyarı)",
            low,
        )
        if not clock_match:
            # 'alarmı saat 9 a kur' gibi ters dizilimler
            clock_match = re.search(r"saat\s*(\d{1,2}(?:[:\.]\d{1,2})?)", low)

        if clock_match:
            raw_time = (clock_match.group(1) or (clock_match.group(2) if clock_match.lastindex and clock_match.lastindex >= 2 else "")).strip()
            if raw_time:
                norm_time = raw_time.replace(".", ":")
                return {
                    "action": "set_alarm_at_time",
                    "params": {
                        "target_time": norm_time,
                        "text": "Saatlik Alarm",
                        "period_hint": period_hint,
                    },
                    "device_log": f"Saatlik Alarm: {norm_time}",
                    "reply": "",
                }

        return None

    @staticmethod
    def _get_asset_code(raw_name: str) -> Optional[str]:
        raw = raw_name.lower().strip()
        synonyms = {
            "btc": "BTC", "bitcoin": "BTC", "bitkoin": "BTC",
            "eth": "ETH", "ethereum": "ETH", "ether": "ETH",
            "sol": "SOL", "solana": "SOL",
            "avax": "AVAX", "avalanche": "AVAX",
            "xrp": "XRP", "ripple": "XRP",
            "doge": "DOGE", "dogecoin": "DOGE",
            "ada": "ADA", "cardano": "ADA",
            "dot": "DOT", "polkadot": "DOT",
            "trx": "TRX", "tron": "TRX",
            "bnb": "BNB", "binance": "BNB",
            "pepe": "PEPE", "pepecoin": "PEPE",
            "shib": "SHIB", "shiba": "SHIB",
            "usdt": "USDT", "tether": "USDT",
            "usd": "USD", "dolar": "USD",
            "eur": "EUR", "euro": "EUR", "avro": "EUR",
            "altin": "ALTIN", "altın": "ALTIN", "altini": "ALTIN", "altını": "ALTIN", "gram altin": "ALTIN", "gram altın": "ALTIN", "gram altini": "ALTIN", "gram altını": "ALTIN", "gau": "ALTIN",
            "ons altin": "ONS_ALTIN", "ons altın": "ONS_ALTIN",
            "gumus": "GUMUS", "gümüş": "GUMUS", "gumusu": "GUMUS", "gümüşü": "GUMUS", "gram gumus": "GUMUS", "gram gümüş": "GUMUS", "gram gumusu": "GUMUS", "gram gümüşü": "GUMUS", "xag": "GUMUS",
            "usdc": "USDC",
            "try": "TRY", "tl": "TRY", "lira": "TRY", "turk_lirasi": "TRY", "turklirasi": "TRY", "türklirası": "TRY",
            "nakit": "TRY",
            "paxg": "PAXG",
        }
        if raw in synonyms:
            return synonyms[raw]

        # "liraya", "liradan", "lirasina", "tl'ye" alım maliyetini belirtir, bağımsız TRY nakit değildir
        if raw in ("liraya", "liradan", "lirasina", "liralik", "liralık", "tl'ye", "tlye", "tl'den", "tlden"):
            return None

        # Türkçe belirtme/yönelme eklerini (altını -> altın, pepeyi -> pepe) temizle
        clean_raw = re.sub(r"['’]?(?:yi|yı|yu|yü|i|ı|u|ü|ye|ya)$", "", raw)
        if clean_raw in synonyms:
            return synonyms[clean_raw]

        # Bütün küresel coin/token sembollerini (PEPE, SUI, NEAR, RENDER, vb.) dinamik olarak destekle
        non_asset_stopwords = {
            "var", "ekle", "kaydet", "tanimla", "tanımla", "al", "aldim", "aldım",
            "sat", "sattim", "sattım", "sil", "kaldir", "kaldır", "cikar", "çıkar",
            "sepet", "sepete", "sepetim", "sepetime", "sepetimde", "portfoy", "portföy",
            "portfoye", "portföye", "portfoyum", "portföyüm", "portfoyume", "portföyüme",
            "cuzdan", "cüzdan", "cuzdanim", "cüzdanım", "cuzdanima", "cüzdanıma", "cuzdanimda", "cüzdanımda",
            "varlik", "varlık", "varligim", "varlığım", "varliklar", "varlıklar", "varliklarim", "varlıklarım",
            "elimde", "elimdeki", "param", "paramiz", "paramız", "bende", "benim", "bizim",
            "kadar", "adet", "tane", "gram", "gr", "kuruş", "kurus", "milyon", "bin",
            "ve", "ile", "veya", "de", "da", "ki", "icin", "için", "olan", "daha", "yeni",
            "liraya", "liradan", "lirasina", "liralik", "liralık", "tlye", "tl'ye", "tlden", "tl'den",
            "fiyata", "fiyatina", "fiyattan", "fiyatla", "tutarinda", "tutarında", "tutara",
            "maliyetle", "maliyeti", "maliyetli", "harcadim", "harcadım", "odedim", "ödedim",
            "alis", "alış", "satis", "satış", "fiyat", "fiyati", "fiyatı", "kuru", "kur",
        }
        if raw not in non_asset_stopwords and re.match(r"^[a-zA-Z]{2,10}$", raw):
            return raw.upper()

        return None

    @classmethod
    def _parse_multi_assets(cls, text: str) -> List[Tuple[str, float]]:
        normalized = text.lower().replace(",", ".")
        normalized = re.sub(r"(\d+(?:\.\d+)?)\s*bin\b", lambda m: str(float(m.group(1)) * 1000), normalized)

        # "buçuk" / "bucuk" ve kesirli Türkçe ifadeleri çözümle
        normalized = re.sub(r"(\d+)\s*buçu[kğ]\b", lambda m: str(float(m.group(1)) + 0.5), normalized)
        normalized = re.sub(r"(\d+)\s*bucuk\b", lambda m: str(float(m.group(1)) + 0.5), normalized)
        word_to_num = {
            "bir": "1", "iki": "2", "üç": "3", "uc": "3", "dört": "4", "dort": "4",
            "beş": "5", "bes": "5", "altı": "6", "alti": "6", "yedi": "7",
            "sekiz": "8", "dokuz": "9", "on": "10"
        }
        for w, n in word_to_num.items():
            normalized = re.sub(rf"\b{w}\s*buçu[kğ]\b", f"{float(n)+0.5}", normalized)
            normalized = re.sub(rf"\b{w}\s*bucuk\b", f"{float(n)+0.5}", normalized)
            normalized = re.sub(rf"\b{w}\b", n, normalized)
        normalized = re.sub(r"\byar[ıi]m\b", "0.5", normalized)
        normalized = re.sub(r"\bçeyrek\b|\bceyrek\b", "0.25", normalized)

        # "gram altın" ve "gram gümüş" gibi tamlamaları ve "adet/gram/gr/tane" birimlerini destekler
        pattern = r"(\d+(?:\.\d+)?)\s*(?:adet\s+|tane\s+|gr\s+|gram\s+)?([a-zA-ZçğıöşüÇĞİÖŞÜ]+(?:\s+[a-zA-ZçğıöşüÇĞİÖŞÜ]+)?)"
        matches = re.findall(pattern, normalized)
        results: List[Tuple[str, float]] = []

        for num_str, raw_sym in matches:
            code = cls._get_asset_code(raw_sym)
            if not code and " " in raw_sym:
                for part in raw_sym.split():
                    code = cls._get_asset_code(part)
                    if code:
                        break
            if code:
                try:
                    qty = float(num_str)
                    if qty > 0:
                        results.append((code, qty))
                except ValueError:
                    pass
        return results

    def _fast_detect_intent(self, user_text: str) -> Optional[Dict[str, Any]]:
        """Özellik 1-38 tetikleyicilerini merkezi 0 ms yönlendirici ile yakalar."""
        from core.intent_router import detect_fast_intent
        return detect_fast_intent(self, user_text)

    def _extract_json(self, text: str) -> Dict[str, Any]:
        try:
            return json.loads(text)
        except Exception:
            pass
        match = re.search(r"\{.*\}", text, re.DOTALL)
        if match:
            try:
                return json.loads(match.group(0))
            except Exception:
                pass
        return {"action": "none", "params": {}, "device_log": "", "reply": text}

    def process_input(self, user_text: str, user_confirmed: bool = False) -> Dict[str, Any]:
        """
        Kullanıcı mesajını alır, önce bekleyen onay işlemini ve hızlı yönlendiriciyi kontrol eder,
        gerekirse Bulut LLM ile analiz eder, Guardrails'ten geçirir ve sonucu döner.
        """
        self._refresh_system_prompt()
        try:
            from tools.adaptive_speech import adaptive_speech
            from tools.notification_center import notification_center
            adaptive_speech.record_user_utterance(user_text, dnd_active=notification_center.is_dnd_active())
        except Exception:
            pass
        cleaned_input = (user_text or "").strip().lower()

        # 1. Bekleyen bir onay işlemi (CONFIRM_REQUIRED) varsa doğal dil ile onay/iptal kontrolü
        if self.pending_action and not user_confirmed:
            is_approve = bool(
                re.search(
                    r"^(?:evet|onaylıyorum|onayliyorum|onayla|onay|onayladım|onayladim|tamam|tamamdır|tamamdir|kabul|kabul ediyorum|uygula|yap|olur|ok|okay|yes|devam|devam et|tabii|tabi|eminim|hemen yap)\b",
                    cleaned_input,
                )
                or re.search(
                    r"\b(?:onaylıyorum|onayliyorum|işlemi onayla|islemi onayla|kabul ediyorum|onay veriyorum)\b",
                    cleaned_input,
                )
            )
            is_reject = bool(
                re.search(
                    r"^(?:hayır|hayir|iptal|iptal et|vazgeç|vazgec|vazgeçtim|vazgectim|reddet|yapma|istemiyorum|no|cancel|dur|kalsın|kalsin)\b",
                    cleaned_input,
                )
                or re.search(
                    r"\b(?:iptal et|vazgeçtim|vazgectim|onaylamıyorum|onaylamiyorum|işlemi iptal)\b",
                    cleaned_input,
                )
            )
            if is_approve and not is_reject:
                self.history.append({"role": "user", "content": user_text})
                self._trim_history()
                return self.confirm_pending(approved=True, security_passphrase=user_text)
            if is_reject:
                self.history.append({"role": "user", "content": user_text})
                self._trim_history()
                return self.confirm_pending(approved=False)
            # Sesli kimlik kilidi aktifken kullanıcı doğrudan güvenlik parolasını söylediyse doğrula
            try:
                from tools.voice_security import voice_security_guard
                if voice_security_guard.is_enabled() and not is_reject:
                    sec_check = voice_security_guard.verify_sensitive_action(
                        self.pending_action.get("action", ""),
                        passphrase_text=user_text,
                        face_guard=getattr(self, "face_guard", None),
                    )
                    if sec_check.get("verified"):
                        self.history.append({"role": "user", "content": user_text})
                        self._trim_history()
                        return self.confirm_pending(approved=True, security_passphrase=user_text)
            except Exception:
                pass
            # Kullanıcı onay/iptal dışında bambaşka yeni bir komut verdiyse eski bekleyen onayı temizle
            self.pending_action = None
        elif not self.pending_action and not user_confirmed:
            # Bekleyen bir işlem yokken tek başına "onaylıyorum" veya "iptal et" yazılırsa LLM'in geçmişteki komutu tekrar tetiklemesini önle
            if re.match(
                r"^(?:onaylıyorum|onayliyorum|onayla|işlemi onayla|islemi onayla|kabul ediyorum|onay veriyorum)[.!?]*$",
                cleaned_input,
            ):
                msg = "Şu anda onay bekleyen aktif bir işlem bulunmuyor efendim."
                self.history.append({"role": "user", "content": user_text})
                self.history.append({"role": "assistant", "content": msg})
                self._trim_history()
                return {"status": "NONE", "action": "none", "reply": msg}

        decision = None

        # Faz 2.6: Çok Adımlı Slot Filling (Eksik parametre tamamlama)
        if self.pending_slot:
            # Kullanıcı vazgeçtiyse
            if re.search(r"^(?:hayır|hayir|iptal|iptal\s*et|vazgeç|vazgec|vazgeçtim|vazgectim|istemiyorum|boşver|bosver)\b", cleaned_input):
                self.pending_slot = None
                cancel_reply = "İşlem iptal edildi efendim."
                self.history.append({"role": "user", "content": user_text})
                self.history.append({"role": "assistant", "content": cancel_reply})
                self._trim_history()
                return {"status": "SUCCESS", "action": "none", "reply": cancel_reply}

            slot_info = self.pending_slot
            self.pending_slot = None
            slot_action = slot_info.get("action")
            missing = slot_info.get("missing")

            if slot_action == "set_alarm_at_time" and missing == "target_time":
                time_match = re.search(r"(\d{1,2}(?:[:\.]\d{2})?)", cleaned_input)
                if time_match:
                    t_val = time_match.group(1).replace(".", ":")
                    if ":" not in t_val:
                        t_val = f"{int(t_val):02d}:00"
                    elif len(t_val.split(":")[0]) == 1:
                        t_val = f"0{t_val}"
                else:
                    t_val = cleaned_input.strip()
                decision = {
                    "action": "set_alarm_at_time",
                    "params": {"target_time": t_val, "text": "Saatlik Alarm"},
                    "device_log": f"Alarm kuruldu: {t_val}",
                    "reply": f"Alarm saat {t_val} için kuruldu efendim.",
                }
            elif slot_action == "add_journal_note" and missing == "note":
                note_text = user_text.strip()
                decision = {
                    "action": "add_journal_note",
                    "params": {"note": note_text, "category": "genel"},
                    "device_log": "Günlüğe not eklendi",
                    "reply": f"Notunuz günlüğe kaydedildi: '{note_text}'",
                }

        self.history.append({"role": "user", "content": user_text})
        self._trim_history()

        if decision is None:
            decision = self._fast_detect_intent(user_text)

        if decision is None:
            self._refresh_system_prompt()
            raw_response = self.llm.chat(self.history, format_json=True)
            decision = self._extract_json(raw_response)

        return self._finalize_action_decision(decision, user_confirmed=user_confirmed)

    def _record_none_reply(self, reply: str, apply_persona: bool = True) -> Dict[str, Any]:
        """Eylemsiz (sohbet/bilgi) yanıtını geçmişe ve bağlama kaydeder."""
        if not reply or not reply.strip():
            reply = "Anlaşıldı efendim."
        target_max_sent = 2
        try:
            from tools.adaptive_speech import adaptive_speech
            prof = adaptive_speech.get_current_profile()
            if prof.get("enabled", True):
                target_max_sent = max(1, min(4, int(prof.get("max_sentences", 2))))
        except Exception:
            pass
        final_reply = (
            self.proactive_advisor.apply_persona_style(reply, max_sentences=target_max_sent)
            if apply_persona
            else reply
        )
        self.last_action_context = {
            "action": "none",
            "params": {},
            "result": None,
            "reply": final_reply,
            "timestamp": time.time(),
        }
        self.history.append({"role": "assistant", "content": final_reply})
        self._trim_history()
        return {
            "status": "SUCCESS",
            "action": "none",
            "reply": final_reply,
            "full_read": target_max_sent >= 4,
        }

    def _finalize_action_decision(
        self,
        decision: Dict[str, Any],
        user_confirmed: bool = False,
        fallback_stream_reply: str = "",
    ) -> Dict[str, Any]:
        """Kararı güvenlik kurallarından geçirir, eylemi yürütür ve zengin HUD yanıtını üretir."""
        action_name = decision.get("action", "none")
        params = decision.get("params", {}) or {}
        device_log = decision.get("device_log", "")
        reply = decision.get("reply", "")

        if action_name == "none" or not action_name:
            if not reply or not reply.strip():
                reply = fallback_stream_reply or "Anlaşıldı efendim."
            return self._record_none_reply(reply, apply_persona=not bool(fallback_stream_reply))

        if action_name == "summarize_document":
            doc_ref = str(params.get("document") or params.get("path") or "")
            resolved = self.document_reader.resolve_document_path(doc_ref)
            if resolved:
                params["path"] = str(resolved)
            elif doc_ref.startswith("C:\\") or doc_ref.startswith("c:\\") or "/" in doc_ref or "\\" in doc_ref:
                params["path"] = doc_ref

        status, reason = self.guardrails.evaluate(action_name, params)

        if status == ActionStatus.FORBIDDEN:
            self.log_device_change(f"ENGELLENDİ: {action_name}", "danger")
            blocked_reply = f"Güvenlik Engeli: Bu işlem güvenlik politikamız gereği kesinlikle yasaklanmıştır. ({reason})"
            self.history.append({"role": "assistant", "content": blocked_reply})
            self._trim_history()
            return {"status": "FORBIDDEN", "action": action_name, "reason": reason, "reply": blocked_reply}

        if status == ActionStatus.CONFIRM_REQUIRED and not user_confirmed:
            self.pending_action = {
                "action": action_name,
                "params": params,
                "device_log": device_log or self._default_device_log(action_name, params),
                "reply": reply,
            }
            self.log_device_change(f"Onay Bekliyor: {action_name}", "warning")
            confirm_prompt = (
                f"Onay Gerekiyor: {reason}\n"
                "Bu işlemi onaylıyor musunuz efendim? ('Onaylıyorum' veya 'İptal' yazabilirsiniz)"
            )
            self.history.append({"role": "assistant", "content": confirm_prompt})
            self._trim_history()
            return {
                "status": "CONFIRM_REQUIRED",
                "action": action_name,
                "params": params,
                "reason": reason,
                "reply": confirm_prompt,
            }

        execution_result = self._execute_action(action_name, params)
        log_label = device_log or self._default_device_log(action_name, params)
        self.log_device_change(log_label, "success")

        is_full_read = action_name in (
            "analyze_screen", "analyze_webcam", "analyze_clipboard",
            "summarize_document", "read_emails", "run_macro",
            "evening_shutdown_routine", "get_daily_debrief",
            "read_news_ticker", "get_news_briefing", "convene_agent_council",
            "get_finance_summary", "stop_meeting_scribe",
            "get_screen_time_report", "check_web_watches",
        )
        target_max_sent = 10 if is_full_read else 2
        if not is_full_read:
            try:
                from tools.adaptive_speech import adaptive_speech
                prof = adaptive_speech.get_current_profile()
                if prof.get("enabled", True):
                    target_max_sent = max(1, min(4, int(prof.get("max_sentences", 2))))
            except Exception:
                pass
        # Mevcut test beklentisi olan max 2 cümle sınırını etkilememek için yalnızca Detaylı Analiz/full_read veya sohbet yanıtında adaptif sınırı uygula
        persona_max = target_max_sent if (is_full_read or target_max_sent > 2 or action_name == "none") else 2
        final_reply = self.proactive_advisor.apply_persona_style(execution_result or reply, max_sentences=persona_max)

        self.last_action_context = {
            "action": action_name,
            "params": params,
            "result": execution_result,
            "reply": final_reply,
            "timestamp": time.time(),
        }
        self.history.append({"role": "assistant", "content": final_reply})
        self._trim_history()

        resp: Dict[str, Any] = {
            "status": "EXECUTED",
            "action": action_name,
            "result": execution_result,
            "reply": final_reply,
            "full_read": is_full_read,
        }
        if action_name == "set_hud_theme":
            resp["theme"] = self.customization_manager.get_current_theme()
        wave7_extra = getattr(self, "_last_wave7_extra", None)
        if isinstance(wave7_extra, dict):
            resp.update(wave7_extra)
            setattr(self, "_last_wave7_extra", None)
        if action_name == "convene_agent_council" and resp.get("council_reply"):
            council_text = resp.pop("council_reply")
            resp["reply"] = council_text
            if self.history and self.history[-1].get("role") == "assistant":
                self.history[-1]["content"] = council_text
        if action_name == "solve_math" and hasattr(self, "stem_solver"):
            q = str(params.get("query", ""))
            math_info = self.stem_solver.solve_math_expression(q)
            if math_info.get("plot_data"):
                resp["plot_data"] = math_info.get("plot_data")
            if math_info.get("plot_3d_data"):
                resp["plot_3d_data"] = math_info.get("plot_3d_data")
            if math_info.get("spoken_reply"):
                resp["spoken_reply"] = math_info.get("spoken_reply")
        if action_name == "get_technical_analysis" and hasattr(self, "finance_manager"):
            sym = str(params.get("symbol", "BTC"))
            tech_info = self.finance_manager.get_technical_analysis_report(sym)
            if tech_info.get("indicators"):
                resp["technical_data"] = tech_info
            if tech_info.get("spoken_reply"):
                resp["spoken_reply"] = tech_info.get("spoken_reply")
        if action_name == "solve_screen_problem":
            resp["spoken_reply"] = "Ekrandaki soruyu analiz edip çözüm adımlarını ve sonucunu ekrana yansıttım efendim."
        if resp.get("spoken_reply"):
            resp["spoken_reply"] = enforce_jarvis_plain_text(resp["spoken_reply"], max_sentences=2)
        return resp

    def process_input_stream(self, user_text: str, user_confirmed: bool = False):
        """
        Faz 3.1: Gerçek Zamanlı Akışlı (Streaming) İşleme Motoru.
        Hızlı komutlar (0ms) doğrudan tek seferde döner.
        Bulut LLM konuşmalarında tokenlar geldikçe oluşan cümleler (sentence) anında yield edilir;
        böylece ilk sesin duyulma süresi ~350 milisaniyeye iner.
        """
        # 1. Bekleyen onay veya slot doldurma varsa veya hızlı yönlendirici yakalarsa doğrudan çalıştır
        if self.pending_action or self.pending_slot or self._fast_detect_intent(user_text) is not None:
            res = self.process_input(user_text, user_confirmed=user_confirmed)
            yield {"type": "complete", "result": res}
            return

        try:
            from tools.adaptive_speech import adaptive_speech
            from tools.notification_center import notification_center
            adaptive_speech.record_user_utterance(user_text, dnd_active=notification_center.is_dnd_active())
        except Exception:
            pass

        # 2. Bulut LLM çağrısı gerekiyorsa SSE akışı ile dinle
        self._refresh_system_prompt()
        self.history.append({"role": "user", "content": user_text})
        self._trim_history()

        accumulated = ""
        inside_reply = False
        reply_buffer = ""
        emitted_idx = 0

        for token in self.llm.chat_stream(self.history, format_json=True):
            accumulated += token
            if not inside_reply:
                marker = '"reply": "'
                idx = accumulated.find(marker)
                if idx != -1:
                    inside_reply = True
                    reply_buffer = accumulated[idx + len(marker):]
                elif len(accumulated.strip()) > 10 and not accumulated.strip().startswith("{"):
                    inside_reply = True
                    reply_buffer = accumulated
            else:
                reply_buffer += token

            if inside_reply:
                if reply_buffer.endswith('"\n}') or reply_buffer.endswith('"}') or (reply_buffer.endswith('"') and len(reply_buffer) > 10):
                    clean_end = reply_buffer.rstrip('"\n} ')
                    remaining = clean_end[emitted_idx:].strip()
                    if remaining:
                        yield {"type": "sentence", "text": remaining}
                        emitted_idx += len(clean_end[emitted_idx:])
                else:
                    unemitted = reply_buffer[emitted_idx:]
                    for punct in [". ", "! ", "? ", ".\n", "!\n", "?\n"]:
                        if punct in unemitted:
                            p_pos = unemitted.find(punct) + 1
                            sent = unemitted[:p_pos].strip()
                            if sent and len(sent) > 2:
                                yield {"type": "sentence", "text": sent}
                                emitted_idx += p_pos
                                unemitted = reply_buffer[emitted_idx:]

        # 3. Akış tamamlandı, JSON ve eylem çözümleme
        decision = self._extract_json(accumulated)
        stream_fallback = reply_buffer.rstrip('"\n} ').strip()
        final_resp = self._finalize_action_decision(
            decision,
            user_confirmed=user_confirmed,
            fallback_stream_reply=stream_fallback,
        )
        yield {"type": "complete", "result": final_resp}

    def confirm_pending(self, approved: bool, security_passphrase: str = "") -> Dict[str, Any]:
        if not self.pending_action:
            return {"status": "NONE", "reply": "Bekleyen bir onay işlemi bulunmuyor."}

        pending = self.pending_action
        action_name = pending["action"]
        params = pending["params"]

        if approved:
            try:
                from tools.voice_security import voice_security_guard
                sec_check = voice_security_guard.verify_sensitive_action(
                    action_name,
                    passphrase_text=security_passphrase,
                    face_guard=getattr(self, "face_guard", None),
                )
                if not sec_check.get("verified"):
                    msg = f"Güvenlik Kilidi: {sec_check.get('reason', 'Kimlik doğrulaması gerekiyor.')} Lütfen güvenlik parolanızı söyleyin veya yazın efendim."
                    self.history.append({"role": "assistant", "content": msg})
                    self._trim_history()
                    return {"status": "AUTH_REQUIRED", "action": action_name, "reply": msg}
            except Exception:
                pass

        self.pending_action = None

        if not approved:
            self.log_device_change(f"İptal Edildi: {action_name}", "info")
            msg = self.proactive_advisor.apply_persona_style(f"{action_name} işlemi isteğiniz üzerine iptal edildi efendim.")
            self.history.append({"role": "assistant", "content": msg})
            self._trim_history()
            return {"status": "CANCELLED", "action": action_name, "reply": msg}

        res = self._execute_action(action_name, params)
        log_label = pending.get("device_log") or self._default_device_log(action_name, params)
        self.log_device_change(log_label, "success")
        msg = self.proactive_advisor.apply_persona_style(f"Onayınız alındı efendim. {res}")
        self.last_action_context = {
            "action": action_name,
            "params": params,
            "result": res,
            "reply": msg,
            "timestamp": time.time(),
        }
        self.history.append({"role": "assistant", "content": msg})
        self._trim_history()
        return {"status": "EXECUTED", "action": action_name, "result": res, "reply": msg}

    def _default_device_log(self, action_name: str, params: Dict[str, Any]) -> str:
        mapping = {
            "get_time": "Sistem saati sorgulandı",
            "get_weather": f"Hava durumu: {params.get('location', '')}",
            "get_system_stats": "Sistem kaynak analizi yapıldı",
            "set_volume": f"Ses seviyesi: %{params.get('level', '')}",
            "set_brightness": f"Ekran parlaklığı: %{params.get('level', '')}",
            "open_app": f"Uygulama açıldı: {params.get('app_name', '')}",
            "play_spotify": f"Spotify: {params.get('query', 'Parça başlatıldı')}",
            "network_ping_test": "Ağ gecikmesi ve ping testi yapıldı",
            "manage_windows": f"Pencere yönetimi: {params.get('operation', '')}",
            "control_media": f"Medya kontrolü: {params.get('command', '')}",
            "lock_pc": "Bilgisayar oturumu kilitlendi",
            "sleep_pc": "Uyku modu başlatıldı",
            "shutdown_pc": "Bilgisayar kapatma zamanlandı",
            "restart_pc": "Bilgisayar yeniden başlatma zamanlandı",
            "cancel_shutdown": "Zamanlı kapatma iptal edildi",
            "get_top_processes": "En çok kaynak tüketen işlemler listelendi",
            "analyze_screen": "Ekran görüntüsü analiz edildi",
            "analyze_webcam": "Web kamerası analiz edildi",
            "analyze_clipboard": "Pano (Clipboard) içeriği işlendi",
            "play_or_search_web": f"Web/Medya açıldı: {params.get('query', '')}",
            "get_market_rates": "Canlı döviz ve altın kurları sorgulandı",
            "get_finance_summary": "BtcTurk sepeti ve kâr marjı sorgulandı",
            "set_portfolio_asset": f"Portföy güncellendi: {params.get('amount', '')} {params.get('asset', '')}",
            "set_portfolio_assets_batch": f"Portföy güncellendi ({len(params.get('assets', []))} varlık)",
            "remove_portfolio_asset": f"Portföyden silindi: {params.get('asset', '')}",
            "get_metals_rates": "Canlı altın ve gümüş fiyatları sorgulandı",
            "execute_btcturk_order": f"BtcTurk emri ({params.get('pair', '')})",
            "get_news_briefing": "Güncel haber brifingi alındı",
            "research_topic": f"Wikipedia araştırması: {params.get('topic', '')}",
            "read_emails": "Gmail gelen kutusu kontrol edildi",
            "draft_email": "Gmail e-posta taslağı kaydedildi",
            "send_email": f"E-posta gönderildi: {params.get('to', '')}",
            "send_telegram": "Telegram bildirimi gönderildi",
            "send_whatsapp": "WhatsApp masaüstü mesajı açıldı",
            "add_calendar_event": f"Takvime eklendi: {params.get('title', '')}",
            "list_calendar_events": "Takvim ajandası listelendi",
            "delete_calendar_event": "Takvim etkinliği silindi",
            "save_memory": "Kişisel hafızaya bilgi eklendi",
            "recall_memory": "Kişisel hafıza okundu",
            "forget_memory": "Hafıza kaydı silindi",
            "set_reminder": f"Zamanlayıcı kuruldu: {params.get('text', '')}",
            "set_alarm_at_time": f"Saatlik alarm kuruldu: {params.get('target_time', '')}",
            "cancel_reminders": "Aktif alarmlar iptal edildi",
            "list_reminders": "Zamanlayıcılar listelendi",
            "summarize_document": f"Belge özetlendi: {params.get('document', '')}",
            "organize_folder": f"Klasör düzenlendi: {params.get('folder', 'Downloads')}",
            "run_macro": f"Makro çalıştırıldı: {params.get('scenario', '')}",
            "start_pomodoro": f"Pomodoro başlatıldı ({params.get('duration_minutes', 25)} dk)",
            "start_break": f"Pomodoro molası ({params.get('duration_minutes', 5)} dk)",
            "stop_pomodoro": "Pomodoro seansı durduruldu",
            "get_pomodoro_status": "Pomodoro istatistikleri sorgulandı",
            "set_hud_theme": f"HUD Teması: {params.get('theme', 'classic')}",
            "add_custom_shortcut": f"Özel kısayol eklendi: {params.get('trigger', '')}",
            "remove_custom_shortcut": f"Özel kısayol silindi: {params.get('trigger', '')}",
            "list_custom_shortcuts": "Özel kısayollar listelendi",
            "run_custom_shortcut": f"Özel kısayol çalıştırıldı: {params.get('trigger', '')}",
            # Yeni Özellikler (8, 9, 11, 14, 18, 19, 27, 29)
            "add_journal_note": "Not defterine yeni not eklendi",
            "list_journal_notes": "Not defteri listelendi",
            "search_journal_notes": f"Not araması: {params.get('query', '')}",
            "export_journal": "Günlük Markdown formatına aktarıldı",
            "delete_journal_note": f"Not silindi: #{params.get('note_id', '')}",
            "log_habit": f"Alışkanlık ilerlemesi kaydedildi: {params.get('habit_name', '')}",
            "get_habit_status": "Alışkanlık durumu raporlandı",
            "add_habit": f"Yeni hedef tanımlandı: {params.get('name', '')}",
            "enable_dnd": "Rahatsız Etme (DND) modu etkinleştirildi",
            "disable_dnd": "Rahatsız Etme (DND) modu kapatıldı",
            "read_notifications": "Bildirim çekmecesi okundu",
            "clear_notifications": "Bildirim çekmecesi temizlendi",
            "toggle_adaptive_speech": "Adaptif konuşma hızı güncellendi",
            "get_adaptive_speech_status": "Adaptif konuşma profili sorgulandı",
            "start_focus_blocker": "Odak engelleyici aktif edildi",
            "stop_focus_blocker": "Odak engelleyici durduruldu",
            "get_focus_status": "Odak durumu sorgulandı",
            "close_distracting_apps": "Dikkat dağıtıcı uygulamalar kapatıldı",
            "translate_text": f"Çeviri ({params.get('target_lang', 'en')}): {str(params.get('text', ''))[:20]}",
            "list_app_volumes": "Uygulama ses mikseri listelendi",
            "set_app_volume": f"Uygulama sesi: {params.get('app_name', '')} %{params.get('volume', '')}",
            "mute_app": f"Uygulama susturma: {params.get('app_name', '')}",
            "get_git_status": "Git durumu kontrol edildi",
            "get_git_commits": "Git commit geçmişi listelendi",
            "get_git_diff": "Git diff özeti alındı",
            "start_sentry": "Nöbetçi modu (kamera) aktif edildi",
            "stop_sentry": "Nöbetçi modu durduruldu",
            "get_sentry_status": "Nöbetçi modu durumu sorgulandı",
            "add_expense": f"Harcama eklendi: {params.get('amount', '')} TL",
            "get_expense_summary": f"Harcama özeti alındı ({params.get('period', '')})",
            "list_expenses": "Son harcamalar listelendi",
            "delete_expense": f"Harcama silindi: #{params.get('expense_id', '')}",
            "list_monitors": "Monitörler listelendi",
            "move_window_to_monitor": f"Pencere Monitör {params.get('monitor', 2)}'e taşındı",
            "flip_coin": "Yazı-tura atıldı",
            "pick_decision_option": "Seçenekler arasından kura çekildi",
            "analyze_decision": f"Karar analizi: {params.get('option_a', '')} vs {params.get('option_b', '')}",
            "check_hardware_snooping": "Donanım erişim güvenliği denetlendi",
            "set_matrix_mode": f"Matrix modu: {'Açık' if params.get('enabled', True) else 'Kapalı'}",
            "set_startup": f"Windows başlangıç: {'Açık' if params.get('enabled', True) else 'Kapalı'}",
            "get_startup_status": "Başlangıç durumu sorgulandı",
            "convert_unit": "Birim dönüştürüldü",
            "start_project_timer": f"Proje kronometresi: {params.get('project', '')}",
            "stop_project_timer": "Proje kronometresi durduruldu",
            "get_project_time_status": "Proje çalışma süresi sorgulandı",
            "get_next_meeting_countdown": "Toplantı geri sayımı sorgulandı",
            "add_scratchpad_note": "Karalama notu kaydedildi",
            "list_scratchpad_notes": "Karalama notları okundu",
            "delete_scratchpad_note": f"Karalama notu silindi: #{params.get('note_id', '')}",
            "clear_scratchpad_notes": "Karalama notları temizlendi",
            # Paket 1, 3, 4 Uzman Araçları
            "set_persona_mode": f"Kişilik Modu: {params.get('mode', '')}",
            "get_persona_mode": "Kişilik durumu sorgulandı",
            "toggle_proactive": f"Proaktif Bekçi: {'Açık' if params.get('enabled', True) else 'Kapalı'}",
            "solve_math": f"Matematik çözümü: {str(params.get('query', ''))[:25]}",
            "solve_screen_problem": "Ekrandaki soru çözümlendi",
            "get_technical_analysis": f"Teknik Analiz: {params.get('symbol', 'BTC')}",
            # J.A.R.V.I.S. v4.0 Yeni Yetenekler (#1, #4, #7, #8, #9, #12, #14, #15, #16)
            "register_user_face": "Yüz biyometrisi kaydedildi",
            "start_face_guard": "Yüz bekçisi & otomatik kilit aktif",
            "stop_face_guard": "Yüz bekçisi durduruldu",
            "get_face_guard_status": "Yüz bekçisi durumu denetlendi",
            "gui_click_target": f"Görsel arayüz tıklaması: {params.get('target', '')}",
            "gui_click_and_type": f"Görsel metin girişi: {params.get('target', '')}",
            "start_live_translation": f"Canlı toplantı çevirisi: {params.get('target_lang', 'tr')}",
            "stop_live_translation": "Canlı toplantı çevirisi durduruldu",
            "scan_network_radar": "Ev ağı radarı tarandı",
            "trust_network_devices": "Ağdaki cihazlar güvenilir işaretlendi",
            "send_telegram_document": f"Telefona dosya gönderildi: {params.get('file_path', '')}",
            "send_screen_to_telegram": "TELEFON KÖPRÜSÜ: Anlık ekran görüntüsü Telegram'a iletiliyor",
            "start_vision": "VİZYON MOTORU: Holografik el takibi ve jest katmanı başlatılıyor",
            "stop_vision": "VİZYON MOTORU: Holografik el takibi katmanı devre dışı bırakılıyor",
            "simulate_dca_or_target": f"DCA Simülasyonu: {params.get('asset', '')}",
            "add_price_alert": f"Fiyat alarmı kuruldu: {params.get('asset', '')} {params.get('target_price', '')} TL",
            "list_price_alerts": "Fiyat alarmları listelendi",
            "remove_price_alert": f"Fiyat alarmı silindi: {params.get('alert_id_or_asset', '')}",
            "get_market_sentiment": f"Piyasa duygu analizi: {params.get('asset', 'GENEL')}",
            "start_quiz": f"Sınav / Mülakat oturumu: {params.get('topic', '')}",
            "evaluate_quiz_answer": "Sınav cevabı değerlendirildi",
            "stop_quiz": "Sınav oturumu sonlandırıldı",
            # Wave 8 (#3, #5, #6, #7, #8, #9)
            "start_meeting_scribe": f"Ders/Toplantı kaydı başladı: {params.get('title', '')}",
            "stop_meeting_scribe": "Ders/Toplantı özeti çıkarıldı",
            "list_meeting_notes": "Toplantı notları listelendi",
            "toggle_barge_in": "Söz kesme (Barge-In) güncellendi",
            "toggle_voice_security": "Sesli kimlik kilidi güncellendi",
            "set_security_passphrase": "Güvenlik parolası değiştirildi",
            "get_voice_security_status": "Kimlik kilidi durumu denetlendi",
            "activate_workspace_profile": f"Çalışma alanı: {params.get('profile', '')}",
            "list_workspace_profiles": "Çalışma alanı profilleri listelendi",
            "send_telegram_control_panel": "Telegram kontrol paneli gönderildi",
            "get_screen_time_report": "Günlük ekran süresi raporu oluşturuldu",
            "add_web_watch": f"Web/Fiyat takibi eklendi: {params.get('label', '')}",
            "list_web_watches": "Web/Fiyat takipleri listelendi",
            "remove_web_watch": f"Web/Fiyat takibi silindi: {params.get('target', '')}",
            "check_web_watches": "Web/Fiyat takipleri kontrol edildi",
        }
        return mapping.get(action_name, f"İşlem: {action_name}")

    def _execute_action(self, action_name: str, params: Dict[str, Any]) -> str:
        """İzin verilen eylemi merkezi eylem dağıtıcı üzerinden çalıştırır."""
        from core.action_dispatcher import dispatch_action
        return dispatch_action(self, action_name, params)
