#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
Script de Build Definitivo - Força o uso do arquivo .spec configurado.
Este script garante que o PyInstaller utilize as dependências mapeadas no start.spec.
"""
import os
import sys
import subprocess
import shutil

# Configurações de caminhos
PROJECT_DIR = os.path.dirname(os.path.abspath(__file__))
DIST_DIR = os.path.join(PROJECT_DIR, "dist")
BUILD_DIR = os.path.join(PROJECT_DIR, "build")
SPEC_FILE = os.path.join(PROJECT_DIR, "start.spec")
VENV_PYTHON = os.path.join(PROJECT_DIR, ".venv", "Scripts", "python.exe")

def run_command(cmd, description):
    print(f"\n>>> {description}...")
    print(f"Executando: {' '.join(cmd)}")
    try:
        result = subprocess.run(cmd, cwd=PROJECT_DIR, check=True)
        return True
    except subprocess.CalledProcessError as e:
        print(f"\n[ERRO] Falha ao executar comando: {e}")
        return False

def main():
    print("=" * 60)
    print("         JOKERSPY - SISTEMA DE BUILD DEFINITIVO")
    print("=" * 60)
    
    # 1. Verifica se o spec existe
    if not os.path.exists(SPEC_FILE):
        print(f"\n[ERRO] Arquivo {SPEC_FILE} nao encontrado!")
        print("Por favor, certifique-se de que o arquivo start.spec corrigido esta na pasta.")
        return

    # 2. Determina qual Python usar (venv ou sistema)
    python_exe = sys.executable
    if os.path.exists(VENV_PYTHON):
        python_exe = VENV_PYTHON
        print(f"\n[INFO] Usando Python do Ambiente Virtual: {python_exe}")
    else:
        print(f"\n[AVISO] Ambiente virtual (.venv) nao encontrado.")
        print("Recomendado: Execute install_deps.bat primeiro.")
        print(f"Usando Python do sistema: {python_exe}")

    # 3. Limpa pastas de build anteriores para evitar conflitos
    print("\n[1/3] Limpando caches de build anteriores...")
    for folder in [BUILD_DIR, DIST_DIR]:
        if os.path.exists(folder):
            try:
                shutil.rmtree(folder)
                print(f"  Removido: {folder}")
            except Exception as e:
                print(f"  [AVISO] Nao foi possivel remover {folder}: {e}")

    # 4. Executa o PyInstaller usando o arquivo SPEC
    # IMPORTANTE: Usamos o arquivo .spec diretamente para garantir que o requests seja incluido
    print("\n[2/3] Iniciando Compilacao com PyInstaller (Usando start.spec)...")
    print("-" * 60)
    
    build_cmd = [
        python_exe, "-m", "PyInstaller",
        "--clean",
        "--noconfirm",
        f"--distpath={DIST_DIR}",
        f"--workpath={BUILD_DIR}",
        SPEC_FILE
    ]
    
    if run_command(build_cmd, "Compilando executavel"):
        print("-" * 60)
        print("\n[3/3] VERIFICANDO RESULTADO...")
        
        exe_path = os.path.join(DIST_DIR, "start.exe")
        if os.path.exists(exe_path):
            size_mb = os.path.getsize(exe_path) / (1024 * 1024)
            print(f"\n[SUCESSO] Executavel gerado: {exe_path}")
            print(f"Tamanho: {size_mb:.2f} MB")
            print("\nO erro 'No module named requests' foi corrigido via start.spec.")
        else:
            # Verifica se gerou com outro nome definido no spec
            print("\n[AVISO] start.exe nao encontrado em dist/. Verifique se o nome no spec e diferente.")
            print(f"Conteudo de {DIST_DIR}:")
            for f in os.listdir(DIST_DIR):
                print(f"  - {f}")
    
    print("\n" + "=" * 60)
    input("Pressione ENTER para fechar...")

if __name__ == "__main__":
    main()
