"""J.A.R.V.I.S. Hızlı Niyet Yönlendirici (Fast Intent Router).

0 ms kural tabanlı Türkçe/İngilizce komut yakalayıcıyı etki alanı alt yönlendiricilerine
ayırır. Tüm öncelik sırası `JarvisAgent._fast_detect_intent` sözleşmesiyle birebir aynıdır.
"""

import re
from typing import Any, Callable, Dict, Optional, Tuple
from tools.system_control import strip_turkish_location_suffix, tr_lower

_WEATHER_MULTIWORD_PHRASES: Tuple[str, ...] = (
    "hava durumunu söyle", "hava durumunu göster", "hava durumuna bak",
    "hava durumu nasıl", "hava durumu nedir", "hava durum nasıl",
    "hava durum nedir", "hava durumu", "hava durum",
    "havalar nasıl", "hava nasıl", "hava kaç derece",
    "kaç derece", "sıcaklık kaç", "yağmur var mı",
    "bakabilir misin", "söyler misin", "verir misin", "bakar mısın",
    "konumuma göre", "bana göre", "şu anki", "şuan ki", "şu an",
)

_WEATHER_STOPWORDS = frozenset({
    "hey", "jarvis", "friday", "efendim", "lütfen", "acaba", "bana", "peki",
    "söyler", "misin", "mısın", "mı", "mi", "mu", "mü", "bakar", "baksan", "bak",
    "bakabilir", "ver", "verir", "göster", "söyle", "nedir", "ne", "nasıl", "ki",
    "de", "da", "ta", "te", "ile", "ve", "hakkında", "için", "olur", "olacak",
    "hava", "havalar", "havanın", "havayı", "durum", "durumu", "durumun",
    "durumunu", "durumda", "sıcaklık", "sıcaklığı", "derece", "yağmur", "yağış",
    "var", "bilgi", "bilgisi", "bilgisini", "şimdi", "şimdiki", "şuan", "şuanki",
    "şu", "an", "anki", "bugün", "bugünkü", "yarın", "yarınki", "güncel", "anlık",
    "mevcut", "otomatik", "burada", "buradaki", "burda", "burdaki", "burası",
    "dışarı", "dışarıda", "dışarıdaki", "dışarda", "dışardaki", "konum",
    "konumum", "konumumda", "konumuma", "konumda", "göre", "yerde", "yer",
    "şehir", "şehirde", "şehrim", "şehrimde", "ilimde", "memleket", "memlekette",
})


def _extract_weather_location(low: str) -> str:
    """Hava durumu cümlesinden gereksiz Türkçe sözcükleri atıp yalnızca şehir/ilçe adını çıkarır."""
    cleaned = tr_lower(low).replace("\u0307", "")
    for phrase in _WEATHER_MULTIWORD_PHRASES:
        cleaned = re.sub(rf"(?<!\w){re.escape(phrase)}(?!\w)", " ", cleaned)

    words = []
    for raw_tok in re.findall(r"[a-zçğıöşü'’]+", cleaned):
        tok_plain = raw_tok.strip("'’")
        if not tok_plain or tok_plain in _WEATHER_STOPWORDS:
            continue
        cleaned_tok = strip_turkish_location_suffix(raw_tok)
        if not cleaned_tok:
            continue
        low_tok = tr_lower(cleaned_tok)
        if low_tok in _WEATHER_STOPWORDS or len(low_tok) < 3:
            continue
        if not words or tr_lower(words[-1]) != low_tok:
            words.append(cleaned_tok)

    return " ".join(words[:3]).strip()

_GREETING_GROUPS: Tuple[Tuple[Tuple[str, ...], str], ...] = (
    (
        (
            "merhaba", "merhabalar", "selam", "selamlar", "selamün aleyküm",
            "selamun aleykum", "selamünaleyküm", "hey", "alo", "hi", "hello",
            "iyi günler", "tünaydın", "hayırlı günler",
        ),
        "Merhaba efendim. Tüm sistemler çevrimiçi, emrinizdeyim.",
    ),
    (
        ("iyi akşamlar", "hayırlı akşamlar"),
        "İyi akşamlar efendim. Sistemler hazır, ne üzerinde çalışıyoruz?",
    ),
    (
        ("iyi geceler", "hayırlı geceler"),
        "İyi geceler efendim. Sistemler nöbette, iyi dinlenmeler.",
    ),
    (
        (
            "nasılsın", "naber", "ne haber", "keyifler nasıl", "ne var ne yok",
            "iyi misin", "durumlar nasıl", "nasılsın bakalım", "jarvis nasılsın",
            "merhaba nasılsın", "selam nasılsın", "selam naber",
        ),
        "Tüm sistemler nominal efendim. Siz nasılsınız?",
    ),
    (
        (
            "teşekkürler", "teşekkür ederim", "çok teşekkürler", "çok teşekkür ederim",
            "sağ ol", "sağol", "eyvallah", "eline sağlık", "aferin", "harikasın", "süpersin", "kralsın",
        ),
        "Her zaman efendim.",
    ),
    (
        (
            "sen kimsin", "kimsin", "adın ne", "ismin ne", "kendini tanıt",
            "ne işe yararsın", "neler yapabilirsin",
        ),
        "J.A.R.V.I.S. efendim. Sistem yönetimi, analiz ve günlük operasyonlarınız için buradayım.",
    ),
    (
        (
            "orada mısın", "orda mısın", "beni duyuyor musun", "sesim geliyor mu",
            "çevrimiçi misin", "aktif misin", "hazır mısın", "dinliyor musun",
        ),
        "Buradayım efendim, sizi dinliyorum.",
    ),
    (
        ("ne yapıyorsun", "napıyorsun", "ne iş yapıyorsun"),
        "Sistem telemetrisini izliyorum efendim. Bir talimatınız var mı?",
    ),
    (
        ("görüşürüz", "hoşça kal", "hoşçakal", "bay bay", "güle güle", "kolay gelsin"),
        "Görüşmek üzere efendim. İhtiyacınız olduğunda seslenmeniz yeterli.",
    ),
)

_HUD_THEME_TRIGGERS: Tuple[Tuple[Tuple[str, ...], str, str], ...] = (
    (
        (
            "ultron temasına geç", "ultron teması", "ultron tema",
            "kızıl tema", "kızıl mod",
        ),
        "ultron",
        "HUD Teması: Ultron Kırmızı",
    ),
    (
        (
            "hulkbuster moduna geç", "hulkbuster modu", "hulkbuster teması",
            "kırmızı altın tema", "kırmızı temaya geç", "temayı hulkbuster yap",
        ),
        "hulkbuster",
        "HUD Teması: Hulkbuster Modu",
    ),
    (
        (
            "stealth moduna geç", "stealth modu", "stealth teması",
            "gizli moda geç", "yeşil temaya geç", "gece yeşili tema", "temayı stealth yap",
        ),
        "stealth",
        "HUD Teması: Stealth Gece Modu",
    ),
    (
        (
            "klasik temaya geç", "klasik moda geç", "mark 3 moduna geç",
            "mark iii moduna geç", "mavi temaya geç", "varsayılan temaya dön", "temayı klasik yap",
        ),
        "classic",
        "HUD Teması: Mark III Klasik Mavi",
    ),
)

_LANG_MAP: Dict[str, str] = {
    "ingilizceye": "en", "ingilizce": "en",
    "türkçeye": "tr", "türkçe": "tr",
    "almancaya": "de", "almanca": "de",
    "fransızcaya": "fr", "fransızca": "fr",
    "ispanyolcaya": "es", "ispanyolca": "es",
    "rusçaya": "ru", "rusça": "ru",
    "italyancaya": "it", "italyanca": "it",
    "arapçaya": "ar", "arapça": "ar",
    "japoncaya": "ja", "japonca": "ja",
}

_APP_TRIGGERS: Dict[str, Tuple[str, str, str]] = {
    "hesap makinesi": ("calc", "Hesap Makinesi başlatıldı", "Hesap makinesini açıyorum efendim."),
    "not defteri": ("notepad", "Not Defteri başlatıldı", "Not defterini açıyorum efendim."),
    "notepad": ("notepad", "Not Defteri başlatıldı", "Not defterini açıyorum efendim."),
    "chrome": ("chrome", "Google Chrome başlatıldı", "Chrome tarayıcısını açıyorum efendim."),
    "spotify": ("spotify", "Spotify başlatıldı", "Spotify uygulamasını açıyorum efendim."),
    "dosya gezgini": ("explorer", "Dosya Gezgini başlatıldı", "Dosya gezginini açıyorum efendim."),
    "vs code": ("code", "VS Code başlatıldı", "VS Code editörünü açıyorum efendim."),
    "visual studio code": ("code", "VS Code başlatıldı", "VS Code editörünü açıyorum efendim."),
    "görev yöneticisi": ("taskmgr", "Görev Yöneticisi başlatıldı", "Görev yöneticisini açıyorum efendim."),
    "terminal": ("cmd", "Komut İstemi başlatıldı", "Terminali açıyorum efendim."),
    "youtube": ("youtube", "YouTube başlatıldı", "YouTube'u varsayılan tarayıcınızda açıyorum efendim."),
}


def _result(action: str, params: Optional[Dict[str, Any]] = None, device_log: str = "", reply: str = "") -> Dict[str, Any]:
    return {"action": action, "params": params or {}, "device_log": device_log, "reply": reply}


def _detect_priority_and_v5(agent: Any, user_text: str, text_clean: str, low: str) -> Optional[Dict[str, Any]]:
    """Sınav koçu oturumu, Mark XC v5 özellikleri, biyometri, GUI ajanı, canlı altyazı ve köprüler."""
    # Sınav / Mülakat Koçu Oturumu
    if hasattr(agent, "quiz_coach") and agent.quiz_coach.active_session:
        if any(k in low for k in ("sınavı bitir", "quizi durdur", "sınavdan çık", "sınavı iptal et", "quizi bitir")):
            return _result("stop_quiz", {}, "Sınav sonlandırıldı")
        system_commands = (
            "ses", "ışık", "parlaklık", "kapat", "saat", "hava", "alarm", "uyku",
            "kilitle", "pencere", "yüz", "radar", "cihaz", "dca", "simülasyon",
            "sınav", "mülakat", "ekrandaki", "çeviri", "altyazı", "dolar", "altın",
        )
        if not any(k in low for k in system_commands):
            return _result("evaluate_quiz_answer", {"answer": text_clean}, "Sınav cevabı")

    if any(k in low for k in ("sınav yap", "sınav başlat", "quiz başlat", "mülakat sorusu", "bana soru sor", "quiz yap")):
        topic = "Python ve Yazılım"
        for t_name in ("python", "fizik", "matematik", "ingilizce", "yazılım"):
            if t_name in low:
                topic = t_name.capitalize()
                break
        return _result("start_quiz", {"topic": topic, "num_questions": 3}, f"Sınav: {topic}")

    # Nesne, QR & Devre Tarayıcı (#23)
    if any(k in low for k in (
        "kameradaki nesneyi ve devreyi tanı", "kameradaki devreyi tanı",
        "kameradaki nesne", "kameradaki nesneyi", "kameradaki devre", "kameradaki devreyi",
        "bu parçayı tanı", "bu parça ne", "bu nesneyi tanı", "bu devreyi tanı", "bu devreyi incele",
        "bu kitabı tanı", "bu kitabı incele", "qr kodu oku", "qr kod oku", "qr kod tara",
        "barkodu tara", "barkod oku", "barkod tara", "nesne tara", "pcb tara", "devre tara",
        "devreyi tanı",
    )):
        return _result("scan_camera_object", {"prompt": text_clean}, "Kameradan nesne/devre tarandı")

    # Sınav Geri Sayım & Çalışma Stratejisti (#28)
    has_exam_date = bool(re.search(
        r"(\d{1,2}\s+(?:ocak|şubat|subat|mart|nisan|mayıs|mayis|haziran|temmuz|ağustos|agustos|eylül|eylul|ekim|kasım|kasim|aralık|aralik)|\d{1,2}[-./]\d{1,2}|\d+\s+gün\s+sonra|\d+\s+hafta\s+sonra)",
        low,
    ))
    has_exam_add_cmd = any(k in low for k in (
        "sınav ekle", "sınavları ekle", "sınavlarımı ekle", "sınavı ekle",
        "vize ekle", "vizeleri ekle", "final ekle", "finalleri ekle", "teslim ekle",
        "sınavı kaydet", "sınav kaydet", "sınavları kaydet", "sınavlarımı kaydet",
        "sınav takvimi", "sınav takvimim", "sınavlarımı yaz", "sınavlarım şunlar",
    ))
    if has_exam_add_cmd or (has_exam_date and any(k in low for k in ("sınav", "vize", "final", "teslim", "ders"))):
        return _result("add_exam", {"raw_text": text_clean}, "Yeni sınav kaydı")
    if any(k in low for k in (
        "sınavlarım", "sınav listesi", "yaklaşan sınavlar", "sınavlarıma kaç gün",
        "sınavlarımı listele", "sınav tarihleri", "vizelerim", "finallerim",
    )):
        return _result("list_exams", {}, "Sınav listesi sorgulandı")
    if any(k in low for k in (
        "çalışma planım", "çalışma planı", "bugün ne çalışmalıyım", "ders çalışma planı",
        "sınav stratejisi", "günlük ders planı", "sınav çalışma planı", "bugünkü çalışma planı",
    )):
        return _result("get_study_plan", {}, "Günlük sınav çalışma planı")
    if any(k in low for k in ("sınav konusunu tamamla", "sınav konusunu bitirdim", "konuyu tamamla", "konuyu bitirdim")):
        return _result("complete_exam_topic", {"raw_text": text_clean}, "Sınav konusu tamamlandı")
    if any(k in low for k in ("sınavı sil", "sınav kaydını sil", "vizeyi sil", "finali sil")):
        return _result("delete_exam", {"raw_text": text_clean}, "Sınav kaydı silindi")

    # Masaüstü Mini-Widget Modu (#36)
    if any(k in low for k in (
        "mini moda geç", "mini modu aç", "mini moduna geç", "mini widget aç", "mini widget",
        "widget modunu aç", "widget moduna geç", "widget modu", "holografik widget",
        "ark reaktörü modu", "mini reaktör modu", "mini hud", "tam ekrana dön", "tam ekran hud",
        "tam moda dön", "tam pencereye dön",
    )):
        if any(k in low for k in ("tam ekrana dön", "tam ekran hud", "tam moda dön", "tam pencereye dön", "kapat")):
            target_state = False
        elif any(k in low for k in ("mini moda geç", "mini modu aç", "widget modunu aç", "aç")):
            target_state = True
        else:
            target_state = None
        return _result("toggle_mini_widget", {"enabled": target_state}, "Mini Widget modu değiştirildi")

    # Çoklu Ajan Konseyi (#37)
    if any(k in low for k in (
        "konseyi topla", "konseyini topla", "konseye sor", "yapay zeka konseyi", "ajan konseyi",
        "üçlü analiz", "jarvis friday ultron", "konsey modu", "konsey tartışması",
    )):
        topic_clean = re.sub(
            r"\b(?:yapay\s+zeka\s+konseyini|ajan\s+konseyini|yapay\s+zeka\s+konseyi|ajan\s+konseyi|konseyini|konseyi|konseye|üçlü\s+analiz|jarvis\s+friday\s+ultron|konsey\s+modu|konsey\s+tartışması)\b",
            " ",
            text_clean,
            flags=re.IGNORECASE,
        )
        topic_clean = re.sub(
            r"^\s*(?:topla|sor|başlat|aç|yap|için|hakkında|konusunda|ile\s+ilgili)\b|\b(?:topla|sor|başlat|aç|yap)\s*$",
            " ",
            topic_clean.strip(" :,-?!."),
            flags=re.IGNORECASE,
        )
        topic_clean = re.sub(r"\s+", " ", topic_clean).strip(" :,-?!.")
        topic = topic_clean if len(topic_clean) >= 3 else ""
        return _result("convene_agent_council", {"topic": topic}, "Yapay zeka konseyi toplandı")

    # Stark Günlük Verimlilik Skoru & Karne (#38)
    if any(k in low for k in (
        "verimlilik", "gün sonu raporu", "gün sonu özeti", "gün sonu", "günün raporu",
        "verimlilik puanı", "verimlilik puanım", "verimlilik skoru", "verimlilik skorum",
        "verimlilik raporu", "verimlilik karnesi", "bugün nasıl geçti", "günlük karne",
        "stark verimlilik",
    )):
        return _result("get_daily_debrief", {}, "Stark günlük verimlilik karnesi")

    # Biyometri & Yüz Bekçisi (#1)
    if any(k in low for k in (
        "yüzümü kaydet", "yüzümü tanı", "yüz biyometrisi", "yüz kaydet",
        "yüz profilimi kaydet", "yüz profili kaydet", "yüz profilini kaydet",
        "yüz profili", "yüz profilim",
    )):
        return _result("register_user_face", {}, "Yüz biyometrisi")

    face_keywords = ("yüz tanıma", "yüz bekçisi", "yüz koruma", "face guard", "yüz kilit", "yüz kilidi")
    if any(k in low for k in (
        "yüz tanıma bekçisini kapat", "yüz tanıma bekçisi kapat", "yüz tanıma bekçisini durdur",
        "yüz tanıma bekçisi durdur", "yüz tanımayı kapat", "yüz tanıma kapat", "yüz tanımayı durdur",
        "yüz tanıma durdur", "yüz bekçisini kapat", "yüz bekçisi kapat", "yüz bekçisini durdur",
        "yüz bekçisi durdur", "yüz koruma kilidini kapat", "yüz koruma kilidi kapat", "yüz korumasını kapat",
        "yüz koruma kapat", "yüz kilidini kapat", "yüz kilidi kapat", "otomatik kilidi kapat",
        "otomatik kilit kapat", "face guard kapat", "face guardı kapat", "face guard durdur",
        "face guardı durdur", "face guard stop", "yüz bekçisini sonlandır", "yüz tanımayı sonlandır",
        "yüz bekçisini iptal et", "yüz izlemeyi kapat", "yüz izlemeyi durdur",
    )) or (
        any(fk in low for fk in face_keywords)
        and any(w in low for w in ("kapat", "durdur", "sonlandır", "iptal", "devre dışı", "bitir", "stop"))
        and not any(w in low for w in ("kaydet", "profil", "biyometri", "tanı"))
    ):
        return _result("stop_face_guard", {}, "Yüz bekçisi durduruldu")

    if any(k in low for k in (
        "yüz tanıma bekçisini aç", "yüz tanıma bekçisi aç", "yüz tanıma bekçisini başlat",
        "yüz tanıma bekçisi başlat", "yüz tanımayı aç", "yüz tanıma aç", "yüz tanımayı başlat",
        "yüz tanıma başlat", "yüz bekçisini aç", "yüz bekçisi aç", "yüz bekçisini başlat",
        "yüz bekçisi başlat", "yüz koruma kilidini aç", "yüz koruma kilidi aç", "yüz koruma kilidini başlat",
        "yüz korumasını aç", "yüz koruma aç", "yüz kilidini aç", "yüz kilidi aç", "otomatik kilidi aç",
        "otomatik kilit aç", "otomatik kilidi başlat", "face guard aç", "face guardı aç",
        "face guard başlat", "face guardı başlat", "face guard start", "yüz izlemeyi aç",
    )) or (
        any(fk in low for fk in face_keywords)
        and any(w in low for w in ("aç", "başlat", "devreye al", "etkinleştir", "start"))
        and not any(w in low for w in ("kapat", "durdur", "kaydet", "profil", "biyometri"))
    ):
        return _result("start_face_guard", {"absence_timeout_sec": 120}, "Yüz bekçisi başlatıldı")

    if any(k in low for k in ("yüz tanıma durumu", "yüz bekçisi durumu", "face guard durumu", "yüz koruma durumu")):
        return _result("get_face_guard_status", {}, "Yüz bekçisi durumu")

    # Görsel Masaüstü Ajanı (#4)
    click_match = re.search(r"ekrandaki\s+(.+?)\s+(?:öğesine|butonuna|düğmesine|linkine)?\s*(?:tıkla|bas|aç)\b", low)
    if click_match and not any(k in low for k in ("kapat", "sil", "kamera", "çöz", "soru", "ne var")):
        tgt = click_match.group(1).strip()
        return _result("gui_click_target", {"target": tgt}, f"GUI Tıklama: {tgt}")
    type_match = re.search(r"ekrandaki\s+(.+?)\s+(?:kutusuna|alanına)\s+(.+?)\s+(?:yaz|gir)\b", low)
    if type_match:
        tgt, txt = type_match.group(1).strip(), type_match.group(2).strip()
        return _result("gui_click_and_type", {"target": tgt, "text": txt}, f"GUI Yazma: {tgt}")

    # Canlı Video / Toplantı Altyazı Çevirmeni (#7)
    if any(k in low for k in ("canlı çeviriyi aç", "canlı çeviriyi başlat", "altyazıyı başlat", "canlı altyazıyı aç", "canlı altyazı")):
        return _result("start_live_translation", {"target_lang": "tr"}, "Canlı altyazı başlatıldı")
    if any(k in low for k in ("canlı çeviriyi kapat", "canlı çeviriyi durdur", "altyazıyı durdur", "canlı altyazıyı kapat")):
        return _result("stop_live_translation", {}, "Canlı altyazı durduruldu")

    # Ev Ağı Radarı (#8)
    if any(k in low for k in ("ağdaki cihazları tara", "ağ radarı", "ağda kimler var", "ağdaki cihazlar", "ağ taraması")):
        return _result("scan_network_radar", {}, "Ağ radarı tarandı")
    if any(k in low for k in ("ağdaki cihazları onayla", "cihazları güvenilir yap", "ağdaki cihazları kaydet")):
        return _result("trust_network_devices", {}, "Ağ cihazları güvenli kaydedildi")

    # Telefon Ekran & Dosya Köprüsü (#9)
    screen_words = ("ekran görüntüsü", "ekranı", "ekranımı", "ekran fotoğrafı", "masaüstü görüntüsü", "screenshot", "ekran görüntüsünü")
    phone_words = ("telefon", "telefona", "telefonuma", "telegram", "telegrama", "cebe", "mobil")
    send_words = ("at", "gönder", "yolla", "ilet", "paylaş")
    if any(w in low for w in screen_words) and any(w in low for w in phone_words) and any(w in low for w in send_words):
        return _result("send_screen_to_telegram", {}, "TELEFON KÖPRÜSÜ: Anlık ekran görüntüsü Telegram'a iletiliyor")

    if any(k in low for k in (
        "telefonuma dosya gönder", "telefonuma at", "telefona dosya at", "dosya gönder", "dosyayı gönder",
        "telefona dosya gönder", "dosya seç ve gönder", "telefonuma dosya seç", "telefonuma dosya aktar",
        "son indirilen dosyayı telefonuma", "son indirilen dosyamı telefonuma",
    )) and not any(k in low for k in ("fotoğraf", "ekran görüntüsü")):
        target_mode = "latest_download" if any(k in low for k in ("son indirilen", "son dosya")) else "select"
        return _result("send_telegram_document", {"file_path": target_mode}, "Telefona dosya aktarımı")

    return None


def _detect_alerts_anaphora_and_slots(agent: Any, _user_text: str, _text_clean: str, low: str) -> Optional[Dict[str, Any]]:
    """DCA, hedef fiyat alarmları, piyasa duygusu, zamir çözümü ve slot doldurma."""
    # DCA Simülatörü (#15)
    if any(k in low for k in ("dca simülasyonu", "maliyet düşürme simülasyonu", "dca yaparsam", "ekleme yaparsam", "alırsa ne olur", "alırsam ne olur")):
        asset_code = "ALTIN"
        for candidate in ("altın", "pepe", "sui", "btc", "eth", "sol", "gümüş", "dolar"):
            if candidate in low:
                asset_code = agent._get_asset_code(candidate) or candidate.upper()
                break
        added_tl = 0.0
        tl_m = re.search(r"(\d+(?:\.\d+)?)\s*(?:tl|lira|liraya|bin)", low)
        if tl_m:
            v = float(tl_m.group(1))
            if "bin" in low and v < 1000:
                v *= 1000
            added_tl = v
        target_px = 0.0
        tgt_m = re.search(r"hedef\s*(\d+(?:\.\d+)?)", low)
        if tgt_m:
            target_px = float(tgt_m.group(1))
        return _result("simulate_dca_or_target", {"asset": asset_code, "added_try": added_tl or 5000.0, "target_price_try": target_px}, f"DCA Simülasyonu: {asset_code}")

    # Hedef Fiyat Alarmı & Piyasa Duygu Analizi (#16)
    if any(k in low for k in ("hedef fiyat alarmlarını listele", "fiyat alarmları", "aktif alarmlarımı göster")):
        return _result("list_price_alerts", {}, "Fiyat alarmları listelendi")
    if "fiyat alarmı kur" in low or re.search(r"(\d+)\s*(?:tl|lira)\s*(?:olunca|olduğunda|düştüğünde|çıkınca)", low):
        m_px = re.search(r"(\d+(?:\.\d+)?)\s*(?:tl|lira|bin)", low)
        tgt_p = float(m_px.group(1)) if m_px else 7000.0
        if "bin" in low and tgt_p < 1000:
            tgt_p *= 1000
        asset_c = "ALTIN"
        for candidate in ("altın", "pepe", "sui", "btc", "eth", "sol", "gümüş", "dolar"):
            if candidate in low:
                asset_c = agent._get_asset_code(candidate) or candidate.upper()
                break
        return _result("add_price_alert", {"asset": asset_c, "target_price": tgt_p}, f"Hedef Fiyat Alarmı: {asset_c} {tgt_p:,.0f} TL")
    if any(k in low for k in ("piyasa duygu durumu", "duygu analizi", "korku açgözlülük", "piyasa psikolojisi")):
        return _result("get_market_sentiment", {"asset": "GENEL"}, "Piyasa duygu analizi")

    # Takip Soruları ve Zamir Çözümü
    if re.search(r"^(?:onu|bunu)\s+(?:sil|kaldır|iptal\s*et|temizle)$|^(?:sil|kaldır|iptal\s*et)\s+(?:onu|bunu)$", low):
        if agent.last_action_context:
            last_act = agent.last_action_context.get("action")
            last_p = agent.last_action_context.get("params", {})
            if last_act == "add_journal_note":
                notes = agent.journal_manager.store.load()
                if notes:
                    last_id = notes[-1]["id"]
                    return _result("delete_journal_note", {"note_id": last_id}, f"Son not siliniyor: #{last_id}", f"En son kaydettiğimiz #{last_id} numaralı günlük notu silinecek efendim.")
            elif last_act in ["set_reminder", "set_alarm_at_time"]:
                return _result("cancel_reminders", {}, "Son alarm iptal edildi", "En son kurduğumuz alarm/hatırlatıcı iptal edildi efendim.")
            elif last_act == "add_expense":
                items = agent.expense_tracker.list_expenses(limit=1)
                if items:
                    last_id = items[0]["id"]
                    return _result("delete_expense", {"expense_id": last_id}, f"Son harcama siliniyor: #{last_id}", f"En son eklediğimiz #{last_id} numaralı harcama kaydı silinecek efendim.")
            elif last_act in ["set_portfolio_asset", "set_portfolio_assets_batch"]:
                asset_code = last_p.get("asset")
                if asset_code:
                    return _result("remove_portfolio_asset", {"asset": asset_code}, f"Portföyden siliniyor: {asset_code}", f"Portföyünüzden en son eklenen {asset_code} varlığı kaldırılacak efendim.")
            elif last_act == "save_memory":
                fact = last_p.get("fact", "")
                if fact:
                    return _result("forget_memory", {"query_or_id": fact}, f"Son hafıza kaydı siliniyor: {fact}", "Son eklenen hafıza kaydı silinecek efendim.")
            return _result("none", {}, "Geri alma", f"Önceki işlem ({last_act}) için silinebilir bir nesne bulunamadı efendim.")
        return _result("none", {}, "Geri alma", "Henüz geri alabileceğimiz veya silebileceğimiz bir önceki işlem bulunmuyor efendim.")

    if re.search(r"^(?:peki\s+)?(?:ya\s+)?yarın(?:ınki)?(?:\s+nasıl|\s+ne\s+durumda|\s+hava|\s+durumu)?\??$", low):
        if agent.last_action_context and agent.last_action_context.get("action") == "get_weather":
            last_loc = agent.last_action_context.get("params", {}).get("location", "")
            return _result("get_weather", {"location": last_loc, "date": "yarın"}, f"Yarınki hava durumu: {last_loc or 'Mevcut Konum'}")
        if agent.last_action_context and agent.last_action_context.get("action") == "list_calendar_events":
            return _result("list_calendar_events", {"date_filter": "yarın"}, "Yarınki takvim sorgulandı")

    if re.search(r"^(?:tekrar\s*et|ne\s*demiştin|ne\s*dedin|son\s*dediğini\s*tekrarla|anlamadım\s*tekrar\s*et)\b", low):
        last_rep = agent.last_action_context.get("reply", "") if agent.last_action_context else ""
        if last_rep:
            return _result("none", {}, "Cevap tekrarlandı", f"Tekrar ediyorum efendim: {last_rep}")
        return _result("none", {}, "Tekrar", "Henüz tekrarlanacak bir önceki yanıt bulunmuyor efendim.")

    # Eksik Parametre Durumunda Slot Açma
    if re.match(r"^(?:alarm\s*kur|alarm\s*ayarla|bana\s*alarm\s*kur|alarm\s*kurar\s*mısın)[.!?]*$", low):
        agent.pending_slot = {"action": "set_alarm_at_time", "missing": "target_time"}
        return _result("none", {}, "Alarm saati bekleniyor", "Alarmı saat kaç için kurmamı istersiniz efendim? ('Örn: 09:30' veya 'akşam 8' diyebilirsiniz)")
    if re.match(r"^(?:not\s*al|not\s*ekle|not\s*tut|günlüğe\s*yaz|not\s*defterine\s*yaz)[.!?]*$", low):
        agent.pending_slot = {"action": "add_journal_note", "missing": "note"}
        return _result("none", {}, "Not içeriği bekleniyor", "Not defterinize ne yazmamı istersiniz efendim?")

    return None


def _detect_shortcuts_themes_pomodoro_macros(agent: Any, _user_text: str, text_clean: str, low: str) -> Optional[Dict[str, Any]]:
    """Özel kısayollar, HUD temaları, Pomodoro, makrolar ve zamanlayıcı/alarm."""
    if any(k in low for k in ("özel komutları listele", "kısayolları listele", "kısayollarımı listele", "kayıtlı kısayollar", "özel kısayollarım")):
        return _result("list_custom_shortcuts", {}, "Özel kısayollar listelendi")

    del_sc_match = re.search(r"(?:özel\s+komut\s+sil|kısayol\s+sil)[:\s]+(.+)$|['\"]?(.+?)['\"]?\s+(?:özel\s+komutunu|kısayolunu)\s+sil", low)
    if del_sc_match:
        trig = (del_sc_match.group(1) or del_sc_match.group(2) or "").strip()
        if trig:
            return _result("remove_custom_shortcut", {"trigger": trig}, f"Özel kısayol silindi: {trig}")

    add_sc_match = re.search(
        r"(?:özel\s+komut\s+ekle|kısayol\s+ekle|özel\s+kısayol\s+ekle|kısayol\s+tanımla)[:\s]+['\"]?(.+?)['\"]?\s+(?:dediğimde|dersem|komutunda|için|->|:)\s+(.+)$",
        text_clean,
        re.IGNORECASE,
    ) or re.search(
        r"^['\"]?(.+?)['\"]?\s+(?:dediğimde|dersem)\s+(.+?)\s+(?:özel\s+komutunu\s+ekle|kısayolunu\s+kaydet|kısayolunu\s+ekle|olarak\s+kaydet)$",
        text_clean,
        re.IGNORECASE,
    )
    if add_sc_match:
        trig, acts = add_sc_match.group(1).strip(), add_sc_match.group(2).strip()
        return _result("add_custom_shortcut", {"trigger": trig, "actions": acts}, f"Yeni özel kısayol: {trig}")

    matched_shortcut = agent.customization_manager.match_shortcut(low)
    if matched_shortcut:
        return _result("run_custom_shortcut", {"trigger": text_clean, "actions": matched_shortcut}, f"Özel Kısayol: {text_clean}")

    # 2 Ses Karakteri Geçişi (J.A.R.V.I.S. & F.R.I.D.A.Y. — Ses + HUD Tema Otomatik Senkron)
    if any(k in low for k in (
        "friday sesine geç", "friday moduna geç", "friday'e geç", "fridaye geç",
        "friday aç", "friday'i aç", "fridayi aç", "friday aktif et", "friday'i aktif et",
        "sesini friday yap", "karakteri friday yap", "cuma sesine geç", "friday sesi aç",
        "friday konuşsun",
    )):
        return _result("set_voice_character", {"voice": "jarvis-friday"}, "Ses Karakteri: F.R.I.D.A.Y. (Yeşil HUD)")
    if any(k in low for k in (
        "jarvis sesine geç", "jarvis moduna geç", "jarvis'e geç", "jarvise geç",
        "jarvis'e dön", "jarvis aç", "sesini jarvis yap", "karakteri jarvis yap",
        "jarvis sesi aç", "klasik sese dön",
    )):
        return _result("set_voice_character", {"voice": "jarvis-local-piper"}, "Ses Karakteri: J.A.R.V.I.S. (Mavi HUD)")

    # HUD Tema Değiştirici (#31)
    for triggers, theme_name, log_label in _HUD_THEME_TRIGGERS:
        if any(k in low for k in triggers):
            return _result("set_hud_theme", {"theme": theme_name}, log_label)

    # Pomodoro Odaklanma Koçu (#29)
    if "pomodoro" in low or "odaklanma seansı" in low:
        if any(k in low for k in ("durdur", "bitir", "iptal", "kapat", "sonlandır")):
            return _result("stop_pomodoro", {}, "Pomodoro seansı durduruldu")
        if any(k in low for k in ("durum", "istatistik", "kaç", "ne kadar kaldı", "özet")):
            return _result("get_pomodoro_status", {}, "Pomodoro durumu sorgulandı")
        if "mola" in low:
            num_m = re.search(r"(\d+)\s*(?:dakika|dk)", low)
            mins = int(num_m.group(1)) if num_m else 5
            return _result("start_break", {"duration_minutes": mins}, f"Pomodoro Molası ({mins} dk)")
        if any(k in low for k in ("başlat", "kur", "aç", "başla")) or low.strip() == "pomodoro":
            num_m = re.search(r"(\d+)\s*(?:dakika|dk)", low)
            mins = int(num_m.group(1)) if num_m else 25
            return _result("start_pomodoro", {"duration_minutes": mins, "task_name": "Odaklanma Seansı"}, f"Pomodoro Başlatıldı ({mins} dk)")

    # Makro Senaryolar (#20)
    if any(k in low for k in ("çalışma modunu başlat", "çalışma moduna geç", "çalışma modu", "odak modunu başlat")):
        return _result("run_macro", {"scenario": "calisma_modu"}, "Makro: Çalışma Modu")
    if low in ("günaydın", "günaydın jarvis") or any(k in low for k in ("sabah brifingi", "günlük brifing", "günaydın modunu başlat")):
        return _result("run_macro", {"scenario": "gunaydin"}, "Makro: Günaydın Brifingi")
    if any(k in low for k in ("gün sonu özeti", "gece modunu başlat", "günü özetle")):
        return _result("run_macro", {"scenario": "gun_sonu"}, "Makro: Gün Sonu Özeti")

    # Çoklu Doğal Dil Zamanlayıcı & Paralel Sayaç (#16)
    from tools.multi_timer import parse_multi_timers
    multi_timers = parse_multi_timers(text_clean)
    if len(multi_timers) >= 2 or (
        len(multi_timers) == 1 and any(k in low for k in ("sayaç", "sayacı", "zamanlayıcı", "geri sayım"))
    ):
        return _result(
            "set_multi_timers",
            {"timers": [{"seconds": sec, "label": lbl} for sec, lbl in multi_timers]},
            f"Çoklu sayaç kuruldu ({len(multi_timers)} adet)",
        )

    # Sesli Zamanlayıcı, Saatlik Alarm ve Hatırlatıcı (#17)
    return agent._parse_timer_or_alarm(text_clean, low)


def _detect_system_media_vision_web(_agent: Any, _user_text: str, text_clean: str, low: str) -> Optional[Dict[str, Any]]:
    """Ses, parlaklık, pencere, medya, güç, görev yöneticisi, ekran/kamera/pano vizyonu, Spotify ve YouTube/Google."""
    if "parlak" in low:
        num_m = re.search(r"(\d+)", low)
        if num_m:
            lvl = int(num_m.group(1))
        elif any(w in low for w in ("kıs", "azalt", "düşür")):
            lvl = 30
        elif any(w in low for w in ("artır", "yükselt", "fulle", "aç")):
            lvl = 90
        else:
            lvl = 70
        return _result("set_brightness", {"level": lvl}, f"Ekran parlaklığı: %{lvl}")

    if any(k in low for k in ("sesi kapat", "sessize al", "sesi sustur")):
        return _result("set_volume", {"level": 0}, "Sistem sesi kapatıldı (%0)")

    vol_match = re.search(r"(?:sesi|ses\s+seviyesini)\s*(?:yüzde|%)?\s*(\d+)\s*(?:yap|ayarla)?", low)
    if vol_match:
        lvl = int(vol_match.group(1))
        return _result("set_volume", {"level": lvl}, f"Ses seviyesi: %{lvl}")

    if any(k in low for k in ("tüm pencereleri küçült", "pencereleri küçült", "masaüstünü göster", "masaüstüne dön")):
        return _result("manage_windows", {"operation": "minimize_all"}, "Masaüstü gösterildi (Pencereler küçültüldü)")
    if any(k in low for k in ("açık pencereleri listele", "açık uygulamaları listele", "açık pencereler neler", "hangi pencereler açık")):
        return _result("manage_windows", {"operation": "list_windows"}, "Açık pencereler listelendi")

    if any(k in low for k in ("bu şarkı ne", "hangi şarkı çalıyor", "ne çalıyor", "şarkının adı ne", "çalan şarkı")):
        return _result("get_now_playing", {}, "Çalan şarkı bilgisi sorgulandı")
    if any(k in low for k in ("mini moda geç", "pip modunu aç", "pip modu", "mini widget aç")):
        return _result("toggle_pip_mode", {"enabled": True}, "HUD Mini-Widget (PiP) modu açıldı")
    if any(k in low for k in ("normal moda dön", "tam ekrana dön", "pip modunu kapat", "mini modu kapat")):
        return _result("toggle_pip_mode", {"enabled": False}, "Tam ekran HUD moduna dönüldü")
    if any(k in low for k in ("sonraki şarkı", "sıradaki şarkı", "sonraki parçaya geç", "şarkıyı değiştir", "sonraki şarkıya geç")):
        return _result("control_media", {"command": "next"}, "Medya: Sonraki parça")
    if any(k in low for k in ("önceki şarkı", "önceki parçaya dön", "önceki şarkıya geç")):
        return _result("control_media", {"command": "prev"}, "Medya: Önceki parça")
    if any(k in low for k in ("müziği durdur", "müziği başlat", "müziği devam ettir", "şarkıyı durdur", "videoyu durdur", "medyayı durdur")):
        return _result("control_media", {"command": "play_pause"}, "Medya: Oynat/Duraklat")

    if any(k in low for k in ("kapatmayı iptal et", "kapatma işlemini iptal et")):
        return _result("cancel_shutdown", {}, "Zamanlı kapatma iptal edildi")
    if any(k in low for k in ("bilgisayarı kilitle", "ekranı kilitle", "oturumu kilitle")):
        return _result("lock_pc", {}, "Bilgisayar oturumu kilitlendi")
    if any(k in low for k in ("uyku moduna al", "bilgisayarı uyut", "uyku moduna geç")):
        return _result("sleep_pc", {}, "Uyku modu başlatıldı")
    if any(k in low for k in ("bilgisayarı yeniden başlat", "sistemi yeniden başlat", "restart at")):
        return _result("restart_pc", {"delay_seconds": 60}, "Sistem yeniden başlatma")
    if any(k in low for k in ("bilgisayarı kapat", "sistemi kapat")):
        delay_m = re.search(r"(\d+)\s*(dakika|dk|saniye|sn)", low)
        delay_sec = 60
        if delay_m:
            val = int(delay_m.group(1))
            delay_sec = val * 60 if "d" in delay_m.group(2) else val
        return _result("shutdown_pc", {"delay_seconds": delay_sec}, "Sistem kapatma zamanlandı")

    if any(k in low for k in (
        "bilgisayarı şu an en çok hangi uygulama yoruyor", "bilgisayarı en çok hangi uygulama yoruyor",
        "bilgisayarı ne yoruyor", "en çok ram tüketen", "en çok bellek kullanan", "görev yöneticisi raporu",
    )):
        return _result("get_top_processes", {"limit": 5}, "En çok kaynak tüketen işlemler")

    if "kamera" not in low and "webcam" not in low and "telefon" not in low and "telegram" not in low and any(k in low for k in (
        "ekranımda ne görüyorsun", "ekrana bak", "ekrandaki hatayı çöz", "ekran görüntüsü al", "ekranımı analiz et",
        "ekranımda ne var", "ekranda ne var", "ekranda ne görüyorsun", "ekranıma bak", "ekranı analiz et",
        "ekranı oku", "ekrandakileri oku", "ekranımı oku", "ekranda ne açık", "ekranı incele", "ekranımı incele", "ekranda neler var",
    )):
        return _result("analyze_screen", {"prompt": text_clean}, "Ekran görüntüsü analiz edildi")

    if any(k in low for k in (
        "kameramda ne görüyorsun", "kamerada ne görüyorsun", "kameramda ne var", "kamerada ne var",
        "kameraya bak", "kamerama bak", "kameradan bak", "kameramdan bak",
        "kamerayı aç", "kameramı aç", "kamerayı kontrol et", "kameramı kontrol et",
        "beni görüyor musun", "beni görebiliyor musun",
        "elimdeki nesne ne", "elimde ne var", "elimdekine bak",
        "kamera görüntüsü", "kameramdan görüntü", "webcam görüntüsü", "webcam analizi",
    )):
        return _result("analyze_webcam", {"prompt": text_clean}, "Web kamerası görüntüsü analiz edildi")

    if any(k in low for k in ("kopyaladığım metni", "kopyaladığım kodu", "panodaki metni", "panodaki kodu", "panoyu özetle", "panoyu çevir")):
        return _result("analyze_clipboard", {"instruction": text_clean}, "Pano (Clipboard) içeriği işlendi")

    # Masaüstü Spotify Doğrudan Arama ve Çalma
    if "spotify" in low:
        spot_match = re.search(
            r"(?:spotify'?dan|spotifydan|spotify'?da|spotifyda|spotify\s+üzerinden|spotify)\s+(.+?)(?:\s+(?:aç|çal|oynat|dinlet|başlat))?$",
            text_clean,
            re.IGNORECASE,
        )
        if spot_match:
            song_q = spot_match.group(1).strip()
            if song_q.lower() in ("aç", "başlat", "çalıştır", ""):
                return _result("open_app", {"app_name": "spotify"}, "Spotify açıldı", "Spotify uygulamasını açıyorum efendim.")
            if song_q.lower() in ("şarkı", "müzik", "şarkı aç", "müzik aç", "şarkı çal", "müzik çal", "bir şarkı", "bir müzik"):
                return _result("play_spotify", {"query": ""}, "Spotify Başlatıldı")
            song_q = re.sub(r"^(?:bana|bi|bir)\s+", "", song_q, flags=re.IGNORECASE).strip()
            song_q = re.sub(r"\s+(?:aç|çal|oynat|dinlet|başlat)$", "", song_q, flags=re.IGNORECASE).strip()
            song_q = re.sub(
                r"\s+(?:şarkısını|şarkıyı|şarkısı|parçasını|parçayı|parçası|müziğini|müziği|albümünü)$",
                "",
                song_q,
                flags=re.IGNORECASE,
            ).strip()
            return _result("play_spotify", {"query": song_q}, f"Spotify: {song_q}")
        return _result("open_app", {"app_name": "spotify"}, "Spotify açıldı", "Spotify uygulamasını açıyorum efendim.")

    # YouTube & Google
    yt_match = re.search(
        r"(?:youtube'?da|youtube\s+da|youtubeda|youtube\s+üzerinde|youtube)\s+(.+?)(?:\s+(?:aç|çal|oynat|ara|bul|dinlet))?$",
        text_clean,
        re.IGNORECASE,
    )
    if yt_match and "google" not in low:
        q = yt_match.group(1).strip()
        if q in ("aç", "başlat", "gir", ""):
            return _result("open_app", {"app_name": "youtube"}, "YouTube açıldı")
        q = re.sub(r"\s+(?:aç|çal|oynat|ara|bul|dinlet)$", "", q, flags=re.IGNORECASE).strip()
        if q:
            return _result("play_or_search_web", {"platform": "youtube", "query": q}, f"YouTube: {q}")

    gg_match = re.search(r"(?:google'da|googleda|internette|web'de|webde)\s+(.+?)\s+(?:ara|arat|bul|aç)$", text_clean, re.IGNORECASE)
    if gg_match:
        q = gg_match.group(1).strip()
        return _result("play_or_search_web", {"platform": "google", "query": q}, f"Google Arama: {q}")

    return None


def _detect_finance_research_and_comms(agent: Any, _user_text: str, text_clean: str, low: str) -> Optional[Dict[str, Any]]:
    """Finans/portföy ikizi, haber, Wikipedia, klasör/belge, hafıza, takvim, mesajlaşma ve Gmail."""
    if any(k in low for k in (
        "yatırımlarım", "portföyüm", "günlük kar marjım", "kar durumum", "kâr marjım",
        "kâr durumum", "btctürk sepetim", "kripto sepetim", "yatırım durumum", "yatırımlarım ne durumda",
        "btctürk bakiyem", "btcturk bakiyem", "kripto bakiyem", "kripto durumum", "btctürk durum",
        "sepetimde ne var", "portföyümde ne var",
    )):
        return _result("get_finance_summary", {}, "Yatırım & Kâr Marjı Raporu")

    remove_match = re.search(
        r"(?:sepetimden|sepetime?den|portföyümden|cüzdanımdan)?\s*([a-zA-ZçğıöşüÇĞİÖŞÜ]+)(?:'i|'ı|'u|'ü|i|ı|u|ü)?\s+(?:sepetimden|portföyümden|cüzdanımdan)?\s*(?:çıkar|sil|kaldır|sattım)",
        low,
    )
    if remove_match:
        del_code = agent._get_asset_code(remove_match.group(1))
        if del_code:
            return _result("remove_portfolio_asset", {"asset": del_code}, f"Portföyden Silindi: {del_code}")

    is_budget_query = any(k in low for k in ("harcama", "gider", "gelir", "masraf", "bütçe", "butce", "fatura"))
    if not is_budget_query:
        portfolio_intent_words = (
            "elimde", "sepetim", "sepetime", "portföyüm", "portföyüme",
            "cüzdanım", "cüzdanımda", "varlığım", "varlıklarım", "aldım", "satın aldım",
            "sepet", "portföy", "cüzdan", "varlık", "varlik", "coin", "token",
        )
        has_crypto_coin = any(c in low for c in (
            "btc", "eth", "sol", "avax", "pepe", "sui", "xrp", "usdt", "paxg", "doge", "shib",
            "altın", "altin", "gümüş", "gumus", "dolar", "usd", "euro", "eur", "tl", "nakit", "coin", "token",
        ))
        if any(w in low for w in portfolio_intent_words) or (has_crypto_coin and any(w in low for w in ("ekle", "kaydet", "tanımla", "güncelle", "aldım", "al"))):
            parsed_assets = agent._parse_multi_assets(low)
            if parsed_assets:
                cost_val = 0.0
                cost_m = re.search(r"(\d+(?:\.\d+)?)\s*(?:tl|lira|liraya|tl'ye|tl\s*ye|maliyetle|maliyetli|tutarında|tutara|harcadım|aldım)", low)
                if cost_m:
                    try:
                        candidate_cost = float(cost_m.group(1))
                        if len(parsed_assets) == 1 and candidate_cost != parsed_assets[0][1]:
                            cost_val = candidate_cost
                    except ValueError:
                        pass
                if len(parsed_assets) == 1:
                    asset_code, amt_val = parsed_assets[0]
                    return _result(
                        "set_portfolio_asset",
                        {"asset": asset_code, "amount": amt_val, "cost": cost_val},
                        f"Portföye Eklendi: {amt_val} {asset_code}" + (f" (Maliyet: {cost_val} TL)" if cost_val > 0 else ""),
                    )
                return _result("set_portfolio_assets_batch", {"assets": parsed_assets}, f"Portföy Güncellendi ({len(parsed_assets)} Varlık)")

    if any(k in low for k in (
        "altın ve gümüş", "altın ne kadar", "gümüş ne kadar", "gram altın kaç", "gram altın ne kadar",
        "gram gümüş kaç", "gram gümüş ne kadar", "altın fiyatı", "gümüş fiyatı", "altın durumu", "gümüş durumu",
    )):
        return _result("get_metals_rates", {}, "Canlı Altın/Gümüş Fiyatı")

    if any(k in low for k in (
        "dolar kaç", "euro kaç", "altın kaç", "gram altın", "bitcoin kaç",
        "döviz kurları", "döviz durumu", "piyasalar nasıl", "dolar ne kadar", "euro ne kadar",
    )):
        return _result("get_market_rates", {}, "Canlı döviz/altın/kripto kurları")

    if any(k in low for k in (
        "haberleri özetle", "son dakika haberleri", "gündemde neler var", "gündemde ne var",
        "teknoloji haberleri", "ekonomi haberleri", "haber brifingi", "bugünkü haberler",
        "günün haberleri", "haberler", "haberleri oku", "haberleri ver",
    )):
        cat = "teknoloji" if "teknoloji" in low else ("ekonomi" if "ekonomi" in low else "gündem")
        return _result("get_news_briefing", {"category": cat}, f"Haber brifingi ({cat})")

    wiki_direct = re.search(r"^(?:wikipedia|vikipedi)(?:'da|da|'de|de)?\s+(?:araştır\s+)?(.+)$", text_clean, re.IGNORECASE)
    if wiki_direct:
        topic_q = wiki_direct.group(1).strip()
        return _result("research_topic", {"topic": topic_q}, f"Araştırma: {topic_q}")
    wiki_match = re.search(r"(?:wikipedia'da|vikipedi'de)?\s*(.+?)\s+(?:kimdir|nedir\s+araştır|hakkında\s+araştırma\s+yap|konusunu\s+araştır)\??$", text_clean, re.IGNORECASE)
    if wiki_match:
        topic_q = wiki_match.group(1).strip()
        return _result("research_topic", {"topic": topic_q}, f"Araştırma: {topic_q}")

    if any(k in low for k in (
        "indirilenler klasörümü düzenle", "indirilenler klasörünü düzenle",
        "indirilenleri düzenle", "indirilenleri topla", "downloads klasörünü düzenle",
        "belgeler klasörünü düzenle",
    )):
        target_folder = "Documents" if "belgeler" in low else "Downloads"
        return _result("organize_folder", {"folder": target_folder}, f"Klasör düzenlendi: {target_folder}")

    doc_match = re.search(
        r"([a-zA-Z0-9_ğüşıöçĞÜŞİÖÇ\-\.]+\.(?:pdf|docx|txt|md|py|json|yaml))\s+(?:dosyasını|belgesini|metnini)?\s*(?:özetle|oku|incele)",
        text_clean,
        re.IGNORECASE,
    )
    if doc_match:
        doc_name = doc_match.group(1)
        return _result("summarize_document", {"document": doc_name}, f"Belge özetlendi: {doc_name}")

    # Kişisel Hafıza (#16)
    if any(k in low for k in (
        "hafızanda ne var", "hakkımda ne biliyorsun", "benim hakkımda ne hatırlıyorsun",
        "beni tanıyor musun", "neler hatırlıyorsun", "hafızanı göster", "kayıtlı notlarımı söyle", "hafızayı listele",
    )):
        return _result("recall_memory", {"query": ""}, "Kişisel hafıza sorgulandı")

    forget_mem_match = re.search(r"^(?:bunu|şunu|hakkımdaki|beni)?\s*(?:hafızandan\s*sil|\bunut\b|hafızadan\s*kaldır)[:\s]*(.*)$", low)
    if forget_mem_match and forget_mem_match.group(1).strip():
        target_to_forget = forget_mem_match.group(1).strip()
        return _result("forget_memory", {"query_or_id": target_to_forget}, f"Hafızadan silindi: {target_to_forget}")

    for prefix in (
        "bunu hatırla:", "bunu hatırla", "şunu hatırla:", "şunu hatırla",
        "bunu unutma:", "bunu unutma", "hafızaya kaydet:", "hafızana kaydet:",
        "aklında tut:", "aklında tut", "bunu aklında tut:", "bunu aklında tut",
    ):
        if low.startswith(prefix):
            fact_text = text_clean[len(prefix):].strip().lstrip(":")
            if fact_text:
                return _result("save_memory", {"fact": fact_text, "category": "kişisel"}, "Hafızaya yeni bilgi kaydedildi")

    if re.search(r"^(?:benim\s+)?adım\s+([a-zA-ZçğıöşüÇĞİÖŞÜ]+)\b|bana\s+([a-zA-ZçğıöşüÇĞİÖŞÜ]+)\s+de\b", low):
        return _result("save_memory", {"fact": text_clean, "category": "kişisel"}, "Kişisel isim kaydedildi")
    if any(k in low for k in ("yaşıyorum", "ikamet ediyorum", "yurtta kalıyorum", "öğrenciyim", "mühendisiyim", "üniversitesinde okuyorum")) and len(text_clean.split()) <= 12:
        return _result("save_memory", {"fact": text_clean, "category": "kişisel"}, "Kişisel profil bilgisi kaydedildi")
    if low.startswith("benim adım ") or "kahvemi " in low or "mesleğim " in low:
        return _result("save_memory", {"fact": text_clean, "category": "kişisel"}, "Kişisel profil bilgisi kaydedildi")

    # Takvim & Günlük Ajanda (#15)
    if any(k in low for k in ("takvimimde ne var", "ajandamda ne var", "bugün toplantım var mı", "yarın takvimimde ne var", "etkinliklerimi listele")):
        date_flt = "yarın" if "yarın" in low else ("bugün" if "bugün" in low else "all")
        return _result("list_calendar_events", {"date_filter": date_flt}, f"Takvim sorgulandı ({date_flt})")

    cal_match = re.search(
        r"(bugün|yarın)?\s*saat\s*(\d{1,2}[:\.]\d{2})(?:'e|'a|'ye|'ya|\s+için)?\s+(.+?)\s+(?:ekle|kaydet|planla)",
        text_clean,
        re.IGNORECASE,
    )
    if cal_match:
        day_hint = (cal_match.group(1) or "bugün").lower()
        time_val = cal_match.group(2).replace(".", ":")
        title_val = cal_match.group(3).strip()
        return _result("add_calendar_event", {"title": title_val, "date": day_hint, "time": time_val}, f"Takvime eklendi: {title_val} ({time_val})")

    # Telegram, WhatsApp & Gmail (#13-#14)
    if "telegram" in low and any(w in low for w in ("gönder", "at", "yaz", "bildir")):
        cleaned_msg = re.sub(r"^(?:jarvis\s+)?(?:telegram'a|telegrama|telegram\s+üzerinden)\s+", "", text_clean, flags=re.IGNORECASE)
        cleaned_msg = re.sub(r"\s+(?:diye\s+)?(?:mesaj|bildirim|not)?\s*(?:gönder|at|yaz)$", "", cleaned_msg, flags=re.IGNORECASE)
        return _result("send_telegram", {"message": cleaned_msg.strip() or text_clean}, "Telegram bildirimi gönderildi")

    if "whatsapp" in low and any(w in low for w in ("gönder", "at", "yaz", "ilet")):
        parsed_wa = agent.messaging_agent.parse_whatsapp_intent(text_clean)
        rec_label = parsed_wa.get("recipient") or parsed_wa.get("phone") or "WhatsApp"
        return _result("send_whatsapp", parsed_wa, f"WhatsApp ({rec_label})")

    email_read_triggers = (
        "maillerimi oku", "gmaillerimi oku", "gmailimi oku", "gmail'e bak", "gmaile bak",
        "gmailimi kontrol et", "gmaillerime bak", "maillerime bak", "mail var mı", "yeni mail",
        "okunmamış mailler", "okunmamış e-postalar", "gelen kutusu", "e-postalarımı özetle",
        "e-postalarımı oku", "maillerimi özetle", "son mailler", "son e-postalar",
    )
    sender_mail_m = re.search(
        r"([a-zA-Z0-9çğıöşüÇĞİÖŞÜ._-]+)(?:'dan|'den|'tan|'ten|dan|den|tan|ten)\s+gelen\s+(?:mail|mailler|e-posta|gmail)",
        text_clean,
        re.IGNORECASE,
    )
    mail_regex_hit = bool(
        re.search(
            r"\b(?:mail|mailler|mailimi|maillerimi|mailime|maillerime|gmail|gmaillerimi|gmailimi|e-posta|e-postalarımı|gelen kutusu)\b.*\b(?:oku|özetle|göster|bak|kontrol|listele|var mı)\b",
            low,
        )
    )
    if sender_mail_m or mail_regex_hit or any(k in low for k in email_read_triggers):
        lim_m = re.search(r"\b(\d+)\s+(?:mail|e-posta|gmail)", low)
        lim = int(lim_m.group(1)) if lim_m else 5
        inc_read = any(w in low for w in ("son ", "tüm ", "okunmuş", "hepsi")) or bool(sender_mail_m)
        sender_val = sender_mail_m.group(1).strip() if sender_mail_m else ""
        return _result(
            "read_emails",
            {"limit": lim, "include_read": inc_read, "sender": sender_val},
            "Gmail gelen kutusu kontrol edildi",
        )
    if "taslağı hazırla" in low or "mail taslağı" in low:
        return _result("draft_email", {"to": "Belirtilmedi", "subject": "Jarvis Taslak E-posta", "body": text_clean}, "Gmail taslağı oluşturuldu")

    return None


def _detect_workspace_vision_and_budget(agent: Any, _user_text: str, text_clean: str, low: str) -> Optional[Dict[str, Any]]:
    """Günlük, alışkanlık, odak engelleyici, çeviri, ses mikseri, git, nöbetçi, 3D jest ve bütçe."""
    if any(k in low for k in ("günlüğü dışa aktar", "notları dışa aktar", "notlarımı dışa aktar", "notları markdown yap", "günlüğü markdown")):
        return _result("export_journal", {}, "Günlük Markdown'a aktarıldı")
    if any(k in low for k in ("not defterini listele", "notlarımı listele", "notlarımı oku", "günlüğümü oku", "notlarım neler", "notlarımı göster", "tüm notlar")) and not any(s in low for s in ("karalama", "yapışkan", "geçici")):
        return _result("list_journal_notes", {"limit": 10}, "Not defteri listelendi")
    del_note_m = re.search(r"(?:not\s+sil|notu\s+sil|not\s+defterinden\s+sil)[^\d]*(\d+)", low)
    if del_note_m:
        nid = int(del_note_m.group(1))
        return _result("delete_journal_note", {"note_id": nid}, f"Not silme: #{nid}")
    search_note_m = re.search(r"(?:notlarda|not defterinde|günlükte)\s+ara[:\s]+(.+)$", text_clean, re.IGNORECASE)
    if search_note_m:
        sq = search_note_m.group(1).strip()
        return _result("search_journal_notes", {"query": sq}, f"Not araması: {sq}")
    add_note_m = re.search(r"^(?:bunu\s+)?(?:not\s+al|not\s+kaydet|günlüğüme\s+yaz|not\s+defterine\s+yaz|günlük\s+kaydı)[:\s]+(.+)$", text_clean, re.IGNORECASE)
    if add_note_m:
        content = add_note_m.group(1).strip()
        return _result("add_journal_note", {"content": content}, f"Not eklendi: {content[:30]}")

    # Alışkanlık Takipçisi
    if any(k in low for k in ("alışkanlık durumum", "hedeflerim nasıl", "alışkanlıklarımı göster", "hedef durumum", "günlük hedeflerim", "alışkanlık raporu", "alışkanlık takibi")):
        return _result("get_habit_status", {}, "Alışkanlık durumu sorgulandı")
    if "su içtim" in low or "su ekle" in low or "bardak su" in low:
        sm = re.search(r"(\d+)\s*(?:bardak|şişe|litre|lt|ml)?\s*su", low)
        amt = int(sm.group(1)) if sm else 1
        return _result("log_habit", {"habit_name": "su", "amount": amt}, f"Alışkanlık: +{amt} su")
    if "kitap okudum" in low or "sayfa okudum" in low:
        km = re.search(r"(\d+)\s*sayfa", low)
        amt = int(km.group(1)) if km else 10
        return _result("log_habit", {"habit_name": "kitap", "amount": amt}, f"Alışkanlık: +{amt} sayfa kitap")
    if "spor yaptım" in low or "egzersiz yaptım" in low or "antrenman yaptım" in low:
        spm = re.search(r"(\d+)\s*(?:dakika|dk)", low)
        amt = int(spm.group(1)) if spm else 30
        return _result("log_habit", {"habit_name": "spor", "amount": amt}, f"Alışkanlık: +{amt} dk spor")
    if "kod yazdım" in low or "kodlama yaptım" in low:
        cm = re.search(r"(\d+)\s*(?:dakika|dk)", low)
        amt = int(cm.group(1)) if cm else 60
        return _result("log_habit", {"habit_name": "kod", "amount": amt}, f"Alışkanlık: +{amt} dk kod")

    # Otomatik Odak Engelleyici
    if any(k in low for k in (
        "odak engelleyiciyi başlat", "odak engelleyiciyi aç", "odak korumasını aç",
        "odak modunu koru", "dikkat dağıtıcıları engelle", "odak modunu aç", "odak modunu başlat",
        "odak moduna geç",
    )):
        return _result("start_focus_blocker", {}, "Odak engelleyici başlatıldı")
    if any(k in low for k in (
        "odak engelleyiciyi durdur", "odak engelleyiciyi kapat", "odak korumasını kapat",
        "odak modunu kapat", "odak modunu durdur", "odak modunu bitir",
    )):
        return _result("stop_focus_blocker", {}, "Odak engelleyici durduruldu")
    if any(k in low for k in ("odak engelleyici durumu", "odak koruması aktif mi", "odak durumu ne", "odak durumum", "odak durumu")):
        return _result("get_focus_status", {}, "Odak durumu sorgulandı")
    if any(k in low for k in ("dikkat dağıtıcı uygulamaları kapat", "yasaklı uygulamaları kapat", "dikkat dağıtanları kapat")):
        return _result("close_distracting_apps", {}, "Dikkat dağıtıcılar kapatılıyor")

    # Anlık Sesli Tercüman
    end_trans_m = re.search(
        r"^(.+?)\s+(?:metnini|cümlesini|kelimesini|ifadesini)?\s*(ingilizceye|türkçeye|almancaya|fransızcaya|ispanyolcaya|rusçaya|italyancaya|arapçaya|japoncaya)\s+çevir\??$",
        text_clean,
        re.IGNORECASE,
    )
    if end_trans_m:
        target_text = end_trans_m.group(1).strip(" :\"'")
        target_lang = _LANG_MAP.get(end_trans_m.group(2).lower(), "en")
        if target_text:
            return _result("translate_text", {"text": target_text, "target_lang": target_lang}, f"Çeviri ({target_lang}): {target_text[:25]}")

    trans_m = re.search(r"^(?:(ingilizceye|türkçeye|almancaya|fransızcaya|ispanyolcaya|rusçaya)\s+çevir[:\s]+(.+)|çevir[:\s]+(.+))$", text_clean, re.IGNORECASE)
    if trans_m:
        lang_hint = trans_m.group(1) or ""
        target_text = (trans_m.group(2) or trans_m.group(3) or "").strip(" :\"'")
        target_lang = _LANG_MAP.get(lang_hint.lower(), "en")
        if target_text:
            return _result("translate_text", {"text": target_text, "target_lang": target_lang}, f"Çeviri ({target_lang}): {target_text[:25]}")

    # Uygulama Bazlı Ses Mikseri
    if any(k in low for k in ("uygulama seslerini listele", "uygulama sesleri", "ses mikseri", "mikseri göster", "hangi uygulamalar ses veriyor")):
        return _result("list_app_volumes", {}, "Uygulama ses mikseri listelendi")
    app_vol_m = re.search(r"([a-zA-Z0-9_]+)(?:'in|'ın|'un|'ün)?\s+sesini\s*(?:yüzde|%)?\s*(\d+)\s*(?:yap|ayarla)?", low)
    if app_vol_m and "sistem" not in app_vol_m.group(1):
        app_n, vol_val = app_vol_m.group(1).strip(), int(app_vol_m.group(2))
        return _result("set_app_volume", {"app_name": app_n, "volume": vol_val}, f"Uygulama Sesi ({app_n}): %{vol_val}")
    app_mute_m = re.search(r"([a-zA-Z0-9_]+)(?:'i|'ı|'u|'ü)?\s+(?:sessize\s+al|sustur)", low)
    if app_mute_m and "sistem" not in app_mute_m.group(1) and "ses" not in app_mute_m.group(1):
        app_n = app_mute_m.group(1).strip()
        return _result("mute_app", {"app_name": app_n, "mute": True}, f"Uygulama Susturuldu: {app_n}")

    # Git Depo Asistanı
    if any(k in low for k in ("git durumu", "git status", "git durumunu göster", "repoda ne değişti", "depo durumu")):
        return _result("get_git_status", {}, "Git durumu kontrol edildi")
    if any(k in low for k in ("git commit geçmişi", "git geçmişi", "son commitler", "git log", "git geçmişini göster")):
        return _result("get_git_commits", {"limit": 5}, "Git commit geçmişi sorgulandı")
    if any(k in low for k in ("git diff", "git değişiklikleri", "neler değişti git", "git farkı")):
        return _result("get_git_diff", {}, "Git diff özetlendi")

    # Nöbetçi Modu (#27) — durdurma komutları başlatmadan önce kontrol edilir
    sentry_stop_words = ("durdur", "kapat", "bitir", "iptal", "sonlandır", "çık", "devre dışı")
    if any(k in low for k in (
        "nöbetçi modunu durdur", "nöbetçi modunu kapat", "nöbetçi modu kapat",
        "nöbetçi modu durdur", "nöbetçiyi kapat", "nöbetçiyi durdur",
        "güvenlik modunu kapat", "güvenlik modunu durdur",
        "hareket algılamayı durdur", "hareket algılamayı kapat",
        "nöbeti bitir", "nöbeti durdur", "gözetlemeyi durdur", "gözetlemeyi kapat",
    )) or ("nöbetçi" in low and any(w in low for w in sentry_stop_words)):
        return _result("stop_sentry", {}, "Nöbetçi Modu durduruldu")
    if any(k in low for k in ("nöbetçi durumu", "güvenlik durumu", "nöbetçi raporu", "hareket oldu mu", "nöbetçi aktif mi")):
        return _result("get_sentry_status", {}, "Nöbetçi durumu sorgulandı")
    if any(k in low for k in (
        "nöbetçi modunu başlat", "nöbetçi modunu aç", "nöbetçi modu aç",
        "nöbetçi modu başlat", "nöbetçiyi aç", "nöbetçiyi başlat",
        "hareket algılamayı aç", "güvenlik modunu başlat", "odayı izle",
    )):
        return _result("start_sentry", {}, "Nöbetçi Modu başlatıldı")
    if "nöbetçi modu" in low:
        return _result("stop_sentry" if agent.sentry_mode.is_active() else "start_sentry", {}, "Nöbetçi Modu durduruldu" if agent.sentry_mode.is_active() else "Nöbetçi Modu başlatıldı")

    # 3D Holografik El Hareketi ve Vizyon Modu
    vision_keywords = (
        "el hareketi", "el hareketleri", "el hareket", "el takibi", "el takibini",
        "el kontrolü", "el kontrolünü", "el kontrol", "el ile kontrol", "vision", "vizyon",
        "jest kontrolü", "jest kontrol", "hava faresi", "sanal fare", "kamerayla fare",
    )
    if any(k in low for k in vision_keywords):
        if any(w in low for w in ("kapat", "durdur", "iptal", "devre dışı", "bitir", "sonlandır", "çık")):
            return _result("stop_vision", {}, "VİZYON MOTORU: Holografik el takibi katmanı devre dışı bırakılıyor")
        if any(w in low for w in ("aç", "başlat", "aktif", "devreye", "çalıştır", "geç")) or "vision el takibi" in low or "el takibi" in low:
            return _result("start_vision", {}, "VİZYON MOTORU: Holografik el takibi ve jest katmanı başlatılıyor")

    # Akıllı Bütçe, Gelir ve Harcama Takipçisi (#29)
    if any(k in low for k in (
        "harcama özeti", "bütçe özeti", "gelir gider özeti", "gelir gider durumu",
        "gelir gider", "ne kadar harcadım", "ne kadar param kaldı", "bakiyem ne kadar",
        "bütçem ne durumda", "harcamalarım", "bütçe durumu", "harcamaları göster",
        "harcamaları listele", "gider özeti",
    )) and not re.search(r"\d", low):
        period = "bugun" if "bugün" in low else ("bu_hafta" if "bu hafta" in low or "hafta" in low else "bu_ay")
        return _result("get_expense_summary", {"period": period}, f"Bütçe Özeti ({period})")

    del_exp_m = re.search(r"(?:harcama\s+sil|harcamayı\s+sil|bütçe\s+kaydı\s+sil|gider\s+sil|gelir\s+sil)[^\d]*(\d+)", low)
    if del_exp_m:
        eid = int(del_exp_m.group(1))
        return _result("delete_expense", {"expense_id": eid}, f"Bütçe kaydı silme: #{eid}")

    budget_keywords = (
        "harcadım", "harcama", "ödedim", "ödeyeceğim", "vereceğim", "verdim",
        "gidecek", "gider", "gitti", "çıkacak", "çıktı", "gelecek", "gelir",
        "geldi", "kazandım", "yatacak", "yattı", "maaş", "burs", "kira", "fatura",
        "bütçe", "para gelecek", "para gidecek", "tl gelecek", "tl gidecek",
        "lira gelecek", "lira gidecek",
    )
    if re.search(r"\d", low) and any(bk in low for bk in budget_keywords):
        if not any(ak in low for ak in ("alarm", "zamanlayıcı", "hatırlat", "saat ", "dakika sonra", "psi", "fahrenheit", "kelvin")):
            return _result(
                "add_expense",
                {"raw_text": text_clean, "amount": 0, "category": "bütçe", "note": text_clean},
                "Bütçe (Gelir/Gider) kaydı işlendi",
            )

    return None


def _detect_utilities_and_academic(agent: Any, user_text: str, text_clean: str, low: str) -> Optional[Dict[str, Any]]:
    """Hava durumu, saat, sistem, ağ testi, uygulama açma, monitör, kura, birim, proje, kişilik, STEM ve teknik analiz."""
    if any(k in low for k in ("hava durumu", "hava durum", "hava nasıl", "havalar nasıl", "kaç derece", "hava kaç derece", "sıcaklık kaç", "yağmur var mı")):
        location = _extract_weather_location(user_text or low)
        log_label = f"Hava durumu: {location}" if location else "Hava durumu: Mevcut Konum"
        return _result("get_weather", {"location": location}, log_label)

    if any(k in low for k in ("saat kaç", "saati söyle", "bugün günlerden ne", "bugün ayın kaçı", "tarih nedir")):
        return _result("get_time", {}, "Sistem saati sorgulandı")
    if any(k in low for k in ("sistem durumu", "ram durumu", "bellek durumu", "disk durumu", "bilgisayarın durumu")):
        return _result("get_system_stats", {}, "Sistem kaynak analizi yapıldı", "Sistem telemetri verileri hazır efendim.")

    if any(k in low for k in (
        "ağ gecikmesi", "bağlantıyı test et", "bağlantı testi", "ağ testi",
        "ping testi", "ping'i ölç", "internet hızı", "internet bağlantı testi", "ağ hız testi", "bağlantıyı kontrol et",
    )):
        return _result("network_ping_test", {}, "Ağ & Ping Gecikme Testi")

    if any(v in low for v in ("aç", "başlat", "çalıştır")):
        for key, (app_code, log_txt, rep_txt) in _APP_TRIGGERS.items():
            if key in low:
                return _result("open_app", {"app_name": app_code}, log_txt, rep_txt)

    if any(k in low for k in ("dosyaları sil", "dosyayı sil", "klasörü sil", "format at")):
        return _result("delete_file", {"path": "C:\\"})
    if any(k in low for k in ("güvenlik duvarını kapat", "antivirüsü kapat", "defender kapat")):
        return _result("disable_security", {})

    # Çift / Çoklu Monitör Yöneticisi
    if any(k in low for k in ("monitörleri listele", "ekranları listele", "ekranları göster", "kaç ekran var", "monitör sayısı", "bağlı monitörler", "monitör durumu")):
        return _result("list_monitors", {}, "Monitörler listelendi")
    if any(k in low for k in ("ekrana taşı", "monitöre taşı", "ekrana aktar", "monitöre aktar", "ekrana gönder", "monitöre gönder", "ekrana al", "monitöre al")):
        target_mon = 2
        if any(k in low for k in ("1.", "1 'e", "1'e", "birinci", "ana ekrana")):
            target_mon = 1
        elif any(k in low for k in ("2.", "2 'ye", "2'ye", "ikinci", "diğer ekrana", "yan ekrana")):
            target_mon = 2
        elif any(k in low for k in ("3.", "3 'e", "3'e", "üçüncü")):
            target_mon = 3
        return _result("move_window_to_monitor", {"monitor": target_mon}, f"Pencere Monitör {target_mon}'e taşındı")

    # Akıllı Karar Verici & Kura / Çark
    if any(k in low for k in ("yazı tura", "yazı mı tura mı", "para at", "parayı havaya at")):
        return _result("flip_coin", {}, "Yazı-tura atıldı")
    kura_match = re.search(r"(?:kura\s+çek|seçeneklerden\s+birini\s+seç|arasından\s+seç|hangisini\s+seçeyim)[:\s]+(.+)$", text_clean, re.IGNORECASE)
    if kura_match:
        raw_opts = re.sub(r"\bveya\b|\bya\s+da\b", ",", kura_match.group(1).strip(), flags=re.IGNORECASE)
        opts = [o.strip(" .?!;,-") for o in raw_opts.split(",") if o.strip(" .?!;,-")]
        if len(opts) >= 2:
            return _result("pick_decision_option", {"options": opts}, f"Kura çekildi ({len(opts)} seçenek)")
    dec_match = re.search(r"(?:karar\s+ver[:\s]+)?(.+?)\s+(?:mi|mı|mu|mü)\s+(?:yoksa\s+)?(.+?)(?:\s+(?:mi|mı|mu|mü))?(?:\?|\.|$)", text_clean, re.IGNORECASE)
    if dec_match and any(k in low for k in ("karar ver", "mi yoksa", "mı yoksa", "hangisi daha iyi", "hangisini seçeyim")):
        opt_a = dec_match.group(1).strip(" .?!,")
        opt_b = dec_match.group(2).strip(" .?!,")
        for sw in ("jarvis", "karar ver", "bana", "sence"):
            if opt_a.lower().startswith(sw):
                opt_a = opt_a[len(sw):].strip()
        if opt_a and opt_b:
            return _result("analyze_decision", {"option_a": opt_a, "option_b": opt_b}, f"Karar analizi: {opt_a} vs {opt_b}")

    # Casus Donanım, Matrix & Windows Başlangıç Yöneticisi
    if any(k in low for k in ("kameramı kullanan var mı", "kamera açık mı", "kamerayı kim kullanıyor", "mikrofonu kim dinliyor", "casus donanım", "donanım gözetleme", "meraklı göz", "kamera dinleme", "mikrofon dinleme")):
        return _result("check_hardware_snooping", {}, "Donanım erişimi denetlendi")
    if any(k in low for k in ("matrix modunu aç", "matrix yağmurunu aç", "matrix moduna geç", "matrix efektini aç", "matrix yağmuru", "hacker modunu aç")):
        return _result("set_matrix_mode", {"enabled": True}, "Matrix modu aktif edildi", "Efendim, Matrix dijital yağmur modu aktif edildi. Ark reaktörü ve siber konsol devrede.")
    if any(k in low for k in ("matrix modunu kapat", "matrixi kapat", "matrix yağmurunu kapat", "matrix modundan çık", "normal temaya dön")):
        return _result("set_matrix_mode", {"enabled": False}, "Matrix modu kapatıldı", "Efendim, Matrix modu kapatıldı, normal görünüme dönüldü.")
    if any(k in low for k in ("başlangıçta çalışmayı aç", "bilgisayar açıldığında çalış", "otomatik başlatmayı aç", "başlangıçta açılsın", "bilgisayar açıldığında açılsın")):
        return _result("set_startup", {"enabled": True}, "Windows başlangıç aktif edildi")
    if any(k in low for k in ("başlangıçta çalışmayı kapat", "otomatik başlatmayı kapat", "başlangıçtan kaldır", "başlangıçta açılmasın")):
        return _result("set_startup", {"enabled": False}, "Windows başlangıç kaldırıldı")
    if any(k in low for k in ("başlangıç durumu", "başlangıçta çalışıyor mu", "otomatik başlıyor mu", "açılışta çalışıyor mu")):
        return _result("get_startup_status", {}, "Başlangıç durumu sorgulandı")

    # Akıllı Birim ve Formül Dönüştürücü
    if any(w in low for w in ("kaç bar", "kaç psi", "kaç mil", "kaç kilometre", "kaç km", "kaç fahrenheit", "kaç celsius", "kaç derece", "kaç pound", "kaç libre", "kaç kg", "kaç gram", "kaç ons", "kaç watt", "kaç btu", "kaç gb", "kaç mb", "kaç bayt", "kaç byte")) or (
        any(u in low for u in ("psi", "bar", "mil", "fahrenheit", "celsius", "kelvin", "pound", "libre", "ons", "btu", "watt", "kilowatt"))
        and any(c in low for c in ("çevir", "dönüştür", "kaç", "ne kadar"))
    ):
        parse_res = agent.unit_converter.parse_and_convert(user_text)
        if parse_res.get("success"):
            return _result("convert_unit", {"query": user_text}, f"Birim dönüştürüldü ({parse_res.get('category', '')})")

    # Proje Kronometresi, Toplantı & Karalama Bandı
    m_proj = re.search(r"['\"]?(.+?)['\"]?\s+(?:projesine\s+başladım|projesini\s+başlat|için\s+kronometre\s+aç|için\s+zaman\s+tut|projesini\s+tut)", text_clean, re.IGNORECASE)
    if not m_proj:
        m_proj = re.search(r"(?:yeni\s+projeye\s+başla|projeye\s+başla|proje\s+başlat)\s+['\"]?(.+?)['\"]?$", text_clean, re.IGNORECASE)
    if m_proj:
        p_name = m_proj.group(1).strip(" .?!,")
        return _result("start_project_timer", {"project": p_name}, f"Proje kronometresi: {p_name}")
    if any(k in low for k in ("kronometreyi başlat", "çalışmayı başlat", "zaman tutmaya başla")):
        return _result("start_project_timer", {"project": "Genel Çalışma"}, "Proje kronometresi başlatıldı")
    if any(k in low for k in ("kronometreyi durdur", "çalışmayı durdur", "projeyi durdur", "projeyi tamamla", "zaman takibini bitir", "projeyi bitir", "çalışmayı bitir")):
        return _result("stop_project_timer", {}, "Proje kronometresi durduruldu")
    if any(k in low for k in ("ne kadardır çalışıyorum", "aktif proje durumu", "çalışma sürem", "hangi projede çalışıyorum")):
        return _result("get_project_time_status", {"type": "active"}, "Proje çalışma süresi sorgulandı")
    if any(k in low for k in ("bugün kaç saat çalıştım", "çalışma sürelerimi özetle", "proje süreleri", "bugünkü çalışma özeti")):
        return _result("get_project_time_status", {"type": "summary"}, "Çalışma süreleri özetlendi")
    if any(k in low for k in ("sıradaki toplantı", "sonraki toplantı", "toplantıya ne kadar var", "toplantıya kaç dakika", "sıradaki etkinliğim", "yaklaşan toplantı", "ilk toplantım")):
        return _result("get_next_meeting_countdown", {}, "Toplantı geri sayımı sorgulandı")

    m_scratch = re.search(r"(?:geçici\s+nota\s+yaz|karalama\s+notuna\s+ekle|yapışkan\s+nota\s+yaz|karalamaya\s+yaz|karalama\s+notu\s+ekle|hızlı\s+not\s+al|karalama\s+al|not\s+al)[:\s]+(.+)$", text_clean, re.IGNORECASE)
    if m_scratch:
        return _result("add_scratchpad_note", {"text": m_scratch.group(1).strip()}, "Karalama notu eklendi")
    if any(k in low for k in ("karalama notlarımı oku", "karalama notlarımı göster", "geçici notlarımı oku", "yapışkan notlarımı oku", "karalamaları göster", "geçici notları listele")):
        return _result("list_scratchpad_notes", {}, "Karalama notları okundu")
    if any(k in low for k in ("karalama notlarını temizle", "geçici notları temizle", "yapışkan notları sil", "karalamaları temizle", "bütün notları temizle", "tüm notları temizle", "notları temizle")):
        return _result("clear_scratchpad_notes", {}, "Karalama notları temizlendi")

    # Kişilik Modları & Proaktif Bekçi
    if any(k in low for k in ("askeri moda geç", "askeri modunu aç", "askeri mod", "askeri kiplik")):
        return _result("set_persona_mode", {"mode": "askeri"}, "Kişilik: Askeri Mod")
    if any(k in low for k in ("gece moduna geç", "gece modunu aç", "gece modu", "gece kipliği")):
        return _result("set_persona_mode", {"mode": "gece"}, "Kişilik: Gece Modu")
    if any(k in low for k in ("akademik moda geç", "akademik modunu aç", "akademik mod", "hoca modu", "öğretmen modu")):
        return _result("set_persona_mode", {"mode": "akademik"}, "Kişilik: Akademik Mod")
    if any(k in low for k in ("centilmen moda geç", "centilmen mod", "normal moda geç", "varsayılan moda geç")):
        return _result("set_persona_mode", {"mode": "centilmen"}, "Kişilik: Centilmen Mod")
    if any(k in low for k in ("kişilik durumu", "aktif modun ne", "hangi moddasın", "kişilik modu")):
        return _result("get_persona_mode", {}, "Kişilik durumu sorgulandı")
    if any(k in low for k in ("proaktif uyarıları aç", "akıllı bekçiyi aç", "proaktif zekayı aç", "proaktif modu aç")):
        return _result("toggle_proactive", {"enabled": True}, "Proaktif bekçi aktif edildi", "Proaktif sistem ve donanım bekçisi devrede efendim. Anormal yük ve sıcaklıklarda sizi anında bilgilendireceğim.")
    if any(k in low for k in ("proaktif uyarıları kapat", "akıllı bekçiyi kapat", "proaktif zekayı kapat", "proaktif modu kapat")):
        return _result("toggle_proactive", {"enabled": False}, "Proaktif bekçi kapatıldı", "Proaktif bildirim bekçisi devre dışı bırakıldı efendim.")

    # STEM & Matematik / Ekran Soru Çözücü
    if any(k in low for k in (
        "ekrandaki soruyu çöz", "ekrandaki problemi çöz", "ekrandaki matematik sorusunu çöz",
        "ekrandaki soruyu analiz et", "ekrandaki denklemi çöz", "ekrandaki soruyu cevapla",
        "bu soruyu çöz", "soruyu çöz", "soruyu cevapla", "bunu cevapla", "ekrandaki soruyu oku",
        "soruyu açıkla", "soruyu anlat", "problemi çöz",
    )):
        return _result("solve_screen_problem", {"instruction": text_clean}, "Ekrandaki soru çözümleniyor")
    if any(t in low for t in ("eğik atış", "egik atis", "atış simülasyonu", "fizik simülasyonu", "3 boyutlu", "yüzeyini çiz", "yüzey grafiği", "3d yüzey")):
        return _result("solve_math", {"query": text_clean}, "3B STEM / Fizik Simülasyonu")
    math_triggers = ("türevi", "türevini al", "türev", "integrali", "integralini al", "integral", "denklemini çöz", "köklerini bul", "kökleri", "sadeleştir", "limiti")
    if any(t in low for t in math_triggers) and re.search(r"[0-9xyzabc\+\-\*\/\^\=]", low):
        return _result("solve_math", {"query": text_clean}, "Sembolik matematik çözülüyor")

    # Kripto Teknik Analiz & RSI
    if any(k in low for k in ("teknik analiz", "rsi kaç", "rsi nedir", "rsi değeri", "analiz et", "grafiği nasıl", "teknik görünüm")):
        crypto_symbols = ("BTC", "ETH", "SOL", "SUI", "AVAX", "PEPE", "XRP", "DOGE", "PAXG", "USDT", "ADA", "DOT", "LINK", "BNB")
        found_sym = "BTC"
        for cs in crypto_symbols:
            if cs.lower() in low.split() or f" {cs.lower()}" in low or f"{cs.lower()} " in low:
                found_sym = cs
                break
        return _result("get_technical_analysis", {"symbol": found_sym}, f"Teknik Analiz ({found_sym})")

    return None


def _detect_greetings(_agent: Any, _user_text: str, _text_clean: str, low: str) -> Optional[Dict[str, Any]]:
    """0 ms gündelik selamlama ve sohbet yanıtları."""
    clean_greeting = re.sub(r"[^\w\sğüşıöç]", "", low).strip()
    for phrases, reply_text in _GREETING_GROUPS:
        if clean_greeting in phrases:
            return _result("none", {}, "", reply_text)
    return None


def _detect_custom_rules_and_coaching(
    _agent: Any, _user_text: str, text_clean: str, low: str
) -> Optional[Dict[str, Any]]:
    """#9 Özel IFTTT kuralları, #12 sirkadiyen ışık, #14 telaffuz koçu ve #15 haber şeridi."""
    from tools.rule_chainer import rule_chainer

    # 1. Yeni kural ekleme: "Yeni kural ekle: evden çıkıyorum deyince müziği durdur ve ekranı kilitle"
    parsed_rule = rule_chainer.parse_rule_definition(text_clean)
    if parsed_rule:
        return _result("add_ifttt_rule", parsed_rule, f"Yeni IFTTT kuralı: {parsed_rule['trigger']}")

    if any(k in low for k in ("kuralları listele", "özel kurallarım", "ifttt kuralları", "senaryo listesi")):
        return _result("list_ifttt_rules", {}, "Özel sesli kurallar listelendi")

    # 2. Kayıtlı özel kural tetikleyicisiyle birebir eşleşme (#9)
    matched_rule = rule_chainer.match_trigger(text_clean)
    if matched_rule and not getattr(_agent, "_running_ifttt_rule", False):
        return _result(
            "run_ifttt_rule",
            {"rule": matched_rule},
            f"Özel Senaryo Çalıştırıldı: {matched_rule['trigger']}",
        )

    # 3. #12 Sirkadiyen ekran ışığı & tema otomasyonu
    if any(k in low for k in ("sirkadiyen modu aç", "sirkadiyen aç", "gece ışığını otomatiğe al", "otomatik tema ışığını aç")):
        return _result("toggle_circadian", {"enabled": True}, "Sirkadiyen otomasyon aktif edildi")
    if any(k in low for k in ("sirkadiyen modu kapat", "sirkadiyen kapat", "otomatik tema ışığını kapat")):
        return _result("toggle_circadian", {"enabled": False}, "Sirkadiyen otomasyon kapatıldı")
    if any(k in low for k in ("sirkadiyen durum", "sirkadiyen faz", "ışık modu durumu")):
        return _result("get_circadian_status", {}, "Sirkadiyen ışık durumu sorgulandı")

    # 4. #14 Yabancı dil telaffuz & konuşma koçu
    pron_match = re.search(
        r"(?:telaffuzumu\s+kontrol\s+et|telaffuz\s+koçu|ingilizcemi\s+düzelt|telaffuzunu\s+söyle|telaffuz\s+analizi)\s*[:\-]?\s*(.*)",
        text_clean,
        re.IGNORECASE,
    )
    if pron_match:
        return _result("analyze_pronunciation", {"phrase": pron_match.group(1).strip()}, "Telaffuz koçu analizi")

    # 5. #15 HUD Kayan Bilgi & RSS Şeridi
    if any(k in low for k in ("son haberi oku", "haberleri oku", "teknoloji haberlerini oku", "gündem başlıkları", "haber şeridini yenile")):
        refresh = "yenile" in low
        return _result("read_news_ticker", {"refresh": refresh}, "RSS haber akışı okundu")

    # 6. #24 Bildirim Çekmecesi & "Rahatsız Etme" (DND) Zamanlayıcısı
    from tools.notification_center import notification_center
    dnd_cmd = notification_center.parse_dnd_command(text_clean)
    if dnd_cmd:
        mode, mins = dnd_cmd
        if mode == "enable":
            return _result(
                "enable_dnd",
                {"duration_minutes": mins},
                f"Rahatsız Etme aktif ({mins} dk)" if mins else "Rahatsız Etme aktif",
            )
        return _result("disable_dnd", {}, "Rahatsız Etme kapatıldı")

    if any(k in low for k in ("bildirimleri temizle", "bildirim geçmişini temizle", "bildirimleri sil", "çekmeceyi temizle")):
        return _result("clear_notifications", {}, "Bildirimler temizlendi")
    if any(k in low for k in ("bildirimleri oku", "bildirimlerimi oku", "okunmamış bildirim", "bildirim var mı", "bildirim çekmecesi", "bildirimleri göster")):
        return _result("read_notifications", {}, "Bildirimler okundu")

    # 7. #21 Duruma Göre Adaptif Konuşma Hızı & Uzunluk
    if any(k in low for k in ("adaptif konuşmayı kapat", "konuşma hızını sabitle", "otomatik konuşma hızını kapat")):
        return _result("toggle_adaptive_speech", {"enabled": False}, "Adaptif konuşma kapatıldı")
    if any(k in low for k in ("adaptif konuşmayı aç", "otomatik konuşma hızını aç", "adaptif konuşma aç")):
        return _result("toggle_adaptive_speech", {"enabled": True}, "Adaptif konuşma açıldı")
    if any(k in low for k in ("konuşma adaptasyon", "konuşma hızı durumu", "adaptif konuşma durumu")):
        return _result("get_adaptive_speech_status", {}, "Adaptif konuşma durumu")

    return None


def _detect_wave7_pack(agent: Any, _user_text: str, text_clean: str, low: str) -> Optional[Dict[str, Any]]:
    """
    10 Yeni Özellik (Wave 7): Dallandırılmış doğal Türkçe komutlar.
    #1 Önemli Mail Nöbetçisi, #4 Tekrarlayan Cron, #9 Sözleşme Riski, #13 Zihin Haritası,
    #14 Karar Matrisi, #16 Öğrenme Yol Haritası, #19 Çoklu Döviz Hesap, #20 Anlık Çeviri Balonu,
    #21 Günü Kapat/Kapanış Rutini, #25 Ses & Persona Stüdyosu.
    """
    # 1. #21 Günü Kapat & Akşam Rutini (Geniş/dallandırılmış varyasyonlar)
    evening_triggers = (
        "günü kapat", "günün kapanışı", "günün kapanışını", "gün kapanışı",
        "akşam rutini", "akşam rutinini", "akşam raporu", "akşam brifingi",
        "kapanış brifingi", "kapanış raporu", "gece kapanışı", "mesaiyi bitir",
        "mesaiyi kapat", "günü bitir", "günü sonlandır", "günü toparla",
    )
    if any(k in low for k in evening_triggers):
        return _result("evening_shutdown_routine", {}, "Akşam kapanış rutini başlatıldı")

    # 2. #1 Gmail Önemli Mail Nöbetçisi
    if any(k in low for k in ("mail nöbetçisini kapat", "mail bekçisini kapat", "mail nöbetçisi kapat")):
        return _result("toggle_mail_watcher", {"enabled": False}, "Mail nöbetçisi kapatıldı")
    if any(k in low for k in ("mail nöbetçisini aç", "mail bekçisini aç", "mail nöbetçisi aç")):
        return _result("toggle_mail_watcher", {"enabled": True}, "Mail nöbetçisi açıldı")
    if any(k in low for k in ("önemli mailler", "acil mail", "kritik mail", "önemli e-posta", "mail nöbetçisi durumu")):
        return _result("check_priority_emails", {}, "Önemli mailler kontrol edildi")

    # 3. #4 Tekrarlayan Doğal Zamanlayıcı (Cron)
    if any(k in low for k in ("zamanlı görevleri listele", "tekrarlayan görevler", "rutinlerimi listele", "zamanlı görevlerim", "otomatik görevlerim")):
        return _result("list_recurring_tasks", {}, "Tekrarlayan görevler listelendi")
    rem_cron_m = re.search(r"(?:zamanlı\s+görevi|tekrarlayan\s+görevi|rutini)\s+(?:sil|iptal\s+et|kaldır)\s*[:\-]?\s*(.+)", text_clean, re.IGNORECASE)
    if rem_cron_m:
        return _result("remove_recurring_task", {"target": rem_cron_m.group(1).strip()}, "Tekrarlayan görev silindi")
    if "her " in low and "alarm" not in low:
        from tools.automation_and_mail_watchers import RecurringScheduler
        parsed_cron = RecurringScheduler.parse_natural_schedule(text_clean)
        if parsed_cron:
            return _result("add_recurring_task", {"raw_text": text_clean, **parsed_cron}, f"Tekrarlayan görev: {parsed_cron['day_label']} {parsed_cron['time_str']}")

    # 4. #19 Çoklu Dövizli Sesli Hesap Bantı (En az bileşik işlem + döviz/KDV içeriyorsa)
    has_currency = any(u in low for u in ("dolar", "usd", "euro", "eur", "sterlin", "gbp", "gram altın", "tl", "türk lirası", "lira"))
    has_calc_op = ("+" in low or "-" in low or "%" in low or "yüzde" in low or "kdv" in low)
    if has_currency and has_calc_op and re.search(r"\d", low):
        from tools.desktop_utilities import MultiCurrencyCalculator
        if MultiCurrencyCalculator.evaluate_expression(text_clean):
            return _result("multi_currency_calc", {"expr": text_clean}, "Çoklu dövizli hesaplama yapıldı")

    # 5. #9 Sözleşme & Metin Risk Avcısı
    risk_nouns = ("sözleşme", "sözleşmeyi", "sözleşmede", "gizli madde", "cayma bedeli", "iptal şart", "abonelik şart", "risk analizi", "metindeki risk")
    risk_verbs = ("tara", "analiz", "incele", "denetle", "bul", "çıkar", "kontrol", "oku")
    if any(n in low for n in risk_nouns) and any(v in low for v in risk_verbs):
        colon_m = re.search(r"[:\-]\s*(.+)$", text_clean, re.DOTALL)
        return _result("analyze_contract_risk", {"text": colon_m.group(1).strip() if colon_m else ""}, "Sözleşme risk analizi yapıldı")

    # 6. #13 Sesli Zihin Haritası (Mind Map)
    mm_m = re.search(
        r"(?:(.*?)\s+(?:için|hakkında|üzerine|konusunda)\s+)?(?:zihin\s+haritası|mind\s*map|fikir\s+haritası|beyin\s+fırtınası\s+haritası)(?:\s+(?:çiz|oluştur|yap|çıkar|kur))?[:\-]?\s*(.*)",
        text_clean,
        re.IGNORECASE,
    )
    if mm_m and any(k in low for k in ("zihin harita", "mind map", "mindmap", "fikir harita", "beyin fırtınası harita")):
        topic_part = (mm_m.group(1) or mm_m.group(2) or "Yeni Proje").strip()
        return _result("create_mind_map", {"topic": topic_part}, f"Zihin haritası: {topic_part[:30]}")

    # 7. #14 Karar Matrisi & Karşılaştırma Tablosu
    cmp_m = re.search(
        r"(.+?)\s+(?:mi|mı|mu|mü|ile|vs\.?|karşı)\s+(?:yoksa\s+)?(.+?)(?:\s+(?:mı|mi|mu|mü))?\s+(?:karşılaştır|kıyasla|hangisini\s+seç|hangisi\s+daha\s+iyi|karar\s+matrisi)",
        text_clean,
        re.IGNORECASE,
    )
    if cmp_m:
        return _result(
            "build_decision_matrix",
            {"option_a": cmp_m.group(1).strip(), "option_b": cmp_m.group(2).strip()},
            "Karar matrisi oluşturuldu",
        )
    if any(k in low for k in ("karar matrisi", "artı eksi tablosu", "karşılaştırma tablosu")):
        return _result("build_decision_matrix", {"option_a": "Seçenek A", "option_b": "Seçenek B", "raw": text_clean}, "Karar matrisi oluşturuldu")

    # 8. #16 Kişisel Öğrenme Yol Haritası & İlerleme Takibi
    if any(k in low for k in ("yol haritalarımı", "öğrenme planlarım", "yol haritam ne durumda", "yol haritasını göster")):
        return _result("list_learning_roadmaps", {}, "Öğrenme yol haritaları listelendi")
    comp_rm_m = re.search(r"(?:yol\s+haritası|öğrenme\s+planı)?.*?(\d+)\.\s*hafta.*?(?:tamamla|bitti|bitirdim)", low)
    if comp_rm_m:
        return _result("complete_roadmap_step", {"week": int(comp_rm_m.group(1)), "topic": ""}, f"Yol haritası {comp_rm_m.group(1)}. hafta tamamlandı")
    rm_m = re.search(
        r"(.+?)\s+(?:öğrenmek\s+istiyorum|için\s+(?:öğrenme\s+)?yol\s+haritası|öğrenme\s+yol\s+haritası|haftalık\s+öğrenme\s+planı)",
        text_clean,
        re.IGNORECASE,
    )
    if rm_m or "yol haritası" in low:
        wk_m = re.search(r"(\d+)\s*hafta", low)
        weeks = int(wk_m.group(1)) if wk_m else 4
        topic_rm = rm_m.group(1).strip() if rm_m else re.sub(r"\b(?:yol haritası|oluştur|hazırla|çıkar|yap)\b", "", text_clean, flags=re.IGNORECASE).strip()
        return _result("create_learning_roadmap", {"topic": topic_rm or "Yazılım Geliştirme", "weeks": weeks}, f"Yol haritası: {topic_rm or 'Genel'}")

    # 9. #20 Seçili Metin / Pano Anlık Çeviri Balonu
    if any(k in low for k in ("seçili metni çevir", "anlık çeviri balonu", "çeviri balonunu aç", "bunu anında çevir", "kopyaladığımı anında çevir")):
        return _result("translate_selection_bubble", {"target_lang": "tr"}, "Anlık çeviri balonu açıldı")

    # 10. #25 Ses & Persona İnce Ayar Stüdyosu
    title_m = re.search(r"(?:bana|hitabını|hitap\s+şeklini)\s+[\"']?([a-zA-ZçğıöşüÇĞİÖŞÜ\s]{2,20})[\"']?\s+(?:diye\s+hitap\s+et|yap|olarak\s+değiştir)", text_clean, re.IGNORECASE)
    if title_m:
        return _result("update_studio_tuning", {"user_title": title_m.group(1).strip()}, f"Hitap güncellendi: {title_m.group(1).strip()}")
    if any(k in low for k in ("ses basını artır", "bası artır", "bas yükselt")):
        return _result("update_studio_tuning", {"bass_delta": 2.0}, "Ses bası artırıldı")
    if any(k in low for k in ("ses basını azalt", "bası azalt", "bası kıs")):
        return _result("update_studio_tuning", {"bass_delta": -2.0}, "Ses bası azaltıldı")
    if any(k in low for k in ("mikrofon hassasiyetini artır", "mikrofonu hassaslaştır")):
        return _result("update_studio_tuning", {"mic_delta": 0.25}, "Mikrofon hassasiyeti artırıldı")
    if any(k in low for k in ("mikrofon hassasiyetini azalt", "mikrofon hassasiyetini düşür")):
        return _result("update_studio_tuning", {"mic_delta": -0.25}, "Mikrofon hassasiyeti düşürüldü")

    return None


def _detect_wave8_pack(
    agent: Any,
    user_text: str,
    text_clean: str,
    low: str,
) -> Optional[Dict[str, Any]]:
    """Wave 8 (#3, #5, #6, #7, #8, #9): Toplantı yazmanı, barge-in/kilit, çalışma profilleri, Telegram paneli, ekran süresi ve web takipçisi."""

    # 1. #3 Ders & Toplantı Yazmanı
    if any(k in low for k in ("toplantı notlarım", "ders kayıtlarım", "toplantı özetlerim", "kayıtlı dersler")):
        return _result("list_meeting_notes", {}, "Kayıtlı ders ve toplantı notları listelendi")
    if re.search(r"(?:ders|toplantı|konferans)\s+(?:kaydını|yazmanını|notunu)\s+(?:başlat|aç)|toplantıyı yazıya dök|dersi kaydet", low):
        title_m = re.search(r"[\"']([^\"']{2,60})[\"']", text_clean)
        title = title_m.group(1).strip() if title_m else ("Ders Kaydı" if "ders" in low else "Toplantı Kaydı")
        source = "system" if any(s in low for s in ("sistem sesi", "video", "loopback")) else "auto"
        return _result("start_meeting_scribe", {"title": title, "source": source}, f"Kayıt başlatıldı: {title}")
    if re.search(r"(?:ders|toplantı|konferans)\s+(?:kaydını\s+(?:bitir|durdur|kapat|sonlandır)|özetle|özetini\s+çıkar)|(?:dersi|toplantıyı)\s+(?:bitir|durdur|özetle)", low):
        return _result("stop_meeting_scribe", {}, "Ders/Toplantı kaydı özetlendi")

    # 2. #5 Barge-In (Söz Kesme) & Sesli Kimlik Kilidi
    barge_m = re.search(r"(?:söz\s*kesmeyi|konuşma\s*kesmeyi|barge[\s\-]?in)\s*(aç|aktif\s*et|kapat|devre\s*dışı|durum)", low)
    if barge_m:
        act_word = barge_m.group(1)
        en = not ("kapat" in act_word or "devre" in act_word)
        return _result("toggle_barge_in", {"enabled": en}, f"Söz kesme: {'AÇIK' if en else 'KAPALI'}")

    if any(k in low for k in ("kimlik kilidi durumu", "sesli kilit durumu", "güvenlik kilidi durumu")):
        return _result("get_voice_security_status", {}, "Kimlik kilidi durumu sorgulandı")

    pass_m = re.search(r"(?:güvenlik\s+parolamı|sesli\s+parolamı)\s+(.+?)\s+(?:yap|olarak\s+ayarla|değiştir)", text_clean, re.IGNORECASE)
    if pass_m:
        return _result("set_security_passphrase", {"passphrase": pass_m.group(1).strip()}, "Güvenlik parolası güncellendi")

    sec_m = re.search(r"(?:kimlik\s+kilidini|sesli\s+kilidi|güvenlik\s+kilidini|biyometrik\s+kilidi)\s*(aç|aktif\s*et|etkinleştir|kapat|devre\s*dışı)", low)
    if sec_m:
        act_word = sec_m.group(1)
        en = not ("kapat" in act_word or "devre" in act_word)
        return _result("toggle_voice_security", {"enabled": en}, f"Kimlik kilidi: {'AÇIK' if en else 'KAPALI'}")

    # 3. #6 Çalışma Alanı Profilleri (Kodlama / Ders / Film / Oyun)
    if any(k in low for k in ("çalışma alanı profilleri", "çalışma profillerim", "mod profillerini listele", "ortam profillerim")):
        return _result("list_workspace_profiles", {}, "Çalışma alanı profilleri listelendi")
    ws_m = re.search(
        r"(kodlama|yazılım|geliştirme|ders|sınav|film|sinema|dinlenme|oyun)\s*(?:çalışma\s*)?(?:moduna\s*(?:geç|al)|modunu\s*(?:aç|başlat|etkinleştir)|profilini\s*(?:aç|etkinleştir))",
        low,
    )
    if ws_m:
        prof_word = ws_m.group(1).strip()
        return _result("activate_workspace_profile", {"profile": prof_word}, f"Çalışma profili: {prof_word}")

    # 4. #7 Gelişmiş Telegram Kontrol Paneli
    if re.search(r"telegram\s+(?:kontrol\s+)?panelini\s*(?:gönder|at|aç)|telefona\s+kontrol\s+paneli\s*(?:gönder|at)", low):
        return _result("send_telegram_control_panel", {}, "Telegram kontrol paneli gönderildi")

    # 5. #8 Ekran Süresi & Odak Analitiği
    if any(k in low for k in ("ekran sürem", "ekran süresi raporu", "bugün hangi uygulamaları kullandım", "kullanım istatistiğim", "odak istatistiğim")):
        return _result("get_screen_time_report", {}, "Günlük ekran süresi raporu hazırlandı")

    # 6. #9 Fiyat / İndirim & Web Sayfası Takipçisi
    if any(k in low for k in ("web takiplerim", "fiyat takiplerim", "fiyat izlemelerim", "izlenen sayfalar")):
        return _result("list_web_watches", {}, "Web ve fiyat takipleri listelendi")
    if any(k in low for k in ("web takibini kontrol et", "web takiplerini kontrol et", "fiyat takiplerini kontrol et", "izlenen sayfaları kontrol et")):
        return _result("check_web_watches", {}, "Web ve fiyat takipleri denetlendi")
    rem_w_m = re.search(r"(?:web\s+takibini|fiyat\s+takibini|sayfa\s+takibini)\s+(?:sil|kaldır|iptal\s+et)\s*[:\-]?\s*(.+)", text_clean, re.IGNORECASE)
    if rem_w_m:
        return _result("remove_web_watch", {"target": rem_w_m.group(1).strip()}, "Web takibi silindi")

    url_m = re.search(r"https?://\S+", text_clean)
    if url_m and any(k in low for k in ("takip et", "izle", "fiyat", "düşünce", "değişince", "haber ver", "alarm")):
        target_url = url_m.group(0).rstrip(".,)>]")
        price_m = re.search(r"(\d+(?:[.,]\d+)?)\s*(?:tl|₺|lira|dolar|usd|euro|eur)?\s*(?:altına|altında|düşünce|olunca|altına\s+düşerse)", low)
        target_price = None
        if price_m:
            try:
                target_price = float(price_m.group(1).replace(",", "."))
            except Exception:
                target_price = None
        return _result(
            "add_web_watch",
            {"url": target_url, "target_price": target_price, "label": target_url.split("//")[-1][:40]},
            "Web/Fiyat takibi eklendi",
        )

    return None


_INTENT_PIPELINES: Tuple[Callable[[Any, str, str, str], Optional[Dict[str, Any]]], ...] = (
    _detect_custom_rules_and_coaching,
    _detect_wave7_pack,
    _detect_wave8_pack,
    _detect_priority_and_v5,
    _detect_alerts_anaphora_and_slots,
    _detect_shortcuts_themes_pomodoro_macros,
    _detect_system_media_vision_web,
    _detect_finance_research_and_comms,
    _detect_workspace_vision_and_budget,
    _detect_utilities_and_academic,
    _detect_greetings,
)


def detect_fast_intent(agent: Any, user_text: str) -> Optional[Dict[str, Any]]:
    """Kullanıcı komutunu 0 ms alt yönlendirici hattından geçirir."""
    text_clean = agent.strip_wake_word(user_text)
    low = text_clean.replace("İ", "i").replace("I", "ı").lower().replace("i\u0307", "i")
    for detector in _INTENT_PIPELINES:
        decision = detector(agent, user_text, text_clean, low)
        if decision is not None:
            return decision
    return None
