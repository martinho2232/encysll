#!/usr/bin/env python
# -*- coding: utf-8 -*-

import os
import time
import tkinter as tk
from tkinter.filedialog import askopenfilename
from Cryptodome.PublicKey import RSA
from Cryptodome.Cipher import PKCS1_OAEP
from Cryptodome.Hash import SHA3_512
import base64
import getpass

def decrypt(encrypted_blob, private_key, passphrase=None):
    """Descriptografa um bloco de dados"""
    try:
        key = RSA.import_key(private_key, passphrase=passphrase)
        cipher = PKCS1_OAEP.new(key, hashAlgo=SHA3_512)
        
        # Base64 decode dos dados
        encrypted_blob = base64.b64decode(encrypted_blob)
        
        # Descriptografa
        decrypted_message = cipher.decrypt(encrypted_blob)
        
        # Limpeza de memória
        del key, cipher
        
        return decrypted_message
        
    except ValueError as e:
        print(f"❌ Erro de descriptografia: {e}")
        return bytes('\n[ERRO] Falha na descriptografia\n', 'utf-8')
    except Exception as e:
        print(f"❌ Erro inesperado: {e}")
        return bytes('\n[ERRO] Erro inesperado na descriptografia\n', 'utf-8')

def decrypt_many(encrypted_log, private_key, passphrase=None):
    """Descriptografa múltiplas mensagens em um log"""
    if passphrase == '':
        passphrase = None
        
    delimiter = '---END---'
    
    if isinstance(encrypted_log, bytes):
        encrypted_log = encrypted_log.decode('utf-8')
    
    # Remove quebras de linha e marcadores ---START---
    encr_log_str2 = encrypted_log.replace('\n', '')
    encr_log_str3 = encr_log_str2.replace('---START---', '')
    
    # Divide pelos delimitadores
    encrypted_split = encr_log_str3.split(delimiter)
    
    # Filtra elementos vazios
    encrypted_messages = [k for k in encrypted_split if len(k) > 0]
    
    print(f"🔍 Encontradas {len(encrypted_messages)} mensagens para descriptografar...")
    
    # Descriptografa cada mensagem
    decrypted_messages = []
    for i, message in enumerate(encrypted_messages, 1):
        try:
            decrypted_msg = decrypt(bytes(message, 'utf-8'), private_key, passphrase).decode('utf-8')
            decrypted_messages.append(decrypted_msg)
            print(f"✅ Mensagem {i}/{len(encrypted_messages)} descriptografada")
        except Exception as e:
            print(f"❌ Erro na mensagem {i}: {e}")
            decrypted_messages.append(f"\n[ERRO] Mensagem {i} corrompida\n")
    
    decrypted_blob = '\n'.join(decrypted_messages)
    return decrypted_blob

def main():
    print("=== 🔓 Descriptografador de Logs ===\n")
    
    # Configuração do tkinter para file dialogs
    root = tk.Tk()
    root.withdraw()
    
    # Seleciona arquivo de log criptografado
    print("📁 Selecione o arquivo de log criptografado...")
    encrypted_log_filename = askopenfilename(
        title="SELECIONE SEU ARQUIVO DE LOG CRIPTOGRAFADO",
        filetypes=[("Arquivos de texto", "*.txt"), ("Todos os arquivos", "*.*")],
        multiple=False
    )
    
    if not encrypted_log_filename or encrypted_log_filename == "":
        print("❌ Nenhum arquivo selecionado. Saindo...")
        return
    
    # Seleciona arquivo de chave privada
    print("🔑 Selecione o arquivo de chave privada...")
    private_key_filename = askopenfilename(
        title="SELECIONE SUA CHAVE PRIVADA (*.pem)",
        filetypes=[("Arquivos PEM", "*.pem")],
        multiple=False
    )
    
    if not private_key_filename or private_key_filename == "":
        print("❌ Nenhuma chave privada selecionada. Saindo...")
        return
    
    try:
        # Lê o log criptografado
        with open(encrypted_log_filename, "rb") as f:
            encrypted_log_str = f.read()
        
        # Limpa console
        if os.name == 'nt':
            os.system('cls')
        else:
            os.system('clear')
        
        print("=== 🔓 Descriptografador de Logs ===\n")
        
        # Solicita senha
        passphrase = getpass.getpass(prompt='🔒 Digite a senha da sua chave privada:\n')
        
        # Lê a chave privada
        with open(private_key_filename, "rb") as f:
            private_key = f.read()
        
        print('⏳ Iniciando descriptografia...')
        
        # Descriptografa
        decrypted_log = decrypt_many(encrypted_log_str, private_key, passphrase)
        
        # Limpa a chave da memória
        del private_key
        
        # Salva log descriptografado
        base_name = ".".join(encrypted_log_filename.split(".")[:-1])
        new_filename = base_name + "_decrypted.txt"
        
        with open(new_filename, "w", encoding='utf-8') as f:
            f.write(decrypted_log)
        
        # Limpa o log da memória
        del decrypted_log
        
        print(f'\n🎉 Descriptografia concluída!')
        print(f'💾 Arquivo salvo como: {new_filename}')
        
    except Exception as e:
        print(f'❌ Erro durante a descriptografia: {e}')
        return
    
    # Opção de limpar console
    try:
        erase = input('\n🧹 Limpar o console? (s/n): ').lower()
        if erase == 's':
            if os.name == 'nt':
                os.system('cls')
            else:
                os.system('clear')
            print('✅ Console limpo')
            time.sleep(2)
    except:
        pass

if __name__ == '__main__':
    main()