"""PCN — Sistema Integrado de Seguimento V6.
Versão web monolítica: não importa ficheiros auxiliares locais.
Token e passwords apenas em Secrets do Streamlit Cloud.
"""
from __future__ import annotations

# === ACESSO KOBO (antigo kobo_api.py) ===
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


# === RECONCILIAÇÃO (antigo motor.py) ===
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
        pap = procurar(rec, "idpap", "id_pap", "codigo_pap")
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


# === INTERFACE STREAMLIT (antigo app.py) ===
"""Sistema Integrado de Seguimento PCN — apenas Streamlit Web.
Dados lidos exclusivamente da API Kobo, sem ficheiros locais de PAP.
"""
from datetime import datetime, timezone
import hmac
import os
import time
import pandas as pd
import streamlit as st

st.set_page_config(page_title="PCN | Seguimento de PAP", page_icon="📋", layout="wide")
st.markdown("""<style>
.block-container {padding-top: 1.55rem; max-width: 1450px;}
[data-testid="stMetric"] {border: 1px solid #d7dee7; border-radius: 9px; padding: 12px;}
</style>""", unsafe_allow_html=True)


def segredo(chave: str) -> str:
    try:
        return str(st.secrets.get(chave, os.getenv(chave, ""))).strip()
    except (FileNotFoundError, KeyError):
        return str(os.getenv(chave, "")).strip()


def autenticar():
    pw=segredo("APP_PASSWORD")
    if not pw:
        st.error("Acesso bloqueado: define APP_PASSWORD nas Secrets do Streamlit Cloud.")
        st.stop()
    if st.session_state.get("autenticado"):
        return
    st.title("PCN — Acesso reservado")
    st.info("Sistema com informações pessoais e financeiras dos PAP. Acesso exclusivo a utilizadores autorizados.")
    with st.form("acesso"):
        entrada=st.text_input("Palavra-passe", type="password")
        enviar=st.form_submit_button("Entrar", type="primary")
    if enviar:
        viewer=segredo("VIEWER_PASSWORD")
        if hmac.compare_digest(entrada.encode("utf-8"),pw.encode("utf-8")):
            st.session_state["autenticado"]=True
            st.session_state["perfil"]="gestao"
            st.rerun()
        elif viewer and not hmac.compare_digest(viewer.encode("utf-8"),pw.encode("utf-8")) and hmac.compare_digest(entrada.encode("utf-8"),viewer.encode("utf-8")):
            st.session_state["autenticado"]=True
            st.session_state["perfil"]="consulta"
            st.rerun()
        else: st.error("Palavra-passe incorreta.")
    st.stop()


def dataframe(dados, colunas=None, height=300):
    if not dados:
        st.caption("Não existem registos nesta secção com os dados disponíveis.")
        return
    df=pd.DataFrame(dados)
    if colunas: df=df[[c for c in colunas if c in df.columns]]
    st.dataframe(df, use_container_width=True, height=height, hide_index=True)


def fcfa(v):
    if v is None:return "—"
    return f"{float(v):,.0f}".replace(",", " ") + " FCFA"


def baixar(dados, titulo, ficheiro, key):
    if dados:
        csv=pd.DataFrame(dados).to_csv(index=False).encode("utf-8-sig")
        st.download_button(titulo,data=csv,file_name=ficheiro,mime="text/csv",key=key)


def filtro_por_pap(lista, codigo):
    return [row for row in lista if row.get("PAP")==codigo]


autenticar()
token=segredo("KOBO_TOKEN")
base=segredo("KOBO_BASE_URL") or "https://kf.kobotoolbox.org"
if not token:
    st.error("Configura KOBO_TOKEN nas Secrets do Streamlit Cloud. Não o coloques no GitHub.")
    st.stop()
if not base.startswith("https://"):
    st.error("KOBO_BASE_URL tem de começar por https://.")
    st.stop()

with st.sidebar:
    st.title("PCN · Seguimento")
    st.caption("PAP · compensações · pagamentos · reclamações")
    if st.button("Atualizar dados Kobo", use_container_width=True):
        st.session_state.pop("pacote",None)
        st.session_state.pop("carregado_em",None)
        st.rerun()
    if st.button("Terminar sessão", use_container_width=True):
        for k in ("autenticado","perfil","pacote","carregado_em"):
            st.session_state.pop(k,None)
        st.rerun()
    st.divider()
    st.caption("Origem: API KoboToolbox v2. Sem carregamento de Excel/ZIP ou gravação de bases de dados no repositório.")

# Dados privados são mantidos somente na sessão do utilizador; nunca em st.cache_data.
if "pacote" not in st.session_state or time.monotonic()-st.session_state.get("carregado_em",0)>300:
    with st.spinner("A consultar as cinco fontes Kobo…"):
        fontes,estados=carregar(base,token)
        resultado=consolidar(fontes)
        try:
            previstos,estado_media=ler_csv_media(base,token,FORMULARIOS["pagamentos_recentes"][1])
        except KoboError as exc:
            previstos,estado_media=[],"Erro na lista de recibos: "+str(exc)
        resultado=enriquecer_previsoes(resultado,previstos)
        st.session_state["pacote"]={"resultado":resultado,"estados":estados,"estado_media":estado_media,
                                    "instante":datetime.now(timezone.utc).strftime("%d/%m/%Y %H:%M UTC")}
        st.session_state["carregado_em"]=time.monotonic()

pack=st.session_state["pacote"]
r=pack["resultado"]
consulta = st.session_state.get("perfil")=="consulta"
erros=[e for e in pack["estados"] if e["Estado"] != "Ligado"]
st.title("Sistema Integrado de Seguimento — PCN")
st.caption("Atualização: " + pack["instante"] + " · Consulta por API · Valores em FCFA")
if erros:
    st.error(f"Atenção: {len(erros)} de 5 fontes Kobo não foram carregadas. Indicadores e totais são PARCIAIS. Consulta «Estado das ligações».")
else:
    st.success("As cinco fontes Kobo responderam. A correspondência entre PAP continua sujeita a revisão dos casos ambíguos.", icon="✅")

if consulta:
    st.subheader("Indicadores agregados — consulta")
    st.caption("Acesso restrito a totais agregados; dados pessoais e exportações não são apresentados.")
    ss=r["stats"]
    c1,c2,c3=st.columns(3)
    c1.metric("Identidades operacionais provisórias",ss["pap"])
    c2.metric("Registos de pagamento liquidados",ss["pagamentos_positivos"])
    c3.metric("Total registado como pago",fcfa(ss["pago"]))
    c1,c2,c3=st.columns(3)
    c1.metric("Reclamações",ss["reclamacoes"])
    c2.metric("Tratamentos",ss["tratamentos"])
    c3.metric("Referências previstas",ss.get("referencias_previstas",0))
    st.caption("Pagamentos históricos não são descontados automaticamente dos valores previstos de 2026. Indicadores provisórios em caso de falha nas ligações Kobo.")
    st.stop()

abas=st.tabs(["Visão geral", "Ficha individual do PAP", "Pagamentos", "Bens e compensações", "Reclamações", "Qualidade dos dados", "Ligações Kobo"])

with abas[0]:
    s=r["stats"]
    a,b,c,d=st.columns(4)
    a.metric("Identidades operacionais",str(s["pap"]))
    b.metric("Sem atualização PAR",str(s["pap_sem_par"]))
    c.metric("Pagamentos liquidados",str(s["pagamentos_positivos"]))
    d.metric("Montante pago registado",fcfa(s["pago"]))
    a,b,c=st.columns(3)
    a.metric("Bens no PAR",str(s["bens"]))
    b.metric("Reclamações",str(s["reclamacoes"]))
    c.metric("Tratamentos",str(s["tratamentos"]))
    if r.get("previsoes"):
        st.metric("Previsto nas listas de recibos (não deduzido)",fcfa(s.get("total_previsto",0)))
        contagem=pd.DataFrame(r["previsoes"]).groupby(["Origem","Categoria"],dropna=False)["Previsto (FCFA)"].sum()
        st.bar_chart(contagem, horizontal=True)
    st.info("Uma submissão não é necessariamente um PAP distinto. O registo do pagamento com montante positivo equivale a compensação liquidada. A vaga do formulário histórico não é inferida automaticamente.")
    st.markdown("**PAP presentes no sistema**")
    dataframe([{k:v for k,v in row.items() if k != "Observações"} for row in r["pessoas"]],height=320)

with abas[1]:
    pessoas=r["pessoas"]
    if not pessoas:
        st.warning("Nenhum PAP encontrado nas fontes de identificação e pagamentos disponíveis.")
    else:
        q=st.text_input("Pesquisar nome, ID, documento, telefone ou código PAP",key="pesq_pap")
        resultados=[p for p in pessoas if not q or any(q.casefold() in str(p.get(k,"")).casefold()
                       for k in ("ID","Nome","Documento","Telefone","Código PAP"))]
        st.caption(f"{len(resultados)} identidade(s) encontrada(s). Correspondências duvidosas não são fundidas automaticamente.")
        if resultados:
            mapa={p["ID"]:p for p in resultados}
            ident=st.selectbox("Selecionar ficha",options=list(mapa),
                              format_func=lambda k:f"{mapa[k]['Nome']} · {k} · {mapa[k]['PAR']}")
            p=mapa[ident]
            st.subheader(p["Nome"])
            info={k:v for k,v in p.items() if k!="Observações"}
            c1,c2,c3=st.columns(3)
            for c,k in ((c1,"ID"),(c2,"Código PAP"),(c3,"PAR")):
                c.text_input(k, value=str(info.get(k,"")),disabled=True)
            c1,c2,c3=st.columns(3)
            for c,k in ((c1,"Documento"),(c2,"Telefone"),(c3,"Localidade")):
                c.text_input(k,value=str(info.get(k,"")),disabled=True)
            bp=filtro_por_pap(r["bens"],ident)
            pp=filtro_por_pap(r["pagamentos"],ident)
            previsto=[]
            st.markdown("**Bens afetados**")
            dataframe(bp,height=230)
            st.markdown("**Pagamentos registados (liquidados quando positivos)**")
            dataframe(pp,height=230)
            st.metric("Total recebido registado",fcfa(sum(x["Montante (FCFA)"] for x in pp if x["Montante (FCFA)"] and x["Montante (FCFA)"]>0)))
            st.caption("Sem valor global de saldo: não é seguro subtrair pagamentos históricos de avaliações de bens não conciliadas por obrigação.")
            st.markdown("**Referências de origem**")
            st.code("\n".join(p["Observações"]),language="text")
            st.caption("As reclamações são pesquisáveis pelo seu ID. Não são ligadas ao PAP apenas por coincidência de nome do reclamante.")

with abas[2]:
    df=r["pagamentos"]
    c1,c2=st.columns(2)
    tipo=c1.selectbox("Origem do pagamento",["Todas","Pagamento histórico","Pagamento recente"])
    vaga=c2.selectbox("Situação do montante",["Todos","Liquidado","Montante a verificar"])
    vis=[x for x in df if (tipo=="Todas" or x["Fonte"]==tipo) and (vaga=="Todos" or x["Liquidação"]==vaga)]
    st.metric("Total de pagamentos filtrados",fcfa(sum(x["Montante (FCFA)"] for x in vis if x["Montante (FCFA)"] and x["Montante (FCFA)"]>0)))
    dataframe(vis,height=440)
    baixar(vis,"Exportar pagamentos (CSV)","PCN_pagamentos.csv","exp_pag")
    st.caption("Cada submissão distinta é um pagamento, mesmo que a mesma pessoa apareça várias vezes. Apenas IDs técnicos repetidos na mesma fonte são deduplicados.")

with abas[3]:
    st.subheader("Compensações previstas — listas da Media Kobo")
    st.caption("A lista de recibos representa montantes previstos; a confirmação de pagamento é feita nas submissões Kobo. Não há dedução automática do histórico sem prova da mesma obrigação.")
    dataframe(r.get("previsoes",[]),height=340)
    baixar(r.get("previsoes",[]),"Exportar lista prevista (CSV)","PCN_compensacoes_previstas.csv","exp_prev")
    st.subheader("Inventário de bens afetados no PAR")
    dataframe(r["bens"],height=440)
    baixar(r["bens"],"Exportar inventário (CSV)","PCN_bens.csv","exp_bens")
    st.warning("A atualização do PAR pode estar incompleta: os novos PAP e os seus bens podem constar apenas de outras listas ainda não integradas. Não considerar ausência de bens como prova de inexistência de direito.")

with abas[4]:
    st.markdown("**Registo de reclamações e estado do tratamento**")
    dataframe(r["reclamacoes"],height=400)
    st.markdown("**Histórico de tratamentos**")
    dataframe(r["tratamentos"],height=300)
    st.caption("Categorias sensíveis/confidenciais são ocultadas. Os tratamentos são conciliados pelo ID da reclamação.")

with abas[5]:
    st.metric("Pares para verificar (nome coincidente)",str(len(r["duplicados"])))
    dataframe(r["duplicados"],height=300)
    st.markdown("**Outras pendências**")
    dataframe(r["pendencias"],height=200)
    st.markdown("**IDs técnicos repetidos**")
    dataframe(r["duplicados_submissoes"],height=160)
    baixar(r["duplicados"],"Exportar correspondências a confirmar", "PCN_identidades_a_confirmar.csv","exp_conf")
    st.info("Uma coincidência de nome é apenas um alerta, não uma prova de identidade. Para confirmar, confrontar documentos, contactos, códigos e registos originais.")

with abas[6]:
    st.markdown("**Estado das ligações Kobo**")
    dataframe(pack["estados"],height=310)
    st.caption("Servidor: "+base+" · A consulta respeita a paginação da API. Token guardado somente nas Secrets.")
    st.info("Lista de compensações (Media Kobo): "+pack.get("estado_media","não consultada"))
    st.markdown("**Formulários configurados**")
    dataframe([{"Fonte":label,"UID":uid} for label,uid in FORMULARIOS.values()],height=220)
    st.info("A lista de recibos é lida pela API de Media do formulário recente, se o ficheiro 'lista_pagamentos_vaga2.csv' estiver anexado com esse nome. A atualização de submissões e da lista é independente.")

st.divider()
st.caption("Versão Web limpa · Uso interno PCN · Sem dados pessoais no GitHub · Reconciliação operacional sujeita a validação")
