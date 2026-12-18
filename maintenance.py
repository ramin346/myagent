"""Owner-operated maintenance. Not exposed to model actions."""
import os
import re
import sqlite3
import subprocess
import sys
import tempfile
import time
import zipfile
from pathlib import Path
from datetime import datetime, timezone
from contextlib import closing

ROOT=Path(__file__).resolve().parent
REMOTE="https://github.com/ramin346/myagent.git"

def git(*args,cwd=ROOT,timeout=90):
    result=subprocess.run(["git","-C",str(cwd),*args],capture_output=True,text=True,timeout=timeout,
                          env={**os.environ,"GIT_TERMINAL_PROMPT":"0"})
    if result.returncode: raise RuntimeError("Git failed: "+args[0])
    return result.stdout.strip()

def backup(store):
    """Consistent SQLite online snapshot; deliberately excludes all credentials."""
    folder=Path(store.path).resolve().parent/"backups"
    folder.mkdir(mode=0o700,parents=True,exist_ok=True)
    os.chmod(folder,0o700)
    stamp=datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S")+"-"+str(time.time_ns())
    target=folder/("genesis-"+stamp+".zip")
    with tempfile.TemporaryDirectory(dir=folder) as temp:
        db=Path(temp)/"ledger.sqlite3"
        with closing(sqlite3.connect(store.path,timeout=15)) as src, closing(sqlite3.connect(db)) as dst:
            src.backup(dst)
            if dst.execute("PRAGMA integrity_check").fetchone()[0]!="ok": raise RuntimeError("backup integrity check failed")
        # Do not include .env, API keys or Telegram credentials.
        fd=os.open(target,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
        try:
            with os.fdopen(fd,"wb") as f, zipfile.ZipFile(f,"w",zipfile.ZIP_DEFLATED) as z:
                z.write(db,Path(store.path).name)
                z.writestr("README.txt","SQLite ledger and workspace. No .env or secrets. Restore offline only.\n")
        except BaseException:
            target.unlink(missing_ok=True);raise
    return target

def backups(store):
    folder=Path(store.path).resolve().parent/"backups"
    return sorted(folder.glob("genesis-*.zip"),reverse=True)[:20]

def candidate():
    head=git("rev-parse","HEAD")
    line=git("ls-remote",REMOTE,"refs/heads/main")
    if not line:raise RuntimeError("No published main branch")
    remote=line.split()[0]
    if not re.fullmatch("[0-9a-f]{40}",remote):raise RuntimeError("Invalid release identifier")
    return head,remote

def install(store,engine,expected,step):
    """Explicit human approval only; stage and test exact commit, never agent-selected code."""
    if not re.fullmatch("[0-9a-f]{40}",expected):raise ValueError("invalid release")
    if not os.environ.get("INVOCATION_ID"):raise RuntimeError("Run GENESIS as a systemd service first")
    svc=subprocess.run(["systemctl","show","genesis.service","-p","MainPID","-p","Restart"],capture_output=True,text=True,timeout=10)
    props=dict(line.split("=",1) for line in svc.stdout.splitlines() if "=" in line)
    if svc.returncode or props.get("MainPID")!=str(os.getpid()) or props.get("Restart") not in ("always","on-success"):
        raise RuntimeError("genesis.service must be the current process and Restart=always")
    step(10,"بررسی نسخه و تغییرات محلی")
    head,remote=candidate()
    if remote!=expected:raise RuntimeError("نسخه تغییر کرده؛ دوباره بررسی کنید")
    if head==remote:return False
    if git("status","--porcelain","--untracked-files=no"):raise RuntimeError("Tracked local modifications exist")
    # Fetch only the known repository; no user/model supplied URL or shell.
    git("fetch","--no-tags",REMOTE,"refs/heads/main")
    if git("rev-parse","FETCH_HEAD")!=expected:raise RuntimeError("Release changed during fetch")
    git("merge-base","--is-ancestor",head,expected)
    if git("ls-tree","--name-only",expected,".env","data"):
        raise RuntimeError("Release unexpectedly tracks private configuration or data")
    step(30,"دریافت نسخه انجام شد؛ توقف چرخه")
    store.control("pause")
    if not engine.lock.acquire(timeout=120):raise RuntimeError("Current cycle has not finished")
    try:
        step(45,"بکاپ و بررسی سلامت دیتابیس")
        backup(store)
        with tempfile.TemporaryDirectory(prefix="genesis-release-") as temp:
            stage=Path(temp)/"checkout"
            git("worktree","add","--detach",str(stage),expected)
            try:
                step(65,"اجرای تست‌های نسخه جدید")
                # Test in temporary checkout without API credentials or live ledger.
                env={"PATH":os.defpath,"HOME":temp,"PYTHONNOUSERSITE":"1","PYTHONDONTWRITEBYTECODE":"1","LANG":"C.UTF-8"}
                run=subprocess.run([sys.executable,"-m","unittest","discover","-v"],cwd=stage,env=env,capture_output=True,timeout=120)
                if run.returncode:raise RuntimeError("تست نسخه جدید ناموفق؛ نسخه فعلی حفظ شد")
                step(85,"تست موفق؛ نصب نسخه تأییدشده")
                if git("status","--porcelain","--untracked-files=no") or git("rev-parse","HEAD")!=head:raise RuntimeError("Local checkout changed")
                git("merge","--ff-only",expected)
            finally:
                try:git("worktree","remove","--force",str(stage))
                except Exception:pass
        step(95,"نصب انجام شد؛ سرویس در حال راه‌اندازی مجدد")
        return True
    finally:
        engine.lock.release()
