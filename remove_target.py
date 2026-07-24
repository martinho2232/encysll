#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
remove_target.py — Remoção COMPLETA e AGRESSIVA do payload na VM (alvo)

Corrige casos em que:
  - psutil não está instalado
  - o processo não era encontrado (0 kills) e o .exe ficava "em uso"
  - o alvo continuava no dashboard

Uso na VM (mesmo usuário do alvo, idealmente CMD/PowerShell como Admin):
  python remove_target.py
  ou:  REMOVE_TARGET.bat
"""

from __future__ import print_function

import os
import re
import sys
import time
import shutil
import subprocess
import ctypes

# ---------------------------------------------------------------------------
# Paths / nomes (iguais ao start.py)
# ---------------------------------------------------------------------------
PROGRAMDATA = os.environ.get("ProgramData", r"C:\ProgramData")
PERSISTENCE_DIR = os.path.join(PROGRAMDATA, "WindowsServices")
PERSISTENCE_EXE = os.path.join(PERSISTENCE_DIR, "svchost.exe")
PERSISTENCE_EXE_B = os.path.join(PERSISTENCE_DIR, "svchost1.exe")

REG_NAMES = (
    "WindowsSystemService",
    "WindowsSystemServiceHost",
)

TASK_NAMES = (
    "WindowsSystemUpdate",
    "WindowsSystemHostUpdate",
)

LOCAL_STORAGE_PATH = r"C:\op"

# Nomes de imagem a matar SEM dó (payload de teste / build)
FORCE_KILL_IMAGENAMES = (
    "start.exe",
    "WindowsService.exe",
    "WindowsServices.exe",
    "svchost1.exe",
)


def _cf():
    return getattr(subprocess, "CREATE_NO_WINDOW", 0)


def log(msg):
    try:
        print(msg)
    except Exception:
        print(msg.encode("ascii", "replace").decode("ascii"))
    sys.stdout.flush()


def run(args, shell=False, timeout=60):
    try:
        return subprocess.run(
            args,
            shell=shell,
            capture_output=True,
            text=True,
            timeout=timeout,
            creationflags=_cf(),
        )
    except Exception as e:
        class R(object):
            returncode = -1
            stdout = ""
            stderr = str(e)
        return R()


def _norm(p):
    try:
        return os.path.normcase(os.path.abspath(p))
    except Exception:
        return (p or "").lower()


# ---------------------------------------------------------------------------
# Descobrir PIDs de várias formas
# ---------------------------------------------------------------------------
def pids_via_psutil():
    pids = set()
    try:
        import psutil
    except ImportError:
        return pids

    targets = {_norm(PERSISTENCE_EXE), _norm(PERSISTENCE_EXE_B)}
    me = os.getpid()
    for proc in psutil.process_iter(["pid", "name", "exe", "cmdline"]):
        try:
            pid = proc.info.get("pid")
            if not pid or pid == me:
                continue
            name = (proc.info.get("name") or "").lower()
            exe = proc.info.get("exe") or ""
            exe_n = _norm(exe) if exe else ""
            cmd = " ".join(proc.info.get("cmdline") or []).lower()

            if exe_n in targets:
                pids.add(pid)
                continue
            if exe_n and "windowsservices" in exe_n.replace("/", "\\"):
                pids.add(pid)
                continue
            if name in ("start.exe", "windowsservice.exe", "windowsservices.exe", "svchost1.exe"):
                pids.add(pid)
                continue
            # start.py em python
            if "python" in name and ("start.py" in cmd or "remove_target" not in cmd and "windowsservices" in cmd):
                if "start.py" in cmd:
                    pids.add(pid)
        except Exception:
            continue
    return pids


def pids_via_wmic():
    pids = set()
    queries = [
        'wmic process where "ExecutablePath like \'%WindowsServices%\'" get ProcessId /format:list',
        'wmic process where "Name=\'start.exe\'" get ProcessId /format:list',
        'wmic process where "Name=\'svchost1.exe\'" get ProcessId /format:list',
        'wmic process where "Name=\'WindowsService.exe\'" get ProcessId /format:list',
        'wmic process where "CommandLine like \'%start.py%\'" get ProcessId /format:list',
    ]
    for q in queries:
        r = run(q, shell=True)
        out = (r.stdout or "") + "\n" + (r.stderr or "")
        for m in re.finditer(r"ProcessId=(\d+)", out, re.I):
            try:
                pid = int(m.group(1))
                if pid > 0 and pid != os.getpid():
                    pids.add(pid)
            except Exception:
                pass
    return pids


def pids_via_powershell():
    pids = set()
    ps = r"""
$paths = @(
  "$env:ProgramData\WindowsServices\svchost.exe",
  "$env:ProgramData\WindowsServices\svchost1.exe"
)
Get-CimInstance Win32_Process | ForEach-Object {
  $exe = $_.ExecutablePath
  $name = $_.Name
  $cmd = $_.CommandLine
  $hit = $false
  if ($exe) {
    foreach ($p in $paths) { if ($exe -ieq $p) { $hit = $true } }
    if ($exe -match 'WindowsServices\\') { $hit = $true }
  }
  if ($name -match '^(start|svchost1|WindowsService|WindowsServices)\.exe$') { $hit = $true }
  if ($cmd -and $cmd -match 'start\.py') { $hit = $true }
  if ($hit) { Write-Output $_.ProcessId }
}
"""
    r = run(
        ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", ps],
        timeout=90,
    )
    for line in (r.stdout or "").splitlines():
        line = line.strip()
        if line.isdigit():
            pid = int(line)
            if pid != os.getpid():
                pids.add(pid)
    return pids


def pids_via_tasklist_path():
    """Último recurso: tasklist /v e tasklist com filtro de imagem."""
    pids = set()
    for img in FORCE_KILL_IMAGENAMES:
        r = run(["tasklist", "/FI", "IMAGENAME eq %s" % img, "/FO", "CSV", "/NH"])
        for line in (r.stdout or "").splitlines():
            # "name","pid","session","session#","mem"
            parts = [p.strip().strip('"') for p in line.split(",")]
            if len(parts) >= 2 and parts[1].isdigit():
                pids.add(int(parts[1]))
    return pids


def collect_all_pids():
    all_pids = set()
    for fn in (pids_via_psutil, pids_via_wmic, pids_via_powershell, pids_via_tasklist_path):
        try:
            found = fn()
            if found:
                log("  - %s: %s" % (fn.__name__, sorted(found)))
            all_pids |= found
        except Exception as e:
            log("  - %s falhou: %s" % (fn.__name__, e))
    return all_pids


def kill_pid(pid):
    # 1) taskkill
    r = run(["taskkill", "/F", "/T", "/PID", str(pid)])
    if r.returncode == 0:
        return True
    # 2) psutil
    try:
        import psutil
        p = psutil.Process(pid)
        p.kill()
        return True
    except Exception:
        pass
    # 3) ctypes TerminateProcess
    try:
        PROCESS_TERMINATE = 0x0001
        handle = ctypes.windll.kernel32.OpenProcess(PROCESS_TERMINATE, False, pid)
        if handle:
            ctypes.windll.kernel32.TerminateProcess(handle, 1)
            ctypes.windll.kernel32.CloseHandle(handle)
            return True
    except Exception:
        pass
    return False


def kill_payload_processes():
    log("[1/6] Encerrando processos do payload...")
    # Primeiro: kill por imagem conhecida (exceto svchost.exe do sistema)
    for img in FORCE_KILL_IMAGENAMES:
        r = run(["taskkill", "/F", "/T", "/IM", img])
        if r.returncode == 0:
            log("  - taskkill /IM %s OK" % img)

    pids = collect_all_pids()
    if not pids:
        log("  - Nenhum PID listado pelos scanners — tentando wmic path direto...")
        run(
            'wmic process where "ExecutablePath like \'%\\\\WindowsServices\\\\%\'" call terminate',
            shell=True,
        )

    killed = 0
    for pid in sorted(pids):
        ok = kill_pid(pid)
        log("  - PID %s -> %s" % (pid, "OK" if ok else "FALHA"))
        if ok:
            killed += 1

    time.sleep(1.5)
    # segunda varredura
    pids2 = collect_all_pids()
    for pid in sorted(pids2):
        if kill_pid(pid):
            killed += 1
            log("  - PID %s (2a) OK" % pid)
    time.sleep(1.0)
    log("  Total kills: %s" % killed)
    return killed


# ---------------------------------------------------------------------------
# Registro / tasks
# ---------------------------------------------------------------------------
def remove_registry():
    log("[2/6] Removendo registro HKCU\\Run...")
    for name in REG_NAMES:
        r = run([
            "reg", "delete",
            r"HKCU\Software\Microsoft\Windows\CurrentVersion\Run",
            "/v", name, "/f",
        ])
        if r.returncode == 0:
            log("  - Removido: %s" % name)
        else:
            log("  - Ausente: %s" % name)


def remove_tasks():
    log("[3/6] Removendo tarefas agendadas...")
    for tn in TASK_NAMES:
        r = run(["schtasks", "/Delete", "/TN", tn, "/F"])
        if r.returncode == 0:
            log("  - Removida: %s" % tn)
        else:
            log("  - Ausente: %s" % tn)


# ---------------------------------------------------------------------------
# Apagar arquivos em uso
# ---------------------------------------------------------------------------
def unlock_and_delete(path):
    """Tenta de tudo para apagar um arquivo (mesmo em uso)."""
    if not os.path.exists(path):
        return True

    run(["attrib", "-h", "-s", "-r", path])
    try:
        os.chmod(path, 0o777)
    except Exception:
        pass

    # takeown / icacls (admin ajuda)
    run(["takeown", "/f", path])
    run(["icacls", path, "/grant", "Administrators:F"])
    run(["icacls", path, "/grant", "%s:F" % os.environ.get("USERNAME", "Everyone")])

    try:
        os.remove(path)
        if not os.path.exists(path):
            return True
    except Exception:
        pass

    r = run('cmd /c del /f /q "%s"' % path, shell=True)
    if not os.path.exists(path):
        return True

    # Move + delete (às vezes libera)
    tmp = path + ".trash_%s" % int(time.time())
    try:
        os.rename(path, tmp)
        try:
            os.remove(tmp)
        except Exception:
            run('cmd /c del /f /q "%s"' % tmp, shell=True)
        if not os.path.exists(path):
            return True
    except Exception:
        pass

    # Agenda delete no reboot
    try:
        MOVEFILE_DELAY_UNTIL_REBOOT = 0x4
        ctypes.windll.kernel32.MoveFileExW(path, None, MOVEFILE_DELAY_UNTIL_REBOOT)
        log("  - Agendado delete no reboot: %s" % path)
    except Exception:
        pass

    return not os.path.exists(path)


def remove_persistence_files():
    log("[4/6] Removendo arquivos de persistência...")
    for f in (PERSISTENCE_EXE, PERSISTENCE_EXE_B):
        if os.path.exists(f):
            # matar quem segura o arquivo de novo
            kill_payload_processes()
            time.sleep(0.8)
            ok = unlock_and_delete(f)
            log("  - %s: %s" % (f, "APAGADO" if ok else "AINDA EXISTE (reboot pode limpar)"))
        else:
            log("  - Ausente: %s" % f)

    if os.path.isdir(PERSISTENCE_DIR):
        run(["attrib", "-h", "-s", "-r", PERSISTENCE_DIR])
        # apaga tudo dentro
        try:
            for root, dirs, files in os.walk(PERSISTENCE_DIR, topdown=False):
                for name in files:
                    unlock_and_delete(os.path.join(root, name))
                for name in dirs:
                    try:
                        os.rmdir(os.path.join(root, name))
                    except Exception:
                        pass
            try:
                os.rmdir(PERSISTENCE_DIR)
            except Exception:
                run('cmd /c rmdir /s /q "%s"' % PERSISTENCE_DIR, shell=True)
        except Exception as e:
            log("  - walk error: %s" % e)
            run('cmd /c rmdir /s /q "%s"' % PERSISTENCE_DIR, shell=True)

        if os.path.exists(PERSISTENCE_DIR):
            log("  - Pasta ainda existe: %s" % PERSISTENCE_DIR)
        else:
            log("  - Pasta removida: %s" % PERSISTENCE_DIR)
    else:
        log("  - Pasta ausente: %s" % PERSISTENCE_DIR)


def _rmtree_hard(path):
    if not os.path.exists(path):
        return True

    def _onerror(func, p, exc_info):
        try:
            run(["attrib", "-h", "-s", "-r", p])
            os.chmod(p, 0o777)
            func(p)
        except Exception:
            unlock_and_delete(p)

    try:
        shutil.rmtree(path, onerror=_onerror)
    except TypeError:
        # Python 3.12+ usa onexc
        def _onexc(func, p, exc):
            _onerror(func, p, None)
        try:
            shutil.rmtree(path, onexc=_onexc)
        except Exception:
            pass
    except Exception:
        pass

    if os.path.exists(path):
        run('cmd /c rmdir /s /q "%s"' % path, shell=True)
    return not os.path.exists(path)


def remove_logs():
    log("[5/6] Removendo C:\\op ...")
    if not os.path.exists(LOCAL_STORAGE_PATH):
        log("  - Ausente: %s" % LOCAL_STORAGE_PATH)
        return
    ok = _rmtree_hard(LOCAL_STORAGE_PATH)
    log("  - %s: %s" % (LOCAL_STORAGE_PATH, "REMOVIDO" if ok else "FALHA"))


def verify():
    log("[6/6] Verificação final...")
    pids = collect_all_pids()
    if pids:
        log("  ! Ainda há PIDs: %s — matando de novo..." % sorted(pids))
        for pid in pids:
            kill_pid(pid)
        time.sleep(1)
        pids = collect_all_pids()

    alive_file = os.path.exists(PERSISTENCE_EXE) or os.path.exists(PERSISTENCE_EXE_B)
    alive_proc = bool(pids)

    if not alive_proc and not alive_file:
        log("  OK: nenhum processo do payload e arquivos principais sumiram.")
        log("  → O alvo DEVE sumir do dashboard (reconecte F5 se necessário).")
        return True

    if alive_proc:
        log("  FALHA: processos ainda vivos: %s" % sorted(pids))
        log("  → Abra o Task Manager e finalize manualmente esses PIDs.")
    if alive_file:
        log("  FALHA: ainda existe %s" % PERSISTENCE_EXE)
        log("  → Feche tudo e rode como Administrador, ou reinicie a VM e rode de novo.")
    return False


def main():
    print("=" * 58)
    print("  REMOVE TARGET v2 — limpeza agressiva")
    print("=" * 58)
    print()

    if sys.platform != "win32":
        log("Somente Windows.")
        sys.exit(1)

    # Loop de limpeza (combate watchdog recriando)
    for i in range(1, 4):
        log("--- rodada %s/3 ---" % i)
        kill_payload_processes()
        remove_registry()
        remove_tasks()
        remove_persistence_files()
        remove_logs()
        time.sleep(1.2)

    ok = verify()

    print()
    print("=" * 58)
    if ok:
        print("  SUCESSO. Atualize o dashboard (F5). O alvo deve sumir.")
    else:
        print("  PARCIAL. Faça o seguinte na VM:")
        print("  1) Abra Task Manager → detalhes")
        print("  2) Procure processos com caminho contendo WindowsServices")
        print("  3) Finalizar tarefa → rode este script de novo")
        print("  4) Ideal: clique direito no .bat → Executar como administrador")
    print("=" * 58)

    try:
        input("\nPressione ENTER para fechar...")
    except EOFError:
        pass


if __name__ == "__main__":
    main()
