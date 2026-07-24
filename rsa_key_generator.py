#!/usr/bin/env python
# -*- coding: utf-8 -*-

import os
import sys
from Cryptodome.PublicKey import RSA
import getpass

full_path = os.path.dirname(os.path.realpath(sys.argv[0]))

def generate_keys():
    print("=== 🔑 Gerador de Chaves RSA ===\n")
    
    passphrase_1 = getpass.getpass(
        prompt='Digite a senha para sua chave privada (input será oculto):\n'
    )

    passphrase_2 = getpass.getpass(
        prompt='Confirme a senha (input será oculto):\n'
    )

    if passphrase_1 != passphrase_2:
        print("❌ Erro: As senhas não coincidem!")
        return False

    if not passphrase_1:
        print("⚠️  Aviso: Chave sem senha é menos segura!")
        confirm = input("Continuar mesmo assim? (s/n): ").lower()
        if confirm != 's':
            return False

    print('⏳ Gerando suas chaves RSA...')

    try:
        # Gera par de chaves RSA 4096-bit
        new_key = RSA.generate(4096)
        export_format = 'PEM'

        # Exporta chave privada (protegida por senha)
        private_key = new_key.export_key(
            pkcs=8,
            protection=f"scryptAndAES128-CBC",
            passphrase=passphrase_1 if passphrase_1 else None
        )

        # Exporta chave pública
        public_key = new_key.publickey().export_key(
            format=export_format
        )

        # Salva chave privada
        private_key_path = os.path.join(full_path, "private_key.pem")
        with open(private_key_path, "wb") as f:
            f.write(private_key)
        print(f"✅ Chave privada salva: {private_key_path}")

        # Salva chave pública
        public_key_path = os.path.join(full_path, "public_key.pem")
        with open(public_key_path, "wb") as f:
            f.write(public_key)
        print(f"✅ Chave pública salva: {public_key_path}")

        print('\n🎉 Chaves geradas com sucesso!')
        print('📝 Use a chave pública no start.py e guarde a privada com segurança!')
        
        return True

    except Exception as e:
        print(f'❌ Erro ao gerar chaves: {e}')
        return False

def main():
    try:
        success = generate_keys()
        if success:
            input("\n🎯 Pressione Enter para sair...")
        else:
            input("\n❌ Pressione Enter para tentar novamente...")
            
    except KeyboardInterrupt:
        print("\n\n⚠️  Operação cancelada pelo usuário")

if __name__ == '__main__':
    main()