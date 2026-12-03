"""
Jarvis Masaüstü Başlatıcı (.exe) ve Simge (.ico) Oluşturucu (tools/build_exe.py)
Neden:
- Kullanıcının terminal açmadan, tek tıklamayla (sessiz arka plan modunda) Jarvis HUD arayüzünü başlatabilmesini sağlar.
- Canlı proje dizinini çalıştırdığı için projeye yeni özellikler eklendikçe tekrar derlemeye gerek kalmadan güncel kodu çalıştırır.
"""

import os
import sys
import struct
import subprocess
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
ICO_PATH = BASE_DIR / "ui" / "jarvis.ico"
EXE_PATH = BASE_DIR / "Jarvis.exe"


def generate_arc_reactor_ico(output_path: Path) -> None:
    """J.A.R.V.I.S. 3D Mavi Holografik Nöral Küre simgesi (.ico) üretir (Tüm Windows çözünürlükleri)."""
    try:
        import math
        import numpy as np
        from PIL import Image, ImageDraw

        size = 256
        img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
        draw = ImageDraw.Draw(img)
        cx, cy = size // 2, size // 2

        # 1. Arka plan uzay halesi
        for r in range(120, 20, -4):
            alpha = int(45 * (1.0 - r / 120.0))
            draw.ellipse([cx - r, cy - r, cx + r, cy + r], fill=(4, 20, 36, alpha))

        # 2. Dış kılavuz ve hedefleme çemberleri
        draw.ellipse([cx - 112, cy - 112, cx + 112, cy + 112], outline=(0, 240, 255, 160), width=2)
        draw.ellipse([cx - 98, cy - 98, cx + 98, cy + 98], outline=(0, 180, 255, 200), width=3)
        draw.ellipse([cx - 102, cy - 46, cx + 102, cy + 46], outline=(0, 240, 255, 180), width=2)

        # 3. 3D Nöral filament düğümleri ve bağlantı çizgileri
        np.random.seed(42)
        pts = []
        for i in range(85):
            theta = np.random.uniform(0, 2 * np.pi)
            phi = np.random.uniform(0, np.pi)
            r = 76 + np.random.uniform(-9, 9)
            px = cx + int(r * math.sin(phi) * math.cos(theta))
            py = cy + int(r * math.cos(phi))
            pts.append((px, py))

        for i in range(0, len(pts), 2):
            p1 = pts[i]
            p2 = pts[(i + 1) % len(pts)]
            draw.line([p1, p2], fill=(0, 220, 255, 140), width=1)

        for px, py in pts:
            draw.ellipse([px - 2, py - 2, px + 2, py + 2], fill=(0, 255, 255, 240))

        # 4. Merkez enerji çekirdeği (Glowing Core)
        for r in range(36, 0, -2):
            alpha = int(255 * (1.0 - r / 36.0))
            draw.ellipse([cx - r, cy - r, cx + r, cy + r], fill=(180, 255, 255, alpha))

        output_path.parent.mkdir(parents=True, exist_ok=True)
        img.save(
            output_path,
            format="ICO",
            sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)],
        )
    except Exception as e:
        pass


def build_jarvis_exe() -> Path:
    """C# derleyicisi (csc.exe) ile sıfır konsol pencereli Jarvis.exe başlatıcısını derler."""
    generate_arc_reactor_ico(ICO_PATH)

    venv_python = BASE_DIR / ".venv" / "Scripts" / "python.exe"
    venv_pythonw = BASE_DIR / ".venv" / "Scripts" / "pythonw.exe"
    python_exe = str(venv_python) if venv_python.exists() else sys.executable
    pythonw_exe = str(venv_pythonw) if venv_pythonw.exists() else str(Path(python_exe).with_name("pythonw.exe"))
    if not Path(pythonw_exe).exists():
        pythonw_exe = python_exe

    project_dir_escaped = str(BASE_DIR).replace("\\", "\\\\")
    python_exe_escaped = str(python_exe).replace("\\", "\\\\")
    pythonw_exe_escaped = str(pythonw_exe).replace("\\", "\\\\")

    cs_code = f"""
using System;
using System.IO;
using System.Diagnostics;
using System.Windows.Forms;
using System.Reflection;
using System.Threading;

[assembly: AssemblyTitle("J.A.R.V.I.S. v4.0 AI Assistant")]
[assembly: AssemblyDescription("J.A.R.V.I.S. v4.0 Masaustu Baslatici")]
[assembly: AssemblyProduct("J.A.R.V.I.S. v4.0")]
[assembly: AssemblyVersion("4.0.0.0")]

namespace JarvisLauncher
{{
    static class Program
    {{
        [STAThread]
        static void Main(string[] args)
        {{
            bool createdNew;
            using (Mutex mutex = new Mutex(true, "Local\\\\StarkIndustries_Jarvis_MarkVII_ExeLauncher", out createdNew))
            {{
                if (!createdNew && (args == null || args.Length == 0))
                {{
                    // Zaten baska bir baslatici calisiyor, cift tiklamada mukerrer surec acma
                    return;
                }}

                try
                {{
                    string exeDir = AppDomain.CurrentDomain.BaseDirectory;
                    string projectDir = exeDir;
                    if (!File.Exists(Path.Combine(projectDir, "main.py")))
                    {{
                        projectDir = "{project_dir_escaped}";
                    }}

                    string mainPy = Path.Combine(projectDir, "main.py");
                    if (!File.Exists(mainPy))
                    {{
                        MessageBox.Show(
                            "main.py bulunamadi: " + mainPy,
                            "J.A.R.V.I.S. Baslatma Hatasi",
                            MessageBoxButtons.OK,
                            MessageBoxIcon.Error
                        );
                        return;
                    }}

                    string pyExe = Path.Combine(projectDir, ".venv", "Scripts", "pythonw.exe");
                    if (!File.Exists(pyExe))
                    {{
                        pyExe = Path.Combine(projectDir, ".venv", "Scripts", "python.exe");
                    }}
                    if (!File.Exists(pyExe))
                    {{
                        pyExe = "{pythonw_exe_escaped}";
                    }}
                    if (!File.Exists(pyExe))
                    {{
                        pyExe = "{python_exe_escaped}";
                    }}
                    if (!File.Exists(pyExe))
                    {{
                        MessageBox.Show(
                            "Sanal ortam (.venv) bulunamadi:\\n" + Path.Combine(projectDir, ".venv", "Scripts", "pythonw.exe"),
                            "J.A.R.V.I.S. Baslatma Hatasi",
                            MessageBoxButtons.OK,
                            MessageBoxIcon.Error
                        );
                        return;
                    }}

                    ProcessStartInfo psi = new ProcessStartInfo();
                    psi.FileName = pyExe;
                    psi.Arguments = "\\"" + mainPy + "\\"";
                    psi.WorkingDirectory = projectDir;
                    psi.CreateNoWindow = true;
                    psi.UseShellExecute = false;
                    psi.WindowStyle = ProcessWindowStyle.Hidden;

                    Process.Start(psi);
                }}
                catch (Exception ex)
                {{
                    MessageBox.Show(
                        "Jarvis baslatilirken hata olustu:\\n" + ex.Message,
                        "J.A.R.V.I.S. Hata",
                        MessageBoxButtons.OK,
                        MessageBoxIcon.Error
                    );
                }}
            }}
        }}
    }}
}}
"""

    cs_file = BASE_DIR / "tools" / "_jarvis_launcher.cs"
    cs_file.write_text(cs_code.strip(), encoding="utf-8-sig")

    csc_candidates = [
        Path(r"C:\Windows\Microsoft.NET\Framework64\v4.0.30319\csc.exe"),
        Path(r"C:\Windows\Microsoft.NET\Framework\v4.0.30319\csc.exe"),
    ]
    csc_path = next((p for p in csc_candidates if p.exists()), None)
    if not csc_path:
        raise FileNotFoundError(
            "C# derleyicisi (csc.exe) bulunamadı. Uygulamayı yine de run.bat ile başlatabilirsiniz."
        )

    cmd = [
        str(csc_path),
        "/nologo",
        "/utf8output",
        "/target:winexe",
        "/optimize+",
        f"/out:{EXE_PATH}",
        f"/win32icon:{ICO_PATH}",
        str(cs_file),
    ]
    res = subprocess.run(cmd, capture_output=True, text=True)
    try:
        cs_file.unlink(missing_ok=True)
    except Exception:
        pass

    if res.returncode != 0 or not EXE_PATH.exists():
        raise RuntimeError(f"Jarvis.exe derlenemedi: {res.stdout} {res.stderr}")

    return EXE_PATH


if __name__ == "__main__":
    out = build_jarvis_exe()
    print(f"BASARILI: {out}")
