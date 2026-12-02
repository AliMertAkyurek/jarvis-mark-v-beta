"""
Özellik 18: Belge (PDF / Word / TXT / Markdown) Okuma ve Özetleme (tools/document_reader.py)
Neden: Kullanıcının Masaüstü, İndirilenler veya Belgeler klasöründeki bir dosyayı
tam yolunu yazmak zorunda kalmadan ('rapor.pdf dosyasını özetle') okutup özetletebilmesi için.
"""

import zipfile
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Optional
from core.logger import logger

BASE_DIR = Path(__file__).resolve().parent.parent


class DocumentReader:
    """
    İzinli dizinlerdeki TXT, MD, DOCX ve PDF belgelerini bulur, metnini çıkarır ve özetler.
    """

    def __init__(self, search_dirs: Optional[list[str]] = None):
        home = Path.home()
        self.search_dirs = [Path(p) for p in search_dirs] if search_dirs else [
            BASE_DIR,
            home / "Downloads",
            home / "Documents",
            home / "OneDrive" / "Desktop",
            home / "Desktop",
        ]

    def resolve_document_path(self, path_or_name: str) -> Optional[Path]:
        """
        Tam dosya yolu verilmemişse izinli klasörlerde dosya adını arar.
        """
        raw = path_or_name.strip().strip('"').strip("'")
        if not raw:
            return None

        direct = Path(raw)
        if direct.is_file():
            return direct.resolve()

        # İzinli klasörlerde ara
        for folder in self.search_dirs:
            if not folder.exists():
                continue
            candidate = folder / raw
            if candidate.is_file():
                return candidate.resolve()

            # Büyük/küçük harf duyarsız veya uzantısız eşleşme
            for item in folder.iterdir():
                if item.is_file() and (
                    item.name.lower() == raw.lower()
                    or item.stem.lower() == raw.lower()
                ):
                    return item.resolve()

        return None

    def _extract_docx_text(self, file_path: Path) -> str:
        """
        Harici kütüphaneye ihtiyaç duymadan .docx (ZIP+XML) içinden paragraf metinlerini çıkarır.
        """
        with zipfile.ZipFile(file_path, "r") as zf:
            xml_content = zf.read("word/document.xml")
        tree = ET.fromstring(xml_content)
        paragraphs = []
        for elem in tree.iter():
            if elem.tag.endswith("}t") and elem.text:
                paragraphs.append(elem.text)
        return " ".join(paragraphs)

    def _extract_pdf_text(self, file_path: Path) -> str:
        """
        pypdf kütüphanesi ile PDF belgesinden metin çıkarır.
        """
        try:
            from pypdf import PdfReader
            reader = PdfReader(str(file_path))
            pages_text = []
            for page in reader.pages[:15]:
                pages_text.append(page.extract_text() or "")
            return "\n".join(pages_text).strip()
        except ImportError:
            return "PDF okumak için pypdf paketi yükleniyor efendim."
        except Exception as e:
            return f"PDF okuma hatası: {str(e)}"

    def extract_text(self, file_path: Path, max_chars: int = 8000) -> str:
        """
        Dosya uzantısına göre metni çıkarır ve güvenli uzunlukta kırpar.
        """
        ext = file_path.suffix.lower()
        if ext == ".docx":
            text = self._extract_docx_text(file_path)
        elif ext == ".pdf":
            text = self._extract_pdf_text(file_path)
        else:
            try:
                text = file_path.read_text(encoding="utf-8")
            except UnicodeDecodeError:
                text = file_path.read_text(encoding="cp1254", errors="replace")

        return text[:max_chars].strip()

    def summarize_document(self, path_or_name: str, llm_client=None) -> str:
        """
        Belgeyi bulur, içeriğini çıkarır ve Bulut LLM ile Türkçe özetler.
        """
        resolved = self.resolve_document_path(path_or_name)
        if not resolved:
            logger.warning({"query": path_or_name}, "Document not found in allowed directories")
            return f"'{path_or_name}' adlı belge izinli klasörlerde bulunamadı efendim."

        try:
            content = self.extract_text(resolved)
            if not content:
                return f"'{resolved.name}' belgesi boş veya içinden metin çıkarılamadı efendim."

            logger.info({"file": resolved.name, "chars": len(content)}, "Document text extracted")

            # Bulut LLM yapılandırılmışsa akıllı özet çıkar
            if llm_client and getattr(llm_client, "is_configured", lambda: False)():
                prompt_messages = [
                    {
                        "role": "system",
                        "content": (
                            "Sen Jarvis'sin. Aşağıdaki belge içeriğini Türkçe olarak, "
                            "3-4 cümlede net ve anlaşılır şekilde özetle. JSON değil düz metin döndür."
                        ),
                    },
                    {
                        "role": "user",
                        "content": f"Belge Adı: {resolved.name}\n\nİçerik:\n{content[:6000]}",
                    },
                ]
                summary = llm_client.chat(prompt_messages, format_json=False)
                if summary and "API anahtarı" not in summary:
                    return f"'{resolved.name}' belgesinin özeti efendim: {summary}"

            # Bulut LLM hazır değilse ilk satırlardan yerel özet üret
            lines = [ln.strip() for ln in content.splitlines() if ln.strip()]
            preview = " ".join(lines[:5])[:450]
            return (
                f"'{resolved.name}' belgesi okundu ({len(content)} karakter, {len(lines)} satır). "
                f"Öne çıkan içerik: {preview}..."
            )
        except Exception as e:
            logger.error({"file": str(resolved), "error": str(e)}, "Document summarization failed")
            return f"Belge incelenirken hata oluştu: {str(e)}"
