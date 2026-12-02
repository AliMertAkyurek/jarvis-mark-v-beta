"""
Ortak JSON Veri Deposu (tools/json_store.py)
Neden (DRY): Not defteri, alışkanlık takipçisi, harcama takipçisi gibi modüllerin
hepsi 'data/*.json' dosyasını okuyup yazıyor. Bu tekrar eden mantık tek bir sınıfta toplandı.
Bozuk/eksik dosyada sistem çökmez, varsayılan değere döner ve hata loglanır.
"""

import os
import json
import threading
from pathlib import Path
from typing import Any, Callable
from core.logger import logger

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"
DATA_DIR.mkdir(parents=True, exist_ok=True)


def get_data_file_path(file_name: str) -> Path:
    """
    Test modundayken (JARVIS_TEST_MODE=1) gerçek kullanıcı verilerini (data/*.json)
    kirletmemek için data/test/ alt dizinini kullanır.
    """
    if os.environ.get("JARVIS_TEST_MODE") == "1":
        test_dir = DATA_DIR / "test"
        test_dir.mkdir(parents=True, exist_ok=True)
        return test_dir / file_name
    return DATA_DIR / file_name


class JsonStore:
    """Tek bir JSON dosyasını thread-safe şekilde okuyup yazar."""

    def __init__(self, file_name: str, default_factory: Callable[[], Any]):
        self.file_name = file_name
        self._default_factory = default_factory
        self._lock = threading.Lock()
        if not self.path.exists():
            self.save(self._default_factory())

    @property
    def path(self) -> Path:
        return get_data_file_path(self.file_name)

    def load(self) -> Any:
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            expected_type = type(self._default_factory())
            if isinstance(data, expected_type):
                return data
            logger.warning({"file": self.path.name}, "Json store type mismatch, using default")
        except Exception as e:
            logger.error({"file": self.path.name, "error": str(e)}, "Json store read failed")
        return self._default_factory()

    def save(self, data: Any) -> None:
        with self._lock:
            self.path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
