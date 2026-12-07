"""PCN · Portal público de seguimento das compensações. Ligação direta ao Kobo.
Acesso exclusivo às fontes Kobo configuradas nas Secrets; não grava em servidor.
"""
from __future__ import annotations

# ===== KOBO API =====
"""Consulta direta, paginada e autenticada à API v2 do KoboToolbox.
Nunca persistir token ou dados pessoais no repositório.
"""
from urllib.parse import urljoin, urlparse
import pandas as pd
import requests
import csv
import io
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

FORMULARIOS = {
    "par": ("Atualização do PAR", "aoVP6hNo7AVnZHfn4wfRXi"),
    "pagamentos_anteriores": ("Registo de Pagamentos — Lote I", "aT8W7Hx5DMt89PLPv5Tjqp"),
    "pagamentos_recentes": ("Pagamentos — formulário recente", "agy224ftGKYtHtwxx6VMUe"),
    "reclamacoes": ("Registo de reclamações", "aZY9JySfeYVp6t8GuwKrok"),
    "tratamentos": ("Seguimento e tratamento de reclamações", "aR6oJHJxqMy4wTBL58Jb9f"),
}

class KoboError(RuntimeError):
    pass


def _session(token: str) -> requests.Session:
    s = requests.Session()
    s.headers.update({"Authorization": "Token " + token, "Accept": "application/json"})
    retry = Retry(total=3, backoff_factor=0.7, status_forcelist=[429, 500, 502, 503, 504],
                  allowed_methods=frozenset(["GET"]))
    s.mount("https://", HTTPAdapter(max_retries=retry))
    return s


def ler_submissoes(session: requests.Session, base: str, uid: str, max_paginas: int = 1000) -> list[dict]:
    raiz = base.rstrip("/")
    if urlparse(raiz).scheme != "https" or not urlparse(raiz).hostname:
        raise KoboError("KOBO_BASE_URL tem de ser um endereço HTTPS válido.")
    host = urlparse(raiz).hostname
    url = f"{raiz}/api/v2/assets/{uid}/data/"
    resultados: list[dict] = []
    visitados = set()
    for _ in range(max_paginas):
        if url in visitados:
            raise KoboError("Paginação circular detetada no Kobo.")
        visitados.add(url)
        response = session.get(url, params={"format": "json", "limit": 1000} if len(visitados) == 1 else None,
                               timeout=(10, 75), allow_redirects=False)
        if response.status_code in (301, 302, 303, 307, 308):
            raise KoboError("O servidor devolveu um redirecionamento inesperado.")
        if response.status_code == 401:
            raise KoboError("Token Kobo inválido ou expirado (401).")
        if response.status_code == 403:
            raise KoboError("Sem autorização para ler este formulário (403).")
        if response.status_code == 404:
            raise KoboError("Formulário inexistente neste servidor ou UID incorreto (404).")
        try:
            response.raise_for_status()
        except requests.RequestException as exc:
            raise KoboError(f"Erro HTTP {response.status_code} na consulta Kobo.") from exc
        try:
            payload = response.json()
        except ValueError as exc:
            raise KoboError("O Kobo devolveu uma resposta não JSON.") from exc
        if isinstance(payload, list):
            resultados.extend(x for x in payload if isinstance(x, dict))
            return resultados
        if not isinstance(payload, dict) or not isinstance(payload.get("results"), list):
            raise KoboError("Formato da resposta Kobo inesperado.")
        resultados.extend(x for x in payload["results"] if isinstance(x, dict))
        nxt = payload.get("next")
        if not nxt:
            return resultados
        url = urljoin(raiz + "/", str(nxt))
        p = urlparse(url)
        if p.scheme != "https" or p.hostname != host or not p.path.startswith("/api/v2/assets/"):
            raise KoboError("Paginação fora do domínio Kobo autorizado bloqueada.")
    raise KoboError("Limite de paginação atingido. Rever volume de dados e configuração.")


def carregar(base: str, token: str) -> tuple[dict[str, list[dict]], list[dict]]:
    """Não lança erro global por uma fonte indisponível; reporta erros por formulário."""
    s = _session(token)
    fontes: dict[str, list[dict]] = {}
    estados: list[dict] = []
    try:
        for chave, (rotulo, uid) in FORMULARIOS.items():
            try:
                registos = ler_submissoes(s, base, uid)
                fontes[chave] = registos
                estados.append({"Fonte": rotulo, "UID": uid, "Estado": "Ligado", "Submissões": len(registos), "Detalhe": ""})
            except (KoboError, requests.RequestException) as exc:
                fontes[chave] = []
                estados.append({"Fonte": rotulo, "UID": uid, "Estado": "Erro", "Submissões": None, "Detalhe": str(exc)})
    finally:
        s.close()
    return fontes, estados


def ler_csv_media(base: str, token: str, uid: str,
                   nome_alvo: str = "lista_pagamentos_vaga2.csv") -> tuple[list[dict], str]:
    """Lê o CSV de referência da 2.ª vaga na secção Media do Kobo.
    O ficheiro é descarregado apenas de um URL HTTPS do mesmo servidor Kobo.
    Uma falha aqui não deve impedir o acesso às submissões.
    """
    raiz=base.rstrip("/")
    host=urlparse(raiz).hostname
    if urlparse(raiz).scheme != "https" or not host:
        raise KoboError("Servidor Kobo inválido")
    sess=_session(token)
    try:
        url=f"{raiz}/api/v2/assets/{uid}/files/"
        visitados=set(); ficheiros=[]
        for _ in range(100):
            if url in visitados: raise KoboError("Paginação circular na media")
            visitados.add(url)
            resp=sess.get(url,timeout=(10,40),allow_redirects=False)
            resp.raise_for_status()
            obj=resp.json()
            if isinstance(obj,dict):
                ficheiros += obj.get("results",[])
                seguinte=obj.get("next")
                if not seguinte: break
                url=urljoin(raiz+"/",str(seguinte))
                uri=urlparse(url)
                if uri.scheme!="https" or uri.hostname!=host or not uri.path.startswith(f"/api/v2/assets/{uid}/files/"):
                    raise KoboError("Página de media fora do servidor autorizado")
            elif isinstance(obj,list): ficheiros += obj; break
            else: raise KoboError("Resposta inesperada de ficheiros media")
        encontrados=[]
        for f in ficheiros:
            fn=str((f.get("metadata") or {}).get("filename", ""))
            if fn.lower()==nome_alvo.lower(): encontrados.append(f)
        if not encontrados: return [],"Ficheiro não encontrado em Media: "+nome_alvo
        # A API pode devolver várias revisões. Preferir a mais recente.
        ficheiro=encontrados[-1]
        url=ficheiro.get("content", "")
        uri=urlparse(str(url))
        if uri.scheme!="https" or uri.hostname!=host or not uri.path.startswith(f"/api/v2/assets/{uid}/files/"):
            raise KoboError("Endereço de media não autorizado")
        response=sess.get(url,timeout=(10,60),allow_redirects=False,stream=True)
        response.raise_for_status()
        buffer=bytearray()
        for bloco in response.iter_content(chunk_size=65536):
            buffer.extend(bloco)
            if len(buffer)>10_000_000: raise KoboError("Lista media excede o limite de 10 MB")
        texto=bytes(buffer).decode("utf-8-sig")
        itens=list(csv.DictReader(io.StringIO(texto)))
        if not itens or not {"codigo_recibo","total_previsto_fcfa"}.issubset(itens[0]):
            raise KoboError("CSV de pagamentos com colunas inesperadas")
        return itens, "Ligado ("+str(len(itens))+" referências)"
    except (requests.RequestException,UnicodeError,csv.Error) as exc:
        raise KoboError("Não foi possível carregar o CSV dos recibos da Media") from exc
    finally:
        sess.close()

# ===== IDENTIDADES, BENS, PAGAMENTOS, RECLAMACOES =====
"""Reconciliação conservadora PCN: identidade, bens, pagamentos e reclamações.

Somente evidência forte agrega identidades; o motor NÃO considera nome igual
suficiente, nem deduz vaga a partir do título do formulário antigo.
"""
from collections import defaultdict
from datetime import datetime
from difflib import SequenceMatcher
from hashlib import sha256
import re
import unicodedata


def norm(value) -> str:
    if value is None: return ""
    s = unicodedata.normalize("NFKD", str(value))
    s = "".join(c for c in s if not unicodedata.combining(c)).lower()
    s = re.sub(r"[^a-z0-9]+", "_", s)
    return s.strip("_")


def txt(value) -> str:
    if isinstance(value, (list, dict)): return ""
    return "" if value is None else str(value).strip()


def documento(value) -> str:
    return re.sub(r"[^A-Z0-9]", "", txt(value).upper())


def nome(value) -> str:
    return " ".join(norm(value).split("_"))


def telefone(value) -> str:
    digits = re.sub(r"\D", "", txt(value))
    if len(digits) == 12 and digits.startswith("245"): digits = digits[3:]
    return digits if len(digits) >= 7 else ""


def dinheiro(value) -> float | None:
    if value is None or str(value).strip() == "": return None
    if isinstance(value, (int, float)) and not isinstance(value, bool): return float(value)
    v = txt(value).replace("FCFA", "").replace("XOF", "").replace(" ", "").replace("\u00a0", "")
    if "," in v and "." in v:
        v = v.replace(".", "").replace(",", ".") if v.rfind(",") > v.rfind(".") else v.replace(",", "")
    elif "," in v:
        v = v.replace(",", ".") if len(v.split(",")[-1]) <= 2 else v.replace(",", "")
    elif "." in v and len(v.split(".")[-1]) == 3:
        v = v.replace(".", "")
    try: return float(v)
    except ValueError: return None


def folhas(reg: dict, prefix: str = "") -> dict:
    out = {}
    for k, v in reg.items():
        key = (prefix + "/" if prefix else "") + str(k)
        if isinstance(v, dict): out.update(folhas(v, key))
        elif not isinstance(v, list): out[key] = v
    return out


def procurar(reg: dict, *aliases, default=""):
    flat = folhas(reg)
    targets = [norm(a) for a in aliases]
    items = [(norm(k),v) for k,v in flat.items()]
    for target in targets:
        for key, value in items:
            if key == target and txt(value): return value
    for target in targets:
        for key, value in items:
            if key.endswith("_" + target) and txt(value): return value
    return default


def referencia(rec: dict, fonte: str, i: int) -> str:
    v = procurar(rec, "_uuid", "_id")
    return f"{fonte}:{v}" if txt(v) else f"{fonte}:sem_id:{i}"


def observacao(rec: dict, fonte: str, i: int) -> dict:
    if fonte == "par":
        name = procurar(rec, "Nome completo do PAP", "nome_pap", "Lista PAP de localidade", "nome")
        doc = procurar(rec, "Numero do documento", "n_doc", "ndoc")
        phone = procurar(rec, "Telefone", "contato_pap", "contacto", "contacto_pap")
        pap = procurar(rec, "idpap", "id_pap", "codigo_pap", "Lista PAP de *${localidade}*", "Selecione o PAP ")
        # A opção "novo_..." identifica a operação de criação, não uma identidade.
        if norm(pap).startswith("novo_"): pap = ""
    else:
        name = procurar(rec, "nomePAP", "nome_pap", "nome", "Nome completo do PAP")
        doc = procurar(rec, "ndoc", "n_doc", "referencia_id", "Numero do documento")
        phone = procurar(rec, "Contatoto", "contacto", "contato", "telefone")
        pap = procurar(rec, "idpap", "id_pap", "codigo_pap", "id")
    return {
        "ref": referencia(rec, fonte, i), "fonte": fonte, "raw": rec,
        "nome": txt(name), "nome_norm": nome(name), "documento": documento(doc),
        "telefone": telefone(phone), "codigo_pap": txt(pap),
        "regiao": txt(procurar(rec, "regiao", "Região")),
        "sector": txt(procurar(rec, "sector", "Sector", "setor")),
        "localidade": txt(procurar(rec, "localidade", "Selecione a localidade", "novalocalidade")),
        "data": txt(procurar(rec, "data_pagamento", "data_de_pagamento", "Data do pagamento", "data_efetiva_pagamento", "_submission_time", "end", "start")),
    }


def _igual_nome(a: dict, b: dict) -> bool:
    n1, n2 = a["nome_norm"], b["nome_norm"]
    return bool(n1 and n2 and (n1 == n2 or SequenceMatcher(None, n1, n2).ratio() >= .88))


def _conflito(a: dict, b: dict) -> bool:
    if a["documento"] and b["documento"] and a["documento"] != b["documento"]: return True
    if a["nome_norm"] and b["nome_norm"] and SequenceMatcher(None, a["nome_norm"], b["nome_norm"]).ratio() < .57: return True
    return False


def _evidencia_forte(a: dict, b: dict) -> str:
    if _conflito(a,b): return ""
    if a["documento"] and a["documento"] == b["documento"]: return "Documento igual"
    if a["codigo_pap"] and a["codigo_pap"] == b["codigo_pap"] and _igual_nome(a,b): return "Código PAP e nome"
    if a["telefone"] and a["telefone"] == b["telefone"] and _igual_nome(a,b): return "Telefone e nome"
    return ""


def repeticoes(obj, caminho=""):
    """Recolhe repeat groups, sem transformar listas de anexos em bens."""
    if isinstance(obj, dict):
        for k,v in obj.items():
            path = f"{caminho}/{k}" if caminho else k
            if isinstance(v, list) and v and all(isinstance(z, dict) for z in v):
                if any(x in norm(path) for x in ("bens_afetados", "bens_impactados", "inventario")):
                    for item in v: yield path, item
            elif isinstance(v, dict): yield from repeticoes(v, path)


def bens_de(obs: dict) -> list[dict]:
    if obs["fonte"] != "par": return []
    out=[]
    for path, item in repeticoes(obs["raw"]):
        out.append({"PAP": "", "Tipo": txt(procurar(item,"Tipos de bens impactados", "tipos_de_bens_impactados", "tipo_bem")),
                    "Especificação": txt(procurar(item,"Especificar", "especificar", "descricao")),
                    "Quantidade": procurar(item,"Quantidade", "quantidade", default=""),
                    "Área (m²)": procurar(item,"Superficie em m²", "superficie_em_m", "area", default=""),
                    "Observação": txt(procurar(item,"Observação", "observacao")), "Origem":obs["ref"]})
    return out


def pagamentos_de(obs: dict) -> dict | None:
    if not obs["fonte"].startswith("pagamentos_"): return None
    valor = dinheiro(procurar(obs["raw"],"Montante_pago", "montante_pago", "valor_pago", "valor_pagamento", "montante"))
    # A declaração operacional é que um pagamento registado com montante positivo está liquidado.
    return {"PAP": "", "Referência": obs["ref"], "Data": obs["data"],
            "Montante (FCFA)": valor, "Liquidação": "Liquidado" if valor is not None and valor > 0 else "Montante a verificar",
            "Fonte": "Pagamento histórico" if obs["fonte"] == "pagamentos_anteriores" else "Pagamento recente",
            "Data do registo": txt(procurar(obs["raw"], "_submission_time", "end")),
            "Data efetiva declarada": txt(procurar(obs["raw"], "data_pagamento", "data_de_pagamento", "Data do pagamento", "data_efetiva_pagamento")),
            "Vaga": (txt(procurar(obs["raw"],"vaga_pagamento", "vaga", "onda_pagamento", "fase_pagamento")) or "Por identificar"),
            "Bens/Componentes": txt(procurar(obs["raw"],"Tipos_de_ativos_compensados", "tipos_de_ativos", "tipo_de_compensacao")),
            "Meio": txt(procurar(obs["raw"],"Forma_de_pagamento", "forma_de_pagamento")),
            "Código recibo": txt(procurar(obs["raw"],"codigo_recibo", "numero_recibo", "referencia_recibo")),
            "Código PAP pagamento": txt(procurar(obs["raw"], "idpap", "id_pap", "codigo_pap")),
            "Recibo": txt(procurar(obs["raw"],"foto_recibo", "numero_recibo", "referencia_recibo"))}


def _id_reclamacao(rec:dict) -> str:
    return txt(procurar(rec, "id_reclamacao", "ID_Reclama_o_id_reclamacao", "numero_recla"))


# Tabelas públicas de motivos/soluções: não expor textos livres com dados pessoais.
MOTIVOS_SOCIAIS = {
    'compensacao':'Compensação', 'reassentamento':'Reassentamento',
    'conflitos':'Conflitos comunitários', 'trabalho':'Relações de trabalho',
    'compensacao_valor_falta':'Compensação — valor em falta ou divergente',
    'compensacao_bens_nao_reg':'Compensação — bens não registados',
    'alteracao_nome_pap':'Correção do nome do PAP',
    'outros':'Outros assuntos sociais', 'vbg':'Reservada',
}
MOTIVOS_AMBIENTAIS = {
    'poluicao_agua':'Poluição da água', 'poluicao_ar':'Poluição do ar',
    'ruido':'Ruído', 'terras_arvores':'Terrenos e árvores afetados',
    'infraestruturas_afetadas':'Infraestruturas afetadas',
    'perturbacoes_obras':'Perturbações das obras',
    'seguranca_rodoviaria':'Segurança rodoviária e acidentes',
    'residuos':'Resíduos ou derrames', 'fauna_flora':'Impacto na fauna e flora',
    'outros':'Outros assuntos ambientais',
}
ACOES_PUBLICAS = {
    'contacto_reclamante':'Contacto ao reclamante','visita_campo':'Visita de campo',
    'reuniao_comunidade':'Reunião comunitária','correcao_obra':'Correção da obra',
    'ajuste_compensacao':'Ajuste de compensação','atualizacao_registo':'Atualização do registo',
    'encaminhamento':'Encaminhamento','outro':'Outra medida',
}
REMEDIACOES_PUBLICAS = {
    'valor_pago':'Pagamento','bem_substituido':'Substituição de bem',
    'correcao_infraestrutura':'Correção de infraestrutura','limpeza':'Limpeza',
    'mitigacao_ruido_poeira':'Mitigação de ruído/poeira',
    'sinalizacao_seguranca':'Sinalização de segurança', 'outro':'Outra remediação',
}
RESULTADOS_PUBLICOS = {
    'resolvida':'Resolvida','parcialmente_resolvida':'Parcialmente resolvida',
    'nao_procedente':'Não procedente','encaminhada':'Encaminhada',
    'em_execucao':'Em execução','em_analise':'Em análise',
    'recebida':'Recebida','arquivada':'Arquivada',
}
def _termos_multiplos(value, mapping):
    raw=txt(value).replace(',', ' ')
    return ', '.join(dict.fromkeys(mapping.get(norm(z), 'Outra medida') for z in raw.split() if z)) or 'Não especificada'

def classificar_motivo(rec):
    categoria=norm(procurar(rec,'categoria_principal'))
    sub_social=norm(procurar(rec,'social_tipo'))
    sub_ambiental=norm(procurar(rec,'ambiental_tipo'))
    if 'social' in categoria and sub_social:
        return MOTIVOS_SOCIAIS.get(sub_social,'Outros assuntos sociais'), 'Social'
    if 'ambiental' in categoria and sub_ambiental:
        return MOTIVOS_AMBIENTAIS.get(sub_ambiental,'Outros assuntos ambientais'), 'Ambiental'
    if sub_social:return MOTIVOS_SOCIAIS.get(sub_social,'Outros assuntos sociais'), 'Social'
    if sub_ambiental:return MOTIVOS_AMBIENTAIS.get(sub_ambiental,'Outros assuntos ambientais'), 'Ambiental'
    if 'social' in categoria:return 'Assunto social não especificado','Social'
    if 'ambiental' in categoria:return 'Assunto ambiental não especificado','Ambiental'
    return 'Outro assunto / por classificar','Outro'

def resultado_publico(trat):
    # 'resultado' descreve a decisão; 'estado' acompanha o circuito e pode divergir.
    outcome=norm(procurar(trat,'resultado'))
    andamento=norm(procurar(trat,'estado'))
    if outcome and outcome in RESULTADOS_PUBLICOS:
        return RESULTADOS_PUBLICOS[outcome]
    return RESULTADOS_PUBLICOS.get(andamento,'Em tratamento' if andamento else 'Com seguimento')

def data_publica(value):
    # Valores Excel e ISO do Kobo; preserva sem inventar datas.
    try:
        day=interpretar_data(value)
        return day.isoformat() if day else ''
    except (NameError,ValueError):
        return txt(value)[:10]

def consolidar(fontes: dict[str, list[dict]]) -> dict:
    obs=[]; documentos_duplicados=[]; raw_vistos=set(); ignorados=0
    for fonte in ("par", "pagamentos_anteriores", "pagamentos_recentes"):
        for i, rec in enumerate(fontes.get(fonte, [])):
            if not isinstance(rec, dict): continue
            o=observacao(rec,fonte,i)
            if o["ref"] in raw_vistos:
                documentos_duplicados.append({"Fonte": fonte, "Referência": o["ref"], "Motivo":"Mesmo ID de submissão repetido na origem"})
                continue
            raw_vistos.add(o["ref"])
            if not any(o[k] for k in ("nome", "documento", "telefone", "codigo_pap")):
                o["sem_identidade"]=True; ignorados+=1
            obs.append(o)
    n=len(obs); parent=list(range(n))
    def root(i):
        while parent[i] != i:
            parent[i]=parent[parent[i]]; i=parent[i]
        return i
    membros_por_raiz={i:[i] for i in range(n)}
    def unir(a,b):
        r1,r2=root(a),root(b)
        if r1==r2: return
        # Uma cadeia de ligações não pode juntar documentos contraditórios.
        left=membros_por_raiz[r1]; right=membros_por_raiz[r2]
        if any(_conflito(obs[x],obs[y]) for x in left for y in right): return
        if len(left)<len(right): r1,r2=r2,r1; left,right=right,left
        parent[r2]=r1
        membros_por_raiz[r1]=left+right
        del membros_por_raiz[r2]
    indices=defaultdict(list)
    for i,o in enumerate(obs):
        if o.get("sem_identidade"): continue
        for k in ("documento","codigo_pap","telefone"):
            if o[k]: indices[(k,o[k])].append(i)
    for (k,_), ids in indices.items():
        for i in range(len(ids)):
            for j in range(i+1,len(ids)):
                if _evidencia_forte(obs[ids[i]],obs[ids[j]]): unir(ids[i],ids[j])
    grupos=defaultdict(list)
    for i,o in enumerate(obs): grupos[root(i)].append(i)
    pessoas=[]; mapa={}; bens=[]; pagamentos=[]; pendentes=[]
    for ids in grupos.values():
        grupo=[obs[i] for i in ids]
        prior=sorted(grupo,key=lambda o:(o["fonte"]!="par", not bool(o["documento"]), not bool(o["nome"])))
        first=prior[0]
        docs=sorted(set(o["documento"] for o in grupo if o["documento"]))
        chaves_nominais=sorted((o["nome_norm"],o["telefone"]) for o in grupo if o["nome_norm"] and o["telefone"])
        codigos=sorted((o["codigo_pap"],o["nome_norm"]) for o in grupo if o["codigo_pap"] and o["nome_norm"])
        if docs: chave="DOC:"+docs[0]
        elif codigos: chave="COD:"+"|".join(codigos[0])
        elif chaves_nominais: chave="TEL:"+"|".join(chaves_nominais[0])
        else: chave="REF:"+sorted(o["ref"] for o in grupo)[0]
        codigo="PAP-"+sha256(chave.encode()).hexdigest()[:10].upper()
        pessoa={"ID":codigo,"Nome":next((o["nome"] for o in prior if o["nome"]),"(sem nome)"),
                "Documento":next((o["documento"] for o in prior if o["documento"]),""),
                "Telefone":next((o["telefone"] for o in prior if o["telefone"]),""),
                "Código PAP":next((o["codigo_pap"] for o in prior if o["codigo_pap"]),""),
                "Região":next((o["regiao"] for o in prior if o["regiao"]),""),
                "Sector":next((o["sector"] for o in prior if o["sector"]),""),
                "Localidade":next((o["localidade"] for o in prior if o["localidade"]),""),
                "PAR": "Atualizado" if any(o["fonte"]=="par" for o in grupo) else "Sem atualização PAR",
                "Registos fonte": len(grupo), "Observações": [o["ref"] for o in grupo]}
        pessoas.append(pessoa)
        for i in ids:
            o=obs[i]; mapa[o["ref"]]=codigo
            for row in bens_de(o): row["PAP"]=codigo; bens.append(row)
            p=pagamentos_de(o)
            if p: p["PAP"]=codigo if not o.get("sem_identidade") else "Por conciliar"; pagamentos.append(p)
        if first.get("sem_identidade"):
            pendentes.append({"Tipo":"Identidade ausente","Referência":first["ref"],"Detalhe":"Não foi possível identificar PAP nesta submissão"})
    # As reclamações não são presumidas reclamações do PAP só pelo nome do reclamante.
    complaints=[]; trat=[]
    for i, r in enumerate(fontes.get('reclamacoes',[])):
        if not isinstance(r,dict):continue
        category=txt(procurar(r,'categoria_principal'))
        sub=txt(procurar(r,'social_tipo'))+' '+txt(procurar(r,'ambiental_tipo'))
        detalhe=txt(procurar(r,'descricao_livre'))
        confid=norm(procurar(r,'confidencial')) in ('sim','yes','true','1')
        privacy=confid or any(s in norm(category+' '+sub+' '+detalhe) for s in
            ('vbg','violencia_baseada_no_genero','violencia_sexual','abuso_sexual','exploracao_sexual','assedio_sexual'))
        motivo,grupo=classificar_motivo(r)
        complaints.append({'ID reclamação':_id_reclamacao(r),
             'Data':data_publica(procurar(r,'data_registo','_submission_time')),
             'Região':txt(procurar(r,'regiao')),'Sector':txt(procurar(r,'sector')),
             'Localidade':'' if privacy else txt(procurar(r,'localidade')),
             'Tema': 'Reservada' if privacy else grupo,
             'Motivo': 'Reservada' if privacy else motivo,
             'Situação':'Registada',
             'Prioridade':'Reservada' if privacy else txt(procurar(r,'prioridade_nivel')),
             'Privacidade':'Reservada' if privacy else 'Normal',
             'Tipo de reclamante':'Reservado' if privacy else txt(procurar(r,'relacionamento')),
             'Relacionado com o projeto':txt(procurar(r,'relacionada_projeto')),
             'Ação realizada':'Sem seguimento registado',
             'Remediação':'Não indicada','Valor de remediação (FCFA)':None,
             'SLA cumprido':'Por verificar','N.º tratamentos':0,
             'Referência':referencia(r,'reclamacoes',i)})
    for i,r in enumerate(fontes.get('tratamentos',[])):
        if not isinstance(r,dict):continue
        trat.append({'ID reclamação':_id_reclamacao(r),
            'Situação':resultado_publico(r),
            'Estado processual':txt(procurar(r,'estado')),
            'Resultado declarado':txt(procurar(r,'resultado')),
            'Data':data_publica(procurar(r,'data_resolucao','_submission_time')),
            'Ação realizada':_termos_multiplos(procurar(r,'acoes_tomadas'),ACOES_PUBLICAS),
            'Remediação':_termos_multiplos(procurar(r,'remediacao'),REMEDIACOES_PUBLICAS),
            'Valor de remediação (FCFA)':dinheiro(procurar(r,'valor_pago')),
            'SLA cumprido':txt(procurar(r,'sla_cumprido')),
            'Referência':referencia(r,'tratamentos',i)})
    por_recl=defaultdict(list)
    for t in trat:
        if t['ID reclamação']:por_recl[t['ID reclamação']].append(t)
    for c in complaints:
        matches=por_recl.get(c['ID reclamação'],[])
        if matches:
            # Preferir a última resolução com resultado definido, não 'recebida' por defeito.
            ult=matches[-1]
            c['Situação']=ult['Situação'] or 'Com seguimento'
            c['Ação realizada']=ult['Ação realizada']
            c['Remediação']=ult['Remediação']
            c['Valor de remediação (FCFA)']=ult['Valor de remediação (FCFA)']
            c['SLA cumprido']=ult['SLA cumprido'] or 'Por verificar'
            c['Data do tratamento']=ult['Data']
            c['N.º tratamentos']=len(matches)
        else:c['N.º tratamentos']=0
    potenciais=[]; byname=defaultdict(list)
    for p in pessoas:
        if p["Nome"] != "(sem nome)": byname[nome(p["Nome"])].append(p)
    for _,lista in byname.items():
        if len(lista)>1:
            for a_i in range(len(lista)):
                for b_i in range(a_i+1,len(lista)):
                    a,b=lista[a_i],lista[b_i]
                    if len(potenciais)>=500:break
                    potenciais.append({"PAP A":a["ID"],"PAP B":b["ID"],"Nome":a["Nome"],
                                       "Motivo":"Nome igual, identidade não reunida automaticamente",
                                       "Documentos distintos": bool(a["Documento"] and b["Documento"] and a["Documento"]!=b["Documento"])})
    for p in pagamentos:
        if p["Montante (FCFA)"] is None or p["Montante (FCFA)"] <= 0:
            pendentes.append({"Tipo":"Montante não positivo/inválido","Referência":p["Referência"],"Detalhe":"Rever campo financeiro"})
    stats={"submissoes":sum(len(v) for v in fontes.values()),"observacoes":len(obs),"pap":len(pessoas),
           "pap_sem_par":sum(p["PAR"]!="Atualizado" for p in pessoas),
           "pagamentos":len(pagamentos),
           "pagamentos_positivos":sum(p["Montante (FCFA)"] is not None and p["Montante (FCFA)"]>0 for p in pagamentos),
           "pago":sum(p["Montante (FCFA)"] for p in pagamentos if p["Montante (FCFA)"] is not None and p["Montante (FCFA)"]>0),
           "bens":len(bens),"reclamacoes":len(complaints),"tratamentos":len(trat)}
    return {"pessoas":pessoas,"bens":bens,"pagamentos":pagamentos,"reclamacoes":complaints,
            "tratamentos":trat,"duplicados":potenciais,"pendencias":pendentes,
            "duplicados_submissoes":documentos_duplicados,"stats":stats}



def enriquecer_previsoes(resultado: dict, itens: list[dict]) -> dict:
    """Mantém montantes previstos separados dos pagamentos históricos.
    Identidade/obrigação só é ligada em caso de código do recibo inequívoco.
    Não calcula saldo após deduções sem correspondência por obrigação.
    """
    previsoes=[]; vistos=set(); por_codigo=defaultdict(list); repetidos=[]
    for i,x in enumerate(itens):
        codigo=txt(x.get("codigo_recibo"))
        if not codigo: continue
        # Um código pode representar vários bens ou componentes; não eliminar
        # itens com o mesmo código. Só linhas integralmente idênticas são descartadas.
        assinatura=tuple(sorted((str(k),txt(v)) for k,v in x.items()))
        if assinatura in vistos:
            repetidos.append({"Código":codigo,"Problema":"Linha integralmente repetida na lista; ignorada"})
            continue
        vistos.add(assinatura)
        previsoes.append({"Código recibo":codigo,
            "ID componente":f"COMP-{sha256((codigo+'|'+str(i)+'|'+str(assinatura)).encode()).hexdigest()[:12].upper()}",
            "Código mestre origem":txt(x.get("id_pap_v2")),
            "Nome":txt(x.get("nome_pap")),
            "Origem":txt(x.get("origem_compensacao")),
            "Pagador":txt(x.get("entidade_pagadora")) or "PCN",
            "Categoria":txt(x.get("categoria")),
            "Bem":txt(x.get("descricao_compensacao")) or txt(x.get("bem_afetado")),
            "Valor bem":dinheiro(x.get("valor_bem_fcfa")),
            "Subsistência":dinheiro(x.get("valor_subsistencia_fcfa")),
            "Previsto (FCFA)":dinheiro(x.get("total_previsto_fcfa")),
            "Região":txt(x.get("regiao")),"Sector":txt(x.get("sector")),
            "Localidade":txt(x.get("localidade")),
            "Documento":documento(x.get("numero_documento")),
            "Telefone":telefone(x.get("telefone"))})
        por_codigo[codigo].append(previsoes[-1])
    for cod,componentes in por_codigo.items():
        if len(componentes)>1:
            repetidos.append({"Código":cod,"Problema":f"{len(componentes)} componentes com o mesmo código: preservadas; conciliar pagamento por obrigação"})
    resultado["previsoes"]=previsoes
    resultado["repetidos_lista"]=repetidos
    resultado["stats"]["referencias_previstas"]=len(previsoes)
    resultado["stats"]["total_previsto"]=sum(x["Previsto (FCFA)"] or 0 for x in previsoes)
    # Não ligar a pessoa por nome, nem substituir o ID histórico pelo ID de lista.
    por_codigo={}
    for pag in resultado["pagamentos"]:
        codigo=pag.get("Código recibo", "")
        if codigo: por_codigo.setdefault(codigo,[]).append(pag)
    por_codigo_comp=defaultdict(list)
    for comp in previsoes:por_codigo_comp[comp['Código recibo']].append(comp)
    for x in previsoes:
        pag=por_codigo.get(x["Código recibo"],[])
        # Não repartir nem duplicar um pagamento de recibo comum a várias componentes.
        unico=len(por_codigo_comp[x["Código recibo"]])==1
        x["Pagamento registado com mesmo código"] = (sum(y["Montante (FCFA)"] or 0 for y in pag if (y["Montante (FCFA)"] or 0)>0) if unico else None)
        x["Correspondência"] = ("Código partilhado — obrigação por conciliar" if not unico else ("Código coincidente — confirmar obrigação" if pag else "Sem ligação financeira demonstrada"))
    return resultado

# ===== CONCILIACAO E ANALISE =====
"""Camada de apresentação/reconciliação explicável da V6.
Não altera as fontes Kobo; não funde PAP apenas por nome.
"""
from collections import defaultdict, Counter
from hashlib import sha256


def _n(v):
    return str(v or '').strip().upper().replace('/2026','').strip()


def construir_indice(resultado):
    """Liga obrigações a PAP apenas por códigos de referência ou documento inequívocos."""
    pessoas = resultado.get('pessoas', [])
    por_codigo, por_doc = defaultdict(set), defaultdict(list)
    for p in pessoas:
        for token in [_n(p.get('Código PAP'))]:
            if token: por_codigo[token].add(p['ID'])
        d = documento(p.get('Documento'))
        if d: por_doc[d].append(p)
    previsoes=[]
    for r in resultado.get('previsoes', []):
        x=dict(r)
        refs=[_n(x.get('Código mestre origem'))]  # Recibo identifica obrigação, não identidade do PAP.
        candidates=set()
        for c in refs:
            candidates.update(por_codigo.get(c,set()))
        if not candidates:
            # Documento isolado não basta se os nomes contradizem.
            doc=documento(x.get('Documento'))
            if doc and nome(x.get('Nome')):
                candidates.update(p['ID'] for p in por_doc.get(doc,[]) if nome(p.get('Nome'))==nome(x.get('Nome')))
        x['PAP associado'] = next(iter(candidates)) if len(candidates)==1 else ''
        x['Estado associação'] = 'Associação por referência/documento' if len(candidates)==1 else ('Referências ambíguas' if len(candidates)>1 else 'Sem correspondência demonstrada')
        # Comparação conservadora por código de recibo; não descontar outros pagamentos do mesmo PAP.
        previsto=x.get('Previsto (FCFA)')
        recebido=x.get('Pagamento registado com mesmo código')
        x['Montante por código (FCFA)']=recebido
        if x.get('Correspondência','').startswith('Código partilhado'):
            x['Situação obrigação']='Várias componentes — conciliar recibo'
        elif previsto is None:
            x['Situação obrigação']='Avaliação não disponível'
        elif recebido is None:
            x['Situação obrigação']='Pagamento sem correspondência demonstrada'
        elif recebido>previsto:
            x['Situação obrigação']='Rever valor superior ao previsto'
        elif recebido==previsto and recebido>0:
            x['Situação obrigação']='Coincidência total por código — validar'
        elif recebido>0:
            x['Situação obrigação']='Pagamento parcial por código — validar'
        else:
            x['Situação obrigação']='Sem pagamento associado por código'
        previsoes.append(x)
    return previsoes


def resumo_por_pessoa(resultado, previsoes):
    por_bens=defaultdict(list); por_pag=defaultdict(list); por_prev=defaultdict(list)
    for b in resultado.get('bens',[]):por_bens[b.get('PAP','')].append(b)
    for p in resultado.get('pagamentos',[]):por_pag[p.get('PAP','')].append(p)
    for c in previsoes:
        if c.get('PAP associado'):por_prev[c['PAP associado']].append(c)
    saida=[]
    for p in resultado.get('pessoas', []):
        pid=p['ID']; pp=por_pag[pid]; cc=por_prev[pid]
        x={k:v for k,v in p.items() if k!='Observações'}
        x['N.º bens PAR']=len(por_bens[pid]);x['N.º pagamentos']=len(pp)
        x['Liquidado registado (FCFA)']=sum((d.get('Montante (FCFA)') or 0) for d in pp if (d.get('Montante (FCFA)') or 0)>0)
        x['Referências financeiras associadas']=len(cc)
        x['Previsto associado (FCFA)']=sum((c.get('Previsto (FCFA)') or 0) for c in cc)
        saida.append(x)
    return saida


def estado_reclamacoes(resultado):
    recl=resultado.get('reclamacoes', [])
    tratamentos=resultado.get('tratamentos', [])
    tratados={str(t.get('ID reclamação','')).strip() for t in tratamentos if str(t.get('ID reclamação','')).strip()}
    ids={str(x.get('ID reclamação','')).strip() for x in recl if str(x.get('ID reclamação','')).strip()}
    return {'registadas':len(recl),'com_tratamento':sum(bool(str(x.get('ID reclamação','')).strip() in tratados) for x in recl),
            'sem_tratamento':sum(str(x.get('ID reclamação','')).strip() not in tratados for x in recl),
            'tratamentos_orfaos':sum(str(t.get('ID reclamação','')).strip() not in ids for t in tratamentos)}


def agregados(resultado, previstos):
    pag=resultado.get('pagamentos',[])
    pag_por_fonte=defaultdict(lambda:{'operacoes':0,'total':0.0})
    for x in pag:
        k=x.get('Fonte') or 'Não indicado'; pag_por_fonte[k]['operacoes']+=1
        v=x.get('Montante (FCFA)') or 0
        if v>0:pag_por_fonte[k]['total']+=v
    previstos_cat=defaultdict(lambda:{'referencias':0,'total':0.0})
    for p in previstos:
        key=(p.get('Origem') or 'Origem não indicada', p.get('Categoria') or 'Outro')
        previstos_cat[key]['referencias']+=1
        previstos_cat[key]['total']+=(p.get('Previsto (FCFA)') or 0)
    return pag_por_fonte, previstos_cat


def incluir_identidades_das_listas(resultado, previsoes):
    """Universo operacional: PAR atualizado + pagamentos reais + lista aprovada.

    O identificador do recibo liga a previsão ao PAP de um pagamento já
    reconciliado; nome isolado nunca identifica duas pessoas como uma só.
    """
    pessoas = resultado['pessoas']
    por_id={x['ID']:x for x in pessoas}
    pagos_por_recibo=defaultdict(set)
    for pag in resultado['pagamentos']:
        codigo=_n(pag.get('Código recibo'))
        pid=pag.get('PAP','')
        if codigo and pid in por_id:
            pagos_por_recibo[codigo].add(pid)
    por_doc=defaultdict(set); por_tel=defaultdict(set)
    for pe in pessoas:
        if pe.get('Documento') and pe.get('Nome'):
            por_doc[(documento(pe['Documento']),nome(pe['Nome']))].add(pe['ID'])
        if pe.get('Telefone') and pe.get('Nome'):
            por_tel[(telefone(pe['Telefone']),nome(pe['Nome']))].add(pe['ID'])
    created={}
    for rec in previsoes:
        if rec.get('PAP associado'):
            continue
        name=nome(rec.get('Nome'))
        doc=documento(rec.get('Documento'))
        phone=telefone(rec.get('Telefone'))
        code=_n(rec.get('Código recibo'))
        matches=pagos_por_recibo.get(code,set()) if code else set()
        if len(matches)==1:
            candidate=next(iter(matches))
            pe=por_id[candidate]
            # Se houver nomes contraditórios, suspender a associação.
            if not name or not pe.get('Nome') or nome(pe['Nome'])==name:
                rec['PAP associado']=candidate
                rec['Estado associação']='Recibo associado a pagamento do PAP'
                continue
        matches=(por_doc.get((doc,name),set()) if doc and name else set())
        if not matches and phone and name:
            matches=por_tel.get((phone,name),set())
        if len(matches)==1:
            rec['PAP associado']=next(iter(matches))
            rec['Estado associação']='Identidade coincidente em fonte existente'
            continue
        # Fichas da mesma pessoa na lista: usar apenas documento+nome ou telefone+nome.
        if doc and name:key='DOC|'+doc+'|'+name
        elif phone and name:key='TEL|'+phone+'|'+name
        else:key='REC|'+(code or sha256(str(rec).encode()).hexdigest())
        if key not in created:
            uid='PAP-LISTA-'+sha256(key.encode('utf-8')).hexdigest()[:10].upper()
            person={'ID':uid,'Nome':rec.get('Nome') or '(sem nome)',
                    'Documento':doc,'Telefone':phone,'Código PAP':rec.get('Código mestre origem') or code,
                    'Região':rec.get('Região') or '','Sector':rec.get('Sector') or '',
                    'Localidade':rec.get('Localidade') or '',
                    'PAR':'Sem atualização PAR','Registos fonte':0,'Observações':[]}
            created[key]=person;pessoas.append(person);por_id[uid]=person
        person=created[key]
        person['Registos fonte']+=1
        person['Observações'].append('lista_recibos:'+code)
        rec['PAP associado']=person['ID']
        rec['Estado associação']='Identidade adicional da lista definitiva'
    resultado['stats']['pap']=len(pessoas)
    resultado['stats']['pap_sem_par']=sum(p.get('PAR')!='Atualizado' for p in pessoas)
    return previsoes


def metricas_pagamentos(pagamentos):
    """Métricas publicáveis com separação de pessoas, operações e montantes."""
    positivos=[x for x in pagamentos if (x.get('Montante (FCFA)') or 0)>0]
    associados={x.get('PAP') for x in positivos if x.get('PAP') not in ('',None,'Por conciliar')}
    por_pap=Counter(x.get('PAP') for x in positivos if x.get('PAP') not in ('',None,'Por conciliar'))
    return {'operacoes':len(positivos),'pap_pagos':len(associados),
            'sem_identidade':sum(x.get('PAP') in ('',None,'Por conciliar') for x in positivos),
            'repetidos_pap':sum(n>1 for n in por_pap.values()),
            'liquidado':sum(x['Montante (FCFA)'] for x in positivos)}


def quantidade_bem(b):
    """Não confundir entrada do inventário com unidade física."""
    q=dinheiro(b.get('Quantidade'))
    if q is None or q<=0:return None
    return q


def filtrar_pagamentos(pagamentos, previsoes, *, vaga='Todas', origem='PCN e PRAE',
                       tipo='Todos', local='Todas', pap_ids=None):
    """Não descartar silenciosamente pagamentos sem classificação: devolve-os à parte."""
    pap_ids=set(pap_ids) if pap_ids is not None else None
    referencias=defaultdict(list)
    for c in previsoes:
        code=txt(c.get('Código recibo'))
        if code:referencias[code].append(c)
    selecionados=[]; nao_classificados=[]
    for p in pagamentos:
        if vaga!='Todas' and str(p.get('Vaga') or 'Por identificar')!=vaga:continue
        if pap_ids is not None and p.get('PAP') not in pap_ids:continue
        if origem=='PCN e PRAE' and tipo=='Todos' and local=='Todas':
            selecionados.append(p);continue
        matches=referencias.get(txt(p.get('Código recibo')),[])
        if not matches:
            nao_classificados.append(p);continue
        if any((origem=='PCN e PRAE' or c.get('Origem')==origem)
               and (tipo=='Todos' or categoria_bem(str(c.get('Categoria') or '')+' '+str(c.get('Bem') or ''))==tipo)
               and (local=='Todas' or c.get('Localidade')==local) for c in matches):
            selecionados.append(p)
    return selecionados,nao_classificados


def interpretar_data(valor):
    """Data local de pagamento, não a data de sincronização ou publicação."""
    from datetime import date
    if not valor:return None
    try:
        if isinstance(valor,(int,float)) or (isinstance(valor,str) and valor.replace('.','',1).isdigit() and '.' in valor):
            numero=float(valor)
            if 20000<=numero<=90000:
                value=pd.to_datetime(numero,unit='D',origin='1899-12-30',utc=True)
                return value.date()
        raw=str(valor).strip()
        formato_dia=not bool(re.match(r'^\d{4}-\d{2}-\d{2}',raw))
        value=pd.to_datetime(valor,dayfirst=formato_dia,errors='coerce',utc=True)
        return None if pd.isna(value) else value.date()
    except (ValueError,TypeError,OverflowError):return None


def preparar_vagas(pagamentos, definicoes=None, separacao_dias=21):
    """Vagas oficiais por intervalo configurado; grupos temporais são provisórios.

    definicoes: [{nome:'1.ª vaga',inicio:'2025-01-01',fim:'2025-01-31'}, ...]
    Os cortes inferidos NÃO são uma atribuição oficial a vaga.
    """
    from datetime import timedelta
    definicoes=definicoes or []
    intervalos=[]
    for d in definicoes:
        if not isinstance(d,dict):continue
        inicio=interpretar_data(d.get('inicio'))
        fim=interpretar_data(d.get('fim'))
        if inicio and fim and inicio<=fim and d.get('nome'):
            intervalos.append((str(d['nome']),inicio,fim))
    # Períodos detectados pela atividade histórica; permitem validar limites reais.
    datas=sorted(set(interpretar_data(p.get('Data')) for p in pagamentos)-{None})
    grupos=[]
    for dia in datas:
        if not grupos or (dia-grupos[-1][-1]).days>separacao_dias:
            grupos.append([dia])
        else:grupos[-1].append(dia)
    periodos=[{'Período':f'Período {i} (por validar)','Início':x[0].isoformat(),
               'Fim':x[-1].isoformat(),
               'Operações':sum(interpretar_data(p.get('Data')) in set(x) for p in pagamentos)}
              for i,x in enumerate(grupos,1)]
    conflitos=[]
    for p in pagamentos:
        dt=interpretar_data(p.get('Data'))
        explicita=str(p.get('Vaga') or '').strip()
        if explicita=='Por identificar':explicita=''
        matches=[n for n,a,b in intervalos if dt and a<=dt<=b]
        p['Vaga original']=explicita or 'Não indicada'
        p['Vaga']=explicita if explicita else (matches[0] if len(matches)==1 else 'Por identificar')
        p['Método vaga']='Declarada no Kobo' if explicita else ('Intervalo validado' if len(matches)==1 else 'Por validar')
        p['Período cronológico']=next((x['Período'] for x in periodos if dt and x['Início']<=dt.isoformat()<=x['Fim']),'Sem data válida')
        if (len(matches)>1 or (explicita and matches and explicita not in matches)):
            conflitos.append({'Pagamento':p['Referência'],'Data':p.get('Data'),
                              'Vaga declarada':explicita,'Vagas do período':', '.join(matches)})
    return periodos,conflitos


# ===== TABELAS NORMALIZADAS =====
"""Camada de dados normalizada, independente da interface. Não altera fontes Kobo."""
from collections import Counter, defaultdict
from datetime import datetime
from hashlib import sha256
from copy import deepcopy
import re

CATEGORIAS=('Árvores','Infraestruturas','Terrenos','Outros bens','Não especificado')

def categoria(texto):
    s=norm(texto)
    if any(w in s for w in ('arvor','mangueir','cajueir','palmeir','laranjeir','fruteir')):return 'Árvores'
    if any(w in s for w in ('infra','casa','edific','muro','vedac','estrutura','constru','loja','quiosq')):return 'Infraestruturas'
    if any(w in s for w in ('terren','parcela','pedreira','solo')):return 'Terrenos'
    if any(w in s for w in ('subsist','rendiment','inquilin','aluguer','arrend')):return 'Subsistência'
    return 'Outros bens' if s else 'Não especificado'

def _data(s):
    """Inclui datas Excel serializadas, ISO e dd/mm/aaaa."""
    return interpretar_data(s).isoformat() if interpretar_data(s) else None

def _id_componente(x):return x.get('ID componente','')

def _fingerprint(x):
    return sha256('|'.join(str(x.get(k,'')) for k in ('PAP','Tipo','Especificação','Quantidade','Área (m²)','Origem')).encode()).hexdigest()[:14]

def _identidades_aprovadas(pessoas, bens, pagamentos, previsoes, decisoes):
    """Associa referências de SUBMISSÃO a um ID mestre persistente.

    Não funde grupos que possuam documentos contraditórios; em caso de
    conflito preserva as pessoas separadas para revisão.
    """
    decisoes=decisoes or {}
    agrupadas={};redir={};conflitos=[];aplicadas=0
    for p in pessoas:
        refs=p.get('Observações',[])
        destinos={decisoes[r] for r in refs if r in decisoes and decisoes[r]}
        if len(destinos)>1:
            conflitos.append({'ID':p['ID'],'Motivo':'Referências da mesma pessoa com IDs mestre contraditórios'})
            destino=p['ID']
        elif destinos:
            destino=next(iter(destinos));aplicadas+=1
        else:destino=p['ID']
        if destino in agrupadas:
            x=agrupadas[destino]
            doc1=documento(x.get('Documento'));doc2=documento(p.get('Documento'))
            if doc1 and doc2 and doc1!=doc2:
                conflitos.append({'ID':p['ID'],'Motivo':'Documentos distintos para mesmo ID mestre'})
                destino=p['ID']
        redir[p['ID']]=destino
        if destino not in agrupadas:
            agrupadas[destino]=dict(p);agrupadas[destino]['ID']=destino
            agrupadas[destino]['aliases']=[p['ID']]
        else:
            x=agrupadas[destino];x['aliases'].append(p['ID'])
            x['Observações']=list(dict.fromkeys(x.get('Observações',[])+p.get('Observações',[])))
            if p.get('PAR')=='Atualizado':x['PAR']='Atualizado'
            for campo in ('Nome','Código PAP','Região','Sector','Localidade'):
                if not x.get(campo) and p.get(campo):x[campo]=p[campo]
    for item in bens:item['PAP']=redir.get(item.get('PAP'),item.get('PAP'))
    for item in pagamentos:
        if item.get('PAP') not in ('Por conciliar','',None):item['PAP']=redir.get(item['PAP'],item['PAP'])
    for item in previsoes:
        if item.get('PAP associado'):item['PAP associado']=redir.get(item['PAP associado'],item['PAP associado'])
    return list(agrupadas.values()),aplicadas,conflitos

def construir_modelo(fontes, lista, vagas=None, decisoes=None):
    """Reconciliador para leituras API em tempo real. Sem escrita nas fontes originais."""
    bruto=consolidar(fontes)
    bruto=enriquecer_previsoes(bruto,lista)
    previsoes=construir_indice(bruto)
    previsoes=incluir_identidades_das_listas(bruto,previsoes)
    pessoas=deepcopy(bruto['pessoas'])
    bens=deepcopy(bruto['bens'])
    pagamentos=deepcopy(bruto['pagamentos'])
    previsoes=deepcopy(previsoes)
    pessoas,n_decisoes,conflitos_ids=_identidades_aprovadas(pessoas,bens,pagamentos,previsoes,decisoes)
    # Normalized physical inventory; do not treat subsistence as a physical good.
    bem_rows=[]
    for b in bens:
        cat=categoria(str(b.get('Tipo',''))+' '+str(b.get('Especificação','')))
        q=dinheiro(b.get('Quantidade'))
        bem_rows.append({'id_bem':'BEM-'+_fingerprint(b),'pap_id':b.get('PAP',''),
            'categoria':cat,'descricao':b.get('Especificação') or b.get('Tipo'),
            'quantidade':q if q and q>0 else None,'area_m2':dinheiro(b.get('Área (m²)')),
            'localizacao_fonte':b.get('Origem',''),'origem_registo':'Atualização PAR',
            'ref_fonte':b.get('Origem','')})
    # Recent compensations remain obligations until payments can be linked by a UNIQUE reference.
    comp_rows=[]
    for c in previsoes:
        comp_rows.append({'id_componente':_id_componente(c),'pap_id':c.get('PAP associado') or '',
            'codigo_recibo':c.get('Código recibo') or '', 'codigo_pap_origem':c.get('Código mestre origem') or '',
            'nome_lista':c.get('Nome',''),'categoria':categoria(str(c.get('Categoria',''))+' '+str(c.get('Bem',''))),
            'tipo_compensacao':c.get('Categoria') or '',
            'descricao':c.get('Bem',''),'origem':(c.get('Origem') or 'Não indicada').upper(),
            'pagador':c.get('Pagador') or 'PCN', 'previsto':c.get('Previsto (FCFA)'),
            'valor_bem':c.get('Valor bem'),'subsistencia':c.get('Subsistência'),
            'regiao':c.get('Região',''),'sector':c.get('Sector',''),'localidade':c.get('Localidade',''),
            'estado_identidade':c.get('Estado associação','')})
    comp_codigo=defaultdict(list)
    for x in comp_rows:
        if x['codigo_recibo']:comp_codigo[x['codigo_recibo']].append(x)
    pag_rows=[]; visto=set()
    for p in pagamentos:
        ref=p.get('Referência') or ''
        if ref in visto:continue
        visto.add(ref)
        v=dinheiro(p.get('Montante (FCFA)'))
        dt=_data(p.get('Data efetiva declarada')) or _data(p.get('Data do registo')) or _data(p.get('Data'))
        cod=p.get('Código recibo') or ''
        cands=comp_codigo.get(cod,[]) if cod else []
        link='';quality='Sem código de obrigação inequívoco'
        if len(cands)==1 and v and v>0:
            c=cands[0]
            if c.get('pap_id') and c['pap_id']==p.get('PAP'):
                link=c['id_componente'];quality='Código único e PAP concordante'
            else:quality='Código único, identidade por verificar'
        elif len(cands)>1:quality='Código partilhado por várias componentes'
        pag_rows.append({'id_pagamento':ref,'pap_id':p.get('PAP') if p.get('PAP')!='Por conciliar' else '',
            'data':dt,'data_declarada':p.get('Data efetiva declarada'),'montante':v,
            'liquidado':bool(v is not None and v>0),'origem_formulario':p.get('Fonte',''),
            'vaga':p.get('Vaga') or 'Por identificar','codigo_recibo':cod,
            'id_componente_vinculada':link,'qualidade_vinculo':quality,
            'tipo_declarado':p.get('Bens/Componentes') or ''})
    # Use the same dated classifier as the previous production version.
    pag_dict=[{'Referência':p['id_pagamento'],'Data':p['data'] or '',
       'Data efetiva declarada':p['data_declarada'] or '', 'Vaga':p['vaga']} for p in pag_rows]
    periodos, conflitos=preparar_vagas(pag_dict,vagas)
    byref={r['Referência']:r['Vaga'] for r in pag_dict}
    for p in pag_rows:p['vaga']=byref.get(p['id_pagamento'],p['vaga'])
    # Unclassified payments stay in totals and are never silently filtered out.
    pessoas_id={x['ID'] for x in pessoas}
    pagos={x['pap_id'] for x in pag_rows if x['liquidado'] and x['pap_id'] in pessoas_id}
    outros={x['pap_id'] for x in pag_rows if x['liquidado'] and x['pap_id'] and x['pap_id'] not in pessoas_id}
    if outros:raise AssertionError('Pagamento atribuído a PAP fora do universo operacional: '+str( list(outros)[:3]))
    total=sum(x['montante'] for x in pag_rows if x['liquidado'])
    bad_paid=[x for x in pag_rows if x['liquidado'] and not x['pap_id']]
    resumo={'pap':len(pessoas),'pap_atualizados':sum(x.get('PAR')=='Atualizado' for x in pessoas),
        'pap_adicionais':sum(x.get('PAR')!='Atualizado' for x in pessoas),
        'pap_compensados_identificados':len(pagos),'pagamentos':len(pag_rows),
        'pagamentos_liquidados':sum(x['liquidado'] for x in pag_rows),
        'pagamentos_sem_identidade':len(bad_paid),'montante_liquidado':total,
        'montante_sem_identidade':sum(x['montante'] for x in bad_paid),
        'registos_bens':len(bem_rows),'bens_quantidade_conhecida':sum(x['quantidade'] is not None for x in bem_rows),
        'componentes_previstas':len(comp_rows),
        'montante_previsto':sum(x['previsto'] or 0 for x in comp_rows),
        'pagamentos_vinculados_obrigacao':sum(bool(x['id_componente_vinculada']) for x in pag_rows),
        'reclamacoes':len(bruto['reclamacoes']),'tratamentos':len(bruto['tratamentos']),
        'decisoes_de_identidade_aplicadas':n_decisoes,'conflitos_identidade':len(conflitos_ids), 'conflitos_vaga':len(conflitos)}
    assert resumo['pap_compensados_identificados']<=resumo['pap']
    return {'pessoas':pessoas,'bens':bem_rows,'compensacoes':comp_rows,
        'pagamentos':pag_rows,'reclamacoes':bruto['reclamacoes'],'tratamentos':bruto['tratamentos'],
        'possiveis_duplicados':bruto['duplicados'],'conflitos_identidade':conflitos_ids,'pendencias':bruto['pendencias'], 'periodos':periodos,'conflitos_vaga':conflitos,
        'indicadores':resumo}


def linhas_pap(modelo):
    """Uma linha por pessoa, filtros coesos para todas as secções."""
    bens=defaultdict(list);comps=defaultdict(list);pays=defaultdict(list)
    for b in modelo['bens']:bens[b['pap_id']].append(b)
    for c in modelo['compensacoes']:comps[c['pap_id']].append(c)
    for p in modelo['pagamentos']:pays[p['pap_id']].append(p)
    out=[]
    for p in modelo['pessoas']:
        pid=p['ID']; bs=bens[pid];cs=comps[pid];ps=pays[pid]
        # count distinct asset entries, not physical units; no invented quantities
        out.append({'pap_id':pid,'nome':p.get('Nome',''),'codigo_par':p.get('Código PAP',''),
          'origem_pap':'Atualização PAR' if p.get('PAR')=='Atualizado' else 'Fontes adicionais',
          'regiao':p.get('Região',''),'sector':p.get('Sector',''),'localidade':p.get('Localidade',''),
          'registos_bens':len(bs),'categorias_bens':', '.join(sorted(set(b['categoria'] for b in bs))),
          'componentes':len(cs),'operacoes':len(ps),
          'pago':sum(q['montante'] for q in ps if q['liquidado']),
          'previsto':sum(c['previsto'] or 0 for c in cs),
          'compensado':any(q['liquidado'] for q in ps),
          'saldo_validado':None})
    return out

# ===== DECISÕES PRIVADAS =====
"""Decisões de identidade validadas, em PostgreSQL externo privado.
Nunca publicar uma ligação com escrita no portal público.
"""
import csv
import re
from datetime import datetime

SQL_SCHEMA="""
CREATE TABLE IF NOT EXISTS pcn_identidades_validadas (
  ref_fonte TEXT PRIMARY KEY,
  id_mestre TEXT NOT NULL,
  decisao_por TEXT NOT NULL,
  motivo TEXT NOT NULL,
  validado_em TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
"""

def ler_decisoes(url):
    if not url:return {},'Não configurado — IDs provisórios'
    import psycopg
    try:
        with psycopg.connect(url,connect_timeout=8) as conn:
            with conn.cursor() as cur:
                cur.execute('SELECT ref_fonte,id_mestre FROM pcn_identidades_validadas')
                return dict(cur.fetchall()),'Base de identidades ligada'
    except Exception as exc:
        return {},'Erro na base de identidades — decisões não aplicadas'

def gravar_decisoes(url, csv_path):
    """CLI local, fora do portal. Exige PostgreSQL com permissões de escrita."""
    import psycopg
    with open(csv_path,encoding='utf-8-sig',newline='') as f:
        rows=list(csv.DictReader(f))
    required={'ref_fonte','id_mestre','decisao_por','motivo'}
    if any(not required.issubset(row) for row in rows):raise ValueError('Faltam colunas obrigatórias')
    if any(not all(str(r.get(k,'')).strip() for k in required) for r in rows):raise ValueError('Existem decisões incompletas')
    with psycopg.connect(url,connect_timeout=12) as conn:
        with conn.cursor() as cur:
            cur.execute(SQL_SCHEMA)
            for r in rows:
                cur.execute('''INSERT INTO pcn_identidades_validadas
                  (ref_fonte,id_mestre,decisao_por,motivo) VALUES (%s,%s,%s,%s)
                  ON CONFLICT (ref_fonte) DO UPDATE SET
                  id_mestre=EXCLUDED.id_mestre,decisao_por=EXCLUDED.decisao_por,
                  motivo=EXCLUDED.motivo, validado_em=NOW()''',
                  tuple(r[k].strip() for k in ('ref_fonte','id_mestre','decisao_por','motivo')))
        conn.commit()
    return len(rows)

# ===== PORTAL WEB =====
"""Portal PCN — leitura Kobo em tempo real + tabelas normalizadas e visões decisórias."""
from collections import Counter,defaultdict
from datetime import datetime,timezone
import streamlit as st
import pandas as pd
import plotly.express as px

st.set_page_config(page_title='PCN | Compensações',page_icon='🛣️',layout='wide',initial_sidebar_state='expanded')
st.markdown('''<style>
.block-container{padding-top:1.5rem;max-width:1480px}.stMetric{padding:.35rem}
h1,h2,h3{letter-spacing:-.025em}div[data-testid="stMetric"]{background:#f3f7fa;border-radius:13px;padding:17px;border:1px solid #dfe8ee}
section[data-testid="stSidebar"]{border-right:1px solid #e2e9ee}
</style>''',unsafe_allow_html=True)

def conf(k,default=''):
    try:return st.secrets.get(k,default)
    except Exception:return default

def moeda(x):return f'{x:,.0f}'.replace(',',' ')+' FCFA'

def fmt(x):return f'{x:,}'.replace(',',' ')

def info(k,value,desc):st.metric(k,value,help=desc)

def chart_no_data(msg):st.info(msg)

@st.cache_data(ttl=600,show_spinner=False)
def carregar_tudo(base,token):
    fontes,estado=carregar(base,token)
    lista,diag=ler_csv_media(base,token,FORMULARIOS['pagamentos_recentes'][1])
    return fontes,estado,lista,diag,datetime.now(timezone.utc).strftime('%d/%m/%Y %H:%M UTC')

@st.cache_data(ttl=120,show_spinner=False)
def modelo_da_vez(_fontes,_lista,_vagas,_decisoes,nonce):
    return construir_modelo(_fontes,_lista,_vagas,_decisoes)

base=conf('KOBO_BASE_URL','https://kf.kobotoolbox.org')
token=conf('KOBO_TOKEN','')
with st.sidebar:
    st.markdown('### 🛣️ PCN')
    st.caption('Sistema integrado de compensações · Lote I')
    pagina=st.radio('Navegação',['Visão geral','PAP e beneficiários','Bens afetados','Compensações previstas','Pagamentos e vagas','Reclamações','Qualidade e fontes'],label_visibility='collapsed')
    if st.button('↻ Sincronizar Kobo',use_container_width=True):
        carregar_tudo.clear();modelo_da_vez.clear();st.rerun()
    st.divider()
    st.caption('Dados atualizados diretamente dos formulários Kobo; nunca se alteram as submissões de origem.')

st.title('PCN | Acompanhamento das compensações')
st.caption('Lote I · Projeto de Conetividade Norte · Pagamentos PCN e compensações de origem PRAE')
if not token:
    st.error('Configura KOBO_TOKEN nas Secrets do Streamlit. Não coloques credenciais no GitHub.')
    st.stop()
try:
    with st.spinner('A sincronizar as fontes Kobo...'):
        fontes,estado,lista,diag,atualizado=carregar_tudo(base,token)
except Exception:
    st.error('Não foi possível sincronizar o Kobo. Consulta o estado da API e as Secrets.')
    st.stop()

falhas=[x for x in estado if x['Estado']!='Ligado']
if falhas:st.error('Há fontes indisponíveis. Os totais podem estar incompletos. Consulta «Qualidade e fontes».')
if not lista:st.warning('A lista recente de compensações não foi encontrada em Media. Indicadores financeiros previstos incompletos.')
vagas=conf('VAGAS_PAGAMENTO',[])
if not isinstance(vagas,list):vagas=[]
decisoes,status_db=ler_decisoes(conf('PCN_DATABASE_READ_URL',''))
try:
    m=modelo_da_vez(fontes,lista,vagas,decisoes,atualizado)
except Exception as exc:
    st.error('A reconciliação falhou. Os totais não serão publicados até o erro ser corrigido.')
    st.stop()
ind=m['indicadores'];paps=linhas_pap(m);df_pap=pd.DataFrame(paps)
comp=m['compensacoes'];pays=m['pagamentos'];bens=m['bens']

# Filtros por PAP e bens: a mesma seleção define os PAP abrangidos e todas as vistas.
with st.expander('Filtros do universo de PAP e bens',expanded=pagina in ('PAP e beneficiários','Bens afetados')):
    c1,c2,c3,c4=st.columns(4)
    localidades=sorted({x['localidade'] for x in paps if x['localidade']})
    regioes=sorted({x['regiao'] for x in paps if x['regiao']})
    with c1:regiao=st.selectbox('Região',['Todas']+regioes)
    with c2:local=st.selectbox('Localidade',['Todas']+localidades)
    with c3:cat=st.selectbox('Categoria',['Todas','Árvores','Infraestruturas','Terrenos','Outros bens','Não especificado'])
    with c4:nb=st.selectbox('N.º registos de bens',['Todos','0','1','2','3','4+'])
comp_por_pap=defaultdict(list);bens_por_pap=defaultdict(list)
for x in comp:
    if x['pap_id']:comp_por_pap[x['pap_id']].append(x)
for x in bens:bens_por_pap[x['pap_id']].append(x)
filtrados=[]
for p in paps:
    bs=bens_por_pap[p['pap_id']]
    cs=comp_por_pap[p['pap_id']]
    n=len(bs)
    if regiao!='Todas' and p['regiao']!=regiao:continue
    if local!='Todas' and p['localidade']!=local:continue
    if cat!='Todas' and not any(q['categoria']==cat for q in bs+cs):continue
    if nb!='Todos' and (n<4 if nb=='4+' else n!=int(nb)):continue
    filtrados.append(p)
ids={p['pap_id'] for p in filtrados}
bs=[x for x in bens if x['pap_id'] in ids]
cs=[x for x in comp if x['pap_id'] in ids]
ps=[x for x in pays if x['pap_id'] in ids]

if pagina=='Visão geral':
    st.subheader('Situação geral do projeto')
    a,b,c,d=st.columns(4)
    with a:info('Total de PAP',fmt(ind['pap']),'Pessoas únicas das fontes conciliadas; ainda sujeitas à validação de identidades.')
    with b:info('PAP que receberam',fmt(ind['pap_compensados_identificados']),'Pessoas com pelo menos uma operação de pagamento positiva e identidade ligada.')
    with c:info('Montante liquidado',moeda(ind['montante_liquidado']),'Soma das operações com montante positivo nos dois formulários de pagamento.')
    with d:info('Previsto nas listas',moeda(ind['montante_previsto']),'Valor das componentes constantes da lista recente. Não é saldo por pagar.')
    a,b,c,d=st.columns(4)
    with a:info('PAP da atualização',fmt(ind['pap_atualizados']),'Identidades únicas reconhecidas no formulário de atualização PAR.')
    with b:info('PAP adicionais',fmt(ind['pap_adicionais']),'Identidades provenientes dos pagamentos e das novas listas sem correspondência PAR.')
    with c:info('Operações liquidadas',fmt(ind['pagamentos_liquidados']),'Pagamentos positivos: um PAP pode ter várias operações.')
    with d:info('Reclamações',fmt(ind['reclamacoes']),'Total de reclamações registadas; casos sensíveis exibidos apenas em agregado.')
    st.divider()
    l,r=st.columns(2,gap='large')
    with l:
        st.markdown('#### Compensações previstas por categoria')
        counter=defaultdict(float)
        for x in comp:counter[x['categoria']]+=x['previsto'] or 0
        if counter:
            df=pd.DataFrame([{'Categoria':k,'FCFA':v} for k,v in counter.items()]).sort_values('FCFA')
            st.plotly_chart(px.bar(df,x='FCFA',y='Categoria',orientation='h',text_auto='.2s',color_discrete_sequence=['#116B82']),use_container_width=True)
        else:chart_no_data('Ainda sem lista financeira sincronizada.')
    with r:
        st.markdown('#### PAP por número de entradas do inventário')
        counts=Counter('0' if x['registos_bens']==0 else '4+' if x['registos_bens']>=4 else str(x['registos_bens']) for x in paps)
        st.plotly_chart(px.bar(x=list(counts),y=list(counts.values()),labels={'x':'Registos de bens','y':'PAP'},color_discrete_sequence=['#178B8D']),use_container_width=True)
    l,r=st.columns(2,gap='large')
    with l:
        st.markdown('#### Pagamentos por vaga')
        agg=defaultdict(float)
        for x in pays:
            if x['liquidado']:agg[x['vaga']]+=x['montante']
        if agg:
            st.plotly_chart(px.bar(pd.DataFrame([{'Vaga':k,'Liquidado':v} for k,v in agg.items()]),x='Vaga',y='Liquidado',color_discrete_sequence=['#186784']),use_container_width=True)
        else:chart_no_data('Sem pagamentos positivos.')
    with r:
        st.markdown('#### Motivos das reclamações')
        counts=Counter(x.get('Motivo') or 'Não indicado' for x in m['reclamacoes'] if x.get('Privacidade')!='Reservada')
        if counts:
            df=pd.DataFrame([{'Motivo':k,'Casos':v} for k,v in counts.most_common(7)])
            st.plotly_chart(px.bar(df,x='Casos',y='Motivo',orientation='h',color_discrete_sequence=['#178B8D']),use_container_width=True)
        else:chart_no_data('Não existem motivos publicáveis.')
    st.caption('O total de PAP pode conter identidades provisórias. Os saldos por obrigação não são publicados enquanto a ligação financeira não estiver validada.')

elif pagina=='PAP e beneficiários':
    st.subheader('PAP e beneficiários')
    a,b,c=st.columns(3)
    a.metric('PAP na seleção',len(filtrados),help='Uma linha por identidade operacional na seleção.')
    b.metric('PAP com pagamento',sum(x['compensado'] for x in filtrados),help='Pessoas com pelo menos uma operação positiva.')
    c.metric('PAP com mais de uma operação',sum(x['operacoes']>1 for x in filtrados))
    search=st.text_input('Pesquisar PAP por nome, código ou localidade')
    candidatos=[x for x in filtrados if search.lower() in (x['nome']+' '+x['codigo_par']+' '+x['localidade']).lower()]
    options={x['pap_id']:x for x in candidatos}
    if options:
        chosen=st.selectbox('Selecionar PAP',list(options),format_func=lambda pid:f"{options[pid]['nome']} · {options[pid]['localidade']} · {options[pid]['codigo_par']}")
        r=options[chosen]
        st.markdown('### '+r['nome'])
        a,b,c,d=st.columns(4)
        a.metric('Entradas do inventário',r['registos_bens']);b.metric('Compensações previstas',r['componentes']);c.metric('Pagamentos',r['operacoes']);d.metric('Liquidado',moeda(r['pago']))
        st.caption('Localização: '+(r['localidade'] or 'Não registada')+' · Origem: '+r['origem_pap'])
        tabs=st.tabs(['Bens','Compensações','Pagamentos'])
        with tabs[0]:st.dataframe(pd.DataFrame([x for x in bs if x['pap_id']==chosen]).drop(columns=['ref_fonte','localizacao_fonte'],errors='ignore'),hide_index=True,use_container_width=True)
        with tabs[1]:st.dataframe(pd.DataFrame([x for x in cs if x['pap_id']==chosen]).drop(columns=['estado_identidade','codigo_pap_origem'],errors='ignore'),hide_index=True,use_container_width=True)
        with tabs[2]:st.dataframe(pd.DataFrame([x for x in ps if x['pap_id']==chosen]).drop(columns=['id_pagamento'],errors='ignore'),hide_index=True,use_container_width=True)
    else:st.info('Sem PAP nesta seleção.')
    with st.expander('Consultar tabela resumida de beneficiários'):
        public=[{k:r[k] for k in ('nome','localidade','origem_pap','registos_bens','componentes','operacoes','pago')} for r in candidatos]
        st.dataframe(public,hide_index=True,use_container_width=True)

elif pagina=='Bens afetados':
    st.subheader('Inventário de bens afetados')
    a,b,c=st.columns(3)
    a.metric('Entradas do inventário',len(bs),help='Registos do grupo de bens afetados, não necessariamente unidades físicas.')
    b.metric('PAP com inventário',len({x['pap_id'] for x in bs}))
    c.metric('Entradas com quantidade',sum(x['quantidade'] is not None for x in bs))
    counter=Counter(x['categoria'] for x in bs)
    if counter:
        st.plotly_chart(px.bar(pd.DataFrame([{'Categoria':k,'Entradas':v} for k,v in counter.items()]),x='Categoria',y='Entradas',color_discrete_sequence=['#178B8D']),use_container_width=True)
    with st.expander('Detalhes do inventário'):
        st.dataframe(pd.DataFrame(bs).drop(columns=['ref_fonte','localizacao_fonte'],errors='ignore'),hide_index=True,use_container_width=True)
    st.caption('Uma entrada do inventário pode representar várias árvores. Subsistência é uma compensação e não um bem físico.')

elif pagina=='Compensações previstas':
    st.subheader('Compensações previstas')
    a,b,c=st.columns(3)
    a.metric('Componentes',len(cs));b.metric('Valor previsto',moeda(sum(x['previsto'] or 0 for x in cs)));c.metric('PAP abrangidos',len({x['pap_id'] for x in cs if x['pap_id']}))
    orig=st.selectbox('Projeto de origem',['PCN e PRAE','PCN','PRAE'])
    df=[x for x in cs if orig=='PCN e PRAE' or x['origem']==orig]
    totals=defaultdict(float)
    for x in df:totals[x['categoria']]+=x['previsto'] or 0
    if totals:st.plotly_chart(px.bar(pd.DataFrame([{'Categoria':k,'FCFA':v} for k,v in totals.items()]),x='Categoria',y='FCFA',color_discrete_sequence=['#178B8D']),use_container_width=True)
    with st.expander('Consultar componentes previstas'):
        st.dataframe(pd.DataFrame([{k:v for k,v in x.items() if k not in ('id_componente','codigo_recibo','codigo_pap_origem','estado_identidade')} for x in df]),hide_index=True,use_container_width=True)
    st.caption('Compensações previstas não equivalem a montante por pagar. É necessária ligação validada entre obrigação e pagamento.')

elif pagina=='Pagamentos e vagas':
    st.subheader('Pagamentos e vagas')
    op=st.selectbox('Vaga',['Todas']+sorted(set(x['vaga'] for x in pays)))
    sel=[x for x in ps if op=='Todas' or x['vaga']==op]
    validos=[x for x in sel if x['liquidado']]
    a,b,c,d=st.columns(4)
    a.metric('Operações positivas',len(validos));b.metric('PAP pagos',len({x['pap_id'] for x in validos if x['pap_id']}))
    c.metric('Montante liquidado',moeda(sum(x['montante'] for x in validos)));d.metric('Ligadas a obrigação',sum(bool(x['id_componente_vinculada']) for x in validos))
    dates=defaultdict(float)
    for x in validos:
        if x['data']:dates[x['data'][:7]]+=x['montante']
    if dates:
        st.plotly_chart(px.line(pd.DataFrame([{'Mês':k,'FCFA':v} for k,v in sorted(dates.items())]),x='Mês',y='FCFA',markers=True),use_container_width=True)
    with st.expander('Consultar operações'):
        st.dataframe(pd.DataFrame([{k:v for k,v in x.items() if k not in ('id_pagamento',)} for x in sel]),hide_index=True,use_container_width=True)
    with st.expander('Períodos cronológicos observados (não são vagas oficiais)'):
        st.dataframe(m['periodos'],hide_index=True,use_container_width=True)
    st.caption('Para classificar vagas por data, configurar VAGAS_PAGAMENTO após validação dos intervalos. Data efetiva prevalece sobre data de submissão.')

elif pagina=='Reclamações':
    st.subheader('Reclamações e tratamentos')
    recl=m['reclamacoes'];motivos=Counter(x.get('Motivo') or 'Não especificado' for x in recl if x.get('Privacidade')!='Reservada')
    a,b,c=st.columns(3)
    a.metric('Reclamações',len(recl));b.metric('Com tratamento',sum(x.get('N.º tratamentos',0)>0 for x in recl));c.metric('Sem tratamento',sum(x.get('N.º tratamentos',0)==0 for x in recl))
    if motivos:
        st.plotly_chart(px.bar(pd.DataFrame([{'Motivo':k,'Casos':v} for k,v in motivos.most_common()]),x='Casos',y='Motivo',orientation='h',color_discrete_sequence=['#178B8D']),use_container_width=True)
    agg=Counter(x.get('Situação') or 'Não indicado' for x in recl)
    st.subheader('Resultados do acompanhamento')
    st.dataframe(pd.DataFrame([{'Situação':k,'Reclamações':v} for k,v in agg.items()]),hide_index=True,use_container_width=True)
    st.caption('Dados de casos sensíveis apenas agregados; sem contactos, códigos internos, narrativas ou identificação de reclamantes.')

elif pagina=='Qualidade e fontes':
    st.subheader('Qualidade da conciliação e fontes')
    a,b,c,d=st.columns(4)
    a.metric('Pagamentos sem PAP',ind['pagamentos_sem_identidade']);b.metric('Pagamentos sem obrigação ligada',ind['pagamentos_liquidados']-ind['pagamentos_vinculados_obrigacao']);c.metric('PAP adicionais',ind['pap_adicionais']);d.metric('Bens sem quantidade',ind['registos_bens']-ind['bens_quantidade_conhecida'])
    st.subheader('Estado das ligações Kobo')
    st.dataframe(estado,hide_index=True,use_container_width=True)
    st.caption('Última sincronização: '+atualizado)
    st.caption('Lista de compensações: '+diag)
    st.caption('Base de decisões validadas: '+status_db)
    st.subheader('Cobertura da reconciliação financeira')
    st.progress(min(1.0,ind['pagamentos_vinculados_obrigacao']/max(1,ind['pagamentos_liquidados'])))
    st.caption(f"{ind['pagamentos_vinculados_obrigacao']} operações com código de obrigação único e PAP concordante, de {ind['pagamentos_liquidados']} operações liquidadas.")
    with st.expander('Possíveis identidades duplicadas — uso interno'):
        st.dataframe(pd.DataFrame(m['possiveis_duplicados']),hide_index=True,use_container_width=True)
    st.warning('A divulgação pública de nomes e valores das compensações deve ser autorizada pela UGP. Este portal oculta contactos e informações sensíveis nas páginas de consulta, mas deve ser revisto antes da publicação.')
