"""
Akıllı Birim ve Formül Dönüştürücü (tools/unit_converter.py)
SOLID Prensipleri:
- Single Responsibility: Fiziksel birimlerin (uzunluk, ağırlık, sıcaklık, basınç, hız, enerji, güç, veri)
  standartlar arası dönüşümünü yapar ve matematiksel formülleri hesaplar.
- Open/Closed: Yeni birim türleri ve katsayıları mevcut koda dokunmadan eklenebilir.

Neden:
- Kullanıcının "150 PSI kaç Bar?", "12 mil kaç kilometre?", "35 Celsius kaç Fahrenheit?",
  "5000 BTU kaç Watt?" gibi günlük ve mühendislik birim dönüştürme sorularını 0ms'de yanıtlar.
"""

import re
from typing import Dict, Any, Optional, Tuple
from core.logger import logger


class UnitConverter:
    """Fiziksel büyüklüklerin ve birimlerin dönüşümünü yapan uzman sınıf."""

    # Temel SI birimlerine göre çarpan tabloları (Base Units: metre, kilogram, pascal, m/s, joule, watt, byte)
    CONVERSIONS = {
        "length": {
            "base": "metre",
            "units": {
                "mm": 0.001,
                "milimetre": 0.001,
                "cm": 0.01,
                "santimetre": 0.01,
                "m": 1.0,
                "metre": 1.0,
                "km": 1000.0,
                "kilometre": 1000.0,
                "in": 0.0254,
                "inc": 0.0254,
                "inç": 0.0254,
                "inch": 0.0254,
                "ft": 0.3048,
                "fit": 0.3048,
                "foot": 0.3048,
                "feet": 0.3048,
                "yd": 0.9144,
                "yarda": 0.9144,
                "yard": 0.9144,
                "mi": 1609.344,
                "mil": 1609.344,
                "mile": 1609.344,
                "nmi": 1852.0,
                "deniz mili": 1852.0,
            },
        },
        "mass": {
            "base": "gram",
            "units": {
                "mg": 0.001,
                "miligram": 0.001,
                "g": 1.0,
                "gram": 1.0,
                "kg": 1000.0,
                "kilogram": 1000.0,
                "kilo": 1000.0,
                "ton": 1000000.0,
                "t": 1000000.0,
                "oz": 28.3495,
                "ons": 28.3495,
                "ounce": 28.3495,
                "lb": 453.592,
                "libre": 453.592,
                "pound": 453.592,
            },
        },
        "pressure": {
            "base": "pascal",
            "units": {
                "pa": 1.0,
                "pascal": 1.0,
                "kpa": 1000.0,
                "kilopascal": 1000.0,
                "bar": 100000.0,
                "mbar": 100.0,
                "milibar": 100.0,
                "psi": 6894.757,
                "atm": 101325.0,
                "atmosfer": 101325.0,
                "mmhg": 133.322,
                "torr": 133.322,
            },
        },
        "speed": {
            "base": "km/h",
            "units": {
                "km/h": 1.0,
                "kmh": 1.0,
                "km/s": 1.0,
                "km/sa": 1.0,
                "m/s": 3.6,
                "ms": 3.6,
                "mph": 1.609344,
                "mil/saat": 1.609344,
                "knot": 1.852,
                "düğüm": 1.852,
            },
        },
        "energy": {
            "base": "joule",
            "units": {
                "j": 1.0,
                "joule": 1.0,
                "kj": 1000.0,
                "kilojoule": 1000.0,
                "cal": 4.184,
                "kalori": 4.184,
                "kcal": 4184.0,
                "kilokalori": 4184.0,
                "kwh": 3600000.0,
                "kilowattsaat": 3600000.0,
                "btu": 1055.06,
            },
        },
        "power": {
            "base": "watt",
            "units": {
                "w": 1.0,
                "watt": 1.0,
                "kw": 1000.0,
                "kilowatt": 1000.0,
                "hp": 745.7,
                "bg": 745.7,
                "beygir": 745.7,
                "beygir gücü": 745.7,
                "btu/h": 0.293071,
            },
        },
        "data": {
            "base": "byte",
            "units": {
                "b": 1.0,
                "byte": 1.0,
                "bayt": 1.0,
                "kb": 1024.0,
                "kilobyte": 1024.0,
                "kilobayt": 1024.0,
                "mb": 1024.0 ** 2,
                "megabyte": 1024.0 ** 2,
                "megabayt": 1024.0 ** 2,
                "gb": 1024.0 ** 3,
                "gigabyte": 1024.0 ** 3,
                "gigabayt": 1024.0 ** 3,
                "tb": 1024.0 ** 4,
                "terabyte": 1024.0 ** 4,
                "terabayt": 1024.0 ** 4,
            },
        },
    }

    def __init__(self):
        pass

    def _convert_temperature(self, val: float, src: str, dst: str) -> Optional[float]:
        """Sıcaklık birimleri özel formülle dönüştürülür (C, F, K)."""
        src = src.lower().replace("°", "").replace("derece", "").strip()
        dst = dst.lower().replace("°", "").replace("derece", "").strip()

        # Kaynaktan Celsius'a
        if src in ["c", "celsius", "santigrat"]:
            c_val = val
        elif src in ["f", "fahrenheit"]:
            c_val = (val - 32.0) * (5.0 / 9.0)
        elif src in ["k", "kelvin"]:
            c_val = val - 273.15
        else:
            return None

        # Celsius'tan Hedefe
        if dst in ["c", "celsius", "santigrat"]:
            return c_val
        elif dst in ["f", "fahrenheit"]:
            return (c_val * 9.0 / 5.0) + 32.0
        elif dst in ["k", "kelvin"]:
            return c_val + 273.15
        return None

    def convert(self, value: float, from_unit: str, to_unit: str) -> Dict[str, Any]:
        """Verilen değeri kaynak birimden hedef birime dönüştürür."""
        clean_from = from_unit.strip().lower()
        clean_to = to_unit.strip().lower()

        # Sıcaklık kontrolü
        temp_res = self._convert_temperature(value, clean_from, clean_to)
        if temp_res is not None:
            formatted = f"{value:g} {from_unit.upper()} = {temp_res:.2f} {to_unit.upper()}"
            return {
                "success": True,
                "category": "temperature",
                "value": value,
                "from_unit": from_unit,
                "to_unit": to_unit,
                "result": round(temp_res, 4),
                "message": f"Efendim, {formatted}.",
            }

        # Standart SI ve katsayılı kategorileri ara
        for category, cat_data in self.CONVERSIONS.items():
            units = cat_data["units"]
            if clean_from in units and clean_to in units:
                from_factor = units[clean_from]
                to_factor = units[clean_to]
                # Önce temel birime sonra hedefe çevir
                base_val = value * from_factor
                res_val = base_val / to_factor

                cat_tr = {
                    "length": "Uzunluk",
                    "mass": "Ağırlık",
                    "pressure": "Basınç",
                    "speed": "Hız",
                    "energy": "Enerji",
                    "power": "Güç",
                    "data": "Veri Boyutu",
                }.get(category, category)

                res_formatted = f"{res_val:.4f}".rstrip("0").rstrip(".")
                msg = f"Efendim, {value:g} {clean_from} = {res_formatted} {clean_to} ({cat_tr})."
                logger.info({"category": category, "val": value, "from": clean_from, "to": clean_to, "res": res_val}, "Unit converted")
                return {
                    "success": True,
                    "category": category,
                    "value": value,
                    "from_unit": clean_from,
                    "to_unit": clean_to,
                    "result": round(res_val, 6),
                    "message": msg,
                }

        return {
            "success": False,
            "message": f"Efendim, '{from_unit}' biriminden '{to_unit}' birimine geçerli bir dönüşüm kuralı bulunamadı.",
        }

    def parse_and_convert(self, query: str) -> Dict[str, Any]:
        """
        Türkçe doğal dil sorgularını çözer:
        Örnekler:
        - "150 psi kaç bar eder"
        - "12 mil kaç kilometre"
        - "35 derece kaç fahrenheit"
        - "80 kg kaç pound"
        """
        cleaned = query.replace("İ", "i").replace("I", "ı").lower()
        cleaned = re.sub(r"[?,!]", "", cleaned)

        # Regex: Sayı + Birim + kaç + Hedef Birim
        # Örn: 150 psi kaç bar
        m = re.search(
            r"(-?\d+(?:[.,]\d+)?)\s*([a-zçğıöşü/°]+)\s+(?:kaç|ne\s+kadar)\s+([a-zçğıöşü/°]+)",
            cleaned,
        )
        if m:
            val_str = m.group(1).replace(",", ".")
            src_u = m.group(2).strip()
            dst_u = m.group(3).strip()
            try:
                num = float(val_str)
                # 'eder', 'yapar' gibi son ekleri temizle
                dst_u = re.sub(r"\b(eder|yapar|olur|dir|dır|dur|dür)\b", "", dst_u).strip()
                return self.convert(num, src_u, dst_u)
            except ValueError:
                pass

        # Regex 2: "X'i Y'ye çevir" (Örn: "100 km'yi mile çevir")
        m2 = re.search(
            r"(-?\d+(?:[.,]\d+)?)\s*([a-zçğıöşü/°]+)(?:'?[yiue]|'?[yiu]nı)?\s+([a-zçğıöşü/°]+)(?:'?[yea]|'?[nme])?\s+(?:çevir|dönüştür)",
            cleaned,
        )
        if m2:
            val_str = m2.group(1).replace(",", ".")
            src_u = m2.group(2).strip()
            dst_u = m2.group(3).strip()
            try:
                num = float(val_str)
                return self.convert(num, src_u, dst_u)
            except ValueError:
                pass

        return {
            "success": False,
            "message": "Efendim, dönüştürmek istediğiniz birimi anlayamadım. Örneğin '150 psi kaç bar' veya '12 mil kaç kilometre' şeklinde sorabilirsiniz.",
        }


unit_converter = UnitConverter()
