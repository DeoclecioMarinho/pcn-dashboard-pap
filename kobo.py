"""Conector de LEITURA para a API v2 do KoboToolbox. Nunca grava/edita submissões."""
from __future__ import annotations
from urllib.parse import urlparse, urljoin
import requests


def fetch_submissions(base_url: str, asset_uid: str, token: str, *, limit: int=1000, max_pages: int=30) -> list[dict]:
    if not base_url.startswith('https://'):
        raise ValueError('O endereço do servidor Kobo deve começar por https://.')
    if not asset_uid or not token:
        raise ValueError('Faltam o UID do projeto ou o token API.')
    url = base_url.rstrip('/') + '/api/v2/assets/' + asset_uid.strip() + '/data/?format=json&limit=' + str(limit)
    allowed_host=urlparse(base_url).netloc
    submissions=[]
    for _ in range(max_pages):
        parsed=urlparse(url)
        if parsed.scheme!='https' or parsed.netloc!=allowed_host:
            raise RuntimeError('A API devolveu uma página fora do servidor autorizado.')
        response=requests.get(url,headers={'Authorization': 'Token '+token, 'Accept':'application/json'},timeout=35,allow_redirects=False)
        response.raise_for_status()
        payload=response.json()
        if not isinstance(payload, dict) or not isinstance(payload.get('results'),list):
            raise ValueError('Resposta da API Kobo inesperada.')
        submissions.extend(payload['results'])
        url=payload.get('next')
        if not url:
            return submissions
        url=urljoin(base_url.rstrip('/')+'/',url)
    raise RuntimeError('Limite de páginas da API atingido. Os dados não foram carregados parcialmente.')
