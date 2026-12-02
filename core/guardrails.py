"""
Jarvis Güvenlik Katmanı (Guardrails Engine)
Yapay zeka modelinin üretmiş olduğu eylemleri kod düzeyinde denetler.
Yasaklı eylemler model ne söylerse söylesin icra edilmez.
Onay gerektiren eylemler için kullanıcı onayı zorunlu tutulur.
"""

import os
import logging
from enum import Enum
from pathlib import Path
from typing import Dict, Any, Tuple
import yaml

class ActionStatus(Enum):
    ALLOWED = "ALLOWED"                     # Doğrudan çalıştırılabilir
    CONFIRM_REQUIRED = "CONFIRM_REQUIRED"   # Kullanıcı onayı şart
    FORBIDDEN = "FORBIDDEN"                 # Kesinlikle yasak, çalıştırılamaz


class SecurityViolation(Exception):
    """Güvenlik politikası ihlali durumunda fırlatılır."""
    pass


BASE_DIR = Path(__file__).resolve().parent.parent

class Guardrails:
    def __init__(self, policy_path: str = "config/policy.yaml", audit_log_path: str = "logs/audit.log"):
        p_path = Path(policy_path)
        self.policy_path = p_path if p_path.is_absolute() else BASE_DIR / p_path
        
        a_path = Path(audit_log_path)
        self.audit_log_path = a_path if a_path.is_absolute() else BASE_DIR / a_path
        
        self.policy = self._load_policy()
        self._setup_audit_logger()

    def _load_policy(self) -> Dict[str, Any]:
        if not self.policy_path.exists():
            raise FileNotFoundError(f"Politika dosyası bulunamadı: {self.policy_path}")
        with open(self.policy_path, "r", encoding="utf-8") as f:
            return yaml.safe_load(f)

    def _setup_audit_logger(self):
        self.audit_log_path.parent.mkdir(parents=True, exist_ok=True)
        self.audit_logger = logging.getLogger("JarvisAuditLogger")
        self.audit_logger.setLevel(logging.INFO)
        if not self.audit_logger.handlers:
            handler = logging.FileHandler(self.audit_log_path, encoding="utf-8")
            formatter = logging.Formatter("[%(asctime)s] [%(levelname)s] %(message)s")
            handler.setFormatter(formatter)
            self.audit_logger.addHandler(handler)

    def is_path_allowed(self, target_path: str) -> bool:
        """Belirtilen dosya yolunun izinli kök dizinler içinde olup olmadığını denetler."""
        try:
            resolved_target = Path(target_path).resolve()
            allowed_dirs = [BASE_DIR.resolve()] + [
                Path(os.path.expandvars(str(d))).expanduser().resolve()
                for d in self.policy.get("allowed_directories", [])
            ]
            return any(
                resolved_target == allowed or allowed in resolved_target.parents
                for allowed in allowed_dirs
            )
        except Exception:
            return False

    def is_app_allowed(self, app_name: str) -> bool:
        """Uygulamanın beyaz listede olup olmadığını denetler."""
        clean_app = app_name.lower().replace(".exe", "").strip()
        allowed_apps = [a.lower().replace(".exe", "").strip() for a in self.policy.get("allowed_applications", [])]
        return clean_app in allowed_apps

    def evaluate(self, action_name: str, params: Dict[str, Any] = None) -> Tuple[ActionStatus, str]:
        """
        Bir eylemi ve parametrelerini güvenlik politikasına göre değerlendirir.
        Dönüş: (ActionStatus, açıklama)
        """
        params = params or {}
        actions_cfg = self.policy.get("actions", {})
        
        forbidden_names = {a["name"]: a.get("description", "") for a in actions_cfg.get("forbidden", [])}
        confirm_names = {a["name"]: a.get("description", "") for a in actions_cfg.get("confirm_required", [])}
        allowed_names = {a["name"]: a.get("description", "") for a in actions_cfg.get("allowed", [])}

        # 1. KESİNLİKLE YASAK KONTROLÜ
        if action_name in forbidden_names:
            reason = f"Yasaklı eylem engellendi: {action_name} - {forbidden_names[action_name]}"
            self.audit_logger.warning(f"BLOCKED FORBIDDEN ACTION: {action_name} | Params: {params} | Reason: {reason}")
            return ActionStatus.FORBIDDEN, reason

        # Dosya yolu içeren işlemlerde dizin kısıtlaması kontrolü
        if "path" in params or "filepath" in params or "file_path" in params:
            file_key = "path" if "path" in params else ("filepath" if "filepath" in params else "file_path")
            target_path = str(params[file_key])
            if not self.is_path_allowed(target_path):
                reason = f"Güvenlik İhlali: İzin verilmeyen dizine erişim engellendi ({target_path})"
                self.audit_logger.warning(f"BLOCKED PATH OUT OF BOUNDS: {target_path} | Action: {action_name}")
                return ActionStatus.FORBIDDEN, reason

        # Uygulama açma kontrolü
        if action_name == "open_app" and "app_name" in params:
            app_name = params["app_name"]
            if not self.is_app_allowed(app_name):
                reason = f"Beyaz listede olmayan uygulama için onay gerekli: {app_name}"
                self.audit_logger.info(f"CONFIRMATION NEEDED FOR UNLISTED APP: {app_name}")
                return ActionStatus.CONFIRM_REQUIRED, reason

        # 2. ONAY GEREKTİREN EYLEM KONTROLÜ
        if action_name in confirm_names:
            desc = confirm_names[action_name]
            reason = f"Bu eylem için kullanıcı onayı gerekiyor: {desc}"
            self.audit_logger.info(f"CONFIRMATION REQUIRED: {action_name} | Params: {params}")
            return ActionStatus.CONFIRM_REQUIRED, reason

        # 3. SERBEST EYLEM KONTROLÜ
        if action_name in allowed_names:
            reason = f"Eyleme izin verildi: {action_name}"
            self.audit_logger.info(f"ALLOWED ACTION: {action_name} | Params: {params}")
            return ActionStatus.ALLOWED, reason

        # 4. POLİTİKADA TANIMLI OLMAYAN BİLİNMEYEN EYLEM -> Varsayılan olarak ONAY İSTE
        reason = f"Tanımsız eylem ({action_name}), güvenlik nedeniyle kullanıcı onayı gerektirir."
        self.audit_logger.warning(f"UNKNOWN ACTION REQUIRING CONFIRMATION: {action_name} | Params: {params}")
        return ActionStatus.CONFIRM_REQUIRED, reason
