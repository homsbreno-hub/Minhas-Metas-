"""Configuração privada no servidor. Executar pessoalmente; não enviar chave pelo chat."""
import argparse
import getpass
import json
from pathlib import Path

if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--model',required=True);args=parser.parse_args()
    key=getpass.getpass('Chave do projeto pessoal da OpenAI (entrada oculta): ').strip()
    if len(key)<20 or any(c.isspace() for c in key):raise SystemExit('A chave não foi reconhecida. Nada foi gravado.')
    if not args.model or len(args.model)>100:raise SystemExit('Informe o modelo escolhido.')
    file=Path(__file__).resolve().parent/'data/openai-private.json'
    if file.exists():raise SystemExit('Já existe uma configuração de IA. Nenhuma chave foi substituída.')
    file.write_text(json.dumps({'key':key,'model':args.model}));file.chmod(0o600)
    print('Configuração privada salva. Recarregue o site na aba Web e teste uma foto sintética antes de usar comandas reais.')
