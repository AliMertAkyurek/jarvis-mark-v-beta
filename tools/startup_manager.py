"""
Windows Başlangıç Yöneticisi (tools/startup_manager.py)
SOLID Prensipleri:
- Single Responsibility: Sadece Windows açılışında otomatik başlatma kayıtlarını yönetir.
- Open/Closed: Yeni kayıt mekanizmaları eklenmeye açık, mevcut API değişmez.

Neden:
- Kullanıcının "bilgisayar açıldığında Jarvis de otomatik açılsın" isteğini güvenli şekilde
  Windows Registry (HKCU\\Software\\Microsoft\\Windows\\CurrentVersion\\Run) üzerinden yönetir.
"""

import sys
import winreg
from pathlib import Path
from typing import Dict, Any
from core.logger import logger

REG_RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
APP_NAME = "JarvisAssistant"
BASE_DIR = Path(__file__).resolve().parent.parent


class StartupManager:
    """Windows açılışında J.A.R.V.I.S.'ın otomatik başlamasını yöneten sınıf."""

    def __init__(self, app_name: str = APP_NAME, base_dir: Path = BASE_DIR):
        self.app_name = app_name
        self.base_dir = base_dir

    def _get_target_command(self) -> str:
        """Başlangıçta çalıştırılacak komut dizesini döner (Tercihen Jarvis.exe, yoksa pythonw)."""
        exe_path = self.base_dir / "Jarvis.exe"
        if exe_path.exists():
            return f'"{exe_path}"'

        # Alternatif: pythonw.exe main.py
        py_exe = Path(sys.executable).with_name("pythonw.exe")
        if not py_exe.exists():
            py_exe = Path(sys.executable)
        main_py = self.base_dir / "main.py"
        return f'"{py_exe}" "{main_py}"'

    def is_startup_enabled(self) -> bool:
        """Jarvis'in başlangıçta çalışma durumunu Registry'den sorgular."""
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, REG_RUN_KEY, 0, winreg.KEY_READ) as key:
                val, _ = winreg.QueryValueEx(key, self.app_name)
                return bool(val)
        except FileNotFoundError:
            return False
        except Exception as e:
            logger.warning({"error": str(e)}, "Registry startup query failed")
            return False

    def enable_startup(self) -> Dict[str, Any]:
        """Jarvis'i Windows açılış kaydına (HKCU Run) ekler."""
        cmd = self._get_target_command()
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, REG_RUN_KEY, 0, winreg.KEY_SET_VALUE) as key:
                winreg.SetValueEx(key, self.app_name, 0, winreg.REG_SZ, cmd)
            logger.info({"app": self.app_name, "command": cmd}, "Windows startup enabled")
            return {
                "success": True,
                "enabled": True,
                "command": cmd,
                "message": "J.A.R.V.I.S. Windows açılışına başarıyla kaydedildi efendim. Bilgisayar açıldığında otomatik olarak arka planda başlayacaktır.",
            }
        except Exception as e:
            logger.error({"error": str(e)}, "Windows startup enable error")
            return {
                "success": False,
                "enabled": False,
                "message": f"Başlangıç kaydı eklenirken hata oluştu: {e}",
            }

    def disable_startup(self) -> Dict[str, Any]:
        """Jarvis'i Windows açılış kaydından kaldırır."""
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, REG_RUN_KEY, 0, winreg.KEY_SET_VALUE) as key:
                try:
                    winreg.DeleteValue(key, self.app_name)
                except FileNotFoundError:
                    pass
            logger.info({"app": self.app_name}, "Windows startup disabled")
            return {
                "success": True,
                "enabled": False,
                "message": "J.A.R.V.I.S. Windows başlangıcından kaldırıldı efendim.",
            }
        except Exception as e:
            logger.error({"error": str(e)}, "Windows startup disable error")
            return {
                "success": False,
                "enabled": True,
                "message": f"Başlangıç kaydı silinirken hata oluştu: {e}",
            }

    def sync_startup_path_if_enabled(self) -> bool:
        """Klasör taşındıysa veya adı değiştiyse mevcut Registry başlangıç yolunu otomatik günceller."""
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, REG_RUN_KEY, 0, winreg.KEY_READ) as key:
                current_val, _ = winreg.QueryValueEx(key, self.app_name)
        except FileNotFoundError:
            return False
        except Exception:
            return False

        expected_cmd = self._get_target_command()
        if str(current_val or "").strip().lower() == expected_cmd.strip().lower():
            return False

        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, REG_RUN_KEY, 0, winreg.KEY_SET_VALUE) as key:
                winreg.SetValueEx(key, self.app_name, 0, winreg.REG_SZ, expected_cmd)
            logger.info({"app": self.app_name, "command": expected_cmd}, "Windows startup path synced after folder move")
            return True
        except Exception as e:
            logger.warning({"error": str(e)}, "Windows startup path sync failed")
            return False

    def toggle_startup(self) -> Dict[str, Any]:
        """Mevcut başlangıç durumunu tersine çevirir (Açıksa kapatır, kapalıysa açar)."""
        if self.is_startup_enabled():
            return self.disable_startup()
        return self.enable_startup()

    def get_status_report(self) -> str:
        """Kullanıcıya sesli veya yazılı okunacak özet durum raporu."""
        enabled = self.is_startup_enabled()
        if enabled:
            return "Efendim, J.A.R.V.I.S. başlangıçta çalışma modunda aktiftir. Bilgisayarınızı açtığınızda otomatik olarak başlayacaktır."
        return "Efendim, J.A.R.V.I.S. başlangıçta otomatik başlatma şu an devre dışıdır."


startup_manager = StartupManager()
