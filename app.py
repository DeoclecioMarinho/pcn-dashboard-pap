"""PCN · Portal público de seguimento das compensações. Ligação direta ao Kobo.
Acesso exclusivo às fontes Kobo configuradas nas Secrets; não grava em servidor.
"""
from __future__ import annotations

# ===== KOBO API =====
"""Consulta direta, paginada e autenticada à API v2 do KoboToolbox.
Nunca persistir token ou dados pessoais no repositório.
"""
from urllib.parse import urljoin, urlparse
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

# ===== STREAMLIT WEB =====
"""PCN/PRAE V6 — sistema integrado Web. Sem bases locais privadas no GitHub."""
import hmac
import os
import time
from datetime import datetime, timezone
from collections import Counter

import pandas as pd
import plotly.express as px
import streamlit as st


st.set_page_config(page_title="PCN | Portal de Compensações", page_icon="📊", layout="wide", initial_sidebar_state="expanded")
st.markdown("""<style>
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700;800&display=swap');
html, body, [class*="css"], [data-testid="stAppViewContainer"] {font-family:Inter,Arial,sans-serif;}
[data-testid="stAppViewContainer"] {background:#f5f7fb;}
[data-testid="stSidebar"] {background:linear-gradient(180deg,#102b48,#092036);border-right:1px solid #233b54;}
[data-testid="stSidebar"] * {color:#e3edf6!important;}
[data-testid="stSidebar"] div[data-testid="stRadio"] label {padding:8px 5px;border-radius:9px;}
[data-testid="stSidebar"] div[data-testid="stRadio"] label:hover {background:#244967;}
.block-container {max-width:1510px;padding-top:1.4rem;padding-bottom:2.4rem;}
h1,h2,h3 {letter-spacing:-.025em;color:#122a42;}
h1 {font-size:2rem!important;font-weight:800!important;}
h2 {font-size:1.3rem!important;}
[data-testid="stMetric"] {background:white;border:1px solid #e3eaf2;border-radius:16px;padding:19px 19px;box-shadow:0 5px 20px rgba(26,48,81,.035);}
[data-testid="stMetricLabel"] {font-size:.84rem;color:#62758a;}
[data-testid="stMetricValue"] {font-size:1.48rem;color:#102f48;}
[data-testid="stVerticalBlockBorderWrapper"] {background:white;border-color:#e6ebf2;border-radius:15px;}
[data-testid="stDataFrame"] {border:1px solid #e4eaf2;border-radius:11px;}
[data-testid="stTabs"] button {font-weight:600;}
.pcn-kicker {letter-spacing:.13em;text-transform:uppercase;color:#397b99;font-size:.71rem;font-weight:800;margin-bottom:.55rem;}
.pcn-hero {background:linear-gradient(115deg,#123654 0%,#1b5065 65%,#2b6a76 100%);padding:25px 28px;color:white;border-radius:20px;margin:2px 0 20px;box-shadow:0 12px 28px rgba(9,44,73,.1);}
.pcn-hero h2 {color:white!important;margin:0;font-size:1.57rem!important;}
.pcn-hero p {color:#d9e7ef;margin:8px 0 0;font-size:.88rem;line-height:1.6;}
.pcn-eyebrow {font-size:.8rem;color:#728599;}
.pcn-pill {background:#e8f3f5;color:#20506e;padding:3px 9px;border-radius:25px;font-size:.75rem;}
.pcn-hcard {background:white;border:1px solid #e4eaf1;border-radius:16px;padding:18px 20px;min-height:106px;box-shadow:0 4px 16px rgba(25,45,78,.04);}
.pcn-hlabel {color:#667b8d;font-size:.75rem;font-weight:650;margin-bottom:10px;}
.pcn-hvalue {color:#0e334b;font-size:1.65rem;font-weight:800;letter-spacing:-.045em;white-space:nowrap;}
.pcn-hfoot {color:#82919e;font-size:.69rem;margin-top:8px;}
.pcn-eyeline {border-left:3px solid #2a8691;padding-left:11px;color:#52697d;font-size:.83rem;margin:8px 0 17px;}
.pcn-panel {background:white;border:1px solid #e2e9f1;border-radius:16px;padding:15px 18px;margin-bottom:12px;}
.pcn-panel-title {font-size:.93rem;font-weight:800;color:#1b354c;margin-bottom:6px;}
.pcn-panel-sub {font-size:.77rem;color:#758899;}
.pcn-muted {font-size:.77rem;color:#64748b;}
</style>""", unsafe_allow_html=True)


def secret(key, default=""):
    try:
        value=st.secrets.get(key, os.getenv(key, default))
        return str(value or "").strip()
    except (FileNotFoundError, KeyError, RuntimeError):
        return str(os.getenv(key,default)).strip()


# Portal público: sem ecrã de autenticação. Credenciais Kobo apenas no servidor.
# Não incluir documentos, contactos ou dados reservados na interface ou em exportações.
PUBLICO=True


def money(v):
    try:
        if v is None or pd.isna(v):return "—"
        return f"{float(v):,.0f}".replace(","," ")+" FCFA"
    except (ValueError,TypeError):return "—"


# Os dados podem conter nomes públicos de beneficiários, mas nunca documentos/contactos.
PRIVATE_COLUMNS={"Documento","Telefone","Contacto","N.º documento","Número documento","_uuid","_id","Responsável","Observações","Email","E-mail","GPS","Recibo","Referência"}
def dados_publicos(df):
    if df.empty:return df
    forbidden={"telefone","contacto","documento","email","e-mail","gps","foto","imagem","responsável","responsavel","uuid","anexo","observações","observacoes","morada","nascimento","coordenadas","recibo","detalhe","referência","referencia"}
    cols=[c for c in df.columns if not any(x in str(c).casefold() for x in forbidden) and c not in PRIVATE_COLUMNS]
    return df[cols].copy()

def categoria_bem(texto):
    t=norm(texto).upper()
    if any(k in t for k in ("ARVOR","CAJUEIR","MANGUEIR","PALMEIR","FRUTIF")):return "Árvores"
    if any(k in t for k in ("INFRA","CASA","ARMAZ","BOUTIQUE","CONTENTOR","LOJA","MURO","CONSTRU")):return "Infraestruturas"
    if any(k in t for k in ("SUBSIST","INQUILIN","RENDIMENT","ALUGUER")):return "Subsistência e rendimentos"
    if "TERREN" in t or "PARCEL" in t:return "Terrenos"
    return "Outros bens"

def categorias_roster(rows):
    return [{**b,"Categoria":categoria_bem(' '.join(map(str,[b.get('Tipo',''),b.get('Especificação','')]))) } for b in rows]

def table(rows, cols=None, key=None, height=380):
    if rows is None or len(rows)==0:
        st.info("Não há registos disponíveis para os filtros atuais.")
        return pd.DataFrame()
    df=pd.DataFrame(rows)
    if cols: df=df[[c for c in cols if c in df.columns]]
    df=dados_publicos(df)
    st.dataframe(df,hide_index=True,use_container_width=True,height=height,key=key)
    return df


def export(rows,filename,key,label="Exportar CSV"):
    if not rows:return
    st.download_button(label,dados_publicos(pd.DataFrame(rows)).to_csv(index=False).encode('utf-8-sig'),
                       file_name=filename,mime='text/csv',key=key)


def section(title,detail=None):
    st.subheader(title)
    if detail:st.caption(detail)


def headline_card(label,value,note='',explain=''):
    import html as _html
    label=_html.escape(str(label));value=_html.escape(str(value));note=_html.escape(str(note));explain=_html.escape(str(explain or note),quote=True)
    st.markdown(f'<div class="pcn-hcard"><div class="pcn-hlabel">{label} <abbr title="{explain}" style="cursor:help;text-decoration:none;color:#6591a2;font-size:1rem">ⓘ</abbr></div><div class="pcn-hvalue">{value}</div><div class="pcn-hfoot">{note}</div></div>',unsafe_allow_html=True)


def concise_money(v):
    try:
        f=float(v)
        if f>=1_000_000_000:return f'{f/1_000_000_000:,.2f}'.replace(',',' ').replace('.',',')+' mil M'
        if f>=1_000_000:return f'{f/1_000_000:,.2f}'.replace(',',' ').replace('.',',')+' M'
        return f'{f:,.0f}'.replace(',',' ')
    except (TypeError,ValueError):return '—'


def panel_intro(title,subtitle):
    st.markdown('<div class="pcn-hero"><h2>'+title+'</h2><p>'+subtitle+'</p></div>',unsafe_allow_html=True)


def secret_vagas():
    """[ [VAGAS_PAGAMENTO] ] não é TOML válido; usar [[VAGAS_PAGAMENTO]]."""
    try:
        value=st.secrets.get('VAGAS_PAGAMENTO',[])
        return [dict(x) for x in value] if isinstance(value,(list,tuple)) else []
    except (FileNotFoundError,KeyError,RuntimeError,TypeError):return []


def get_data(base,token):
    with st.spinner("A sincronizar dados de cinco formulários Kobo..."):
        fontes,estados=carregar(base,token)
        data=consolidar(fontes)
        try:
            previstos,estado=ler_csv_media(base,token,FORMULARIOS['pagamentos_recentes'][1])
        except (KoboError,Exception) as e:
            # A falha de uma lista externa não impede as restantes áreas de funcionar.
            previstos=[];estado=f"Indisponível: {type(e).__name__}. Verificar anexo e servidor."
        data=enriquecer_previsoes(data,previstos)
        configuracao=secret_vagas()
        periodos,conflitos=preparar_vagas(data["pagamentos"],configuracao)
        consolidado=construir_indice(data)
        consolidado=incluir_identidades_das_listas(data,consolidado)
        fichas=resumo_por_pessoa(data,consolidado)
        return {'raw':data,'previstos':consolidado,'fichas':fichas,'estado':estados,'media':estado,
                'atualizado':datetime.now(timezone.utc).strftime('%d/%m/%Y, %H:%M UTC'),
                'periodos':periodos,'conflitos_vaga':conflitos,'vagas_configuradas':bool(configuracao)}


token=secret('KOBO_TOKEN')
base=secret('KOBO_BASE_URL','https://kf.kobotoolbox.org') or 'https://kf.kobotoolbox.org'
if not token:
    st.error('Configura KOBO_TOKEN nas Secrets. Nunca coloques o token no GitHub.')
    st.stop()
if not base.startswith('https://'):
    st.error('KOBO_BASE_URL deve começar por https://.')
    st.stop()

viewer=False
with st.sidebar:
    st.markdown('## PCN · Seguimento')
    st.caption('PAP · Compensações · Reclamações')
    st.divider()
    opcoes=[
        'Visão geral','Ficha individual do PAP','Bens e compensações','Pagamentos e vagas',
        'Reclamações e tratamentos','Qualidade dos dados','Fontes e atualização']
    simbolos={'Visão geral':'▦  Visão geral','Ficha individual do PAP':'♙  Ficha individual do PAP',
    'Bens e compensações':'♧  Bens e compensações','Pagamentos e vagas':'▤  Pagamentos e vagas',
    'Reclamações e tratamentos':'◎  Reclamações e tratamentos','Qualidade dos dados':'◇  Qualidade dos dados',
    'Fontes e atualização':'↔  Fontes e atualização'}
    pagina=st.radio('Navegação',opcoes,label_visibility='collapsed',format_func=lambda v:simbolos.get(v,v))
    st.divider()
    st.caption('Obrigações PCN e PRAE · Pagamento PCN')
    if st.button('↻  Sincronizar Kobo',use_container_width=True):
        st.session_state.pop('pcn_data',None)
        st.session_state.pop('pcn_at',None)
        st.rerun()


# Só os dados da própria sessão. Uma nova sessão consulta novamente o Kobo.
if 'pcn_data' not in st.session_state or time.monotonic()-st.session_state.get('pcn_at',0)>300:
    try:
        st.session_state['pcn_data']=get_data(base,token)
        st.session_state['pcn_at']=time.monotonic()
    except Exception as exc:
        st.error('Falha ao preparar a informação do Kobo. Verifica a página de logs do Streamlit.')
        st.caption('Erro técnico: '+type(exc).__name__+'. Consulta os logs privados do Streamlit Cloud para detalhes.')
        st.stop()

p=st.session_state['pcn_data']; r=p['raw']; s=r['stats']
prev=p['previstos']; fichas=p['fichas']; pagos=r['pagamentos']; bens=r['bens']
status=p['estado']; falhas=[x for x in status if x.get('Estado')!='Ligado']


if falhas:
    st.warning(f"{len(falhas)} de 5 ligações Kobo indisponíveis. Alguns indicadores são parciais; consulta 'Fontes e atualização'.")

if pagina=='Visão geral':
    st.markdown('<div class="pcn-hero"><div class="pcn-kicker" style="color:#b0d9dd">PROJETO DE CONECTIVIDADE NORTE</div><h2>Compensações e reassentamento · Lote I</h2><p>Estrada Safim – Bula – São Vicente – Antotinha | Origem PCN / PRAE · Entidade pagadora PCN</p></div>',unsafe_allow_html=True)
    # O filtro da vaga altera as métricas de pagamentos; o universo PAP não muda.
    sl1,sl2,sl3,sl4,sl5=st.columns([1.1,1.1,1.1,1.1,1])
    vagas=sorted({str(x.get('Vaga') or 'Por identificar') for x in pagos})
    vaga=sl1.selectbox('Vaga de pagamento',['Todas']+vagas,key='kpi_vaga')
    origens=sorted({str(x.get('Origem') or 'Não indicada') for x in prev})
    origem=sl2.selectbox('Origem da compensação',['PCN e PRAE']+origens,key='kpi_origem')
    tipos=sorted({categoria_bem(str(x.get('Categoria') or '')+' '+str(x.get('Bem') or '')) for x in prev})
    tipo=sl3.selectbox('Tipo de bem',['Todos']+tipos,key='kpi_tipo')
    local=sl4.selectbox('Localização',['Todas']+sorted({str(x.get('Localidade')) for x in prev if x.get('Localidade')}),key='kpi_local')
    numero_bens=sl5.selectbox('N.º bens do PAP',['Todos','1','2','3','4 ou mais'],key='kpi_num_bens')
    fin=[x for x in prev if (origem=='PCN e PRAE' or str(x.get('Origem') or 'Não indicada')==origem)
        and (tipo=='Todos' or categoria_bem(str(x.get('Categoria') or '')+' '+str(x.get('Bem') or ''))==tipo)
        and (local=='Todas' or str(x.get('Localidade'))==local)]
    contagem_bens=Counter(b.get('PAP') for b in bens if b.get('PAP'))
    pap_scope=None
    if numero_bens!='Todos':
        pap_scope={x['ID'] for x in r['pessoas'] if ((contagem_bens.get(x['ID'],0)>=4)
            if numero_bens=='4 ou mais' else contagem_bens.get(x['ID'],0)==int(numero_bens))}
        fin=[x for x in fin if x.get('PAP associado') in pap_scope]
    ps,sem_classe=filtrar_pagamentos(pagos,prev,vaga=vaga,origem=origem,tipo=tipo,local=local,pap_ids=pap_scope)
    metricas=metricas_pagamentos(ps)
    valor=metricas['liquidado']
    pay_paps={x.get('PAP') for x in ps if (x.get('Montante (FCFA)') or 0)>0 and x.get('PAP') not in ('','Por conciliar',None)}
    if sem_classe:
        st.caption(f'{len(sem_classe)} pagamento(s) sem categoria/origem/localização demonstrada não entram na seleção detalhada. Consulta Pagamentos para os totais globais.')
    pap_atualizados={x.get('ID') for x in r['pessoas'] if x.get('PAR')=='Atualizado'}
    pap_novos={x['ID'] for x in r['pessoas'] if x.get('PAR')!='Atualizado'}
    pap_total=len(r['pessoas'])
    # A seleção de vaga não altera o universo mestre.
    pagamentos_sem_pap=sum(1 for x in pagos if (x.get('Montante (FCFA)') or 0)>0 and x.get('PAP') in ('Por conciliar','',None))
    if pagamentos_sem_pap:st.warning(f'{pagamentos_sem_pap} pagamento(s) positivo(s) sem identificação de beneficiário reconciliada; a contagem de PAP pagos poderá estar incompleta.')
    c1,c2,c3,c4=st.columns(4)
    with c1:headline_card('Total de PAP',f'{pap_total:,}'.replace(',',' '),'Universo operacional: atualização + listas + pagamentos', 'União operacional de pessoas únicas do PAR atualizado, listas definitivas e dois formulários de pagamentos. Correspondências ambíguas continuam sujeitas a revisão.')
    with c2:headline_card('PAP que receberam',str(len(pay_paps)),'Pessoas únicas com pagamento positivo', 'Um PAP conta uma vez, mesmo que tenha recebido várias operações em vagas diferentes.')
    with c3:headline_card('Montante liquidado',concise_money(valor)+' FCFA','Soma de pagamentos efetivos','Só montantes positivos dos dois formulários Kobo; não é o valor previsto.')
    with c4:headline_card('Compensações previstas',concise_money(sum(float(x.get('Previsto (FCFA)') or 0) for x in fin))+' FCFA','Valores constantes das listas disponibilizadas', 'Valores das listas recentes; não equivalem ao saldo ainda por pagar.')
    if len(pay_paps)>pap_total:st.error('Incoerência: PAP pagos acima do universo operacional. Rever identidades e pagamentos.')
    if not prev:st.info('A lista financeira do Kobo ainda não está acessível; os PAP das novas listas e as compensações previstas podem estar incompletos.')
    elif any(x.get('Estado associação','').startswith('Identidade adicional') for x in prev):
        st.caption('O universo integra identidades ainda por validar. Não é um cadastro definitivo: a confirmação de correspondências pode ajustar a contagem.')
    st.markdown('<div style="height:13px"></div>',unsafe_allow_html=True)
    c1,c2,c3,c4=st.columns(4)
    with c1:headline_card('PAP da atualização',len(pap_atualizados),'Pessoas únicas verificadas no formulário do PAR')
    with c2:headline_card('PAP adicionais',len(pap_novos),'Identidades adicionais ou provisórias das listas e pagamentos')
    with c3:headline_card('Operações de pagamento',sum((x.get('Montante (FCFA)') or 0)>0 for x in ps),'Cada liquidação registada é uma operação','Um PAP pode receber várias vezes por bens ou momentos diferentes; não eliminar operações válidas.')
    with c4:headline_card('Reclamações registadas',len(r['reclamacoes']),'Seguimento em página própria')
    # Visualizações executivas
    left,right=st.columns([1.25,1],gap='large')
    with left:
        section('Distribuição das compensações por tipo')
        if fin:
            df=pd.DataFrame(fin)
            df['Categoria de bem']=[categoria_bem(str(x.get('Categoria') or '')+' '+str(x.get('Bem') or '')) for x in fin]
            df['Previsto (FCFA)']=pd.to_numeric(df['Previsto (FCFA)'],errors='coerce').fillna(0)
            agg=df.groupby('Categoria de bem',as_index=False)['Previsto (FCFA)'].sum().sort_values('Previsto (FCFA)')
            fig=px.bar(agg,x='Previsto (FCFA)',y='Categoria de bem',orientation='h',text_auto='.2s',color_discrete_sequence=['#197C83'])
            fig.update_layout(height=320,margin=dict(l=8,r=28,t=10,b=15),plot_bgcolor='white',paper_bgcolor='rgba(0,0,0,0)',xaxis_title='FCFA',yaxis_title='')
            st.plotly_chart(fig,use_container_width=True)
        else:st.info('Sem avaliações para esta seleção.')
    with right:
        section('PAP por número de registos de bens no PAR')
        n_bens=Counter(x.get('PAP') for x in bens if x.get('PAP'))
        # Mostrar bens efetivamente inventariados. Recibos não são contados como bens físicos.
        faixas=Counter(('1 registo' if n==1 else '2 registos' if n==2 else '3 registos' if n==3 else '4 ou mais registos') for n in n_bens.values())
        sem_inventario=len(r['pessoas'])-len(n_bens)
        if sem_inventario>0:faixas['Sem inventário PAR']=sem_inventario
        if faixas:
            fig=px.pie(names=list(faixas),values=list(faixas.values()),hole=.66,color_discrete_sequence=['#0F4563','#22939B','#75C2B7','#D6A65E'])
            fig.update_layout(height=320,margin=dict(l=5,r=5,t=6,b=10),legend=dict(orientation='h',y=-.2,x=0,font_size=10))
            st.plotly_chart(fig,use_container_width=True)
        else:st.info('Sem bens associados nesta sincronização.')
    if fin:
        mapa_origem=defaultdict(float)
        for x in fin:mapa_origem[x.get('Origem') or 'Não indicada']+=float(x.get('Previsto (FCFA)') or 0)
        if len(mapa_origem)>1:
            section('Compensações previstas por projeto de origem','O PCN efetua o pagamento; a origem da obrigação permanece PCN ou PRAE.')
            origem_df=pd.DataFrame([{'Origem':k,'Previsto (FCFA)':v} for k,v in mapa_origem.items()])
            fg=px.bar(origem_df,x='Origem',y='Previsto (FCFA)',text_auto='.2s',color_discrete_sequence=['#147987'])
            fg.update_layout(height=255,margin=dict(l=5,r=5,t=6,b=10),plot_bgcolor='white',paper_bgcolor='rgba(0,0,0,0)')
            st.plotly_chart(fg,use_container_width=True)
    left,right=st.columns([1.25,1],gap='large')
    with left:
        section('Montante pago por vaga — seleção atual')
        if pagos:
            groups=defaultdict(float)
            for x in ps:
                if (x.get('Montante (FCFA)') or 0)>0:groups[str(x.get('Vaga') or 'Por identificar')]+=float(x['Montante (FCFA)'])
            vals=pd.DataFrame([{'Vaga':k,'Liquidado (FCFA)':v} for k,v in groups.items()])
            fig=px.bar(vals,x='Vaga',y='Liquidado (FCFA)',text_auto='.2s',color_discrete_sequence=['#176083'])
            fig.update_layout(height=290,margin=dict(l=5,r=5,t=8,b=22),plot_bgcolor='white',paper_bgcolor='rgba(0,0,0,0)',xaxis_title='',yaxis_title='FCFA')
            st.plotly_chart(fig,use_container_width=True)
        else:st.info('Ainda sem pagamentos disponíveis.')
    with right:
        section('Principais motivos das reclamações')
        cont=Counter(x.get('Motivo') for x in r['reclamacoes'] if x.get('Privacidade')!='Reservada')
        if cont:
            mdf=pd.DataFrame([{'Motivo':k,'Casos':v} for k,v in cont.most_common(5)]).sort_values('Casos')
            fig=px.bar(mdf,x='Casos',y='Motivo',orientation='h',text='Casos',color_discrete_sequence=['#147987'])
            fig.update_layout(height=290,margin=dict(l=2,r=10,t=5,b=5),plot_bgcolor='white',paper_bgcolor='rgba(0,0,0,0)',xaxis_title='',yaxis_title='')
            st.plotly_chart(fig,use_container_width=True)
        else:st.info('Sem motivos publicáveis.')
    with st.expander('Como interpretar os indicadores'):
        st.write('**Total de PAP:** união de pessoas identificadas na atualização, nas listas atuais e nos pagamentos; não é a soma de submissões. **PAP compensados:** pessoas únicas com pelo menos uma operação positiva. **Operações:** um PAP pode ter vários pagamentos. **Bens:** quantidades registadas no inventário; subsistência é componente de compensação. **Previsto:** não equivale a saldo por pagar. **Vagas:** são classificadas por indicação explícita ou por intervalos aprovados de datas.')
        st.caption('Atualizado: '+p['atualizado']+' · Dados Kobo')

elif pagina=='Ficha individual do PAP':
    panel_intro('Ficha do PAP','Identificação, bens afetados, compensações e pagamentos num único lugar.')
    if not fichas:st.warning('Ainda não há identidades carregadas.')
    else:
        query=st.text_input('Pesquisar pelo nome, ID, código do PAP ou localidade',placeholder='Introduz um nome ou código...')
        filtro=st.selectbox('Situação da confirmação',['Todos','Atualizado','Sem atualização PAR'])
        candidatos=[x for x in fichas if (filtro=='Todos' or x.get('PAR')==filtro)]
        if query:
            q=nome(query)
            candidatos=[x for x in candidatos if q in nome(' '.join(str(x.get(k,'')) for k in ('Nome','ID','Código PAP','Localidade')))]
        st.caption(f'{len(candidatos)} identidade(s) encontradas. IDs operacionais provisórios; não são identificadores definitivos de cadastro.')
        if candidatos:
            opcoes={x['ID']:x for x in candidatos}
            chosen=st.selectbox('Selecionar PAP',list(opcoes),format_func=lambda x:f"{opcoes[x]['Nome']}  ·  {opcoes[x].get('Código PAP','')}  ·  {x}")
            row=opcoes[chosen]
            st.subheader(row.get('Nome','(sem nome)'))
            st.caption(f"ID operativo {chosen} · {row.get('PAR','')} · {row.get('Registos fonte',0)} referência(s) nas fontes")
            c1,c2,c3,c4=st.columns(4)
            c1.metric('Registos de bens PAR',row['N.º bens PAR'],help='Entradas do inventário; uma entrada pode representar várias árvores ou unidades.')
            c2.metric('Pagamentos registados',row['N.º pagamentos'])
            c3.metric('Valor recebido',money(row['Liquidado registado (FCFA)']))
            c4.metric('Compensações previstas associadas',row['Referências financeiras associadas'])
            with st.container(border=True):
                st.markdown('**Identificação**')
                st.write({'Código histórico':row.get('Código PAP') or '—','Região':row.get('Região') or '—',
                          'Sector':row.get('Sector') or '—','Localidade':row.get('Localidade') or '—'})
            tabs=st.tabs(['Bens afetados','Compensações previstas','Pagamentos recebidos','Referências da identidade'])
            with tabs[0]:table([x for x in bens if x.get('PAP')==chosen],height=330)
            with tabs[1]:
                rows=[x for x in prev if x.get('PAP associado')==chosen]
                table(rows,height=330)
                if not rows:st.caption('A ausência de correspondência não significa ausência de direito. Novas listas podem ainda não estar associadas ao PAP confirmado.')
            with tabs[2]:
                rows=[x for x in pagos if x.get('PAP')==chosen]
                table(rows,height=330)
                st.caption('Só são somados a esta ficha os pagamentos cuja identidade foi associada de forma suficientemente forte.')
            with tabs[3]:
                source=next((x for x in r['pessoas'] if x['ID']==chosen),{})
                st.caption('Os códigos históricos são preservados no motor de conciliação; os identificadores técnicos não são publicados.')

elif pagina=='Bens e compensações':
    panel_intro('Bens e compensações','Inventário dos bens afetados e valores previstos por tipo de perda.')
    itens_categorias=categorias_roster(bens)
    quantidades=Counter(x.get('PAP') for x in bens if x.get('PAP'))
    q1,q2,q3=st.columns(3)
    q1.metric('PAP com inventário PAR',len(quantidades),help='PAP com pelo menos uma entrada de bem registada na atualização.')
    q2.metric('PAP com 2+ entradas de bens',sum(n>=2 for n in quantidades.values()))
    q3.metric('Categorias de bens',len(set(x['Categoria'] for x in itens_categorias)))
    nb=st.selectbox('Número de bens afetados por PAP',['Todos','1','2','3','4 ou mais'],key='filtro_n_bens')
    cats=st.multiselect('Categorias de bens',['Árvores','Infraestruturas','Terrenos','Subsistência e rendimentos','Outros bens'],key='cats_bens')
    def bem_valido(x):
        n=quantidades.get(x.get('PAP'),0)
        return (not cats or x.get('Categoria') in cats) and (nb=='Todos' or nb=='4 ou mais' and n>=4 or nb!='4 ou mais' and n==int(nb))
    itens_categorias=[x for x in itens_categorias if bem_valido(x)]
    with st.expander('PAP por número de bens / compensações'):
        por_comp=Counter(x.get('PAP associado') for x in prev if x.get('PAP associado'))
        labels={x.get('ID'):x.get('Nome') for x in fichas}
        resumo_bens=[]
        for pid in sorted(set(quantidades)|set(por_comp)):
            n=quantidades.get(pid,0)
            if nb!='Todos' and (n<4 if nb=='4 ou mais' else n!=int(nb)):
                continue
            resumo_bens.append({'PAP':pid,'Nome':labels.get(pid,'PAP sem atualização'), 'Bens no PAR':n, 'Compensações previstas':por_comp.get(pid,0)})
        table(resumo_bens,height=320)
    # Síntese de perdas por categoria: contagens de entradas e quantidade física, quando disponível.
    if itens_categorias:
        linhas_categoria=defaultdict(lambda:{'Entradas':0,'PAP':set(),'Unidades identificadas':0,'Sem quantidade':0})
        for b in itens_categorias:
            k=b['Categoria'];x=linhas_categoria[k];x['Entradas']+=1;x['PAP'].add(b.get('PAP'))
            q=quantidade_bem(b)
            if q is None:x['Sem quantidade']+=1
            else:x['Unidades identificadas']+=q
        df_cat=pd.DataFrame([{'Categoria':k,'Registos de bens':v['Entradas'],'PAP':len(v['PAP']),
           'Quantidade indicada':v['Unidades identificadas'],'Sem quantidade informada':v['Sem quantidade']} for k,v in linhas_categoria.items()])
        section('Perdas por categoria','Entradas do inventário e quantidades declaradas são medidas distintas.')
        fig=px.bar(df_cat.sort_values('Registos de bens'),x='Registos de bens',y='Categoria',orientation='h',text='Registos de bens',color_discrete_sequence=['#16838a'])
        fig.update_layout(height=270,margin=dict(l=4,r=5,t=5,b=5),plot_bgcolor='white',paper_bgcolor='rgba(0,0,0,0)')
        st.plotly_chart(fig,use_container_width=True)
        with st.expander('Quantidades físicas e cobertura por categoria'):
            table(df_cat.to_dict('records'),height=265)
    tab_b,tab_p=st.tabs(['Inventário de bens','Lista financeira prevista'])
    with tab_b:
        st.metric('Registos de bens apresentados',len(itens_categorias))
        rows=itens_categorias
        with st.expander('Consultar inventário detalhado'):
            table(rows,height=440)
            export(rows,'PCN_bens_par.csv','export_bens')
    with tab_p:
        if prev:
            a,b,c=st.columns(3)
            projeto=a.selectbox('Origem da compensação',['Todas']+sorted(set(str(x.get('Origem') or '') for x in prev)))
            categoria=b.selectbox('Categoria',['Todas']+sorted(set(str(x.get('Categoria') or '') for x in prev)))
            estado=c.selectbox('Associação',['Todas']+sorted(set(str(x.get('Estado associação') or '') for x in prev)))
            rows=[x for x in prev if (projeto=='Todas' or x.get('Origem')==projeto) and (categoria=='Todas' or x.get('Categoria')==categoria) and (estado=='Todas' or x.get('Estado associação')==estado)]
            a,b,c=st.columns(3)
            a.metric('Referências',len(rows))
            b.metric('Previsto nas referências',money(sum(x.get('Previsto (FCFA)') or 0 for x in rows)))
            c.metric('Com PAP associado',sum(bool(x.get('PAP associado')) for x in rows))
            table(rows,height=450)
            export(rows,'PCN_compensacoes_previstas.csv','export_prev')
        else:st.warning('A lista de recibos da Media Kobo ainda não foi obtida. O inventário PAR continua disponível.')

elif pagina=='Pagamentos e vagas':
    panel_intro('Pagamentos e vagas','Evolução dos pagamentos realizados e das vagas de compensação.')
    a,b,c=st.columns(3)
    a.metric('Operações positivas',s.get('pagamentos_positivos',0))
    b.metric('Montante liquidado registado',money(s.get('pago',0)))
    c.metric('Pagamentos com vaga explícita',sum(x.get('Vaga') not in ('','Por identificar',None) for x in pagos))
    c1,c2,c3=st.columns(3)
    source=c1.selectbox('Formulário de origem',['Todos']+sorted(set(x.get('Fonte') for x in pagos)))
    vag=c2.selectbox('Vaga',['Todas']+sorted(set(str(x.get('Vaga') or 'Por identificar') for x in pagos)))
    estat=c3.selectbox('Liquidação',['Todos','Liquidado','Montante a verificar'])
    rows=[x for x in pagos if (source=='Todos' or x.get('Fonte')==source) and (vag=='Todas' or str(x.get('Vaga'))==vag) and (estat=='Todos' or x.get('Liquidação')==estat)]
    mm=metricas_pagamentos(rows)
    k1,k2,k3,k4=st.columns(4)
    k1.metric('PAP pagos na seleção',mm['pap_pagos'],help='Beneficiários únicos identificados com pagamento positivo.')
    k2.metric('Operações liquidadas',mm['operacoes'],help='Uma pessoa pode receber em mais de uma operação.')
    k3.metric('Valor liquidado',money(mm['liquidado']))
    k4.metric('PAP com vários pagamentos',mm['repetidos_pap'],help='Nem todo pagamento repetido é duplicação indevida.')
    if mm['sem_identidade']:
        st.warning(f"{mm['sem_identidade']} operação(ões) positiva(s) sem identidade associada; a cobertura de PAP pode estar subestimada.")
    if rows:
        por_vaga=defaultdict(lambda:{'operações':0,'montante':0,'PAP':set()})
        for pag in rows:
            if (pag.get('Montante (FCFA)') or 0)<=0:continue
            key=str(pag.get('Vaga') or 'Por identificar')
            v=por_vaga[key];v['operações']+=1;v['montante']+=pag['Montante (FCFA)']
            if pag.get('PAP') not in ('','Por conciliar',None):v['PAP'].add(pag['PAP'])
        dados_vaga=[{'Vaga':k,'PAP pagos':len(x['PAP']),'Operações':x['operações'],
                     'Liquidado (FCFA)':x['montante']} for k,x in por_vaga.items()]
        section('Cobertura e montantes por vaga','Pessoas únicas, operações e valores não devem ser confundidos.')
        table(dados_vaga,height=230)
    with st.expander('Consultar operações individuais'):
        table(rows,height=420)
        export(rows,'PCN_pagamentos.csv','export_pay')
    section('Cronologia dos pagamentos')
    st.caption('Os períodos abaixo são identificados pelas datas observadas e devem ser validados antes de serem designados como vagas oficiais.')
    table(p.get('periodos',[]),height=230)
    if p.get('vagas_configuradas'):
        st.success('Intervalos de vagas definidos nas Secrets da aplicação.')
    else:
        st.caption('Para associar períodos às vagas oficiais, configurar [[VAGAS_PAGAMENTO]] nas Secrets, com nome, inicio e fim. O formulário antigo pode conter mais de uma vaga.')
    if p.get('conflitos_vaga'):
        with st.expander(f"Datas e vagas contraditórias ({len(p['conflitos_vaga'])})"):
            table(p['conflitos_vaga'],height=240)
    if pagos:
        df_cr=pd.DataFrame([{'Data':interpretar_data(x.get('Data')),'Montante':x.get('Montante (FCFA)') or 0} for x in pagos])
        df_cr=df_cr[df_cr['Data'].notna() & (df_cr['Montante']>0)]
        if not df_cr.empty:
            df_cr['Mês']=pd.to_datetime(df_cr['Data']).dt.to_period('M').astype(str)
            evol=df_cr.groupby('Mês',as_index=False)['Montante'].sum()
            fig=px.bar(evol,x='Mês',y='Montante',color_discrete_sequence=['#167b88'])
            fig.update_layout(height=270,xaxis_title='',yaxis_title='Liquidado (FCFA)',margin=dict(l=0,r=8,t=8,b=0))
            st.plotly_chart(fig,use_container_width=True)
    st.caption('Pagamentos repetidos à mesma pessoa podem ser legítimos; o controlo de duplicações deve ser feito por obrigação e referência de operação.')

elif pagina=='Reclamações e tratamentos':
    panel_intro('Reclamações e respostas','Que problemas são comunicados, qual o seu tratamento e que soluções foram aplicadas.')
    reclam=r['reclamacoes']
    publicas=[x for x in reclam if x.get('Privacidade')!='Reservada']
    ss=estado_reclamacoes(r)
    concluidas={'Resolvida','Não procedente','Arquivada'}
    finalizadas=sum(x.get('Situação') in concluidas for x in reclam)
    sem_seguimento=sum(not x.get('N.º tratamentos') for x in reclam)
    a,b,c,d=st.columns(4)
    a.metric('Recebidas',len(reclam),help='Total de reclamações registadas no Kobo, incluindo casos reservados.')
    b.metric('Com seguimento',ss['com_tratamento'],help='Reclamações com pelo menos um registo correspondente de tratamento.')
    c.metric('Com desfecho final',finalizadas,help='Resultado resolvida, não procedente ou estado arquivada. Não confundir com apenas terem seguimento.')
    d.metric('Sem seguimento registado',sem_seguimento,help='Não foi encontrada uma ficha de tratamento ligada ao registo inicial.')
    if reclam:
        st.caption(f"{sum(x.get('Privacidade')=='Reservada' for x in reclam)} casos reservados incluídos apenas nos totais. Os motivos e localizações destes casos não são publicados.")
    # Resumo informativo; não divulgar texto livre, reclamantes, códigos ou dados sensíveis.
    col1,col2=st.columns([1.35,1],gap='large')
    with col1:
        section('Principais motivos das reclamações','Classificação retirada das categorias e subcategorias do formulário.')
        motivos=Counter(x['Motivo'] for x in publicas)
        if motivos:
            df_m=pd.DataFrame([{'Motivo':k,'Reclamações':v} for k,v in motivos.most_common(12)])
            fig=px.bar(df_m.sort_values('Reclamações'),x='Reclamações',y='Motivo',orientation='h',text='Reclamações',color_discrete_sequence=['#147987'])
            fig.update_layout(height=max(310,34*len(df_m)+75),margin=dict(l=5,r=18,t=8,b=5),xaxis_title='N.º de reclamações',yaxis_title='',plot_bgcolor='white',paper_bgcolor='rgba(0,0,0,0)')
            st.plotly_chart(fig,use_container_width=True)
        else:st.info('Sem temas publicáveis nesta seleção.')
    with col2:
        section('Situação do tratamento','Resultado registado no formulário de seguimento.')
        estados=Counter(x.get('Situação') or 'Por classificar' for x in publicas)
        if estados:
            dfe=pd.DataFrame([{'Situação':k,'Casos':v} for k,v in estados.items()])
            fig=px.pie(dfe,names='Situação',values='Casos',hole=.64,color_discrete_sequence=['#15877c','#e1ab56','#3a7194','#a1b6c3','#c87c76'])
            fig.update_layout(height=320,margin=dict(l=4,r=4,t=5,b=10),legend=dict(orientation='h',y=-.22,x=0,font_size=10))
            st.plotly_chart(fig,use_container_width=True)
        else:st.info('Sem estados publicáveis.')
    section('O que foi feito para responder às reclamações')
    resolucoes=Counter()
    for x in publicas:
        for part in str(x.get('Remediação') or '').split(', '):
            if part and part!='Não especificada':resolucoes[part]+=1
    if resolucoes:
        cols=st.columns(min(len(resolucoes),4))
        for i,(k,v) in enumerate(resolucoes.most_common(4)):
            cols[i].metric(k,v)
    else:st.caption('Não há remediações suficientemente classificadas nos dados disponíveis.')
    col_geo,col_projeto=st.columns(2,gap='large')
    with col_geo:
        section('Localidades com mais reclamações')
        local_counts=Counter(x.get('Localidade') or 'Não indicada' for x in publicas)
        if local_counts:
            lloc=pd.DataFrame([{'Localidade':k,'Casos':v} for k,v in local_counts.most_common(8)]).sort_values('Casos')
            fig=px.bar(lloc,x='Casos',y='Localidade',orientation='h',text='Casos',color_discrete_sequence=['#267b97'])
            fig.update_layout(height=280,margin=dict(l=2,r=10,t=10,b=5),xaxis_title='',yaxis_title='',plot_bgcolor='white',paper_bgcolor='rgba(0,0,0,0)')
            st.plotly_chart(fig,use_container_width=True)
        else:st.info('Sem localidades públicas identificadas.')
    with col_projeto:
        section('Relação com o projeto')
        sim=sum(norm(x.get('Relacionado com o projeto'))=='sim' for x in publicas)
        nao=sum(norm(x.get('Relacionado com o projeto'))=='nao' for x in publicas)
        indisponivel=len(publicas)-sim-nao
        st.metric('Relacionadas com o projeto',sim)
        st.metric('Não relacionadas / por confirmar',nao+indisponivel,
                  help='O formulário permite registar reclamações não relacionadas com o projeto; estas não devem ser confundidas com reclamações de compensações.')
    section('Consulta das reclamações não reservadas','A tabela apresenta assunto, resposta e localização sem códigos internos nem identificação dos reclamantes.')
    c1,c2,c3=st.columns(3)
    temas=sorted(set(x['Tema'] for x in publicas if x.get('Tema')))
    filt_tema=c1.selectbox('Tema',['Todos']+temas,key='r_tema')
    filtro_situacao=c2.selectbox('Situação',['Todas']+sorted(set(x.get('Situação') or 'Não indicada' for x in publicas)),key='r_sit')
    filtro_local=c3.selectbox('Localidade',['Todas']+sorted(set(x.get('Localidade') or '' for x in publicas if x.get('Localidade'))),key='r_local')
    rr=[x for x in publicas if (filt_tema=='Todos' or x.get('Tema')==filt_tema)
        and (filtro_situacao=='Todas' or x.get('Situação')==filtro_situacao)
        and (filtro_local=='Todas' or x.get('Localidade')==filtro_local)]
    colunas=['Data','Tema','Motivo','Situação','Ação realizada','Remediação','SLA cumprido','Região','Sector','Localidade']
    table(rr,cols=colunas,height=440)
    st.caption('As descrições livres podem conter nomes e outras informações pessoais; por isso são usadas na gestão interna, mas não são publicadas automaticamente. Os códigos internos servem apenas para conciliar registo e tratamento.')
    if ss['tratamentos_orfaos']:
        st.caption(f"Controlo interno: {ss['tratamentos_orfaos']} tratamento(s) ainda sem correspondência no registo de reclamações.")

elif pagina=='Qualidade dos dados':
    panel_intro('Qualidade dos dados','Registos com identificação por confirmar e possíveis correspondências.')
    a,b,c,d=st.columns(4)
    a.metric('Pares suspeitos',len(r.get('duplicados',[])))
    b.metric('PAP sem atualização PAR',s.get('pap_sem_par',0))
    c.metric('Pendências de dados',len(r.get('pendencias',[])))
    d.metric('Códigos repetidos na lista',len(r.get('repetidos_lista',[])))
    # Indicadores de impacto: além de contar problemas, mostrar pagamentos/valores afetados.
    n_sem=sum((v.get('Montante (FCFA)') or 0)>0 and v.get('PAP') in ('','Por conciliar',None) for v in pagos)
    v_sem=sum((v.get('Montante (FCFA)') or 0) for v in pagos if (v.get('Montante (FCFA)') or 0)>0 and v.get('PAP') in ('','Por conciliar',None))
    av1,av2,av3=st.columns(3)
    av1.metric('Pagamentos sem PAP associado',n_sem)
    av2.metric('Valor desses pagamentos',money(v_sem))
    av3.metric('Componentes sem PAP associado',sum(not x.get('PAP associado') for x in prev))
    st.caption('Os alertas não equivalem automaticamente a erros ou pagamentos indevidos; identificam casos que exigem conferência.')
    t1,t2,t3,t4=st.tabs(['Identidades','Pendências','Submissões repetidas','Códigos dos recibos'])
    with t1:
        table(r.get('duplicados',[]),height=410)
        export(r.get('duplicados',[]),'PCN_possiveis_duplicados.csv','export_dup')
    with t2:table(r.get('pendencias',[]),height=380)
    with t3:table(r.get('duplicados_submissoes',[]),height=380)
    with t4:table(r.get('repetidos_lista',[]),height=380)
    st.warning('Um possível duplicado não deve ser fundido só pelo nome. Rever documento, telefone, códigos antigos e natureza dos bens antes de confirmar a identidade.')

elif pagina=='Fontes e atualização':
    panel_intro('Fontes e atualização','Situação da sincronização dos formulários KoboToolbox.')
    table(status,height=280)
    esperado={'Atualização do PAR':234,'Registo de Pagamentos — Lote I':297,
        'Pagamentos — formulário recente':110,'Registo de reclamações':145,
        'Seguimento e tratamento de reclamações':81}
    st.caption('Comparação informativa com o último conjunto de quantidades confirmado pela coordenação; divergências podem resultar de novos registos.')
    comparacao=[{'Fonte':e['Fonte'],'Último número de referência':esperado.get(e['Fonte']),
      'Atual Kobo':e.get('Submissões'),'Diferença':((e.get('Submissões') or 0)-esperado[e['Fonte']] if e.get('Estado')=='Ligado' else None)} for e in status if e['Fonte'] in esperado]
    table(comparacao,height=250)
    st.markdown('**Lista de compensações anexada ao formulário recente**')
    st.info(p['media'])
    st.caption('Servidor configurado: '+base)
    st.caption('Atualização através de fontes KoboToolbox.')

    st.info('Os dados são consultados por API. Não é necessário publicar Excel ou dados dos PAP no GitHub. O carregamento é atualizado a cada cinco minutos ou através do comando Sincronizar Kobo.')

st.divider()
st.caption('PCN · Monitorização das compensações e reclamações · Dados atualizados a partir do KoboToolbox.')
