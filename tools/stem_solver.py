"""
Jarvis STEM & Akademik Matematik Çözücü (tools/stem_solver.py)
Neden: SymPy sembolik matematik kütüphanesini ve Gemini Vision multimodal zekasını birleştirerek;
türev, integral, denklem çözümü, limit ve sadeleştirme işlemlerini adım adım çözer,
KaTeX LaTeX formatında görselleştirir ve 2B interaktif fonksiyon grafiği koordinatları üretir.
"""

import importlib.util
import re
import math
from typing import Dict, Any, List, Optional
from core.logger import logger

# Uygulama açılışında ~0.5sn SymPy yükleme gecikmesini önlemek için yalnızca STEM çağrısında lazy-import yapılır.
SYMPY_AVAILABLE: bool = importlib.util.find_spec("sympy") is not None
sp = None
symbols = sympify = diff = integrate = solve = limit = simplify = factor = latex = oo = Eq = None


def _ensure_sympy() -> bool:
    """SymPy modülünü ilk ihtiyaç anında yükler ve modül sembollerini doldurur."""
    global sp, symbols, sympify, diff, integrate, solve, limit, simplify, factor, latex, oo, Eq, SYMPY_AVAILABLE
    if sp is not None:
        return True
    try:
        import sympy as _sp
        from sympy import (
            symbols as _symbols,
            sympify as _sympify,
            diff as _diff,
            integrate as _integrate,
            solve as _solve,
            limit as _limit,
            simplify as _simplify,
            factor as _factor,
            latex as _latex,
            oo as _oo,
            Eq as _Eq,
        )
        sp = _sp
        symbols, sympify, diff, integrate = _symbols, _sympify, _diff, _integrate
        solve, limit, simplify, factor = _solve, _limit, _simplify, _factor
        latex, oo, Eq = _latex, _oo, _Eq
        SYMPY_AVAILABLE = True
        return True
    except ImportError:
        SYMPY_AVAILABLE = False
        return False


class StemSolver:
    """
    Sembolik matematik, mühendislik hesaplamaları ve KaTeX çıktısı üreten uzman çözücü.
    """

    def __init__(self):
        self._x_symbol = None

    @property
    def x(self):
        if self._x_symbol is None and _ensure_sympy():
            self._x_symbol = symbols("x")
        return self._x_symbol

    @staticmethod
    def is_available() -> bool:
        return SYMPY_AVAILABLE

    def _sanitize_expression(self, text: str) -> str:
        """
        Kullanıcıdan gelen doğal Türkçe ifadelerdeki matematiksel terimleri SymPy uyumlu hale getirir.
        Örnek: 3x^2 -> 3*x**2, 2x -> 2*x
        """
        cleaned = text.strip()
        # Türkçe komut kelimelerini ayıkla
        cleaned = re.sub(
            r"\b(türevi|türevini\s+al|türev|integrali|integralini\s+al|integral|denklemini\s+çöz|denklemi|kökleri|köklerini\s+bul|çöz|sadeleştir|limiti|hesapla|kaçtır|nedir)\b",
            "",
            cleaned,
            flags=re.IGNORECASE,
        ).strip()

        # x -> a limit kalıplarını temizle
        cleaned = re.sub(r"x\s*->\s*[-+]?\d+", "", cleaned)

        # Bilinen fonksiyon adlarını koru (sin, cos, tan, log, sqrt, exp vb.)
        known_funcs = ("sin", "cos", "tan", "cot", "sec", "csc", "log", "ln", "exp", "sqrt", "asin", "acos", "atan")

        # Üs simgesi ^ -> **
        cleaned = cleaned.replace("^", "**")

        # 3x veya 5x gibi katsayıları 3*x biçimine sok
        cleaned = re.sub(r"(\d+)\s*([a-zA-Z])", r"\1*\2", cleaned)
        cleaned = re.sub(r"(\))\s*([a-zA-Z])", r"\1*\2", cleaned)
        cleaned = re.sub(r"(\))\s*(\()", r"\1*\2", cleaned)

        # Değişken ve parantez çarpımı (örn: x(x+1) -> x*(x+1)), ama bilinen fonksiyon değilse
        def _repl_paren(m):
            name = m.group(1)
            if name.lower() in known_funcs:
                return f"{name}("
            return f"{name}*("

        cleaned = re.sub(r"([a-zA-Z]+)\s*(\()", _repl_paren, cleaned)

        return cleaned.strip()

    def _spoken_turkish(self, text: str) -> str:
        """
        Matematiksel ifadeyi Jarvis ses sentezleyicisinin (Kokoro/Edge-TTS) pürüzsüz okuyabileceği
        Türkçe fonetik forma dönüştürür.
        """
        spoken = text
        spoken = spoken.replace("**2", " kare")
        spoken = spoken.replace("**3", " küp")
        spoken = re.sub(r"\*\*(\d+)", r" üzeri \1", spoken)
        spoken = spoken.replace("*", " çarpı ")
        spoken = spoken.replace("/", " bölü ")
        spoken = spoken.replace("+", " artı ")
        spoken = spoken.replace("-", " eksi ")
        spoken = spoken.replace("sqrt", "karekök")
        spoken = spoken.replace("sin", "sinüs")
        spoken = spoken.replace("cos", "kosinüs")
        spoken = spoken.replace("tan", "tanjant")
        spoken = spoken.replace("log", "logaritma")
        spoken = spoken.replace("exp", "e üzeri")
        # Fazla boşlukları temizle
        spoken = re.sub(r"\s+", " ", spoken).strip()
        return spoken

    def solve_math_expression(self, query: str) -> Dict[str, Any]:
        """
        Matematik sorusunu analiz eder, SymPy ile çözer ve hem KaTeX formatında
        hem de Türkçe sesli okunuş formatında geri döndürür.
        """
        if not _ensure_sympy():
            return {
                "status": "ERROR",
                "reply": "SymPy matematik motoru kurulu değil efendim.",
                "spoken_reply": "Matematik motoru kurulu değil efendim.",
                "latex_result": "",
            }

        q_low = query.lower()
        if any(w in q_low for w in ("fizik", "eğik atış", "egik atis", "atış simülasyonu", "yörünge")):
            return self.simulate_physics(query)

        is_3d = any(w in q_low for w in ("3 boyutlu", "3d", "3b", "yüzey", "surface")) or ("x" in q_low and "y" in q_low)

        op_type = "eval"
        if any(w in q_low for w in ("türev", "türevi", "türevini", "derivative")):
            op_type = "derivative"
        elif any(w in q_low for w in ("integral", "integrali", "integralini", "integrate")):
            op_type = "integral"
        elif any(w in q_low for w in ("denklem", "kök", "kökleri", "çöz", "solve", "=")):
            op_type = "solve"
        elif any(w in q_low for w in ("limit", "limiti")):
            op_type = "limit"
        elif any(w in q_low for w in ("sadeleştir", "çarpan", "simplify", "factor")):
            op_type = "simplify"

        raw_expr_str = self._sanitize_expression(query)
        x = symbols('x')

        try:
            plot_data = None
            if op_type == "derivative":
                expr = sympify(raw_expr_str)
                res = diff(expr, x)
                latex_inp = latex(expr)
                latex_out = latex(res)
                res_str = str(res)
                reply = f"İfadenin türevi:\n$$\\frac{{d}}{{dx}}\\left({latex_inp}\\right) = {latex_out}$$\nNihai sonuç: **{res_str}**"
                spoken = f"İfadenin x'e göre türevi: {self._spoken_turkish(res_str)} efendim."
                plot_data = self.generate_function_plot_data(res_str)

            elif op_type == "integral":
                expr = sympify(raw_expr_str)
                res = integrate(expr, x)
                latex_inp = latex(expr)
                latex_out = latex(res)
                res_str = str(res)
                reply = f"İfadenin integrali:\n$$\\int \\left({latex_inp}\\right) dx = {latex_out} + C$$\nNihai sonuç: **{res_str} + C**"
                spoken = f"İfadenin integrali: {self._spoken_turkish(res_str)} artı C efendim."
                plot_data = self.generate_function_plot_data(res_str)

            elif op_type == "limit":
                target_val = 0
                lim_match = re.search(r"x\s*->\s*([-+]?\d+)", query)
                if lim_match:
                    target_val = int(lim_match.group(1))
                expr = sympify(raw_expr_str)
                res = limit(expr, x, target_val)
                latex_inp = latex(expr)
                latex_out = latex(res)
                res_str = str(res)
                reply = f"Limit değeri:\n$$\\lim_{{x \\to {target_val}}} \\left({latex_inp}\\right) = {latex_out}$$\nSonuç: **{res_str}**"
                spoken = f"İfadenin x {target_val} noktasına giderken limiti {self._spoken_turkish(res_str)} efendim."

            elif op_type == "solve":
                if "=" in raw_expr_str:
                    parts = raw_expr_str.split("=", 1)
                    eq = Eq(sympify(parts[0]), sympify(parts[1]))
                else:
                    eq = Eq(sympify(raw_expr_str), 0)
                solutions = solve(eq, x)
                latex_sols = [latex(s) for s in solutions]
                sol_str = ", ".join(str(s) for s in solutions) if solutions else "Reel kök bulunamadı"
                reply = f"Denklemin kökleri:\n$$x \\in \\{{{', '.join(latex_sols)}\\}}$$\nÇözüm kümesi: **{sol_str}**"
                spoken = f"Denklemin çözüm kümesi: {self._spoken_turkish(sol_str)} efendim."
                if solutions and not isinstance(eq.lhs - eq.rhs, (int, float)):
                    plot_data = self.generate_function_plot_data(str(eq.lhs - eq.rhs))

            elif op_type == "simplify":
                expr = sympify(raw_expr_str)
                res = simplify(factor(expr))
                latex_inp = latex(expr)
                latex_out = latex(res)
                res_str = str(res)
                reply = f"Sadeleştirilmiş biçim:\n$${latex_inp} = {latex_out}$$\nSonuç: **{res_str}**"
                spoken = f"Sadeleştirilmiş sonuç: {self._spoken_turkish(res_str)} efendim."
                plot_data = self.generate_function_plot_data(res_str)

            else:
                expr = sympify(raw_expr_str)
                res = simplify(expr)
                latex_out = latex(res)
                res_str = str(res)
                reply = f"Hesaplama sonucu:\n$${latex_out}$$\nNihai değer: **{res_str}**"
                spoken = f"Hesaplama sonucu: {self._spoken_turkish(res_str)} efendim."
                plot_data = self.generate_function_plot_data(raw_expr_str)

            plot_3d_data = self.generate_3d_surface_data(raw_expr_str) if is_3d else None

            return {
                "status": "SUCCESS",
                "operation": op_type,
                "raw_query": query,
                "latex_result": reply,
                "result_text": res_str if 'res_str' in locals() else sol_str,
                "spoken_reply": spoken,
                "reply": reply,
                "plot_data": plot_data,
                "plot_3d_data": plot_3d_data,
            }

        except Exception as e:
            logger.warning({"error": str(e), "query": query}, "SymPy math solve error")
            return {
                "status": "FALLBACK_LLM",
                "error": str(e),
                "reply": f"Sembolik çözücü hatası: {str(e)}",
                "spoken_reply": "Matematiksel ifadeyi doğrudan bulut yapay zeka ile inceliyorum efendim.",
            }

    def generate_function_plot_data(
        self,
        expr_str: str,
        x_min: float = -10.0,
        x_max: float = 10.0,
        points_count: int = 100
    ) -> Optional[Dict[str, Any]]:
        """
        Verilen matematiksel fonksiyon için arayüzde (HTML Canvas) çizdirilmek üzere
        2 boyutlu (x, y) veri koordinatlarını üretir.
        """
        if not _ensure_sympy():
            return None

        try:
            x = symbols('x')
            clean_str = self._sanitize_expression(expr_str)
            expr = sympify(clean_str)

            # Sadece tek değişkenli (x) fonksiyonlar için grafik çizilir
            free_symbols = expr.free_symbols
            if not free_symbols or free_symbols != {x}:
                return None

            step = (x_max - x_min) / max(1, points_count - 1)
            points = []
            f_lambdified = sp.lambdify(x, expr, modules=['math'])

            for i in range(points_count):
                curr_x = round(x_min + i * step, 2)
                try:
                    curr_y = float(f_lambdified(curr_x))
                    if math.isnan(curr_y) or math.isinf(curr_y) or abs(curr_y) > 10000:
                        continue
                    points.append({"x": curr_x, "y": round(curr_y, 3)})
                except Exception:
                    continue

            if len(points) < 5:
                return None

            y_values = [p["y"] for p in points]
            return {
                "title": f"f(x) = {expr_str}",
                "x_label": "x",
                "y_label": "y",
                "points": points,
                "min_x": x_min,
                "max_x": x_max,
                "min_y": round(min(y_values), 2),
                "max_y": round(max(y_values), 2),
            }
        except Exception as e:
            logger.warning({"error": str(e), "expr": expr_str}, "Plot data generation failed")
            return None

    def generate_3d_surface_data(
        self,
        expr_str: str,
        x_min: float = -4.0,
        x_max: float = 4.0,
        y_min: float = -4.0,
        y_max: float = 4.0,
        grid_size: int = 20,
    ) -> Optional[Dict[str, Any]]:
        """
        İki değişkenli (x, y) 3B matematiksel yüzey fonksiyonu için
        grid_size x grid_size boyutunda 3B nokta matrisi üretir.
        """
        if not _ensure_sympy():
            return None

        try:
            x, y = symbols('x y')
            clean_str = self._sanitize_expression(expr_str)
            expr = sympify(clean_str)

            f_lamb = sp.lambdify((x, y), expr, modules=['math'])

            step_x = (x_max - x_min) / max(1, grid_size - 1)
            step_y = (y_max - y_min) / max(1, grid_size - 1)

            rows = []
            z_all = []

            for i in range(grid_size):
                cur_x = round(x_min + i * step_x, 2)
                row = []
                for j in range(grid_size):
                    cur_y = round(y_min + j * step_y, 2)
                    try:
                        cur_z = float(f_lamb(cur_x, cur_y))
                        if math.isnan(cur_z) or math.isinf(cur_z):
                            cur_z = 0.0
                        cur_z = max(-50.0, min(50.0, cur_z))
                    except Exception:
                        cur_z = 0.0
                    z_all.append(cur_z)
                    row.append({"x": cur_x, "y": cur_y, "z": round(cur_z, 3)})
                rows.append(row)

            z_min = min(z_all) if z_all else 0.0
            z_max = max(z_all) if z_all else 0.0

            return {
                "type": "surface_3d",
                "title": f"z = f(x, y) = {expr_str}",
                "expr": expr_str,
                "latex": f"z = {latex(expr)}",
                "grid_size": grid_size,
                "x_min": x_min,
                "x_max": x_max,
                "y_min": y_min,
                "y_max": y_max,
                "z_min": round(z_min, 2),
                "z_max": round(z_max, 2),
                "points": rows,
                "grid": [[p["x"], p["y"], p["z"]] for row in rows for p in row],
            }
        except Exception as e:
            logger.warning({"error": str(e), "expr": expr_str}, "3D surface data generation failed")
            return None

    def simulate_physics(self, query: str = "") -> Dict[str, Any]:
        """
        Eğik atış veya mekanik hareket simülasyonu parametrelerini ve yörüngesini hesaplar.
        """
        # Hız ve açı tespiti
        v0 = 30.0
        angle = 45.0
        v_match = re.search(r"(\d+(?:\.\d+)?)\s*(?:m/s|metre/saniye|hız)", query, re.IGNORECASE)
        if v_match:
            v0 = float(v_match.group(1))

        deg_match = re.search(r"(\d+(?:\.\d+)?)\s*(?:derece|°)", query, re.IGNORECASE)
        if deg_match:
            angle = float(deg_match.group(1))

        g = 9.81
        theta = math.radians(angle)

        flight_time = (2 * v0 * math.sin(theta)) / g
        max_height = (v0**2 * (math.sin(theta)**2)) / (2 * g)
        max_range = (v0**2 * math.sin(2 * theta)) / g

        points = []
        n_pts = 50
        dt = flight_time / max(1, n_pts - 1)
        for i in range(n_pts):
            t = i * dt
            px = v0 * math.cos(theta) * t
            py = (v0 * math.sin(theta) * t) - (0.5 * g * (t**2))
            py = max(0.0, py)
            points.append({"x": round(px, 2), "y": round(py, 2)})

        summary_text = (
            f"Eğik atış simülasyonu: Başlangıç hızı {v0:.1f} m/s, fırlatma açısı {angle:.1f}°. "
            f"Menzil {max_range:.1f} metre, tepe noktası {max_height:.1f} metre, havada kalma süresi {flight_time:.1f} saniye."
        )

        return {
            "status": "SUCCESS",
            "title": f"Eğik Atış Simülasyonu (v0={v0} m/s, {angle}°)",
            "reply": summary_text,
            "spoken_reply": f"Menzil {max_range:.1f} metre, maksimum yükseklik {max_height:.1f} metre efendim.",
            "metrics": {
                "velocity": v0,
                "angle": angle,
                "range": round(max_range, 2),
                "height": round(max_height, 2),
                "flight_time": round(flight_time, 2),
            },
            "plot_data": {
                "title": f"Eğik Atış Yörüngesi (v0={v0} m/s, θ={angle}°)",
                "x_label": "Yatay Mesafe (m)",
                "y_label": "Yükseklik (m)",
                "points": points,
                "min_x": 0.0,
                "max_x": round(max_range, 1),
                "min_y": 0.0,
                "max_y": round(max_height, 1),
            },
            "plot_3d_data": {
                "type": "physics_3d",
                "title": f"Eğik Atış Simülasyonu (v0={v0} m/s, {angle}°)",
                "max_height_m": round(max_height, 2),
                "range_m": round(max_range, 2),
                "flight_time_s": round(flight_time, 2),
                "trajectory": [[round(i * dt, 2), p["x"], p["y"], 0.0] for i, p in enumerate(points)],
                "grid": [[p["x"], 0.0, p["y"]] for p in points],
            },
        }

    def solve_screen_problem(self, vision_agent, llm_client, user_instruction: str = "") -> Dict[str, Any]:
        """
        Ekrandaki soru, formül veya diyagramı yakalayıp Gemini Vision multimodal yapay zeka ile
        adım adım çözer ve KaTeX formatında formülleri yapılandırır.
        """
        if not vision_agent:
            return {
                "status": "ERROR",
                "reply": "Görsel yakalama modülü aktif değil efendim.",
                "spoken_reply": "Görsel modüle ulaşılamadı efendim.",
            }

        b64_screen = vision_agent.capture_screen_base64()
        if not b64_screen:
            return {
                "status": "ERROR",
                "reply": "Ekrandaki soru yakalanamadı efendim.",
                "spoken_reply": "Ekran görüntüsü alınamadı efendim.",
            }

        stem_prompt = (
            "Sen dünya çapında bir STEM ve Matematik/Fizik/Mühendislik profesörüsün. "
            "Bu ekran görüntüsündeki soruyu veya formülü tespit et. "
            "1. Sorunun tam metnini ve verilenleri açıkla.\n"
            "2. Çözüm adımlarını tüm matematiksel formülleri KaTeX formatında ($$...$$ veya $...$) yazarak detaylandır.\n"
            "3. En sonda 'NİHAİ CEVAP:' başlığı altında kesin sonucu vurgula.\n"
            "4. Yanıtı akıcı ve nazik bir Türkçe ile ver."
        )
        if user_instruction:
            stem_prompt += f"\nKullanıcının özel sorusu/talebi: {user_instruction}"

        if llm_client and getattr(llm_client, "is_configured", lambda: False)():
            try:
                analysis = llm_client.analyze_image(
                    image_base64=b64_screen,
                    mime_type="image/png",
                    prompt=stem_prompt,
                )
                spoken = "Ekrandaki soruyu analiz edip çözüm adımlarını ve sonucunu ekrana yansıttım efendim."
                return {
                    "status": "SUCCESS",
                    "reply": analysis,
                    "spoken_reply": spoken,
                }
            except Exception as e:
                logger.error({"error": str(e)}, "Stem screen problem solve failed")
                return {
                    "status": "ERROR",
                    "reply": f"Soruyu çözerken yapay zeka hatası oluştu: {str(e)}",
                    "spoken_reply": "Soruyu çözümlerken bir iletişim hatası yaşandı efendim.",
                }

        return {
            "status": "NO_API_KEY",
            "reply": "Ekrandaki soruyu analiz edebilmem için Ayarlar menüsünden Google Gemini API anahtarınızı tanımlamalısınız efendim.",
            "spoken_reply": "Görsel soru çözümü için API anahtarı gerekiyor efendim.",
        }


stem_solver = StemSolver()
