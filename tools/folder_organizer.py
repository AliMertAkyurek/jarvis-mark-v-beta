"""
Özellik 19: Akıllı Klasör Düzenleyici (tools/folder_organizer.py)
Neden: İndirilenler (Downloads) veya Belgeler klasöründeki dağınık dosyaları
türlerine göre alt klasörlere ayırır. Hiçbir dosyayı silmez ve üzerine yazmaz.
"""

import shutil
from pathlib import Path
from typing import Dict, List
from core.logger import logger

BASE_DIR = Path(__file__).resolve().parent.parent

CATEGORY_EXTENSIONS: Dict[str, List[str]] = {
    "Belgeler": [".pdf", ".doc", ".docx", ".xls", ".xlsx", ".ppt", ".pptx", ".txt", ".md", ".rtf"],
    "Gorseller": [".jpg", ".jpeg", ".png", ".gif", ".webp", ".svg", ".bmp", ".ico"],
    "Arsivler": [".zip", ".rar", ".7z", ".tar", ".gz"],
    "Kurulumlar": [".exe", ".msi", ".iso"],
    "Medya": [".mp3", ".wav", ".ogg", ".mp4", ".mkv", ".avi", ".mov"],
    "Veri_ve_Tablolar": [".csv", ".json", ".xml", ".sql"],
}


class FolderOrganizer:
    """
    Belirtilen klasördeki dosyaları uzantılarına göre güvenli alt klasörlere taşır.
    """

    @staticmethod
    def resolve_target_folder(folder_hint: str) -> Path:
        """
        'indirilenler', 'downloads', 'belgeler' gibi ifadeleri gerçek dizin yoluna çevirir.
        """
        low = (folder_hint or "downloads").lower().strip()
        home = Path.home()

        if low in ["indirilenler", "downloads", "download", ""]:
            return (home / "Downloads").resolve()
        if low in ["belgeler", "belgelerim", "documents"]:
            return (home / "Documents").resolve()

        candidate = Path(folder_hint).resolve()
        return candidate

    @staticmethod
    def _get_category(suffix: str) -> str:
        ext = suffix.lower()
        for category, extensions in CATEGORY_EXTENSIONS.items():
            if ext in extensions:
                return category
        return ""

    def organize_folder(self, folder_hint: str = "Downloads") -> str:
        """
        Kullanıcı onayından (CONFIRM_REQUIRED) geçtikten sonra klasörü düzenler.
        Proje kök dizinini (BASE_DIR) bozmamak için kendi dizinini düzenlemeyi reddeder.
        """
        target_dir = self.resolve_target_folder(folder_hint)

        if not target_dir.exists() or not target_dir.is_dir():
            return f"'{target_dir}' klasörü bulunamadı efendim."

        # Güvenlik: Jarvis kendi kaynak kod klasörünü asla taşımamalı
        if target_dir == BASE_DIR.resolve():
            return "Güvenlik nedeniyle Jarvis proje kök dizini otomatik düzenlemeye kapalıdır efendim."

        moved_counts: Dict[str, int] = {}
        total_moved = 0

        try:
            for item in list(target_dir.iterdir()):
                if not item.is_file() or item.name.startswith("."):
                    continue

                category = self._get_category(item.suffix)
                if not category:
                    continue

                dest_folder = target_dir / category
                dest_folder.mkdir(exist_ok=True)

                # Aynı isimli dosya varsa üzerine yazmamak için numara ekle
                dest_path = dest_folder / item.name
                counter = 1
                while dest_path.exists():
                    dest_path = dest_folder / f"{item.stem}_{counter}{item.suffix}"
                    counter += 1

                shutil.move(str(item), str(dest_path))
                moved_counts[category] = moved_counts.get(category, 0) + 1
                total_moved += 1

            logger.info({"folder": str(target_dir), "total_moved": total_moved}, "Folder organized successfully")

            if total_moved == 0:
                return f"'{target_dir.name}' klasörünüz zaten düzenli görünüyor efendim, taşınacak dağınık dosya bulunmadı."

            summary_parts = [f"{cat}: {cnt} dosya" for cat, cnt in moved_counts.items()]
            return (
                f"'{target_dir.name}' klasörünüz başarıyla düzenlendi efendim! "
                f"Toplam {total_moved} dosya ilgili klasörlere ayrıldı ({', '.join(summary_parts)})."
            )
        except Exception as e:
            logger.error({"folder": str(target_dir), "error": str(e)}, "Folder organization failed")
            return f"Klasör düzenlenirken hata oluştu: {str(e)}"
