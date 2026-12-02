"""
Özellik 31 & 33: HUD Tema Değiştirici ve Kişisel Kısayol / Özel Komut Yöneticisi (tools/customization_manager.py)
Neden:
- Özellik 31: Kullanıcının sesle veya HUD üzerinden Iron Man zırh temaları
  (Klasik Mavi Mark III, Hulkbuster Altın/Kırmızı, Stealth Gece Yeşili) arasında geçiş yapmasını sağlar.
- Özellik 33: Kullanıcının kendi özel sesli kısayollarını ('oyun modu dediğimde sesi 80 yap ve hesap makinesini aç')
  tanımlayıp tek cümleyle zincirleme çalıştırmasını sağlar.
"""

import json
import yaml
from pathlib import Path
from typing import Dict, List, Any, Optional
from core.logger import logger

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"
DATA_DIR.mkdir(parents=True, exist_ok=True)
SHORTCUTS_FILE = DATA_DIR / "custom_shortcuts.json"
SETTINGS_FILE = BASE_DIR / "config" / "settings.yaml"

SUPPORTED_THEMES = {
    "classic": "Mark III Klasik Mavi",
    "ultron": "Ultron Kırmızı",
    "hulkbuster": "Hulkbuster Altın ve Kırmızı",
    "stealth": "Stealth Gece Yeşili",
}


class CustomizationManager:
    """
    HUD temasını (Özellik 31) ve kullanıcı tanımlı özel sesli kısayolları (Özellik 33) yönetir.
    """

    def __init__(self):
        if not SHORTCUTS_FILE.exists():
            # Varsayılan örnek kısayollar
            default_shortcuts = {
                "oyun modu": ["sesi 80 yap", "parlaklığı 90 yap"],
                "gece modu": ["stealth moduna geç", "sesi 25 yap", "parlaklığı 30 yap"],
                "toplantı hazırlığı": ["takvimimi oku", "okunmamış maillerimi kontrol et"],
            }
            SHORTCUTS_FILE.write_text(
                json.dumps(default_shortcuts, ensure_ascii=False, indent=2), encoding="utf-8"
            )

    # ==========================================================
    # ÖZELLİK 31: HUD TEMA DEĞİŞTİRİCİ (IRON MAN MODLARI)
    # ==========================================================
    def get_current_theme(self) -> str:
        """Aktif HUD temasını settings.yaml içerisinden okur."""
        try:
            if SETTINGS_FILE.exists():
                cfg = yaml.safe_load(SETTINGS_FILE.read_text(encoding="utf-8")) or {}
                theme = str(cfg.get("ui", {}).get("theme", "classic")).lower()
                if theme in SUPPORTED_THEMES:
                    return theme
        except Exception as e:
            logger.error({"error": str(e)}, "Failed to read HUD theme")
        return "classic"

    def set_theme(self, theme_name: str) -> str:
        """
        HUD temasını değiştirir ve settings.yaml dosyasına kaydeder.
        Desteklenen değerler: 'classic', 'hulkbuster', 'stealth'
        """
        raw = (theme_name or "").strip().lower()
        resolved = "classic"
        if any(k in raw for k in ["ultron", "kırmızı", "crimson", "kızıl", "red"]):
            resolved = "ultron"
        elif any(k in raw for k in ["hulkbuster", "kırmızı altın", "altın", "gold", "hulk"]):
            resolved = "hulkbuster"
        elif any(k in raw for k in ["stealth", "gizli", "gece", "yeşil", "green", "night"]):
            resolved = "stealth"
        elif any(k in raw for k in ["classic", "klasik", "mavi", "mark", "blue", "varsayılan"]):
            resolved = "classic"
        elif raw in SUPPORTED_THEMES:
            resolved = raw

        try:
            cfg: Dict[str, Any] = {}
            if SETTINGS_FILE.exists():
                cfg = yaml.safe_load(SETTINGS_FILE.read_text(encoding="utf-8")) or {}
            cfg.setdefault("ui", {})["theme"] = resolved
            SETTINGS_FILE.write_text(
                yaml.safe_dump(cfg, allow_unicode=True, sort_keys=False), encoding="utf-8"
            )
            label = SUPPORTED_THEMES[resolved]
            logger.info({"theme": resolved}, "HUD theme updated")
            return f"HUD arayüz teması '{label}' olarak değiştirildi efendim."
        except Exception as e:
            logger.error({"error": str(e)}, "Failed to update HUD theme")
            return "HUD teması güncellenirken bir hata oluştu efendim."

    # ==========================================================
    # ÖZELLİK 33: KİŞİSEL KISAYOL / ÖZEL KOMUT TANIMLAMA
    # ==========================================================
    def _load_shortcuts(self) -> Dict[str, List[str]]:
        try:
            data = json.loads(SHORTCUTS_FILE.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                return data
        except Exception:
            pass
        return {}

    def _save_shortcuts(self, shortcuts: Dict[str, List[str]]) -> None:
        SHORTCUTS_FILE.write_text(
            json.dumps(shortcuts, ensure_ascii=False, indent=2), encoding="utf-8"
        )

    @staticmethod
    def _normalize_trigger(trigger: str) -> str:
        return (trigger or "").strip().lower().strip("'\".,!?")

    def add_shortcut(self, trigger: str, actions_input: Any) -> str:
        """
        Yeni bir kişisel sesli kısayol tanımlar.
        actions_input: virgül veya 've' ile ayrılmış komut dizisi ya da liste.
        """
        norm_trigger = self._normalize_trigger(trigger)
        if not norm_trigger or len(norm_trigger) < 2:
            return "Lütfen geçerli bir kısayol tetikleyici adı belirtin efendim."

        if isinstance(actions_input, list):
            actions = [str(a).strip() for a in actions_input if str(a).strip()]
        else:
            raw_str = str(actions_input or "").strip()
            # 've', virgül veya noktalı virgül ile ayrılmış alt komutları ayır
            parts = []
            for chunk in raw_str.replace(";", ",").split(","):
                for sub in chunk.split(" ve "):
                    cleaned = sub.strip().strip("'\".,")
                    if cleaned:
                        parts.append(cleaned)
            actions = parts

        if not actions:
            return "Kısayol için çalıştırılacak en az bir eylem belirtmelisiniz efendim."

        shortcuts = self._load_shortcuts()
        shortcuts[norm_trigger] = actions
        self._save_shortcuts(shortcuts)
        logger.info({"trigger": norm_trigger, "action_count": len(actions)}, "Custom shortcut saved")
        joined = ", ".join(f"'{a}'" for a in actions)
        return (
            f"Özel komut kaydedildi efendim. '{norm_trigger}' dediğinizde sırasıyla şu işlemler "
            f"çalıştırılacak: {joined}."
        )

    def remove_shortcut(self, trigger: str) -> str:
        """Kayıtlı bir özel kısayolu siler."""
        norm_trigger = self._normalize_trigger(trigger)
        shortcuts = self._load_shortcuts()
        if norm_trigger in shortcuts:
            del shortcuts[norm_trigger]
            self._save_shortcuts(shortcuts)
            logger.info({"trigger": norm_trigger}, "Custom shortcut removed")
            return f"'{norm_trigger}' özel komutu silindi efendim."
        return f"'{norm_trigger}' adında kayıtlı bir özel komut bulunamadı efendim."

    def list_shortcuts(self) -> str:
        """Tanımlı tüm özel kısayolları listeler."""
        shortcuts = self._load_shortcuts()
        if not shortcuts:
            return "Henüz tanımlanmış özel bir sesli kısayolunuz bulunmuyor efendim."

        items = [f"'{k}' -> [{', '.join(v)}]" for k, v in shortcuts.items()]
        return f"Tanımlı {len(shortcuts)} özel kısayolunuz var efendim: " + "; ".join(items) + "."

    def match_shortcut(self, user_text: str) -> Optional[List[str]]:
        """
        Kullanıcı girdisi tanımlı bir özel kısayolla eşleşiyorsa alt komut listesini döner.
        """
        norm = self._normalize_trigger(user_text)
        # 'oyun modunu başlat', 'oyun modu çalıştır' gibi ekleri temizle
        for suffix in [
            " çalıştır",
            " başlat",
            " aç",
            " aktif et",
            " etkinleştir",
            " kısayolunu çalıştır",
            " komutunu çalıştır",
        ]:
            if norm.endswith(suffix):
                norm = norm[: -len(suffix)].strip()

        shortcuts = self._load_shortcuts()
        if norm in shortcuts:
            return shortcuts[norm]
        return None
