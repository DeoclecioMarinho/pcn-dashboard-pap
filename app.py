"""PCN · Sistema Integrado V6 — Web profissional. Código autónomo e sem dados privados.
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
        "data": txt(procurar(rec, "_submission_time", "end", "data_pagamento", "start")),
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
            "Vaga": (txt(procurar(obs["raw"],"vaga_pagamento", "vaga", "onda_pagamento", "fase_pagamento")) or "Por identificar"),
            "Bens/Componentes": txt(procurar(obs["raw"],"Tipos_de_ativos_compensados", "tipos_de_ativos", "tipo_de_compensacao")),
            "Meio": txt(procurar(obs["raw"],"Forma_de_pagamento", "forma_de_pagamento")),
            "Código recibo": txt(procurar(obs["raw"],"codigo_recibo", "idpap", "id_pap", "codigo_pap", "numero_recibo")),
            "Recibo": txt(procurar(obs["raw"],"foto_recibo", "numero_recibo", "referencia_recibo"))}


def _id_reclamacao(rec:dict) -> str:
    return txt(procurar(rec, "id_reclamacao", "ID_Reclama_o_id_reclamacao", "numero_recla"))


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
    for i, r in enumerate(fontes.get("reclamacoes",[])):
        if not isinstance(r,dict):continue
        confid=norm(procurar(r,"confidencial")) in ("sim","yes","true","1")
        category=txt(procurar(r,"categoria_principal"))
        detalhes=" ".join(txt(procurar(r,x)) for x in ("social_tipo","ambiental_tipo","outro_tipo"))
        privacy=confid or any(s in norm(category+" "+detalhes) for s in ("vbg", "violencia", "abuso", "exploracao_sexual", "assedio_sexual"))
        complaints.append({"ID reclamação":_id_reclamacao(r),"Data":txt(procurar(r,"data_registo","_submission_time")),
                           "Região":txt(procurar(r,"regiao")),"Sector":txt(procurar(r,"sector")),
                           "Localidade":txt(procurar(r,"localidade")),
                           "Categoria": "Reservada" if privacy else category,
                           "Estado":"Registada", "Prioridade": "Reservada" if privacy else txt(procurar(r,"prioridade_nivel")),
                           "Privacidade": "Reservada" if privacy else "Normal",
                           "Referência":referencia(r,"reclamacoes",i)})
    for i,r in enumerate(fontes.get("tratamentos",[])):
        if not isinstance(r,dict):continue
        trat.append({"ID reclamação":_id_reclamacao(r),"Estado":txt(procurar(r,"estado","resultado")),
                     "Data":txt(procurar(r,"data_resolucao","_submission_time")),
                     "Responsável":txt(procurar(r,"responsavel_cgr", "responsavel")),
                     "Referência":referencia(r,"tratamentos",i)})
    por_recl=defaultdict(list)
    for t in trat:
        if t["ID reclamação"]: por_recl[t["ID reclamação"]].append(t)
    for c in complaints:
        matches=por_recl.get(c["ID reclamação"],[])
        if matches:
            c["Estado"]=matches[-1]["Estado"] or "Com seguimento"
            c["N.º tratamentos"]=len(matches)
        else:c["N.º tratamentos"]=0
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
    previsoes=[]; codigos=set(); repetidos=[]
    for i,x in enumerate(itens):
        codigo=txt(x.get("codigo_recibo"))
        if not codigo: continue
        if codigo in codigos:
            repetidos.append({"Código":codigo,"Problema":"Repetição do código na lista de recibos"})
            continue
        codigos.add(codigo)
        previsoes.append({"Código recibo":codigo,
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
    resultado["previsoes"]=previsoes
    resultado["repetidos_lista"]=repetidos
    resultado["stats"]["referencias_previstas"]=len(previsoes)
    resultado["stats"]["total_previsto"]=sum(x["Previsto (FCFA)"] or 0 for x in previsoes)
    # Não ligar a pessoa por nome, nem substituir o ID histórico pelo ID de lista.
    por_codigo={}
    for pag in resultado["pagamentos"]:
        codigo=pag.get("Código recibo", "")
        if codigo: por_codigo.setdefault(codigo,[]).append(pag)
    for x in previsoes:
        pag=por_codigo.get(x["Código recibo"],[])
        x["Pagamento registado com mesmo código"] = sum(y["Montante (FCFA)"] or 0 for y in pag if y["Montante (FCFA)"] is not None and y["Montante (FCFA)"]>0)
        x["Correspondência"] = ("Código coincidente — confirmar obrigação" if pag else "Sem ligação financeira demonstrada")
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
        refs=[_n(x.get('Código recibo')), _n(x.get('Código mestre origem'))]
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
        recebido=x.get('Pagamento registado com mesmo código') or 0
        x['Montante por código (FCFA)']=recebido
        if previsto is None:
            x['Situação obrigação']='Avaliação não disponível'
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
    """Exibe PAP recentes não atualizados sem os declarar confirmados no PAR.

    Associa apenas registos com documento+nome ou telefone+nome idênticos;
    sem isso, conserva uma identidade provisória por recibo.
    """
    created={}
    for rec in previsoes:
        if rec.get('PAP associado'):
            continue
        name=nome(rec.get('Nome'))
        doc=documento(rec.get('Documento'))
        phone=str(rec.get('Telefone') or '')
        code=str(rec.get('Código recibo') or '')
        if name and doc: key='DOC|'+doc+'|'+name
        elif name and phone: key='TEL|'+phone+'|'+name
        else: key='REC|'+code
        if key not in created:
            uid='PAP-LISTA-'+sha256(key.encode('utf-8')).hexdigest()[:10].upper()
            person={'ID':uid,'Nome':rec.get('Nome') or '(sem nome)',
                'Documento':doc,'Telefone':phone,'Código PAP':code,
                'Região':rec.get('Região') or '','Sector':rec.get('Sector') or '',
                'Localidade':rec.get('Localidade') or '',
                'PAR':'Sem atualização PAR','Registos fonte':0,'Observações':[]}
            created[key]=person
            resultado['pessoas'].append(person)
        pers=created[key]
        pers['Registos fonte']+=1
        pers['Observações'].append('lista_recibos:'+code)
        rec['PAP associado']=pers['ID']
        rec['Estado associação']='Identidade provisória — somente lista recente'
    resultado['stats']['pap']=len(resultado['pessoas'])
    resultado['stats']['pap_sem_par']=sum(p.get('PAR')!='Atualizado' for p in resultado['pessoas'])
    return previsoes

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


st.set_page_config(page_title="PCN | Sistema Integrado V6", page_icon="📊", layout="wide", initial_sidebar_state="expanded")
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


def login():
    pw=secret("APP_PASSWORD")
    if not pw:
        st.error("Acesso reservado. Configura APP_PASSWORD nas Secrets do Streamlit.")
        st.stop()
    if st.session_state.get('logged'):
        return
    st.markdown('<div class="pcn-kicker">Unidade de Gestão do Projeto</div>', unsafe_allow_html=True)
    st.title("PCN · Sistema Integrado de Seguimento")
    st.caption("Acesso reservado aos dados dos PAP, compensações, pagamentos e reclamações.")
    with st.form('login'):
        entered=st.text_input("Palavra-passe",type="password")
        submitted=st.form_submit_button("Entrar",type="primary")
    if submitted:
        viewer=secret("VIEWER_PASSWORD")
        if hmac.compare_digest(entered.encode(),pw.encode()):
            st.session_state['logged']=True;st.session_state['role']='gestao';st.rerun()
        elif viewer and not hmac.compare_digest(viewer.encode(),pw.encode()) and hmac.compare_digest(entered.encode(),viewer.encode()):
            st.session_state['logged']=True;st.session_state['role']='consulta';st.rerun()
        else:
            st.error("Palavra-passe incorreta.")
    st.stop()


def money(v):
    try:
        if v is None or pd.isna(v):return "—"
        return f"{float(v):,.0f}".replace(","," ")+" FCFA"
    except (ValueError,TypeError):return "—"


def table(rows, cols=None, key=None, height=380):
    if rows is None or len(rows)==0:
        st.info("Não há registos disponíveis para os filtros atuais.")
        return pd.DataFrame()
    df=pd.DataFrame(rows)
    if cols: df=df[[c for c in cols if c in df.columns]]
    st.dataframe(df,hide_index=True,use_container_width=True,height=height,key=key)
    return df


def export(rows,filename,key,label="Exportar CSV"):
    if not rows:return
    st.download_button(label,pd.DataFrame(rows).to_csv(index=False).encode('utf-8-sig'),
                       file_name=filename,mime='text/csv',key=key)


def section(title,detail=None):
    st.subheader(title)
    if detail:st.caption(detail)


def headline_card(label,value,note=''):
    import html as _html
    label=_html.escape(str(label));value=_html.escape(str(value));note=_html.escape(str(note))
    st.markdown(f'<div class="pcn-hcard"><div class="pcn-hlabel">{label}</div><div class="pcn-hvalue">{value}</div><div class="pcn-hfoot">{note}</div></div>',unsafe_allow_html=True)


def concise_money(v):
    try:
        f=float(v)
        if f>=1_000_000_000:return f'{f/1_000_000_000:,.2f}'.replace(',',' ').replace('.',',')+' mil M'
        if f>=1_000_000:return f'{f/1_000_000:,.2f}'.replace(',',' ').replace('.',',')+' M'
        return f'{f:,.0f}'.replace(',',' ')
    except (TypeError,ValueError):return '—'


def panel_intro(title,subtitle):
    st.markdown('<div class="pcn-hero"><h2>'+title+'</h2><p>'+subtitle+'</p></div>',unsafe_allow_html=True)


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
        consolidado=construir_indice(data)
        consolidado=incluir_identidades_das_listas(data,consolidado)
        fichas=resumo_por_pessoa(data,consolidado)
        return {'raw':data,'previstos':consolidado,'fichas':fichas,'estado':estados,'media':estado,
                'atualizado':datetime.now(timezone.utc).strftime('%d/%m/%Y, %H:%M UTC')}


login()
token=secret('KOBO_TOKEN')
base=secret('KOBO_BASE_URL','https://kf.kobotoolbox.org') or 'https://kf.kobotoolbox.org'
if not token:
    st.error('Configura KOBO_TOKEN nas Secrets. Nunca coloques o token no GitHub.')
    st.stop()
if not base.startswith('https://'):
    st.error('KOBO_BASE_URL deve começar por https://.')
    st.stop()

role=st.session_state.get('role','gestao')
viewer=role=='consulta'
with st.sidebar:
    st.markdown('## PCN · Seguimento')
    st.caption('Compensações · PAP · Reclamações')
    st.divider()
    opcoes=['Visão geral'] if viewer else [
        'Visão geral','Ficha individual do PAP','Bens e compensações','Pagamentos e vagas',
        'Reclamações e tratamentos','Qualidade e duplicações','Ligações Kobo']
    simbolos={'Visão geral':'▦  Visão geral','Ficha individual do PAP':'♙  Ficha individual do PAP',
    'Bens e compensações':'♧  Bens e compensações','Pagamentos e vagas':'▤  Pagamentos e vagas',
    'Reclamações e tratamentos':'◎  Reclamações e tratamentos','Qualidade e duplicações':'◇  Qualidade e duplicações',
    'Ligações Kobo':'↔  Ligações Kobo'}
    pagina=st.radio('Navegação',opcoes,label_visibility='collapsed',format_func=lambda v:simbolos.get(v,v))
    st.divider()
    st.caption('Origem das obrigações: PCN e PRAE')
    st.caption('Entidade pagadora: PCN')
    if st.button('↻  Sincronizar Kobo',use_container_width=True):
        st.session_state.pop('pcn_data',None)
        st.session_state.pop('pcn_at',None)
        st.rerun()
    if st.button('Terminar sessão',use_container_width=True):
        for k in ('logged','role','pcn_data','pcn_at'):st.session_state.pop(k,None)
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

st.markdown('<div class="pcn-kicker">PCN / PRAE · Sistema de seguimento V6</div>',unsafe_allow_html=True)
if falhas:
    st.warning(f"{len(falhas)} de 5 ligações Kobo indisponíveis. Alguns indicadores são parciais; consulta 'Ligações Kobo'.")

if pagina=='Visão geral':
    panel_intro('Situação das compensações · PCN',
        'Painel executivo do Lote I · Reabilitação Safim–Bula–São Vicente–Antotinha · Origem PCN e PRAE, entidade pagadora PCN.')
    st.caption('Atualização das fontes: '+p['atualizado']+' · Dados consultados diretamente no KoboToolbox')
    if not prev:st.info('A lista financeira prevista não foi obtida do anexo Media. Os valores previstos e a distribuição por origem podem estar incompletos.')
    confirmados=sum(x.get('PAR')=='Atualizado' for x in r['pessoas'])
    pessoas_pag={x.get('PAP') for x in pagos if (x.get('Montante (FCFA)') or 0)>0 and x.get('PAP') not in ('','Por conciliar',None)}
    cards=[('Identidades com atualização PAR',f'{confirmados:,}'.replace(',',' '),'Identidades operacionais com atualização PAR'),
           ('Operações de pagamento',f"{s.get('pagamentos_positivos',0):,}".replace(',',' '),'Submissões com valor positivo no Kobo'),
           ('Montante liquidado',concise_money(s.get('pago',0))+' FCFA','Todas as operações positivas dos formulários'),
           ('Reclamações recebidas',f"{s.get('reclamacoes',0):,}".replace(',',' '),'Registos do mecanismo de reclamações')]
    slots=st.columns(4)
    for col,(label,value,note) in zip(slots,cards):
        with col:headline_card(label,value,note)
    st.markdown('<div style="height:13px"></div>',unsafe_allow_html=True)
    d1,d2,d3,d4=st.columns(4)
    with d1:headline_card('Bens registados no PAR',s.get('bens',0),'Itens do roster, não pessoas')
    with d2:headline_card('Referências de compensação',s.get('referencias_previstas',0),'Recibos previstos, não PAP únicos')
    with d3:headline_card('Montante previsto',concise_money(s.get('total_previsto',0))+' FCFA','Avaliações recentes, não saldo financeiro')
    with d4:headline_card('PAP com pagamentos associados',len(pessoas_pag),'Associação operacional; evitar dupla contagem')
    st.markdown('<div style="height:12px"></div>',unsafe_allow_html=True)
    st.markdown('<div class="pcn-eyeline">A situação financeira separa <b>valores previstos</b> de <b>pagamentos liquidados</b>. Não são períodos ou universos necessariamente equivalentes; por isso não se calcula uma taxa global de execução sem conciliação.</div>',unsafe_allow_html=True)

    left,right=st.columns([1.3,1],gap='large')
    with left:
        section('Compensações previstas por tipo','Distribuição financeira das avaliações recentes')
        if prev:
            df=pd.DataFrame(prev)
            df['Previsto (FCFA)']=pd.to_numeric(df['Previsto (FCFA)'],errors='coerce').fillna(0)
            agg=df.groupby('Categoria',dropna=False)['Previsto (FCFA)'].sum().sort_values().reset_index()
            fig=px.bar(agg,y='Categoria',x='Previsto (FCFA)',orientation='h',text_auto='.2s',
                labels={'Categoria':'','Previsto (FCFA)':'Montante previsto (FCFA)'},color_discrete_sequence=['#247e8b'])
            fig.update_traces(marker_line_width=0,textposition='outside',cliponaxis=False)
            fig.update_layout(height=340,margin=dict(l=5,r=35,t=8,b=20),plot_bgcolor='white',paper_bgcolor='rgba(0,0,0,0)',showlegend=False)
            st.plotly_chart(fig,use_container_width=True)
        else:st.info('À espera do CSV de compensações na Media Kobo.')
    with right:
        section('Origem das compensações','O PCN é responsável pelo pagamento de ambas')
        if prev:
            df=pd.DataFrame(prev)
            grouped=df.groupby('Origem',dropna=False)['Previsto (FCFA)'].sum().reset_index()
            grouped['Origem']=grouped['Origem'].replace('', 'Não indicada')
            fig=px.pie(grouped,values='Previsto (FCFA)',names='Origem',hole=.69,
                color_discrete_sequence=['#154a68','#66b3ad','#c6a166'])
            fig.update_traces(textinfo='percent+label',textposition='outside')
            fig.update_layout(height=340,margin=dict(l=5,r=5,t=8,b=10),showlegend=False)
            st.plotly_chart(fig,use_container_width=True)
        else:st.info('Origem financeira indisponível.')
    l2,r2=st.columns([1.3,1],gap='large')
    with l2:
        section('Pagamentos liquidados por formulário','O formulário histórico pode conter mais de uma vaga')
        if pagos:
            pg=pd.DataFrame(pagos)
            pg['Montante (FCFA)']=pd.to_numeric(pg['Montante (FCFA)'],errors='coerce').fillna(0).clip(lower=0)
            agg=pg.groupby('Fonte',dropna=False)['Montante (FCFA)'].sum().reset_index()
            fig=px.bar(agg,x='Fonte',y='Montante (FCFA)',text_auto='.3s',color_discrete_sequence=['#1c5976'])
            fig.update_layout(height=290,margin=dict(l=5,r=5,t=6,b=30),plot_bgcolor='white',paper_bgcolor='rgba(0,0,0,0)',xaxis_title='',yaxis_title='FCFA')
            st.plotly_chart(fig,use_container_width=True)
        else:st.info('Não foram encontrados pagamentos acessíveis.')
    with r2:
        section('Reclamações e tratamento','Seguimento associado pelo código da reclamação')
        rr=estado_reclamacoes(r)
        labels=['Com tratamento identificado','Sem tratamento identificado']
        values=[rr['com_tratamento'],rr['sem_tratamento']]
        if sum(values):
            fig=px.pie(names=labels,values=values,hole=.69,color_discrete_sequence=['#2e908d','#d9a65e'])
            fig.update_traces(textinfo='percent',textposition='inside')
            fig.update_layout(height=255,margin=dict(l=0,r=0,t=0,b=2),legend=dict(orientation='h',y=-.13,x=0,font_size=10))
            st.plotly_chart(fig,use_container_width=True)
        else:st.info('Sem reclamações acessíveis.')
        st.caption(f"{rr['tratamentos_orfaos']} tratamento(s) sem reclamação associada no conjunto consultado")
    st.divider()
    section('Pontos de atenção para a coordenação','Controlos importantes sem transformar a página inicial numa lista de dados')
    a,b,c=st.columns(3)
    with a:st.info(f"**{s.get('pap_sem_par',0)} identidades sem atualização PAR**\n\nIncluem PAP das listas recentes e identidades ainda por ligar.")
    with b:st.info(f"**{len(r.get('duplicados',[]))} pares de possível duplicação**\n\nA repetição do nome não é suficiente para fundir dois PAP.")
    with c:st.info(f"**{len(falhas)} fontes Kobo com erro**\n\nConsultar a área Ligações Kobo se algum indicador estiver parcial.")

elif pagina=='Ficha individual do PAP':
    panel_intro('Ficha individual do PAP','Uma pessoa, vários bens, várias compensações e vários pagamentos — sem apagar os registos originais.')
    if not fichas:st.warning('Ainda não há identidades carregadas.')
    else:
        query=st.text_input('Pesquisar pelo nome, ID, código do PAP, documento, telefone ou localidade',placeholder='Introduz um nome ou código...')
        filtro=st.selectbox('Situação da confirmação',['Todos','Atualizado','Sem atualização PAR'])
        candidatos=[x for x in fichas if (filtro=='Todos' or x.get('PAR')==filtro)]
        if query:
            q=nome(query)
            candidatos=[x for x in candidatos if q in nome(' '.join(str(x.get(k,'')) for k in ('Nome','ID','Código PAP','Documento','Telefone','Localidade')))]
        st.caption(f'{len(candidatos)} identidade(s) encontradas. IDs operacionais provisórios; não são identificadores definitivos de cadastro.')
        if candidatos:
            opcoes={x['ID']:x for x in candidatos}
            chosen=st.selectbox('Selecionar PAP',list(opcoes),format_func=lambda x:f"{opcoes[x]['Nome']}  ·  {opcoes[x].get('Código PAP','')}  ·  {x}")
            row=opcoes[chosen]
            st.subheader(row.get('Nome','(sem nome)'))
            st.caption(f"ID operativo {chosen} · {row.get('PAR','')} · {row.get('Registos fonte',0)} referência(s) nas fontes")
            c1,c2,c3,c4=st.columns(4)
            c1.metric('Bens no PAR',row['N.º bens PAR'])
            c2.metric('Pagamentos registados',row['N.º pagamentos'])
            c3.metric('Valor recebido',money(row['Liquidado registado (FCFA)']))
            c4.metric('Compensações previstas associadas',row['Referências financeiras associadas'])
            with st.container(border=True):
                st.markdown('**Identificação**')
                st.write({'Código histórico':row.get('Código PAP') or '—','Documento':row.get('Documento') or '—',
                          'Telefone':row.get('Telefone') or '—','Região':row.get('Região') or '—',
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
                for ref in source.get('Observações',[]):st.code(ref)
                st.caption('Reclamações sem identificador comum não são associadas apenas pela coincidência do nome.')

elif pagina=='Bens e compensações':
    panel_intro('Bens afetados e compensações','Inventário do PAR confirmado e reavaliações recentes são fontes distintas.')
    tab_b,tab_p=st.tabs(['Inventário de bens','Lista financeira prevista'])
    with tab_b:
        st.metric('Linhas de bens registadas',len(bens))
        tipos=sorted(set(str(x.get('Tipo') or '') for x in bens if x.get('Tipo')))
        chosen=st.multiselect('Tipo de bem',tipos,default=[])
        rows=[x for x in bens if not chosen or x.get('Tipo') in chosen]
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
    panel_intro('Pagamentos e vagas','Registos Kobo com montante positivo são tratados como compensações liquidadas.')
    a,b,c=st.columns(3)
    a.metric('Operações positivas',s.get('pagamentos_positivos',0))
    b.metric('Montante liquidado registado',money(s.get('pago',0)))
    c.metric('Pagamentos com vaga explícita',sum(x.get('Vaga') not in ('','Por identificar',None) for x in pagos))
    c1,c2,c3=st.columns(3)
    source=c1.selectbox('Formulário de origem',['Todos']+sorted(set(x.get('Fonte') for x in pagos)))
    vag=c2.selectbox('Vaga',['Todas']+sorted(set(str(x.get('Vaga') or 'Por identificar') for x in pagos)))
    estat=c3.selectbox('Liquidação',['Todos','Liquidado','Montante a verificar'])
    rows=[x for x in pagos if (source=='Todos' or x.get('Fonte')==source) and (vag=='Todas' or str(x.get('Vaga'))==vag) and (estat=='Todos' or x.get('Liquidação')==estat)]
    st.metric('Valor filtrado',money(sum(x.get('Montante (FCFA)') or 0 for x in rows if (x.get('Montante (FCFA)') or 0)>0)))
    table(rows,height=490)
    export(rows,'PCN_pagamentos.csv','export_pay')
    st.info('O formulário histórico foi utilizado em vários momentos. Não se atribui automaticamente a 1.ª vaga aos seus pagamentos. Vários pagamentos ao mesmo PAP podem ser legítimos.')

elif pagina=='Reclamações e tratamentos':
    panel_intro('Reclamações e respetivo tratamento','Ligações pelo código da reclamação; registos sensíveis protegidos.')
    ss=estado_reclamacoes(r)
    a,b,c,d=st.columns(4)
    a.metric('Reclamações',ss['registadas'])
    b.metric('Com seguimento',ss['com_tratamento'])
    c.metric('Sem tratamento identificado',ss['sem_tratamento'])
    d.metric('Tratamentos sem ligação',ss['tratamentos_orfaos'])
    codigo=st.text_input('Pesquisar pelo código da reclamação ou localização')
    rr=[x for x in r['reclamacoes'] if not codigo or codigo.casefold() in ' '.join(str(x.get(k,'')) for k in ('ID reclamação','Região','Sector','Localidade')).casefold()]
    table(rr,height=360)
    if rr:
        ids=sorted(set(str(x.get('ID reclamação') or '') for x in rr if x.get('ID reclamação')))
        if ids:
            escolhido=st.selectbox('Consultar histórico de tratamento',ids)
            tratamento=[x for x in r['tratamentos'] if str(x.get('ID reclamação') or '')==escolhido]
            section('Etapas de tratamento — '+escolhido)
            table(tratamento,height=275)
    st.caption('Uma reclamação pode ter vários tratamentos. Uma reclamação sem tratamento identificado pode estar pendente de sincronização ou não ter sido acompanhada neste formulário.')

elif pagina=='Qualidade e duplicações':
    panel_intro('Qualidade dos dados','Revisão concentrada nos conflitos, sem eliminar registos nem juntar pessoas apenas por nomes iguais.')
    a,b,c,d=st.columns(4)
    a.metric('Pares suspeitos',len(r.get('duplicados',[])))
    b.metric('PAP sem atualização PAR',s.get('pap_sem_par',0))
    c.metric('Pendências de dados',len(r.get('pendencias',[])))
    d.metric('Códigos repetidos na lista',len(r.get('repetidos_lista',[])))
    t1,t2,t3,t4=st.tabs(['Identidades','Pendências','Submissões repetidas','Códigos dos recibos'])
    with t1:
        table(r.get('duplicados',[]),height=410)
        export(r.get('duplicados',[]),'PCN_possiveis_duplicados.csv','export_dup')
    with t2:table(r.get('pendencias',[]),height=380)
    with t3:table(r.get('duplicados_submissoes',[]),height=380)
    with t4:table(r.get('repetidos_lista',[]),height=380)
    st.warning('Um possível duplicado não deve ser fundido só pelo nome. Rever documento, telefone, códigos antigos e natureza dos bens antes de confirmar a identidade.')

elif pagina=='Ligações Kobo':
    panel_intro('Fontes Kobo e sincronização','Diagnóstico de acesso aos cinco formulários e ao CSV de compensações previsto.')
    table(status,height=280)
    st.markdown('**Lista de compensações anexada ao formulário recente**')
    st.info(p['media'])
    st.caption('Servidor configurado: '+base)
    st.caption('A chave KOBO_TOKEN está nas Secrets e não é apresentada na interface.')
    form=[{'Fonte':label,'UID':uid} for label,uid in FORMULARIOS.values()]
    table(form,height=270)
    st.info('Os dados são consultados por API. Não é necessário publicar Excel ou dados dos PAP no GitHub. O carregamento é atualizado a cada cinco minutos ou através do comando Sincronizar Kobo.')

st.divider()
st.caption('PCN/PRAE · V6 integral reconstruída · Apenas para uso interno · Os IDs calculados em sessão são provisórios e requerem registo mestre persistente para serem definitivos.')
