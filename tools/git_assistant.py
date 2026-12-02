"""
Ek Özellik 19: Git Depo Asistanı (Git Assistant - tools/git_assistant.py)
Neden: Yazılımcı/geliştirici kullanıcının "Projede hangi dosyalar değişti?", "Son commitleri göster"
veya "Git durumum nedir?" sorularına terminal açmadan Türkçe özet vermesini sağlar.
"""

import os
import subprocess
from pathlib import Path
from typing import Optional, Dict, Any
from core.logger import logger

BASE_DIR = Path(__file__).resolve().parent.parent


class GitAssistant:
    """Git deposu durumunu, commit geçmişini ve değişiklik özetlerini raporlar."""

    def __init__(self, default_repo_dir: Optional[Path] = None):
        self.default_repo_dir = default_repo_dir or BASE_DIR

    def _run_git(self, args: list, repo_path: Optional[Any] = None) -> tuple[int, str]:
        p = Path(repo_path) if repo_path else self.default_repo_dir
        cwd = str(p.resolve())
        try:
            creation_flags = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)
            res = subprocess.run(
                ["git"] + args,
                cwd=cwd,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=8,
                creationflags=creation_flags,
            )
            return res.returncode, (res.stdout or res.stderr or "").strip()
        except Exception as e:
            return -1, str(e)

    def is_git_repo(self, repo_path: Optional[Any] = None) -> bool:
        code, out = self._run_git(["rev-parse", "--is-inside-work-tree"], repo_path)
        return code == 0 and "true" in out.lower()

    def get_status(self, repo_path: Optional[Any] = None) -> str:
        """Mevcut dalı, değiştirilen/yeni dosyaları Türkçe özetler."""
        if not self.is_git_repo(repo_path):
            p = Path(repo_path) if repo_path else self.default_repo_dir
            folder_name = p.name
            return f"'{folder_name}' klasörü şu an bir Git deposu (.git) olarak başlatılmamış efendim."

        # Branch bilgisi
        _, branch_out = self._run_git(["branch", "--show-current"], repo_path)
        branch = branch_out.strip() or "Bilinmeyen dal"

        # Status short
        code, status_out = self._run_git(["status", "--short"], repo_path)
        if code != 0:
            return f"Git durumu sorgulanırken hata oluştu: {status_out}"

        if not status_out:
            return f"Git durumu temiz efendim. Aktif dal: '{branch}'. Bekleyen veya değiştirilen dosya yok."

        lines = [ln.strip() for ln in status_out.splitlines() if ln.strip()]
        modified = []
        untracked = []
        for line in lines:
            if line.startswith("?") or line.startswith("??"):
                untracked.append(line.split()[-1])
            else:
                modified.append(line.split()[-1])

        parts = [f"Aktif dal: '{branch}'"]
        if modified:
            parts.append(f"{len(modified)} değiştirilen dosya ({', '.join(modified[:5])})")
        if untracked:
            parts.append(f"{len(untracked)} yeni/takip edilmeyen dosya ({', '.join(untracked[:5])})")

        logger.info({"branch": branch, "changes_count": len(lines)}, "Git status checked")
        return "Git depo durumu efendim: " + "; ".join(parts) + "."

    def get_recent_commits(self, limit: int = 5, repo_path: Optional[Path] = None) -> str:
        """Son N commit mesajını ve yazarlarını özetler."""
        if not self.is_git_repo(repo_path):
            return "Aktif klasörde bir Git deposu bulunmuyor efendim."

        code, log_out = self._run_git(
            ["log", f"-n{int(limit)}", "--pretty=format:%h - %s (%cr, %an)"],
            repo_path,
        )
        if code != 0 or not log_out:
            return "Git commit geçmişi alınamadı veya henüz hiç commit yapılmamış efendim."

        commits = [c.strip() for c in log_out.splitlines() if c.strip()]
        logger.info({"count": len(commits)}, "Git log checked")
        return f"Son {len(commits)} commit efendim: " + " | ".join(commits)

    def get_diff_summary(self, repo_path: Optional[Path] = None) -> str:
        """Değişiklik yapılan dosyalardaki satır istatistiklerini (diff --stat) raporlar."""
        if not self.is_git_repo(repo_path):
            return "Aktif klasörde bir Git deposu bulunmuyor efendim."

        code, diff_out = self._run_git(["diff", "--stat"], repo_path)
        if code != 0:
            return f"Git diff alınamadı: {diff_out}"

        if not diff_out:
            return "İzlenen dosyalarda kaydedilmemiş bir kod değişikliği bulunmuyor efendim."

        lines = [ln.strip() for ln in diff_out.splitlines() if ln.strip()]
        summary_line = lines[-1] if lines else "Değişiklik var."
        file_count = len(lines) - 1 if len(lines) > 1 else len(lines)

        logger.info({"summary": summary_line}, "Git diff stat checked")
        return f"Git kod değişiklikleri özeti efendim ({file_count} dosya): {summary_line}."
