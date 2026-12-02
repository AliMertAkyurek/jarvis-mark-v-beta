"""
Jarvis Yapılandırılmış Loglama Modülü (core/logger.py)
AGENTS.md kuralına uygun olarak düşük kardinaliteli (sabit mesajlı, bağlam verili)
hata ve bilgi kayıtlarını yönetir.
"""

import json
import logging
import datetime
from pathlib import Path
from typing import Dict, Any, Optional

BASE_DIR = Path(__file__).resolve().parent.parent
LOG_DIR = BASE_DIR / "logs"
LOG_DIR.mkdir(parents=True, exist_ok=True)


class StructuredLogger:
    """
    Sabit mesaj dizeleriyle yapılandırılmış JSON/anahtar-değer loglaması yapar.
    Neden: Dağınık metin birleştirmeleri yerine hata ayıklamayı ve izlenebilirliği
    kolaylaştırmak için bağlam verisi (context) ile mesajı birbirinden ayırır.
    """

    def __init__(self, log_file: Optional[Path] = None):
        self.log_path = log_file or (LOG_DIR / "jarvis_app.log")
        self._logger = logging.getLogger("JarvisStructuredLogger")
        self._logger.setLevel(logging.INFO)

        if not self._logger.handlers:
            handler = logging.FileHandler(self.log_path, encoding="utf-8")
            formatter = logging.Formatter("%(message)s")
            handler.setFormatter(formatter)
            self._logger.addHandler(handler)

    def _write(self, level: str, context: Dict[str, Any], message: str) -> None:
        entry = {
            "timestamp": datetime.datetime.now().isoformat(timespec="seconds"),
            "level": level,
            "message": message,
            "context": context,
        }
        try:
            self._logger.info(json.dumps(entry, ensure_ascii=False))
        except Exception:
            pass

    def debug(self, context: Dict[str, Any], message: str) -> None:
        """Hata ayıklama seviyesinde sabit mesajlı kayıt düşer."""
        self._write("DEBUG", context, message)

    def info(self, context: Dict[str, Any], message: str) -> None:
        """Bilgi seviyesinde sabit mesajlı kayıt düşer."""
        self._write("INFO", context, message)

    def warning(self, context: Dict[str, Any], message: str) -> None:
        """Uyarı seviyesinde sabit mesajlı kayıt düşer."""
        self._write("WARNING", context, message)

    def error(self, context: Dict[str, Any], message: str) -> None:
        """Hata seviyesinde sabit mesajlı kayıt düşer."""
        self._write("ERROR", context, message)


logger = StructuredLogger()
