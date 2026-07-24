#!/usr/bin/env python
# -*- coding: utf-8 -*-
import os
import sys
import shutil
import win32api
import win32con
import win32event
import winerror
import psutil
import time
import subprocess
import winreg

def is_admin():
    """Verifica se está executando como administrador"""
    try:
        return os.getuid() == 0
    except AttributeError:
        import ctypes
        return ctypes.windll.shell32.IsUserAnAdmin()

def kill_processes():
    """Mata todos os processos do keylogger"""
    # Lista de nomes de processos para procurar
    target_names = ['python.exe', 'pythonw.exe', 'start.exe', 'logger_light.exe', 'service_installer.exe', 'py.exe', 'python3.13.exe', 'python3.exe']
    # Lista de strings para procurar na linha de comando
    target_cmds = ['start.py', 'logger_light.py', 'keylogger', 'service_installer.py', 'service_keylogger.py']
    
    killed = []
    
    print("⏳ Buscando processos para terminar...")
    
    # Debug: Salva lista de processos para análise se falhar
    try:
        with open("debug_processes.txt", "w", encoding="utf-8") as f:
            f.write("=== PROCESS LIST ===\n")
            for p in psutil.process_iter(['pid', 'name', 'cmdline', 'cwd']):
                try:
                    f.write(f"{p.info}\n")
                except:
                    pass
        print("   ℹ️  Log de processos salvo em 'debug_processes.txt'")
    except:
        pass

    # 1. Varredura avançada via psutil
    for proc in psutil.process_iter(['pid', 'name', 'cmdline', 'cwd']):
        try:
            # Pula o próprio processo de desinstalação
            if proc.pid == os.getpid():
                continue
                
            should_kill = False
            reason = ""
            
            # A. Verifica arquivos abertos em C:\op (Smoking Gun)
            try:
                for file in proc.open_files():
                    if file.path.lower().startswith(r'c:\op'):
                        should_kill = True
                        reason = f"Mantendo arquivo aberto em C:\\op: {file.path}"
                        break
            except (psutil.AccessDenied, psutil.NoSuchProcess):
                pass
            
            # B. Verifica diretório de trabalho (CWD)
            if not should_kill:
                try:
                    cwd = proc.cwd().lower() if proc.cwd() else ""
                    if r"c:\op" in cwd or "keylogger" in cwd:
                        should_kill = True
                        reason = f"Rodando do diretório: {cwd}"
                except (psutil.AccessDenied, psutil.NoSuchProcess):
                    pass

            # C. Verifica nome e linha de comando
            if not should_kill:
                proc_name = proc.info['name'].lower()
                
                # Verifica se é um processo Python (qualquer versão ou py.exe)
                is_python = 'python' in proc_name or proc_name == 'py.exe'
                
                if is_python:
                    if proc.info['cmdline']:
                        cmdline = ' '.join(proc.info['cmdline']).lower()
                        if any(x in cmdline for x in target_cmds):
                            should_kill = True
                            reason = f"Script Python suspeito: {cmdline}"
                elif proc_name in target_names:
                    # Executáveis compilados
                    should_kill = True
                    reason = f"Executável conhecido: {proc_name}"
            
            if should_kill:
                try:
                    print(f"   🔪 Matando processo suspeito: {proc.info['name']} (PID: {proc.info['pid']})")
                    print(f"      Motivo: {reason}")
                    proc.kill()
                    killed.append(f"{proc.info['name']} (PID: {proc.info['pid']})")
                except Exception as e:
                    print(f"   ⚠️ Falha ao matar {proc.info['name']}: {e}")
                    # Tenta força bruta se falhar
                    subprocess.run(f'taskkill /F /PID {proc.info["pid"]}', shell=True, capture_output=True)
                    
        except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
            continue

    # 2. Tentativa via taskkill (força bruta) para garantir
    print("⏳ Executando limpeza forçada via sistema...")
    for cmd in target_cmds:
        # Tenta matar qualquer python que tenha o script na linha de comando
        subprocess.run(f'taskkill /F /FI "IMAGENAME eq python.exe" /FI "WINDOWTITLE eq {cmd}*"', shell=True, capture_output=True)
        subprocess.run(f'taskkill /F /FI "IMAGENAME eq pythonw.exe" /FI "WINDOWTITLE eq {cmd}*"', shell=True, capture_output=True)
        subprocess.run(f'taskkill /F /FI "IMAGENAME eq py.exe" /FI "WINDOWTITLE eq {cmd}*"', shell=True, capture_output=True)
        subprocess.run(f'taskkill /F /FI "IMAGENAME eq python3.13.exe" /FI "WINDOWTITLE eq {cmd}*"', shell=True, capture_output=True)
    
    # Mata executáveis compilados conhecidos
    subprocess.run('taskkill /F /IM start.exe', shell=True, capture_output=True)
    subprocess.run('taskkill /F /IM logger_light.exe', shell=True, capture_output=True)
            
    return killed

def remove_from_startup():
    """Remove do registro do Windows"""
    print("⏳ Verificando registro do Windows...")
    
    # Lista de chaves para remover
    keys_to_check = [
        (winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Run"),
        (winreg.HKEY_LOCAL_MACHINE, r"Software\Microsoft\Windows\CurrentVersion\Run")
    ]
    
    values_to_remove = ['WindowsSystem', 'Start', 'Taskmgr', 'WindowsSystemService']
    
    removed_count = 0
    
    for hkey, key_path in keys_to_check:
        try:
            key = winreg.OpenKey(hkey, key_path, 0, winreg.KEY_ALL_ACCESS)
            
            for value_name in values_to_remove:
                try:
                    winreg.DeleteValue(key, value_name)
                    print(f"   ✅ Valor removido do registro: {value_name}")
                    removed_count += 1
                except FileNotFoundError:
                    pass
                except Exception as e:
                    print(f"   ⚠️ Erro ao remover {value_name}: {e}")
                    
            winreg.CloseKey(key)
        except Exception as e:
            # Pode falhar se não tiver permissão para HKLM ou a chave não existir
            pass
            
    return removed_count

def remove_windows_service():
    """Remove o serviço do Windows"""
    service_name = "WindowsSystemService"
    print(f"⏳ Verificando serviço '{service_name}'...")
    
    try:
        # Tenta parar o serviço
        subprocess.run(['sc', 'stop', service_name], capture_output=True, timeout=10)
        time.sleep(2)
        
        # Tenta remover via sc
        result = subprocess.run(['sc', 'delete', service_name], capture_output=True, text=True)
        
        if result.returncode == 0:
            print("   ✅ Serviço removido via SC")
            return True
        elif "1060" in result.stdout or "1060" in result.stderr: # Erro 1060 = serviço não existe
            print("   ℹ️ Serviço não encontrado (já removido?)")
            return True
        else:
            # Tenta via script python se existir
            service_installer_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "service_installer.py")
            if os.path.exists(service_installer_path):
                subprocess.run([sys.executable, service_installer_path, 'remove'], capture_output=True)
                print("   ✅ Tentativa de remoção via script executada")
                return True
                
    except Exception as e:
        print(f"   ❌ Erro ao manipular serviço: {e}")
    
    return False

def main():
    os.system('cls' if os.name == 'nt' else 'clear')
    print("=== 🗑️ PARAR KEYLOGGER E REMOVER PERSISTÊNCIA ===\n")
    print("ℹ️  Nota: Arquivos e logs NÃO serão excluídos, apenas os processos e serviços serão parados.\n")
    
    if not is_admin():
        print("⚠️  AVISO: Execute como Administrador para garantir a remoção completa!")
        print("   (Alguns serviços ou chaves de registro podem falhar sem admin)\n")
        input("Pressione Enter para continuar mesmo assim ou Ctrl+C para sair...")
    
    print("\n🚀 Iniciando limpeza de processos e persistência...\n")
    
    # 1. Mata processos
    kill_processes()
    time.sleep(1)
    
    # 2. Remove serviços
    remove_windows_service()
    
    # 3. Remove persistência
    remove_from_startup()
    
    print("\n" + "="*40)
    print("🎉 PROCESSO CONCLUÍDO!")
    print("="*40)
    print("O keylogger deve estar parado.")
    print("Os arquivos em C:\\op e na pasta atual foram PRESERVADOS.")
    
    time.sleep(2)

if __name__ == '__main__':
    try:
        main()
    except KeyboardInterrupt:
        print("\nCancelado pelo usuário.")
    except Exception as e:
        print(f"\nErro fatal: {e}")
        input("Pressione Enter para sair...")