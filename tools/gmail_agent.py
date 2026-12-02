"""
Özellik 13: Gmail Agent (Okuma, Taslak Hazırlama ve Onaylı Gönderim)
Neden ayrı bir modül: Tek Sorumluluk Prensibi (SRP) gereği e-posta protokolleri
(IMAP/SMTP) ve yerel taslak yönetimi ana sistem araçlarından izole edilmiştir.
"""

import os
import re
import json
import imaplib
import smtplib
import email
from email.header import decode_header
from email.message import EmailMessage
import datetime
from pathlib import Path
from typing import Dict, Any, List, Tuple
from core.logger import logger
from tools.json_store import get_data_file_path

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"
DATA_DIR.mkdir(parents=True, exist_ok=True)


def _get_drafts_file() -> Path:
    return get_data_file_path("email_drafts.json")


class GmailAgent:
    """
    Gmail gelen kutusunu okur, taslak hazırlar ve kullanıcı onayından sonra e-posta gönderir.
    """

    def __init__(self):
        self._ensure_drafts_file()

    def _ensure_drafts_file(self) -> None:
        df = _get_drafts_file()
        if not df.exists():
            df.write_text("[]", encoding="utf-8")

    def _get_credentials(self) -> tuple[str, str]:
        """
        Ortam değişkenlerinden Gmail adresini ve Uygulama Şifresini alır.
        Google 16 haneli şifreyi boşluklu verebildiği için boşluklar temizlenir.
        """
        addr = os.getenv("GMAIL_ADDRESS", "").strip()
        app_pw = os.getenv("GMAIL_APP_PASSWORD", "").replace(" ", "").strip()
        return addr, app_pw

    def is_configured(self) -> bool:
        addr, app_pw = self._get_credentials()
        return bool(addr and app_pw)

    @staticmethod
    def verify_credentials(addr: str, app_pw: str) -> Tuple[bool, str]:
        """Verilen Gmail adresi ve Uygulama Şifresi ile IMAP oturumunu canlı test eder."""
        clean_addr = (addr or "").strip()
        clean_pw = (app_pw or "").replace(" ", "").strip()
        if not clean_addr or "@" not in clean_addr:
            return False, "Geçerli bir Gmail adresi girmelisiniz."
        if len(clean_pw) < 12:
            return False, "Google Uygulama Şifresi en az 16 karakter olmalıdır (boşluksuz)."
        if os.environ.get("JARVIS_TEST_MODE") == "1":
            return True, "Test modunda Gmail doğrulandı."
        try:
            mail = imaplib.IMAP4_SSL("imap.gmail.com", 993, timeout=10)
            mail.login(clean_addr, clean_pw)
            mail.logout()
            return True, "Gmail IMAP bağlantısı başarıyla doğrulandı."
        except Exception as e:
            return False, f"Gmail giriş hatası: {str(e)}"

    @staticmethod
    def _extract_plain_body(msg: email.message.Message, max_chars: int = 180) -> str:
        """E-posta içeriğinden temiz metin özetini çıkarır (HTML etiketlerini süzer)."""
        raw_body = ""
        html_body = ""
        if msg.is_multipart():
            for part in msg.walk():
                ctype = (part.get_content_type() or "").lower()
                disp = str(part.get("Content-Disposition", "")).lower()
                if "attachment" in disp:
                    continue
                if ctype == "text/plain" and not raw_body:
                    payload = part.get_payload(decode=True)
                    if payload:
                        charset = part.get_content_charset() or "utf-8"
                        raw_body = payload.decode(charset, errors="replace")
                elif ctype == "text/html" and not html_body:
                    payload = part.get_payload(decode=True)
                    if payload:
                        charset = part.get_content_charset() or "utf-8"
                        html_body = payload.decode(charset, errors="replace")
        else:
            payload = msg.get_payload(decode=True)
            if payload:
                charset = msg.get_content_charset() or "utf-8"
                text_val = payload.decode(charset, errors="replace")
                if (msg.get_content_type() or "").lower() == "text/html":
                    html_body = text_val
                else:
                    raw_body = text_val

        text = raw_body
        if not text and html_body:
            text = re.sub(r"<(script|style)[^>]*>.*?</\1>", " ", html_body, flags=re.IGNORECASE | re.DOTALL)
            text = re.sub(r"<[^>]+>", " ", text)

        text = re.sub(r"https?://\S+", "", text or "")
        text = re.sub(r"\s+", " ", text).strip()
        if len(text) > max_chars:
            text = text[:max_chars].rsplit(" ", 1)[0].strip() + "..."
        return text

    def _decode_mime_text(self, raw_val: str) -> str:
        if not raw_val:
            return ""
        parts = decode_header(raw_val)
        decoded_chunks = []
        for content, enc in parts:
            if isinstance(content, bytes):
                decoded_chunks.append(content.decode(enc or "utf-8", errors="replace"))
            else:
                decoded_chunks.append(str(content))
        return "".join(decoded_chunks)

    def read_unread_emails(
        self,
        limit: int = 5,
        include_read: bool = False,
        sender_filter: str = "",
    ) -> str:
        """
        Gelen kutusundaki e-postaları BODY.PEEK ile okundu durumunu bozmadan çeker ve içerik özetiyle raporlar.
        """
        addr, app_pw = self._get_credentials()
        if not addr or not app_pw:
            drafts = self.list_drafts()
            draft_info = f" Kayıtlı {len(drafts)} taslağınız bulunuyor." if drafts else ""
            logger.info({"configured": False}, "Gmail read requested without credentials")
            return (
                f"Gmail bağlı değil efendim. Ayarlar'dan ekleyebilirsiniz.{draft_info}"
            )

        try:
            mail = imaplib.IMAP4_SSL("imap.gmail.com", 993, timeout=10)
            mail.login(addr, app_pw)
            mail.select("INBOX")

            if sender_filter.strip():
                safe_sender = sender_filter.replace('"', "").strip()
                criteria = f'(FROM "{safe_sender}")' if include_read else f'(UNSEEN FROM "{safe_sender}")'
            else:
                criteria = "ALL" if include_read else "UNSEEN"

            status, response = mail.search(None, criteria)
            msg_ids = response[0].split() if (status == "OK" and response and response[0]) else []

            # Okunmamış yoksa ve gönderen araması da başarısızsa bilgi ver veya son okunmuş mailleri çekmeye izin ver
            if not msg_ids and not include_read and not sender_filter.strip():
                status_all, resp_all = mail.search(None, "ALL")
                all_ids = resp_all[0].split() if (status_all == "OK" and resp_all and resp_all[0]) else []
                if not all_ids:
                    mail.logout()
                    return "Gelen kutunuz tamamen boş efendim."
                recent_ids = all_ids[-min(limit, 3):]
                prefix = "Okunmamış yeni e-postanız yok efendim. Gelen kutusundaki en son mailler:"
            elif not msg_ids:
                mail.logout()
                if sender_filter.strip():
                    return f"'{sender_filter}' kişisinden eşleşen e-posta bulunamadı efendim."
                return "Gelen kutunuzda okunmamış yeni e-posta bulunmuyor efendim."
            else:
                recent_ids = msg_ids[-max(1, min(limit, 10)):]
                if include_read:
                    prefix = f"Gelen kutunuzdaki son {len(recent_ids)} e-posta:"
                else:
                    prefix = f"Toplam {len(msg_ids)} okunmamış e-postanız var efendim. Son gelenler:"

            summaries = []
            for m_id in reversed(recent_ids):
                # BODY.PEEK[] kullanarak maili 'okundu' olarak işaretlemeden içeriği oku
                _, msg_data = mail.fetch(m_id, "(BODY.PEEK[])")
                for response_part in msg_data:
                    if isinstance(response_part, tuple):
                        msg = email.message_from_bytes(response_part[1])
                        sender = self._decode_mime_text(msg.get("From", "Bilinmeyen Gönderici"))
                        sender_short = re.sub(r"\s*<[^>]+>", "", sender).strip() or sender
                        subject = self._decode_mime_text(msg.get("Subject", "Konusuz"))
                        snippet = self._extract_plain_body(msg, max_chars=130)
                        if snippet:
                            summaries.append(f"{sender_short} -> '{subject}' ({snippet})")
                        else:
                            summaries.append(f"{sender_short} -> '{subject}'")

            mail.logout()
            logger.info({"fetched": len(summaries), "include_read": include_read}, "Gmail emails fetched")
            joined = "; ".join(summaries)
            return f"{prefix} {joined}."
        except Exception as e:
            logger.error({"error": str(e)}, "Failed to read Gmail inbox")
            return f"Gmail gelen kutusuna bağlanırken hata oluştu: {str(e)}"

    def save_draft(self, to_address: str, subject: str, body: str) -> str:
        """
        Gönderilmeden önce incelenmek üzere yerel taslak kaydeder.
        """
        try:
            drafts = self.list_drafts()
            draft_item = {
                "id": len(drafts) + 1,
                "to": to_address.strip() or "Belirtilmedi",
                "subject": subject.strip() or "Konusuz",
                "body": body.strip(),
                "created_at": datetime.datetime.now().strftime("%Y-%m-%d %H:%M"),
            }
            drafts.append(draft_item)
            _get_drafts_file().write_text(json.dumps(drafts, ensure_ascii=False, indent=2), encoding="utf-8")
            logger.info({"draft_id": draft_item["id"], "to": draft_item["to"]}, "Email draft saved")
            return (
                f"E-posta taslağı hazırlandı efendim. Alıcı: {draft_item['to']}, "
                f"Konu: {draft_item['subject']}. İçerik: '{draft_item['body']}'. "
                "Göndermemi isterseniz 'e-postayı gönder' diyebilirsiniz."
            )
        except Exception as e:
            logger.error({"error": str(e)}, "Failed to save email draft")
            return f"Taslak kaydedilirken hata oluştu: {str(e)}"

    def list_drafts(self) -> List[Dict[str, Any]]:
        try:
            return json.loads(_get_drafts_file().read_text(encoding="utf-8"))
        except Exception:
            return []

    def send_email(self, to_address: str, subject: str, body: str) -> str:
        """
        Kullanıcı onayından (CONFIRM_REQUIRED) geçtikten sonra SMTP ile e-posta gönderir.
        """
        addr, app_pw = self._get_credentials()
        if not addr or not app_pw:
            # Kimlik bilgisi yoksa taslak olarak sakla ki veri kaybolmasın
            self.save_draft(to_address, subject, body)
            logger.warning({"to": to_address}, "Email queued as draft due to missing SMTP credentials")
            return (
                f"Gmail SMTP bilgileri henüz tanımlanmadığı için '{subject}' konulu e-postanız "
                f"({to_address}) güvenli taslak kutusuna kaydedildi efendim."
            )

        try:
            msg = EmailMessage()
            msg["From"] = addr
            msg["To"] = to_address
            msg["Subject"] = subject
            msg.set_content(body)

            with smtplib.SMTP_SSL("smtp.gmail.com", 465, timeout=10) as server:
                server.login(addr, app_pw)
                server.send_message(msg)

            logger.info({"to": to_address, "subject": subject}, "Email sent via Gmail SMTP")
            return f"{to_address} adresine '{subject}' konulu e-postanız başarıyla gönderildi efendim."
        except Exception as e:
            logger.error({"to": to_address, "error": str(e)}, "Failed to send email via Gmail SMTP")
            return f"E-posta gönderilirken hata oluştu: {str(e)}"
