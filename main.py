"""
Jarvis v3.0 - Ana Başlatıcı
Varsayılan olarak grafiksel HUD arayüzünü başlatır.
Komut satırı modunda çalıştırmak için: python main.py --cli
"""

import sys
import os

try:
    import ctypes
    ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("starkindustries.jarvis.markvii.hud")
except Exception:
    pass

if sys.stdout is None:
    sys.stdout = open(os.devnull, "w", encoding="utf-8")
elif hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

if sys.stderr is None:
    sys.stderr = open(os.devnull, "w", encoding="utf-8")
elif hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from core.guardrails import Guardrails
from core.llm import CloudLLMClient
from core.agent import JarvisAgent


def run_cli():
    banner = """
    ╔═══════════════════════════════════════════════════════════════╗
    ║                  J.A.R.V.I.S. ASİSTAN (CLI)                   ║
    ║     %100 Bulut Yapay Zeka (Gemini) + Güvenlik (Guardrails)    ║
    ╚═══════════════════════════════════════════════════════════════╝
    * Komutlar: 'çıkış' veya 'exit' yazarak kapatabilirsiniz.
    * 'denetim': logs/audit.log kayıtlarını görüntüler.
    """
    print(banner)

    guardrails = Guardrails()
    llm = CloudLLMClient()
    agent = JarvisAgent(guardrails=guardrails, llm=llm)
    print(f"  ✓ Aktif Beyin: {llm.active_backend}")
    print("  ✓ Jarvis hazır ve sizi dinliyor!\n" + "=" * 60 + "\n")

    while True:
        try:
            user_input = input("Siz: ").strip()
            if not user_input:
                continue

            if user_input.lower() in ["çıkış", "exit", "quit", "q"]:
                print("Jarvis: Görüşmek üzere efendim. İyi günler!")
                break

            if user_input.lower() == "denetim":
                audit_file = os.path.join(os.path.dirname(os.path.abspath(__file__)), "logs", "audit.log")
                if os.path.exists(audit_file):
                    print("\n--- SON GÜVENLİK DENETİM KAYITLARI ---")
                    with open(audit_file, "r", encoding="utf-8") as f:
                        for line in f.readlines()[-10:]:
                            print(line.strip())
                    print("--------------------------------------\n")
                else:
                    print("Henüz denetim kaydı bulunmuyor.")
                continue

            if agent.pending_action:
                approved = user_input.lower() in ["evet", "e", "yes", "y", "onay", "onaylıyorum"]
                res = agent.confirm_pending(approved)
                print(f"\nJarvis: {res['reply']}\n")
                continue

            response = agent.process_input(user_input)
            print(f"\nJarvis: {response['reply']}\n")

        except KeyboardInterrupt:
            print("\nJarvis: Görüşmek üzere efendim!")
            break
        except Exception as e:
            print(f"Bir hata oluştu: {e}\n")


if __name__ == "__main__":
    if "--cli" in sys.argv:
        run_cli()
    elif "--legacy-web" in sys.argv:
        from server import launch_hud
        launch_hud()
    else:
        from desktop_app import main
        main()
