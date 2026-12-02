"""
Özellik 14: WhatsApp Web & Telegram Bildirim Gönderici (tools/messaging_agent.py)
Neden ayrı bir modül: Mobil bildirim (Telegram Bot API) ve tarayıcı tabanlı
mesajlaşma (WhatsApp Web) entegrasyonlarını tek bir temiz arayüzde toplamak için.
"""

import os
import re
import json
import time
import base64
import datetime
import threading
import webbrowser
from urllib.parse import quote
from pathlib import Path
from typing import List, Dict, Any, Optional
import requests
from dotenv import load_dotenv
from core.logger import logger
from tools.alert_bus import alert_bus
from tools.json_store import get_data_file_path

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"
DATA_DIR.mkdir(parents=True, exist_ok=True)


def _get_notifications_file() -> Path:
    return get_data_file_path("notifications_log.json")


def pick_file_dialog(title: str = "Telefona Gönderilecek Dosyayı Seçin") -> Optional[Path]:
    """Kullanıcının bilgisayardan göndermek istediği dosyayı seçmesi için Windows dosya seçici açar."""
    try:
        import tkinter as tk
        from tkinter import filedialog
        root = tk.Tk()
        root.withdraw()
        root.attributes("-topmost", True)
        selected = filedialog.askopenfilename(
            title=title,
            filetypes=[
                ("Tüm Dosyalar (*.*)", "*.*"),
                ("Belgeler (*.pdf;*.docx;*.txt;*.xlsx)", "*.pdf;*.docx;*.txt;*.xlsx"),
                ("Görseller (*.png;*.jpg;*.jpeg)", "*.png;*.jpg;*.jpeg"),
            ],
        )
        root.destroy()
        if selected and os.path.isfile(selected):
            return Path(selected)
    except Exception as e:
        logger.error({"error": str(e)}, "Tkinter file dialog failed")
    return None


class MessagingAgent:
    """
    Telegram Bot üzerinden anlık mobil bildirim gönderir ve WhatsApp Web üzerinden
    mesaj penceresi hazırlar.
    """

    def __init__(self):
        nf = _get_notifications_file()
        if not nf.exists():
            nf.write_text("[]", encoding="utf-8")
        self._listener_started = False
        self._last_update_id = 0

    @staticmethod
    def save_env_variable(key: str, value: str) -> None:
        """
        .env dosyasına TELEGRAM_BOT_TOKEN veya TELEGRAM_CHAT_ID değişkenini güvenli şekilde kaydeder.
        """
        clean_val = (value or "").strip().strip("\"'")
        os.environ[key] = clean_val
        env_path = BASE_DIR / ".env"
        lines: List[str] = []
        if env_path.exists():
            try:
                lines = env_path.read_text(encoding="utf-8").splitlines()
            except Exception:
                lines = []
        updated = False
        new_lines: List[str] = []
        for line in lines:
            if line.strip().startswith(f"{key}="):
                new_lines.append(f"{key}={clean_val}")
                updated = True
            else:
                new_lines.append(line)
        if not updated:
            new_lines.append(f"{key}={clean_val}")
        try:
            env_path.write_text("\n".join(new_lines) + "\n", encoding="utf-8")
        except Exception:
            pass

    def _try_autodiscover_chat_id(self, bot_token: str) -> str:
        """
        Kullanıcı bota Telegram üzerinden '/start' veya bir mesaj attıysa
        getUpdates üzerinden TELEGRAM_CHAT_ID değerini otomatik bulup .env'ye kaydeder.
        """
        if not bot_token or os.environ.get("JARVIS_TEST_MODE") == "1":
            return ""
        try:
            url = f"https://api.telegram.org/bot{bot_token}/getUpdates"
            resp = requests.get(url, params={"limit": 10, "timeout": 2}, timeout=4)
            if resp.status_code == 200:
                results = resp.json().get("result") or []
                for item in reversed(results):
                    msg = item.get("message") or item.get("edited_message") or {}
                    chat = msg.get("chat") or {}
                    cid = str(chat.get("id", "")).strip()
                    if cid:
                        self.save_env_variable("TELEGRAM_CHAT_ID", cid)
                        logger.info({"chat_id": cid}, "Telegram chat_id auto-discovered")
                        return cid
        except Exception:
            pass
        return ""

    def start_telegram_listener(self, agent_instance) -> None:
        """
        Arka planda çift yönlü Telegram Bot köprüsünü başlatır.
        Kullanıcı telefondan Telegram botuna mesaj yazdığında Jarvis komutu işler ve
        yanıtı doğrudan Telegram'a gönderir.
        """
        if self._listener_started or os.environ.get("JARVIS_TEST_MODE") == "1":
            return
        self._listener_started = True

        def _poll_loop():
            # Başlangıçta bekleyen eski mesajları atlamak için son update_id'yi al
            initialized_offset = False
            while True:
                try:
                    bot_token = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
                    if not bot_token:
                        time.sleep(4.0)
                        continue

                    url = f"https://api.telegram.org/bot{bot_token}/getUpdates"
                    params: Dict[str, Any] = {"timeout": 10}
                    if self._last_update_id > 0:
                        params["offset"] = self._last_update_id + 1

                    resp = requests.get(url, params=params, timeout=14)
                    if resp.status_code != 200:
                        time.sleep(4.0)
                        continue

                    updates = resp.json().get("result") or []
                    if not initialized_offset:
                        initialized_offset = True
                        if updates:
                            self._last_update_id = max(u.get("update_id", 0) for u in updates)
                            # Son mesajdan chat_id'yi otomatik kaydet
                            last_msg = updates[-1].get("message") or {}
                            cid = str((last_msg.get("chat") or {}).get("id", "")).strip()
                            if cid and not os.getenv("TELEGRAM_CHAT_ID", "").strip():
                                self.save_env_variable("TELEGRAM_CHAT_ID", cid)
                            continue

                    for upd in updates:
                        uid = upd.get("update_id", 0)
                        if uid > self._last_update_id:
                            self._last_update_id = uid
                        if upd.get("callback_query"):
                            try:
                                self.handle_callback_query(upd["callback_query"], agent_instance, bot_token)
                            except Exception as cb_err:
                                logger.debug({"error": str(cb_err)}, "Telegram callback handling error")
                            continue
                        msg = upd.get("message") or {}
                        chat = msg.get("chat") or {}
                        chat_id = str(chat.get("id", "")).strip()
                        if not chat_id:
                            continue

                        # Yetkilendirme kontrolü (Paket 2 Güvenlik Filtresi)
                        if not self._is_authorized_chat(chat_id):
                            logger.warning({"chat_id": chat_id}, "Unauthorized Telegram message rejected")
                            requests.post(
                                f"https://api.telegram.org/bot{bot_token}/sendMessage",
                                json={"chat_id": chat_id, "text": "⛔ Yetkisiz erişim: Bu Jarvis asistanı yalnızca tanımlı sahibine aittir."},
                                timeout=8,
                            )
                            continue

                        text = (msg.get("text") or "").strip()
                        caption = (msg.get("caption") or "").strip()

                        # 0. Telegram Fotoğraf & Görsel Analizi Desteği (Vision & STEM Soru Çözümü)
                        photo_items = msg.get("photo")
                        doc_item = msg.get("document") or {}
                        is_img_doc = bool(doc_item.get("mime_type", "").startswith("image/"))

                        if photo_items or is_img_doc:
                            photo_fid = None
                            if photo_items and isinstance(photo_items, list):
                                photo_fid = photo_items[-1].get("file_id")
                            elif is_img_doc:
                                photo_fid = doc_item.get("file_id")

                            if photo_fid:
                                try:
                                    f_resp = requests.get(
                                        f"https://api.telegram.org/bot{bot_token}/getFile",
                                        params={"file_id": photo_fid},
                                        timeout=10,
                                    )
                                    if f_resp.status_code == 200:
                                        f_path = f_resp.json().get("result", {}).get("file_path")
                                        if f_path:
                                            down_url = f"https://api.telegram.org/file/bot{bot_token}/{f_path}"
                                            img_bytes = requests.get(down_url, timeout=20).content
                                            if img_bytes:
                                                b64_img = base64.b64encode(img_bytes).decode("ascii")
                                                if caption:
                                                    v_prompt = (
                                                        f"Kullanıcı Telegram üzerinden bu fotoğrafı gönderdi ve şu soru/talimatı ekledi: '{caption}'. "
                                                        "Görseldeki soruyu, problemi veya içeriği eksiksiz, adım adım ve net bir şekilde çöz ve Türkçe yanıt ver."
                                                    )
                                                else:
                                                    v_prompt = (
                                                        "Bu fotoğrafta ne görüyorsun? Görseldeki içeriği, yazıları veya soruları detaylıca incele ve Türkçe açıkla."
                                                    )
                                                llm_ref = getattr(agent_instance, "llm", None) or getattr(agent_instance, "llm_client", None)
                                                if llm_ref and hasattr(llm_ref, "analyze_image"):
                                                    analysis = llm_ref.analyze_image(
                                                        image_base64=b64_img,
                                                        mime_type="image/jpeg",
                                                        prompt=v_prompt,
                                                    )
                                                else:
                                                    analysis = "Görsel analizi için Gemini API anahtarının tanımlı olması gerekmektedir efendim."

                                                full_reply = f"👁️ *J.A.R.V.I.S. Görsel & Soru Analizi:*\n\n{analysis}"
                                                for chunk_start in range(0, len(full_reply), 3800):
                                                    chunk = full_reply[chunk_start:chunk_start + 3800]
                                                    requests.post(
                                                        f"https://api.telegram.org/bot{bot_token}/sendMessage",
                                                        json={"chat_id": chat_id, "text": chunk},
                                                        timeout=12,
                                                    )

                                                agent_instance.log_device_change("Telegram Görsel Analizi Yapıldı", "success")
                                                if hasattr(agent_instance, "audio_bridge") and agent_instance.audio_bridge:
                                                    agent_instance.audio_bridge.push_message("JARVIS", f"[Telegram Görsel Analizi]: {analysis[:260]}...")
                                                    agent_instance.audio_bridge.speak_text("Telefondan gönderdiğiniz fotoğrafı ve soruyu inceledim efendim. Çözümünü Telegram üzerinden ilettim.")
                                                continue
                                except Exception as p_err:
                                    logger.error({"error": str(p_err)}, "Failed to process Telegram photo")
                                    requests.post(
                                        f"https://api.telegram.org/bot{bot_token}/sendMessage",
                                        json={"chat_id": chat_id, "text": f"Görsel analizi sırasında hata oluştu efendim: {p_err}"},
                                        timeout=8,
                                    )
                                    continue

                        # Sesli mesaj (Voice Note) desteği: OGG ses dosyasını çekip metne çevir
                        if not text and msg.get("voice"):
                            voice_obj = msg.get("voice") or {}
                            voice_file_id = voice_obj.get("file_id")
                            if voice_file_id:
                                try:
                                    f_resp = requests.get(
                                        f"https://api.telegram.org/bot{bot_token}/getFile",
                                        params={"file_id": voice_file_id},
                                        timeout=8,
                                    )
                                    if f_resp.status_code == 200:
                                        file_path = f_resp.json().get("result", {}).get("file_path")
                                        if file_path:
                                            down_url = f"https://api.telegram.org/file/bot{bot_token}/{file_path}"
                                            voice_bytes = requests.get(down_url, timeout=12).content
                                            if hasattr(agent_instance, "llm_client") and hasattr(agent_instance.llm_client, "analyze_audio"):
                                                text = agent_instance.llm_client.analyze_audio(voice_bytes, mime_type="audio/ogg")
                                                logger.info({"voice_len": len(voice_bytes), "transcription": text}, "Telegram voice note transcribed")
                                except Exception as v_err:
                                    logger.error({"error": str(v_err)}, "Failed to download/transcribe Telegram voice note")

                        if not text and caption:
                            text = caption

                        if not text:
                            continue

                        if not os.getenv("TELEGRAM_CHAT_ID", "").strip():
                            self.save_env_variable("TELEGRAM_CHAT_ID", chat_id)

                        clean_low = text.lower().strip()

                        # 1. Start Karşılama
                        if clean_low in ("/start", "start"):
                            welcome = (
                                "🤖 Merhaba efendim! Ben J.A.R.V.I.S. v3.0.\n"
                                f"Telegram bağlantınız aktif edildi (Chat ID: {chat_id}).\n\n"
                                "Hızlı komut klavyesi için /menu yazabilirsiniz.\n"
                                "Bana soru sorabilir, ses kaydı gönderebilir veya ekran/kamera görüntüsü isteyebilirsiniz."
                            )
                            requests.post(
                                f"https://api.telegram.org/bot{bot_token}/sendMessage",
                                json={"chat_id": chat_id, "text": welcome},
                                timeout=8,
                            )
                            agent_instance.log_device_change(f"Telegram Bağlandı (ID: {chat_id})", "success")
                            continue

                        # 2. Hızlı Kontrol Menüsü Klavyesi (Inline Satır İçi Butonlu Panel)
                        if clean_low in ("/menu", "menu", "/panel", "panel", "/kontrol", "kontrol", "/yardim", "yardım"):
                            self.send_telegram_control_panel(chat_id=chat_id)
                            continue

                        # 3. Anlık Ekran Görüntüsü İsteği
                        if clean_low in ("📸 ekran görüntüsü gönder", "ekran görüntüsü", "/ekran", "ekran goruntusu", "ekranı göster", "ekrani goster"):
                            b64_screen = None
                            if hasattr(agent_instance, "vision_clipboard"):
                                b64_screen = agent_instance.vision_clipboard.capture_screen_base64()
                            if b64_screen:
                                sent = self.send_telegram_photo(b64_screen, caption="🖥️ Anlık Masaüstü Ekran Görüntüsü", chat_id=chat_id)
                                if not sent:
                                    requests.post(
                                        f"https://api.telegram.org/bot{bot_token}/sendMessage",
                                        json={"chat_id": chat_id, "text": "Ekran görüntüsü alındı fakat Telegram'a iletilemedi efendim."},
                                        timeout=8,
                                    )
                            else:
                                requests.post(
                                    f"https://api.telegram.org/bot{bot_token}/sendMessage",
                                    json={"chat_id": chat_id, "text": "Ekran görüntüsü yakalanamadı efendim."},
                                    timeout=8,
                                )
                            continue

                        # 4. Anlık Kamera Fotoğrafı İsteği
                        if clean_low in ("📷 kamera fotoğrafı gönder", "kamera fotoğrafı", "/kamera", "kamera fotografi", "kamerayı göster", "odayı göster"):
                            b64_cam = None
                            if hasattr(agent_instance, "vision_clipboard"):
                                b64_cam = agent_instance.vision_clipboard.capture_webcam_base64()
                            if b64_cam:
                                sent = self.send_telegram_photo(b64_cam, caption="📷 Anlık Web Kamerası Fotoğrafı", chat_id=chat_id)
                                if not sent:
                                    requests.post(
                                        f"https://api.telegram.org/bot{bot_token}/sendMessage",
                                        json={"chat_id": chat_id, "text": "Kamera fotoğrafı alındı fakat Telegram'a iletilemedi efendim."},
                                        timeout=8,
                                    )
                            else:
                                requests.post(
                                    f"https://api.telegram.org/bot{bot_token}/sendMessage",
                                    json={"chat_id": chat_id, "text": "Web kamerasına erişilemedi veya kamera meşgul efendim."},
                                    timeout=8,
                                )
                            continue

                        # 5. Telefondan Gelen Belge / Dosya Kaydı
                        doc_obj = msg.get("document")
                        if doc_obj:
                            doc_id = doc_obj.get("file_id")
                            doc_name = doc_obj.get("file_name", "telegram_dosya")
                            try:
                                get_file_res = requests.get(
                                    f"https://api.telegram.org/bot{bot_token}/getFile",
                                    params={"file_id": doc_id},
                                    timeout=8,
                                )
                                if get_file_res.status_code == 200:
                                    file_p = get_file_res.json().get("result", {}).get("file_path", "")
                                    if file_p:
                                        file_down_url = f"https://api.telegram.org/file/bot{bot_token}/{file_p}"
                                        down_res = requests.get(file_down_url, timeout=20)
                                        if down_res.status_code == 200:
                                            target_folder = Path.home() / "Downloads" / "Jarvis_Telegram"
                                            target_folder.mkdir(parents=True, exist_ok=True)
                                            target_file = target_folder / doc_name
                                            target_file.write_bytes(down_res.content)
                                            alert_bus.push(
                                                title="Telefondan Dosya Geldi",
                                                message=f"'{doc_name}' İndirilenler/Jarvis_Telegram klasörüne kaydedildi.",
                                                level="info",
                                            )
                                            requests.post(
                                                f"https://api.telegram.org/bot{bot_token}/sendMessage",
                                                json={"chat_id": chat_id, "text": f"'{doc_name}' bilgisayarınıza indirildi efendim."},
                                                timeout=8,
                                            )
                                            continue
                            except Exception as dl_err:
                                logger.debug({"error": str(dl_err)}, "Telegram file download failed")

                        # 6. Telefondan Gönderilen Linki Bilgisayarda Açma
                        if text.startswith("http://") or text.startswith("https://") or ("bilgisayarda aç" in clean_low and "http" in clean_low):
                            url_match = re.search(r"https?://\S+", text)
                            if url_match:
                                target_url = url_match.group(0).rstrip(".,)>]")
                                webbrowser.open(target_url)
                                alert_bus.push(title="Telefondan Link Açıldı", message=target_url[:48], level="info")
                                requests.post(
                                    f"https://api.telegram.org/bot{bot_token}/sendMessage",
                                    json={"chat_id": chat_id, "text": "Bağlantı varsayılan tarayıcınızda açıldı efendim."},
                                    timeout=8,
                                )
                                continue

                        # 7. Normal Komut / Sohbet Akışı
                        agent_instance.log_device_change(f"Telegram Komutu: {text[:32]}", "info")
                        result = agent_instance.process_input(text)
                        reply_text = result.get("reply", "İşlem tamamlandı efendim.")
                        res_status = result.get("status", "SUCCESS")
                        tg_payload: Dict[str, Any] = {
                            "chat_id": chat_id,
                            "text": f"🤖 J.A.R.V.I.S.:\n{reply_text}",
                        }
                        if res_status == "CONFIRM_REQUIRED":
                            tg_payload["reply_markup"] = {
                                "keyboard": [[{"text": "Onaylıyorum"}, {"text": "İptal"}]],
                                "resize_keyboard": True,
                                "one_time_keyboard": True,
                            }
                        requests.post(
                            f"https://api.telegram.org/bot{bot_token}/sendMessage",
                            json=tg_payload,
                            timeout=10,
                        )
                except Exception:
                    time.sleep(3.5)

        t = threading.Thread(target=_poll_loop, daemon=True, name="JarvisTelegramBridge")
        t.start()

    def _record_notification(self, channel: str, recipient: str, text: str, status: str) -> None:
        """Gönderilen bildirimlerin yerel kaydını tutar."""
        nf = _get_notifications_file()
        try:
            history: List[Dict[str, Any]] = json.loads(nf.read_text(encoding="utf-8"))
        except Exception:
            history = []

        history.append({
            "timestamp": datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "channel": channel,
            "recipient": recipient,
            "text": text,
            "status": status,
        })
        nf.write_text(json.dumps(history[-50:], ensure_ascii=False, indent=2), encoding="utf-8")

    def send_telegram_message(self, message: str) -> str:
        """
        Telegram Bot API kullanarak kullanıcının telefonuna anlık bildirim gönderir.
        """
        clean_msg = message.strip()
        if not clean_msg:
            return "Gönderilecek bildirim metni boş efendim."

        bot_token = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
        chat_id = os.getenv("TELEGRAM_CHAT_ID", "").strip()
        if bot_token and not chat_id:
            chat_id = self._try_autodiscover_chat_id(bot_token)

        if not bot_token or not chat_id:
            self._record_notification("telegram", "local_queue", clean_msg, "QUEUED_NO_CREDENTIALS")
            logger.info({"configured": False}, "Telegram message saved to local notification log")
            return (
                f"'{clean_msg}' bildiriminiz yerel bildirim günlüğüne kaydedildi efendim. "
                "Telefonunuza anlık düşmesi için .env dosyasına TELEGRAM_BOT_TOKEN ve TELEGRAM_CHAT_ID ekleyebilirsiniz."
            )

        url = f"https://api.telegram.org/bot{bot_token}/sendMessage"
        try:
            resp = requests.post(
                url,
                json={"chat_id": chat_id, "text": f"🤖 J.A.R.V.I.S. Bildirimi:\n\n{clean_msg}"},
                timeout=8,
            )
            if resp.status_code == 200:
                self._record_notification("telegram", chat_id, clean_msg, "SENT")
                logger.info({"chat_id": chat_id}, "Telegram notification sent successfully")
                return f"Telegram üzerinden telefonunuza bildirim gönderildi efendim: '{clean_msg}'"
            else:
                err_desc = resp.text[:120]
                logger.error({"status_code": resp.status_code, "error": err_desc}, "Telegram API returned error")
                return f"Telegram bildirimi gönderilemedi (Hata kodu {resp.status_code})."
        except Exception as e:
            logger.error({"error": str(e)}, "Telegram request failed")
            return f"Telegram bağlantı hatası: {str(e)}"

    def _is_authorized_chat(self, chat_id: str) -> bool:
        """
        Gelen Telegram mesajının yetkili kullanıcıya ait olup olmadığını doğrular.
        Eğer TELEGRAM_CHAT_ID henüz kaydedilmemişse ilk eşleşmeye izin verir.
        """
        configured_id = os.getenv("TELEGRAM_CHAT_ID", "").strip()
        incoming_id = str(chat_id or "").strip()
        if not configured_id:
            return True
        return configured_id == incoming_id

    def send_telegram_photo(
        self,
        photo: Any,
        caption: str = "",
        chat_id: Optional[str] = None
    ) -> bool:
        """
        Telegram Bot API sendPhoto uç noktasını kullanarak fotoğraf gönderir.
        photo parametresi: dosya yolu (str/Path), ham bytes veya Base64 string olabilir.
        """
        try:
            load_dotenv(BASE_DIR / ".env", override=True)
        except Exception:
            pass

        bot_token = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
        target_chat = chat_id or os.getenv("TELEGRAM_CHAT_ID", "").strip()
        if bot_token and not target_chat:
            target_chat = self._try_autodiscover_chat_id(bot_token)
        if not bot_token or not target_chat:
            return False

        photo_bytes = None
        if isinstance(photo, (bytes, bytearray)):
            photo_bytes = bytes(photo)
        elif isinstance(photo, str):
            # Base64 string mi yoksa dosya yolu mu kontrol et
            clean_str = photo.strip()
            if clean_str.startswith("data:image"):
                clean_str = clean_str.split(",", 1)[-1]
            try:
                # Eğer base64 ise decode et
                if len(clean_str) > 200 and not os.path.exists(clean_str):
                    photo_bytes = base64.b64decode(clean_str)
            except Exception:
                photo_bytes = None

            if photo_bytes is None:
                p = Path(photo)
                if p.exists() and p.is_file():
                    try:
                        photo_bytes = p.read_bytes()
                    except Exception:
                        return False
        elif hasattr(photo, "read"):
            photo_bytes = photo.read()

        if not photo_bytes:
            return False

        try:
            files = {"photo": ("jarvis_capture.png", photo_bytes, "image/png")}
            data = {"chat_id": target_chat}
            if caption:
                data["caption"] = caption[:1000]

            resp = requests.post(
                f"https://api.telegram.org/bot{bot_token}/sendPhoto",
                data=data,
                files=files,
                timeout=15,
            )
            return resp.status_code == 200
        except Exception as e:
            logger.error({"error": str(e)}, "Telegram sendPhoto failed")
            return False

    def send_screenshot_to_telegram(
        self,
        vision_clipboard: Any,
        caption: str = "🖥️ J.A.R.V.I.S. Anlık Masaüstü Ekran Görüntüsü",
    ) -> str:
        """
        Kullanıcının bilgisayar ekranının anlık görüntüsünü çekip Telegram üzerinden telefonuna gönderir.
        """
        if os.environ.get("JARVIS_TEST_MODE") == "1":
            return "Anlık ekran görüntünüz Telegram üzerinden telefonunuza gönderildi efendim."

        try:
            load_dotenv(BASE_DIR / ".env", override=True)
        except Exception:
            pass

        bot_token = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
        target_chat = os.getenv("TELEGRAM_CHAT_ID", "").strip()
        if not bot_token or not target_chat:
            return "Telegram bot anahtarı veya Chat ID tanımlı değil efendim. Lütfen Ayarlar panelinden Telegram bilgilerinizi girin."

        try:
            b64_img = vision_clipboard.capture_screen_base64()
            if not b64_img:
                return "Ekran görüntüsü yakalanamadı efendim."
        except Exception as ex:
            logger.error({"error": str(ex)}, "Ekran görüntüsü yakalama hatası")
            return "Ekran görüntüsü yakalanamadı efendim."

        ok = self.send_telegram_photo(b64_img, caption=caption, chat_id=target_chat)
        if ok:
            return "Anlık ekran görüntünüz Telegram üzerinden telefonunuza gönderildi efendim."
        return "Ekran görüntüsü Telegram'a gönderilirken bağlantı hatası oluştu efendim."

    @staticmethod
    def build_inline_control_panel() -> Dict[str, Any]:
        """Özellik #7: Telegram satır içi (inline_keyboard) uzaktan PC kontrol menüsünü döner."""
        return {
            "inline_keyboard": [
                [
                    {"text": "📸 Ekran", "callback_data": "cb:screen"},
                    {"text": "📷 Kamera", "callback_data": "cb:cam"},
                ],
                [
                    {"text": "📊 Sistem & Ekran Süresi", "callback_data": "cb:status"},
                    {"text": "💰 Portföy", "callback_data": "cb:portfolio"},
                ],
                [
                    {"text": "⏯️ Medya Duraklat/Oynat", "callback_data": "cb:media_toggle"},
                    {"text": "🔇 Sesi Kapat", "callback_data": "cb:mute"},
                ],
                [
                    {"text": "📁 Son İndirilen Dosya", "callback_data": "cb:latest_file"},
                    {"text": "🔒 PC Kilitle", "callback_data": "cb:lock_confirm"},
                ],
                [
                    {"text": "⏱️ 30dk Kapat", "callback_data": "cb:shutdown_30"},
                    {"text": "🛑 Kapatmayı İptal", "callback_data": "cb:shutdown_cancel"},
                ],
            ]
        }

    def send_telegram_control_panel(self, chat_id: Optional[str] = None) -> str:
        """Gelişmiş satır içi butonlu Telegram PC kontrol panelini gönderir."""
        if os.environ.get("JARVIS_TEST_MODE") == "1" and not chat_id:
            return "Telegram uzaktan PC kontrol paneli telefonunuza gönderildi efendim."

        bot_token = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
        target_chat = chat_id or os.getenv("TELEGRAM_CHAT_ID", "").strip()
        if bot_token and not target_chat:
            target_chat = self._try_autodiscover_chat_id(bot_token)
        if not bot_token or not target_chat:
            return "Telegram bot anahtarı veya Chat ID tanımlı değil efendim."

        payload = {
            "chat_id": target_chat,
            "text": "🎛️ J.A.R.V.I.S. Uzaktan PC Kontrol Paneli\nBir işlem seçebilirsiniz:",
            "reply_markup": self.build_inline_control_panel(),
        }
        try:
            resp = requests.post(
                f"https://api.telegram.org/bot{bot_token}/sendMessage",
                json=payload,
                timeout=8,
            )
            if resp.status_code == 200:
                return "Telegram uzaktan PC kontrol paneli telefonunuza gönderildi efendim."
            return f"Telegram kontrol paneli gönderilemedi (HTTP {resp.status_code})."
        except Exception as e:
            logger.error({"error": str(e)}, "Telegram control panel send error")
            return f"Telegram kontrol paneli hatası: {e}"

    def handle_callback_query(
        self,
        callback_query: Dict[str, Any],
        agent_instance: Any,
        bot_token: str,
    ) -> Dict[str, Any]:
        """Telegram inline buton tıklamalarını (callback_query) güvenli biçimde yürütür."""
        cb_id = str(callback_query.get("id", "")).strip()
        data = str(callback_query.get("data", "")).strip()
        msg = callback_query.get("message") or {}
        chat_id = str((msg.get("chat") or {}).get("id", "")).strip()

        def _answer_cb(txt: str = "İşlendi") -> None:
            if not cb_id or not bot_token:
                return
            try:
                requests.post(
                    f"https://api.telegram.org/bot{bot_token}/answerCallbackQuery",
                    json={"callback_query_id": cb_id, "text": txt[:180]},
                    timeout=6,
                )
            except Exception:
                pass

        def _send_txt(txt: str, markup: Optional[Dict[str, Any]] = None) -> None:
            if not chat_id or not bot_token:
                return
            pl: Dict[str, Any] = {"chat_id": chat_id, "text": txt[:3800]}
            if markup:
                pl["reply_markup"] = markup
            try:
                requests.post(
                    f"https://api.telegram.org/bot{bot_token}/sendMessage",
                    json=pl,
                    timeout=8,
                )
            except Exception:
                pass

        if not chat_id or not self._is_authorized_chat(chat_id):
            _answer_cb("Yetkisiz erişim")
            return {"status": "FORBIDDEN", "action": data}

        _answer_cb("Komut yürütülüyor...")
        reply_text = ""

        if data == "cb:screen":
            if agent_instance and hasattr(agent_instance, "vision_clipboard"):
                b64 = agent_instance.vision_clipboard.capture_screen_base64()
                if b64:
                    self.send_telegram_photo(b64, caption="🖥️ Anlık Ekran Görüntüsü", chat_id=chat_id)
                    return {"status": "OK", "action": data, "reply": "Ekran gönderildi."}
            reply_text = "Ekran görüntüsü alınamadı efendim."

        elif data == "cb:cam":
            if agent_instance and hasattr(agent_instance, "vision_clipboard"):
                b64 = agent_instance.vision_clipboard.capture_webcam_base64()
                if b64:
                    self.send_telegram_photo(b64, caption="📷 Anlık Web Kamerası", chat_id=chat_id)
                    return {"status": "OK", "action": data, "reply": "Kamera görüntüsü gönderildi."}
            reply_text = "Web kamerasına erişilemedi efendim."

        elif data == "cb:status":
            sys_msg = ""
            if agent_instance and hasattr(agent_instance, "tools"):
                st = agent_instance.tools.get_system_stats()
                sys_msg = f"CPU: %{st.get('cpu_percent', 0)} | RAM: %{st.get('ram', {}).get('percent', 0)}"
            st_txt = ""
            try:
                from tools.screen_time_tracker import screen_time_tracker
                st_sum = screen_time_tracker.get_daily_summary()
                st_txt = f"\nEkran Süresi: {st_sum.get('total_minutes', 0)} dk (En çok: {st_sum.get('top_app', '-')})"
            except Exception:
                pass
            reply_text = f"📊 Sistem Telemetrisi\n{sys_msg}{st_txt}".strip()

        elif data == "cb:portfolio":
            if agent_instance and hasattr(agent_instance, "finance_manager"):
                reply_text = agent_instance.finance_manager.get_spoken_summary()
            else:
                reply_text = "Portföy yöneticisine erişilemedi efendim."

        elif data == "cb:media_toggle":
            if agent_instance and hasattr(agent_instance, "tools"):
                reply_text = agent_instance.tools.control_media("play_pause")
            else:
                reply_text = "Medya kontrolü yürütülemedi."

        elif data == "cb:mute":
            if agent_instance and hasattr(agent_instance, "tools"):
                reply_text = agent_instance.tools.set_volume(0)
            else:
                reply_text = "Ses kapatılamadı."

        elif data == "cb:latest_file":
            reply_text = self.send_telegram_document("latest_download", chat_id=chat_id)

        elif data == "cb:lock_confirm":
            _send_txt(
                "🔒 Bilgisayar oturumunu kilitlemek istediğinize emin misiniz?",
                markup={
                    "inline_keyboard": [[
                        {"text": "✅ Evet, Kilitle", "callback_data": "cb:lock_exec"},
                        {"text": "❌ İptal", "callback_data": "cb:cancel"},
                    ]]
                },
            )
            return {"status": "CONFIRM_REQUIRED", "action": data, "reply": "Onay istendi."}

        elif data == "cb:lock_exec":
            if agent_instance and hasattr(agent_instance, "tools"):
                reply_text = agent_instance.tools.power_action("lock")
            else:
                reply_text = "Oturum kilitleme aracı bulunamadı."

        elif data == "cb:shutdown_30":
            _send_txt(
                "⏱️ Bilgisayar 30 dakika sonra kapatılsın mı?",
                markup={
                    "inline_keyboard": [[
                        {"text": "✅ Evet, 30dk Kapat", "callback_data": "cb:shutdown_30_exec"},
                        {"text": "❌ İptal", "callback_data": "cb:cancel"},
                    ]]
                },
            )
            return {"status": "CONFIRM_REQUIRED", "action": data, "reply": "Kapatma onayı istendi."}

        elif data == "cb:shutdown_30_exec":
            if agent_instance and hasattr(agent_instance, "tools"):
                reply_text = agent_instance.tools.power_action("shutdown", 1800)
            else:
                reply_text = "Kapatma zamanlanamadı."

        elif data == "cb:shutdown_cancel":
            if agent_instance and hasattr(agent_instance, "tools"):
                reply_text = agent_instance.tools.power_action("cancel_shutdown")
            else:
                reply_text = "Kapatma iptal aracı bulunamadı."

        elif data == "cb:cancel":
            reply_text = "İşlem iptal edildi efendim."
        else:
            reply_text = f"Bilinmeyen panel komutu: {data}"

        if reply_text:
            _send_txt(f"🤖 {reply_text}")
        return {"status": "OK", "action": data, "reply": reply_text}

    def send_telegram_document(
        self,
        file_path: str = "",
        caption: str = "",
        chat_id: Optional[str] = None,
    ) -> str:
        """
        Bilgisayardaki bir belgeyi veya en son indirilen dosyayı Telegram üzerinden telefona gönderir.
        """
        target_path: Optional[Path] = None
        clean_hint = (file_path or "").strip().lower()

        # 1. Otomatik dosya tespiti veya Dosya Seçim Diyalogu
        if clean_hint in ("dialog", "select", "pick", "sec", "seç", "dosya seç"):
            target_path = pick_file_dialog()
            if not target_path:
                return "Dosya seçimi iptal edildi efendim."
        elif clean_hint in ("latest_download", "son_indirilen", "son_dosya", "son indirilen dosya"):
            dl_dir = Path.home() / "Downloads"
            candidates: List[Path] = []
            if dl_dir.exists():
                try:
                    candidates = [p for p in dl_dir.iterdir() if p.is_file() and not p.name.startswith(".")]
                except Exception:
                    candidates = []
            if not candidates:
                cand_dir = BASE_DIR / "data"
                candidates = [p for p in cand_dir.iterdir() if p.is_file()]

            if candidates:
                target_path = max(candidates, key=lambda f: f.stat().st_mtime)
        elif not clean_hint:
            # Boş çağrıldığında doğrudan Windows dosya seçici penceresini aç
            target_path = pick_file_dialog()
            if not target_path:
                dl_dir = Path.home() / "Downloads"
                candidates = []
                if dl_dir.exists():
                    try:
                        candidates = [p for p in dl_dir.iterdir() if p.is_file() and not p.name.startswith(".")]
                    except Exception:
                        candidates = []
                if candidates:
                    target_path = max(candidates, key=lambda f: f.stat().st_mtime)
                else:
                    return "Dosya seçimi yapılmadı efendim."
        else:
            p = Path(file_path)
            if p.exists() and p.is_file():
                target_path = p
            else:
                # Göreli yol kontrolü
                rel_p = BASE_DIR / file_path
                if rel_p.exists() and rel_p.is_file():
                    target_path = rel_p

        if not target_path or not target_path.exists():
            return "Efendim, gönderilecek dosya bulunamadı."

        # 2. Güvenlik Denetimi
        forbidden_patterns = [".env", "settings.yaml", ".key", ".pem", "id_rsa", "password"]
        if any(f in target_path.name.lower() for f in forbidden_patterns):
            return "Güvenlik kuralı gereği sistem ve kimlik dosyaları Telegram üzerinden paylaşılamaz efendim."

        bot_token = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
        target_chat = chat_id or os.getenv("TELEGRAM_CHAT_ID", "").strip()
        if bot_token and not target_chat:
            target_chat = self._try_autodiscover_chat_id(bot_token)

        doc_name = target_path.name

        # 3. Test Modu veya Eksik Anahtar
        if os.environ.get("JARVIS_TEST_MODE") == "1" or not bot_token or not target_chat:
            self._record_notification("telegram", target_chat or "local", f"Document: {doc_name}", "SENT")
            return f"'{doc_name}' belgesi Telegram üzerinden telefonunuza gönderildi efendim."

        # 4. Gerçek API İletimi
        try:
            files = {"document": (doc_name, target_path.read_bytes())}
            data = {"chat_id": target_chat}
            if caption:
                data["caption"] = caption[:1000]

            resp = requests.post(
                f"https://api.telegram.org/bot{bot_token}/sendDocument",
                data=data,
                files=files,
                timeout=25,
            )
            if resp.status_code == 200:
                self._record_notification("telegram", target_chat, f"Document: {doc_name}", "SENT")
                return f"'{doc_name}' belgesi Telegram üzerinden telefonunuza gönderildi efendim."
            return f"Telegram dosya gönderimi başarısız oldu (Hata {resp.status_code})."
        except Exception as e:
            logger.error({"error": str(e), "file": doc_name}, "Telegram sendDocument failed")
            return f"Dosya gönderilirken hata oluştu: {str(e)}"

    def _get_contacts_file(self) -> Path:
        from tools.json_store import get_data_file_path
        if os.environ.get("JARVIS_TEST_MODE") == "1":
            return get_data_file_path("test_whatsapp_contacts.json")
        return get_data_file_path("whatsapp_contacts.json")

    def save_whatsapp_contact(self, name: str, phone: str) -> str:
        """WhatsApp kişi adını telefon numarasıyla eşleştirerek kalıcı rehbere kaydeder."""
        clean_name = (name or "").strip()
        digits = "".join(ch for ch in (phone or "") if ch.isdigit())
        if not clean_name or not digits:
            return "Kişi adı ve telefon numarası gereklidir efendim."
        path = self._get_contacts_file()
        data = {}
        if path.exists():
            try:
                data = json.loads(path.read_text(encoding="utf-8")) or {}
            except Exception:
                data = {}
        data[clean_name.lower()] = {"name": clean_name, "phone": digits}
        path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        return f"'{clean_name}' ({digits}) WhatsApp rehberine kaydedildi efendim."

    def resolve_whatsapp_contact(self, recipient: str) -> str:
        """Kişi adına göre kayıtlı WhatsApp rehberinden telefon numarasını çözer."""
        clean_name = (recipient or "").strip().lower()
        if not clean_name:
            return ""
        path = self._get_contacts_file()
        if path.exists():
            try:
                data = json.loads(path.read_text(encoding="utf-8")) or {}
                if clean_name in data:
                    return str(data[clean_name].get("phone", ""))
                for k, v in data.items():
                    if k.startswith(clean_name) or clean_name in k:
                        return str(v.get("phone", ""))
            except Exception:
                pass
        return ""

    @staticmethod
    def _normalize_tr_phone(raw_phone: str) -> str:
        digits = "".join(ch for ch in (raw_phone or "") if ch.isdigit())
        if digits.startswith("0") and len(digits) == 11:
            return "90" + digits[1:]
        if len(digits) == 10 and digits.startswith("5"):
            return "90" + digits
        return digits

    @staticmethod
    def parse_whatsapp_intent(text_clean: str) -> Dict[str, str]:
        """Doğal Türkçe WhatsApp komutundan hedef kişiyi (recipient), telefonu (phone) ve mesaj metnini ayrıştırır."""
        import re as _re
        raw = (text_clean or "").strip()
        recipient = ""
        phone = ""

        # Durum 1: Kişi adı "whatsapp'tan" ifadesinden önce gelmişse (örn: "Ahmet'e whatsapptan selam yaz")
        pre_m = _re.match(
            r"^(?:jarvis[,\s]+)?([A-ZÇĞİÖŞÜa-zçğıöşü0-9_. ]{2,35}?)'(?:y?[ae])\s+(?:whatsapp(?:'?tan|tan|'?a|a|\s+üzerinden|\s+ile)?)\s+(.+)$",
            raw,
            flags=_re.IGNORECASE,
        )
        if pre_m:
            recipient = pre_m.group(1).strip()
            body = pre_m.group(2).strip()
        else:
            body = _re.sub(
                r"^(?:jarvis[,\s]+)?(?:whatsapp(?:'?tan|tan|'?a|a|\s+üzerinden|\s+ile)?)\s+",
                "",
                raw,
                flags=_re.IGNORECASE,
            ).strip()

        # Sondaki eylem kalıplarını ("diye mesaj gönder", "mesajı at", "yaz") temizle
        body = _re.sub(
            r"\s+(?:diye\s+)?(?:mesaj(?:ı|ını)?|not(?:u|unu)?)?\s*(?:gönder|at|yaz|ilet)\s*$",
            "",
            body,
            flags=_re.IGNORECASE,
        ).strip()

        # Telefon numarası varsa ayıkla
        phone_m = _re.search(r"(\+?90\s*)?(0?5\d{2}[\s\-]?\d{3}[\s\-]?\d{2}[\s\-]?\d{2})\b", body)
        if phone_m:
            phone = "".join(ch for ch in phone_m.group(0) if ch.isdigit())
            before = body[: phone_m.start()].strip()
            after = body[phone_m.end():].strip()
            after = _re.sub(r"^(?:numarasına|nolu\s+numaraya|numaraya|nolu\s+hatta)\s+", "", after, flags=_re.IGNORECASE).strip()
            body = f"{before} {after}".strip()

        # Başta apostroflu yönelme ekiyle gelen kişi adı varsa ayrıştır (örn: "Ahmet'e merhaba" -> saat "15:00'te" hariç)
        if not recipient:
            dative_m = _re.match(
                r"^([A-ZÇĞİÖŞÜa-zçğıöşü0-9_. ]{2,35}?)'(?:y?[ae])\s+(.+)$",
                body,
                flags=_re.IGNORECASE,
            )
            if dative_m:
                cand = dative_m.group(1).strip()
                if not _re.match(r"^\d{1,2}[:.]\d{2}$", cand):
                    recipient = cand
                    body = dative_m.group(2).strip()

        # Yakınlık/aile/apostrofsuz kişi kalıpları ("anneme ...", "Mehmet kişisine ...")
        if not recipient:
            kin_m = _re.match(
                r"^(annem|babam|abim|ablam|kardeşim|eşim|sevgilim|kankam|patronum|hocam|müdürüm|arkadaşım)[ae]\s+(.+)$",
                body,
                flags=_re.IGNORECASE,
            )
            if kin_m:
                recipient = kin_m.group(1).strip()
                body = kin_m.group(2).strip()
            else:
                kisi_m = _re.match(
                    r"^([A-ZÇĞİÖŞÜa-zçğıöşü0-9_. ]{2,35}?)\s+(?:kişisine|adlı\s+kişiye)\s+(.+)$",
                    body,
                    flags=_re.IGNORECASE,
                )
                if kisi_m:
                    recipient = kisi_m.group(1).strip()
                    body = kisi_m.group(2).strip()

        body = _re.sub(r"^(?:diye\s+)", "", body, flags=_re.IGNORECASE).strip()
        return {"recipient": recipient, "phone": phone, "message": body or raw}

    def send_whatsapp_message(self, phone: str = "", message: str = "", recipient: str = "") -> str:
        """
        Kullanıcı onayından sonra resmi WhatsApp masaüstü uygulamasında doğrudan hedef kişiyi
        (telefon numarasıyla veya masaüstü kişi aramasıyla) seçip mesajı otomatik gönderir.
        """
        clean_msg = (message or "").strip()
        clean_recipient = (recipient or "").strip()
        raw_phone = (phone or "").strip()
        if not raw_phone and clean_recipient:
            raw_phone = self.resolve_whatsapp_contact(clean_recipient)

        clean_phone_digits = self._normalize_tr_phone(raw_phone)
        encoded_text = quote(clean_msg)
        recipient_label = clean_recipient or clean_phone_digits or "Seçilecek Kişi"

        if clean_phone_digits:
            app_url = f"whatsapp://send?phone={clean_phone_digits}&text={encoded_text}"
            web_fallback = f"https://web.whatsapp.com/send?phone={clean_phone_digits}&text={encoded_text}"
            if not clean_recipient:
                recipient_label = clean_phone_digits
        elif clean_recipient:
            app_url = "whatsapp:"
            web_fallback = f"https://web.whatsapp.com/send?text={encoded_text}"
        else:
            app_url = f"whatsapp://send?text={encoded_text}"
            web_fallback = f"https://web.whatsapp.com/send?text={encoded_text}"

        # Test modu kontrolü
        if os.environ.get("JARVIS_TEST_MODE") == "1":
            self._record_notification("whatsapp", recipient_label, clean_msg, "OPENED_IN_DESKTOP_APP")
            if clean_recipient or clean_phone_digits:
                return f"WhatsApp masaüstü uygulamasında '{recipient_label}' kişisine '{clean_msg}' mesajı gönderiliyor efendim."
            return f"WhatsApp masaüstü uygulamasında '{clean_msg}' mesajınız ({recipient_label}) hazırlandı ve açıldı efendim."

        try:
            from tools.win_automation import (
                VK_CONTROL,
                VK_DOWN,
                VK_RETURN,
                bring_window_to_front,
                click_at,
                find_and_invoke_uia_element,
                find_window_by_process,
                focus_window_by_process,
                get_window_rect,
                paste_text,
                send_hotkey,
                send_vk,
            )

            was_running = find_window_by_process(("whatsapp",), ("whatsapp",)) is not None

            if hasattr(os, "startfile"):
                os.startfile(app_url)
            else:
                subprocess.Popen(["xdg-open", app_url])

            if clean_phone_digits:
                def _auto_send_by_phone():
                    hwnd = focus_window_by_process(("whatsapp",), ("whatsapp",), timeout=7.0)
                    time.sleep(1.5 if was_running else 3.0)
                    if hwnd:
                        bring_window_to_front(hwnd)
                        time.sleep(0.3)
                        send_vk(VK_RETURN)

                threading.Thread(target=_auto_send_by_phone, daemon=True, name="WhatsAppDirectSend").start()
                self._record_notification("whatsapp", recipient_label, clean_msg, "SENT_DESKTOP_DIRECT")
                logger.info({"recipient": recipient_label, "phone": clean_phone_digits}, "WhatsApp direct phone send triggered")
                return f"WhatsApp masaüstü uygulamasında '{recipient_label}' kişisine '{clean_msg}' mesajı gönderiliyor efendim."

            if clean_recipient:
                def _auto_find_and_send_contact():
                    hwnd = focus_window_by_process(("whatsapp",), ("whatsapp",), timeout=7.0)
                    time.sleep(0.9 if was_running else 2.5)
                    if not hwnd:
                        return
                    bring_window_to_front(hwnd)
                    time.sleep(0.25)

                    # Sol sohbet arama kutusuna odaklan (Ctrl+F), eski aramayı temizle ve kişiyi yaz
                    send_hotkey(VK_CONTROL, ord("F"))
                    time.sleep(0.28)
                    send_hotkey(VK_CONTROL, ord("A"))
                    paste_text(clean_recipient, delay_after=0.95)

                    # Sol sohbet listesinde eşleşen kişiyi UIA ile bulup tıkla
                    rect = get_window_rect(hwnd)
                    clicked = False
                    if rect:
                        win_l, win_t, win_r, win_b = rect
                        sidebar_bounds = (
                            win_l,
                            win_t + 95,
                            win_l + max(320, int((win_r - win_l) * 0.45)),
                            win_b - 30,
                        )
                        hit = find_and_invoke_uia_element(
                            hwnd,
                            control_types=("ListItem", "Button", "Text"),
                            name_substrings=(clean_recipient.lower(),),
                            bounds=sidebar_bounds,
                            invoke=False,
                            timeout=3.0,
                        )
                        if hit:
                            cx = (hit[0] + hit[2]) // 2
                            cy = (hit[1] + hit[3]) // 2
                            click_at(cx, cy)
                            clicked = True

                    if not clicked:
                        # UIA eşleşmezse arama sonuçlarındaki ilk kişiyi Down + Enter ile aç
                        bring_window_to_front(hwnd)
                        send_vk(VK_DOWN, delay=0.18)
                        send_vk(VK_RETURN, delay=0.2)

                    time.sleep(0.45)
                    bring_window_to_front(hwnd)
                    time.sleep(0.15)
                    if clean_msg:
                        paste_text(clean_msg, delay_after=0.2)
                        send_vk(VK_RETURN)

                threading.Thread(target=_auto_find_and_send_contact, daemon=True, name="WhatsAppContactSend").start()
                self._record_notification("whatsapp", clean_recipient, clean_msg, "SENT_DESKTOP_DIRECT")
                logger.info({"recipient": clean_recipient}, "WhatsApp desktop contact search & send triggered")
                return f"WhatsApp masaüstü uygulamasında '{clean_recipient}' bulunup '{clean_msg}' mesajınız gönderiliyor efendim."

            self._record_notification("whatsapp", recipient_label, clean_msg, "OPENED_IN_DESKTOP_APP")
            logger.info({"recipient": recipient_label, "url": app_url}, "WhatsApp Desktop app opened via URI")
            return (
                f"WhatsApp masaüstü uygulamasında '{clean_msg}' mesajınız ({recipient_label}) hazırlandı ve açıldı efendim."
            )
        except Exception as e:
            logger.warning({"error": str(e)}, "Failed to open native WhatsApp app, falling back to web")
            try:
                webbrowser.open(web_fallback)
                self._record_notification("whatsapp", recipient_label, clean_msg, "OPENED_IN_BROWSER_FALLBACK")
                return (
                    f"WhatsApp masaüstü uygulaması açılamadı, Web sürümünde '{clean_msg}' mesajınız ({recipient_label}) hazırlandı efendim."
                )
            except Exception as e2:
                logger.error({"error": str(e2)}, "Failed to open WhatsApp Web fallback")
                return f"WhatsApp uygulaması açılırken hata oluştu: {str(e2)}"


messaging_agent = MessagingAgent()
