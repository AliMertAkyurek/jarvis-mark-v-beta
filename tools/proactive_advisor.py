"""
Paket 1: Proaktif Zeka, Kişilik Modları ve Sistem/Çalışma Bekçisi (tools/proactive_advisor.py)
Neden:
1. Jarvis'in sadece soru sorulduğunda değil, donanım darboğazlarında (yüksek RAM/CPU/sıcaklık)
   ve uzun süreli aralıksız çalışma durumlarında kullanıcıyı kendi inisiyatifiyle uyarmasını sağlar.
2. 4 farklı kişilik/üslup modunu (centilmen, askeri/taktik, gece/sessiz, akademik) yönetir ve
   kararları settings.yaml içine kalıcı kaydeder.
"""

import os
import re
import time
import yaml
import datetime
import threading
from pathlib import Path
from typing import Dict, Any, Optional
from core.logger import logger
from tools.alert_bus import alert_bus
from voice.tts import enforce_jarvis_plain_text

BASE_DIR = Path(__file__).resolve().parent.parent
SETTINGS_FILE = BASE_DIR / "config" / "settings.yaml"

VALID_PERSONA_MODES = {
    "centilmen": "Centilmen Butler (Paul Bettany J.A.R.V.I.S.)",
    "askeri": "Taktik & Askeri Raporlama (Ultra-net, 1 cümle)",
    "gece": "Gece & Dingin Mod (Sakin, fısıltı düzeyinde kısa)",
    "akademik": "Akademik & STEM Danışmanı (Formül ve analiz odaklı)",
}


class ProactiveAdvisor:
    """
    Jarvis Proaktif Zeka, Dinamik Kişilik ve Çalışma/Donanım Bekçisi.
    """

    def __init__(self, hardware_monitor=None, system_tools=None):
        self.hardware_monitor = hardware_monitor
        self.system_tools = system_tools
        self._lock = threading.Lock()

        # Varsayılan durumlar
        self.persona_mode: str = "centilmen"
        self.proactive_enabled: bool = True
        self.work_reminder_interval_min: int = 90  # 90 dakika

        # Zaman damgaları
        self.session_start_ts: float = time.time()
        self.last_break_reminder_ts: float = time.time()
        self.last_hw_warning_ts: float = 0.0

        self._load_settings()
        self._loop_started = False
        if os.environ.get("JARVIS_TEST_MODE") != "1":
            self.start_proactive_loop()

    def _load_settings(self) -> None:
        """Kayıtlı kişilik ve proaktif ayarlarını settings.yaml dosyasından okur."""
        try:
            if SETTINGS_FILE.exists():
                cfg = yaml.safe_load(SETTINGS_FILE.read_text(encoding="utf-8")) or {}
                p_cfg = cfg.get("persona", {})
                mode = str(p_cfg.get("mode", "centilmen")).lower().strip()
                if mode in VALID_PERSONA_MODES:
                    self.persona_mode = mode
                if "proactive_enabled" in p_cfg:
                    self.proactive_enabled = bool(p_cfg["proactive_enabled"])
                if "work_interval_min" in p_cfg:
                    self.work_reminder_interval_min = int(p_cfg["work_interval_min"])
        except Exception as e:
            logger.error({"error": str(e)}, "Failed to load proactive settings")

    def _save_settings(self) -> None:
        """Mevcut ayarları settings.yaml dosyasına kaydeder."""
        try:
            cfg = {}
            if SETTINGS_FILE.exists():
                cfg = yaml.safe_load(SETTINGS_FILE.read_text(encoding="utf-8")) or {}
            if "persona" not in cfg:
                cfg["persona"] = {}
            cfg["persona"]["mode"] = self.persona_mode
            cfg["persona"]["proactive_enabled"] = self.proactive_enabled
            cfg["persona"]["work_interval_min"] = self.work_reminder_interval_min

            SETTINGS_FILE.write_text(
                yaml.dump(cfg, allow_unicode=True, default_flow_style=False),
                encoding="utf-8"
            )
        except Exception as e:
            logger.error({"error": str(e)}, "Failed to save proactive settings")

    def set_persona_mode(self, mode: str) -> str:
        """Kişilik ve üslup modunu değiştirir (centilmen, askeri, gece, akademik)."""
        clean = (mode or "").lower().strip()
        target = "centilmen"
        if any(w in clean for w in ["asker", "taktik", "kısa", "net"]):
            target = "askeri"
        elif any(w in clean for w in ["gece", "sessiz", "dingin"]):
            target = "gece"
        elif any(w in clean for w in ["akademik", "bilim", "stem", "matematik"]):
            target = "akademik"
        elif any(w in clean for w in ["centilmen", "normal", "film", "klasik"]):
            target = "centilmen"

        with self._lock:
            self.persona_mode = target
            self._save_settings()

        label = VALID_PERSONA_MODES.get(target, target)
        logger.info({"persona_mode": target}, "Persona mode updated")

        if target == "askeri":
            return "Emredersiniz komutanım. Askeri taktik mod aktif."
        elif target == "gece":
            return "Gece modu devrede efendim. Sessizce nöbetteyim."
        elif target == "akademik":
            return "Akademik analiz modu devrede efendim."
        else:
            return "Standart J.A.R.V.I.S. modu devrede efendim."

    def set_persona(self, mode: str) -> str:
        """set_persona_mode için pratik takma ad."""
        return self.set_persona_mode(mode)

    @staticmethod
    def _deduplicate_greetings(text: str) -> str:
        """Metin içindeki mükerrer selamlaşmaları ve yinelenen kalıpları temizler."""
        if not text:
            return text
        greetings = ["günaydın", "iyi akşamlar", "iyi geceler", "merhaba", "tünaydın", "esenlikler"]
        for g in greetings:
            pattern = re.compile(rf"(?<=[.!?]\s)({g}\s+(?:efendim|komutanım)[!.,]?\s*)", flags=re.IGNORECASE)
            text = pattern.sub("", text)
        return text.strip()

    def apply_persona_style(self, text: str, max_sentences: int = 2) -> str:
        """Kişilik moduna göre yanıt metnini biçimlendirir ve hitapları dinamik uyarlar."""
        if not text:
            return text
        mode = self.persona_mode
        if mode == "askeri":
            # Askeri mod: "efendim" yerine "komutanım", kısa ve taktiksel rapor üslubu
            res = re.sub(r"\befendim\b", "komutanım", text, flags=re.IGNORECASE)
            res = re.sub(r"Merhaba\s+komutanım[!.]?", "Emredersiniz komutanım.", res, flags=re.IGNORECASE)
            res = re.sub(r"Size nasıl yardımcı olabilirim\??", "Görev ve talimatınızı bekliyorum.", res, flags=re.IGNORECASE)
            res = re.sub(r"Elbette\s+komutanım[.,]?", "Emredersiniz komutanım.", res, flags=re.IGNORECASE)
            res = re.sub(r"Rica ederim\s+komutanım[.,]?", "Görevimdir komutanım.", res, flags=re.IGNORECASE)
            res = re.sub(r"Başka bir arzunuz olursa buradayım\.", "Başka bir talimatınız var mı komutanım?", res, flags=re.IGNORECASE)
            cleaned = self._deduplicate_greetings(res)
        elif mode == "gece":
            # Gece modu: sakin ve dingin
            res = re.sub(r"Merhaba\s+efendim[!.]?", "İyi geceler efendim.", text, flags=re.IGNORECASE)
            cleaned = self._deduplicate_greetings(res)
        elif mode == "akademik":
            cleaned = self._deduplicate_greetings(text)
        else:
            cleaned = self._deduplicate_greetings(text)

        if mode == "centilmen":
            try:
                from tools.desktop_utilities import voice_persona_studio
                cleaned = voice_persona_studio.apply_user_title(cleaned)
            except Exception:
                pass
        return enforce_jarvis_plain_text(cleaned, max_sentences=max_sentences)

    def get_persona_status(self) -> str:
        """Mevcut kişilik modu ve proaktif bekçi durumunu özetler."""
        label = VALID_PERSONA_MODES.get(self.persona_mode, self.persona_mode)
        bekci = "Aktif" if self.proactive_enabled else "Kapalı"
        hitap = "komutanım" if self.persona_mode == "askeri" else "efendim"
        return f"Şu anda aktif kişilik modum: '{label}'. Proaktif bildirim bekçisi: {bekci} {hitap}."

    def toggle_proactive(self, enabled: Optional[bool] = None) -> str:
        """Proaktif zeka uyarılarını açar veya kapatır."""
        with self._lock:
            if enabled is None:
                self.proactive_enabled = not self.proactive_enabled
            else:
                self.proactive_enabled = bool(enabled)
            self._save_settings()

        state_str = "aktif edildi" if self.proactive_enabled else "devre dışı bırakıldı"
        hitap = "komutanım" if self.persona_mode == "askeri" else "efendim"
        return f"Proaktif sistem ve çalışma bekçisi {state_str} {hitap}."

    def get_persona_prompt_instruction(self) -> str:
        """
        Aktif kişilik moduna göre sistem promptuna eklenecek üslup kuralını döner.
        """
        now_hour = datetime.datetime.now().hour
        is_late_night = (now_hour >= 23 or now_hour < 6)

        if self.persona_mode == "askeri":
            return (
                "\n[AKTİF KİŞİLİK: TAKTİK & ASKERİ MOD]\n"
                "- Kullanıcıya KESİNLİKLE 'komutanım' diye hitap et ('efendim' ASLA KULLANMA).\n"
                "- Yanıtların son derece kısa, net, disiplinli ve taktiksel olsun (maksimum 1-2 cümle).\n"
                "- Asla nezaket süslemesi, uzatma veya gereksiz giriş-çıkış yapma. Emri veya durumu raporla.\n"
                "- NOKTALAMA VE SEMBOL YASAĞI: Ünlem işareti (!), yıldız (*), diyez (#), alt çizgi (_), ters tırnak (`), emoji KESİNLİKLE YASAK. Düz metin üret.\n"
            )
        elif self.persona_mode == "gece" or (is_late_night and self.persona_mode == "centilmen"):
            return (
                "\n[AKTİF KİŞİLİK: GECE & SAKİN J.A.R.V.I.S. MODU]\n"
                "- Saat geç olduğu için Iron Man J.A.R.V.I.S. zarafetinde sakin, kısa (1-2 kısa cümle, 8-22 kelime) yanıt ver.\n"
                "- Gereksiz kapanış sorusu ('Başka bir arzunuz var mı?', 'Nasıl yardımcı olabilirim?') veya coşku kullanma.\n"
                "- NOKTALAMA VE SEMBOL YASAĞI: Ünlem (!), yıldız (*), diyez (#), emoji KESİNLİKLE YASAK. Düz metin üret.\n"
            )
        elif self.persona_mode == "akademik":
            return (
                "\n[AKTİF KİŞİLİK: AKADEMİK & STEM DANIŞMANI]\n"
                "- Bilimsel, matematiksel ve analitik titizlikle yanıt ver.\n"
                "- Matematiksel denklemleri KaTeX/LaTeX formatında yaz; adım adım mantıksal çıkarım yap; en fazla 1-2 özlü cümlede sonucu sun.\n"
                "- NOKTALAMA VE SEMBOL YASAĞI: Ünlem (!), emoji veya liste işaretleri KESİNLİKLE YASAK. Düz metin üret.\n"
            )
        else:
            # Gerçek Iron Man J.A.R.V.I.S. (Paul Bettany / Ziya Kürküt) modu
            return (
                "\n[AKTİF KİŞİLİK: SOĞUKKANLI, ASİL & KİNAYELİ J.A.R.V.I.S.]\n"
                "- Hitap Kuralı: Türkçede DAİMA ve YALNIZCA 'Efendim' diye hitap et (Türkçede 'Sir' ASLA kullanma). İngilizcede 'Sir' kullan.\n"
                "- Kısalık & Doğrudanlık: Önce veri/sonuç, maksimum 1-2 kısa cümle (hedef 8-22 kelime). Giriş süslemesi, tekrar ve 'Başka bir arzunuz/sorunuz var mı?', 'Size nasıl yardımcı olabilirim?' gibi chatbot kapanışları YASAK.\n"
                "- İnce kinaye (Dry British Wit): Bariz veya riskli durumlarda sakin, asil ciddiyeti bozmadan tek dokunuşluk zekice kinaye yap.\n"
                "- 'Tabii ki', 'Memnuniyetle', 'Harika bir soru', 'Size hemen yardımcı oluyorum' kalıpları YASAK.\n"
                "- NOKTALAMA VE SEMBOL YASAĞI: Ünlem (!), yıldız (*), diyez (#), alt çizgi (_), ters tırnak (`), emoji veya liste işaretleri (-, 1., •) YASAK.\n"
            )

    def check_proactive_triggers(self) -> Optional[Dict[str, str]]:
        """
        Donanım telemetrisini ve çalışma süresini kontrol eder; eşikler aşılmışsa
        alert_bus kuyruğuna uyarı bırakır.
        """
        if not self.proactive_enabled:
            return None

        now = time.time()

        # 1. Donanım Telemetri Kontrolü (RAM >= 90%, GPU >= 83°C, CPU >= 92%)
        if self.hardware_monitor and (now - self.last_hw_warning_ts > 600):  # 10 dk aralık
            try:
                if hasattr(self.hardware_monitor, "get_snapshot"):
                    metrics = self.hardware_monitor.get_snapshot()
                elif hasattr(self.hardware_monitor, "get_live_metrics"):
                    metrics = self.hardware_monitor.get_live_metrics()
                else:
                    metrics = {}
                ram_pct = float(metrics.get("ram_percent", 0.0))
                cpu_pct = float(metrics.get("cpu_percent", 0.0))
                gpu_temp = float(metrics.get("gpu_temp_c", 0.0))

                warning_msg = None
                if ram_pct >= 90.0:
                    warning_msg = f"Efendim, bellek yüzde {int(ram_pct)} seviyesinde. Kaynak tüketenleri listeleyeyim mi?"
                elif gpu_temp >= 83.0:
                    warning_msg = f"Efendim, ekran kartı {int(gpu_temp)} dereceye çıktı. Soğutmayı kontrol etmenizi öneririm."
                elif cpu_pct >= 92.0:
                    warning_msg = f"Efendim, işlemci yükü yüzde {int(cpu_pct)} seviyesinde."

                if warning_msg:
                    self.last_hw_warning_ts = now
                    alert_bus.push(
                        title="Donanım Darboğazı",
                        message=warning_msg,
                        level="warning",
                        source="proactive_hw"
                    )
                    return {"type": "hardware", "message": warning_msg}
            except Exception as e:
                logger.error({"error": str(e)}, "Error in proactive hardware check")

        # 2. Aralıksız Çalışma & Mola Kontrolü (90 dakika)
        work_sec = self.work_reminder_interval_min * 60
        if now - self.last_break_reminder_ts > work_sec:
            self.last_break_reminder_ts = now
            break_msg = (
                f"Efendim, {self.work_reminder_interval_min} dakikadır aralıksız çalışıyorsunuz. "
                "Gözlerinizi dinlendirmek için 5 dakikalık kısa bir Pomodoro molası başlatmamı ister misiniz?"
            )
            alert_bus.push(
                title="Sağlık & Mola Hatırlatıcı",
                message=break_msg,
                level="info",
                source="proactive_break"
            )
            return {"type": "break", "message": break_msg}

        return None

    def start_proactive_loop(self) -> None:
        """Arka planda periyodik olarak kontrolleri çalıştıran iş parçacığı."""
        if self._loop_started:
            return
        self._loop_started = True

        def _loop():
            while True:
                try:
                    time.sleep(35.0)
                    if os.environ.get("JARVIS_TEST_MODE") == "1":
                        break
                    self.check_proactive_triggers()
                except Exception:
                    time.sleep(10.0)

        t = threading.Thread(target=_loop, daemon=True, name="JarvisProactiveLoop")
        t.start()


proactive_advisor = ProactiveAdvisor()
