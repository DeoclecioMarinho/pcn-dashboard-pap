"""PCN/PRAE V6 integral — aplicação Web autónoma.
As camadas Kobo API, conciliação e análise estão incorporadas nesta versão
para evitar incompatibilidades com módulos antigos no repositório GitHub.
"""
from __future__ import annotations
import sys as _pcn_sys
import types as _pcn_types

_pcn_kobo_api = _pcn_types.ModuleType('kobo_api')
_pcn_kobo_api.__file__ = "<incorporado:kobo_api>"
_pcn_sys.modules['kobo_api'] = _pcn_kobo_api
exec(compile('"""Consulta direta, paginada e autenticada à API v2 do KoboToolbox.\nNunca persistir token ou dados pessoais no repositório.\n"""\nfrom __future__ import annotations\nfrom urllib.parse import urljoin, urlparse\nimport requests\nimport csv\nimport io\nfrom requests.adapters import HTTPAdapter\nfrom urllib3.util.retry import Retry\n\nFORMULARIOS = {\n    "par": ("Atualização do PAR", "aoVP6hNo7AVnZHfn4wfRXi"),\n    "pagamentos_anteriores": ("Registo de Pagamentos — Lote I", "aT8W7Hx5DMt89PLPv5Tjqp"),\n    "pagamentos_recentes": ("Pagamentos — formulário recente", "agy224ftGKYtHtwxx6VMUe"),\n    "reclamacoes": ("Registo de reclamações", "aZY9JySfeYVp6t8GuwKrok"),\n    "tratamentos": ("Seguimento e tratamento de reclamações", "aR6oJHJxqMy4wTBL58Jb9f"),\n}\n\nclass KoboError(RuntimeError):\n    pass\n\n\ndef _session(token: str) -> requests.Session:\n    s = requests.Session()\n    s.headers.update({"Authorization": "Token " + token, "Accept": "application/json"})\n    retry = Retry(total=3, backoff_factor=0.7, status_forcelist=[429, 500, 502, 503, 504],\n                  allowed_methods=frozenset(["GET"]))\n    s.mount("https://", HTTPAdapter(max_retries=retry))\n    return s\n\n\ndef ler_submissoes(session: requests.Session, base: str, uid: str, max_paginas: int = 1000) -> list[dict]:\n    raiz = base.rstrip("/")\n    if urlparse(raiz).scheme != "https" or not urlparse(raiz).hostname:\n        raise KoboError("KOBO_BASE_URL tem de ser um endereço HTTPS válido.")\n    host = urlparse(raiz).hostname\n    url = f"{raiz}/api/v2/assets/{uid}/data/"\n    resultados: list[dict] = []\n    visitados = set()\n    for _ in range(max_paginas):\n        if url in visitados:\n            raise KoboError("Paginação circular detetada no Kobo.")\n        visitados.add(url)\n        response = session.get(url, params={"format": "json", "limit": 1000} if len(visitados) == 1 else None,\n                               timeout=(10, 75), allow_redirects=False)\n        if response.status_code in (301, 302, 303, 307, 308):\n            raise KoboError("O servidor devolveu um redirecionamento inesperado.")\n        if response.status_code == 401:\n            raise KoboError("Token Kobo inválido ou expirado (401).")\n        if response.status_code == 403:\n            raise KoboError("Sem autorização para ler este formulário (403).")\n        if response.status_code == 404:\n            raise KoboError("Formulário inexistente neste servidor ou UID incorreto (404).")\n        try:\n            response.raise_for_status()\n        except requests.RequestException as exc:\n            raise KoboError(f"Erro HTTP {response.status_code} na consulta Kobo.") from exc\n        try:\n            payload = response.json()\n        except ValueError as exc:\n            raise KoboError("O Kobo devolveu uma resposta não JSON.") from exc\n        if isinstance(payload, list):\n            resultados.extend(x for x in payload if isinstance(x, dict))\n            return resultados\n        if not isinstance(payload, dict) or not isinstance(payload.get("results"), list):\n            raise KoboError("Formato da resposta Kobo inesperado.")\n        resultados.extend(x for x in payload["results"] if isinstance(x, dict))\n        nxt = payload.get("next")\n        if not nxt:\n            return resultados\n        url = urljoin(raiz + "/", str(nxt))\n        p = urlparse(url)\n        if p.scheme != "https" or p.hostname != host or not p.path.startswith("/api/v2/assets/"):\n            raise KoboError("Paginação fora do domínio Kobo autorizado bloqueada.")\n    raise KoboError("Limite de paginação atingido. Rever volume de dados e configuração.")\n\n\ndef carregar(base: str, token: str) -> tuple[dict[str, list[dict]], list[dict]]:\n    """Não lança erro global por uma fonte indisponível; reporta erros por formulário."""\n    s = _session(token)\n    fontes: dict[str, list[dict]] = {}\n    estados: list[dict] = []\n    try:\n        for chave, (rotulo, uid) in FORMULARIOS.items():\n            try:\n                registos = ler_submissoes(s, base, uid)\n                fontes[chave] = registos\n                estados.append({"Fonte": rotulo, "UID": uid, "Estado": "Ligado", "Submissões": len(registos), "Detalhe": ""})\n            except (KoboError, requests.RequestException) as exc:\n                fontes[chave] = []\n                estados.append({"Fonte": rotulo, "UID": uid, "Estado": "Erro", "Submissões": None, "Detalhe": str(exc)})\n    finally:\n        s.close()\n    return fontes, estados\n\n\ndef ler_csv_media(base: str, token: str, uid: str,\n                   nome_alvo: str = "lista_pagamentos_vaga2.csv") -> tuple[list[dict], str]:\n    """Lê o CSV de referência da 2.ª vaga na secção Media do Kobo.\n    O ficheiro é descarregado apenas de um URL HTTPS do mesmo servidor Kobo.\n    Uma falha aqui não deve impedir o acesso às submissões.\n    """\n    raiz=base.rstrip("/")\n    host=urlparse(raiz).hostname\n    if urlparse(raiz).scheme != "https" or not host:\n        raise KoboError("Servidor Kobo inválido")\n    sess=_session(token)\n    try:\n        url=f"{raiz}/api/v2/assets/{uid}/files/"\n        visitados=set(); ficheiros=[]\n        for _ in range(100):\n            if url in visitados: raise KoboError("Paginação circular na media")\n            visitados.add(url)\n            resp=sess.get(url,timeout=(10,40),allow_redirects=False)\n            resp.raise_for_status()\n            obj=resp.json()\n            if isinstance(obj,dict):\n                ficheiros += obj.get("results",[])\n                seguinte=obj.get("next")\n                if not seguinte: break\n                url=urljoin(raiz+"/",str(seguinte))\n                uri=urlparse(url)\n                if uri.scheme!="https" or uri.hostname!=host or not uri.path.startswith(f"/api/v2/assets/{uid}/files/"):\n                    raise KoboError("Página de media fora do servidor autorizado")\n            elif isinstance(obj,list): ficheiros += obj; break\n            else: raise KoboError("Resposta inesperada de ficheiros media")\n        encontrados=[]\n        for f in ficheiros:\n            fn=str((f.get("metadata") or {}).get("filename", ""))\n            if fn.lower()==nome_alvo.lower(): encontrados.append(f)\n        if not encontrados: return [],"Ficheiro não encontrado em Media: "+nome_alvo\n        # A API pode devolver várias revisões. Preferir a mais recente.\n        ficheiro=encontrados[-1]\n        url=ficheiro.get("content", "")\n        uri=urlparse(str(url))\n        if uri.scheme!="https" or uri.hostname!=host or not uri.path.startswith(f"/api/v2/assets/{uid}/files/"):\n            raise KoboError("Endereço de media não autorizado")\n        response=sess.get(url,timeout=(10,60),allow_redirects=False,stream=True)\n        response.raise_for_status()\n        buffer=bytearray()\n        for bloco in response.iter_content(chunk_size=65536):\n            buffer.extend(bloco)\n            if len(buffer)>10_000_000: raise KoboError("Lista media excede o limite de 10 MB")\n        texto=bytes(buffer).decode("utf-8-sig")\n        itens=list(csv.DictReader(io.StringIO(texto)))\n        if not itens or not {"codigo_recibo","total_previsto_fcfa"}.issubset(itens[0]):\n            raise KoboError("CSV de pagamentos com colunas inesperadas")\n        return itens, "Ligado ("+str(len(itens))+" referências)"\n    except (requests.RequestException,UnicodeError,csv.Error) as exc:\n        raise KoboError("Não foi possível carregar o CSV dos recibos da Media") from exc\n    finally:\n        sess.close()\n', "<incorporado:kobo_api>", "exec"), _pcn_kobo_api.__dict__)

_pcn_motor = _pcn_types.ModuleType('motor')
_pcn_motor.__file__ = "<incorporado:motor>"
_pcn_sys.modules['motor'] = _pcn_motor
exec(compile('"""Reconciliação conservadora PCN: identidade, bens, pagamentos e reclamações.\n\nSomente evidência forte agrega identidades; o motor NÃO considera nome igual\nsuficiente, nem deduz vaga a partir do título do formulário antigo.\n"""\nfrom __future__ import annotations\nfrom collections import defaultdict\nfrom datetime import datetime\nfrom difflib import SequenceMatcher\nfrom hashlib import sha256\nimport re\nimport unicodedata\n\n\ndef norm(value) -> str:\n    if value is None: return ""\n    s = unicodedata.normalize("NFKD", str(value))\n    s = "".join(c for c in s if not unicodedata.combining(c)).lower()\n    s = re.sub(r"[^a-z0-9]+", "_", s)\n    return s.strip("_")\n\n\ndef txt(value) -> str:\n    if isinstance(value, (list, dict)): return ""\n    return "" if value is None else str(value).strip()\n\n\ndef documento(value) -> str:\n    return re.sub(r"[^A-Z0-9]", "", txt(value).upper())\n\n\ndef nome(value) -> str:\n    return " ".join(norm(value).split("_"))\n\n\ndef telefone(value) -> str:\n    digits = re.sub(r"\\D", "", txt(value))\n    if len(digits) == 12 and digits.startswith("245"): digits = digits[3:]\n    return digits if len(digits) >= 7 else ""\n\n\ndef dinheiro(value) -> float | None:\n    if value is None or str(value).strip() == "": return None\n    if isinstance(value, (int, float)) and not isinstance(value, bool): return float(value)\n    v = txt(value).replace("FCFA", "").replace("XOF", "").replace(" ", "").replace("\\u00a0", "")\n    if "," in v and "." in v:\n        v = v.replace(".", "").replace(",", ".") if v.rfind(",") > v.rfind(".") else v.replace(",", "")\n    elif "," in v:\n        v = v.replace(",", ".") if len(v.split(",")[-1]) <= 2 else v.replace(",", "")\n    elif "." in v and len(v.split(".")[-1]) == 3:\n        v = v.replace(".", "")\n    try: return float(v)\n    except ValueError: return None\n\n\ndef folhas(reg: dict, prefix: str = "") -> dict:\n    out = {}\n    for k, v in reg.items():\n        key = (prefix + "/" if prefix else "") + str(k)\n        if isinstance(v, dict): out.update(folhas(v, key))\n        elif not isinstance(v, list): out[key] = v\n    return out\n\n\ndef procurar(reg: dict, *aliases, default=""):\n    flat = folhas(reg)\n    targets = [norm(a) for a in aliases]\n    items = [(norm(k),v) for k,v in flat.items()]\n    for target in targets:\n        for key, value in items:\n            if key == target and txt(value): return value\n    for target in targets:\n        for key, value in items:\n            if key.endswith("_" + target) and txt(value): return value\n    return default\n\n\ndef referencia(rec: dict, fonte: str, i: int) -> str:\n    v = procurar(rec, "_uuid", "_id")\n    return f"{fonte}:{v}" if txt(v) else f"{fonte}:sem_id:{i}"\n\n\ndef observacao(rec: dict, fonte: str, i: int) -> dict:\n    if fonte == "par":\n        name = procurar(rec, "Nome completo do PAP", "nome_pap", "Lista PAP de localidade", "nome")\n        doc = procurar(rec, "Numero do documento", "n_doc", "ndoc")\n        phone = procurar(rec, "Telefone", "contato_pap", "contacto", "contacto_pap")\n        pap = procurar(rec, "idpap", "id_pap", "codigo_pap", "Lista PAP de *${localidade}*", "Selecione o PAP ")\n        # A opção "novo_..." identifica a operação de criação, não uma identidade.\n        if norm(pap).startswith("novo_"): pap = ""\n    else:\n        name = procurar(rec, "nomePAP", "nome_pap", "nome", "Nome completo do PAP")\n        doc = procurar(rec, "ndoc", "n_doc", "referencia_id", "Numero do documento")\n        phone = procurar(rec, "Contatoto", "contacto", "contato", "telefone")\n        pap = procurar(rec, "idpap", "id_pap", "codigo_pap", "id")\n    return {\n        "ref": referencia(rec, fonte, i), "fonte": fonte, "raw": rec,\n        "nome": txt(name), "nome_norm": nome(name), "documento": documento(doc),\n        "telefone": telefone(phone), "codigo_pap": txt(pap),\n        "regiao": txt(procurar(rec, "regiao", "Região")),\n        "sector": txt(procurar(rec, "sector", "Sector", "setor")),\n        "localidade": txt(procurar(rec, "localidade", "Selecione a localidade", "novalocalidade")),\n        "data": txt(procurar(rec, "_submission_time", "end", "data_pagamento", "start")),\n    }\n\n\ndef _igual_nome(a: dict, b: dict) -> bool:\n    n1, n2 = a["nome_norm"], b["nome_norm"]\n    return bool(n1 and n2 and (n1 == n2 or SequenceMatcher(None, n1, n2).ratio() >= .88))\n\n\ndef _conflito(a: dict, b: dict) -> bool:\n    if a["documento"] and b["documento"] and a["documento"] != b["documento"]: return True\n    if a["nome_norm"] and b["nome_norm"] and SequenceMatcher(None, a["nome_norm"], b["nome_norm"]).ratio() < .57: return True\n    return False\n\n\ndef _evidencia_forte(a: dict, b: dict) -> str:\n    if _conflito(a,b): return ""\n    if a["documento"] and a["documento"] == b["documento"]: return "Documento igual"\n    if a["codigo_pap"] and a["codigo_pap"] == b["codigo_pap"] and _igual_nome(a,b): return "Código PAP e nome"\n    if a["telefone"] and a["telefone"] == b["telefone"] and _igual_nome(a,b): return "Telefone e nome"\n    return ""\n\n\ndef repeticoes(obj, caminho=""):\n    """Recolhe repeat groups, sem transformar listas de anexos em bens."""\n    if isinstance(obj, dict):\n        for k,v in obj.items():\n            path = f"{caminho}/{k}" if caminho else k\n            if isinstance(v, list) and v and all(isinstance(z, dict) for z in v):\n                if any(x in norm(path) for x in ("bens_afetados", "bens_impactados", "inventario")):\n                    for item in v: yield path, item\n            elif isinstance(v, dict): yield from repeticoes(v, path)\n\n\ndef bens_de(obs: dict) -> list[dict]:\n    if obs["fonte"] != "par": return []\n    out=[]\n    for path, item in repeticoes(obs["raw"]):\n        out.append({"PAP": "", "Tipo": txt(procurar(item,"Tipos de bens impactados", "tipos_de_bens_impactados", "tipo_bem")),\n                    "Especificação": txt(procurar(item,"Especificar", "especificar", "descricao")),\n                    "Quantidade": procurar(item,"Quantidade", "quantidade", default=""),\n                    "Área (m²)": procurar(item,"Superficie em m²", "superficie_em_m", "area", default=""),\n                    "Observação": txt(procurar(item,"Observação", "observacao")), "Origem":obs["ref"]})\n    return out\n\n\ndef pagamentos_de(obs: dict) -> dict | None:\n    if not obs["fonte"].startswith("pagamentos_"): return None\n    valor = dinheiro(procurar(obs["raw"],"Montante_pago", "montante_pago", "valor_pago", "valor_pagamento", "montante"))\n    # A declaração operacional é que um pagamento registado com montante positivo está liquidado.\n    return {"PAP": "", "Referência": obs["ref"], "Data": obs["data"],\n            "Montante (FCFA)": valor, "Liquidação": "Liquidado" if valor is not None and valor > 0 else "Montante a verificar",\n            "Fonte": "Pagamento histórico" if obs["fonte"] == "pagamentos_anteriores" else "Pagamento recente",\n            "Vaga": (txt(procurar(obs["raw"],"vaga_pagamento", "vaga", "onda_pagamento", "fase_pagamento")) or "Por identificar"),\n            "Bens/Componentes": txt(procurar(obs["raw"],"Tipos_de_ativos_compensados", "tipos_de_ativos", "tipo_de_compensacao")),\n            "Meio": txt(procurar(obs["raw"],"Forma_de_pagamento", "forma_de_pagamento")),\n            "Código recibo": txt(procurar(obs["raw"],"codigo_recibo", "idpap", "id_pap", "codigo_pap", "numero_recibo")),\n            "Recibo": txt(procurar(obs["raw"],"foto_recibo", "numero_recibo", "referencia_recibo"))}\n\n\ndef _id_reclamacao(rec:dict) -> str:\n    return txt(procurar(rec, "id_reclamacao", "ID_Reclama_o_id_reclamacao", "numero_recla"))\n\n\ndef consolidar(fontes: dict[str, list[dict]]) -> dict:\n    obs=[]; documentos_duplicados=[]; raw_vistos=set(); ignorados=0\n    for fonte in ("par", "pagamentos_anteriores", "pagamentos_recentes"):\n        for i, rec in enumerate(fontes.get(fonte, [])):\n            if not isinstance(rec, dict): continue\n            o=observacao(rec,fonte,i)\n            if o["ref"] in raw_vistos:\n                documentos_duplicados.append({"Fonte": fonte, "Referência": o["ref"], "Motivo":"Mesmo ID de submissão repetido na origem"})\n                continue\n            raw_vistos.add(o["ref"])\n            if not any(o[k] for k in ("nome", "documento", "telefone", "codigo_pap")):\n                o["sem_identidade"]=True; ignorados+=1\n            obs.append(o)\n    n=len(obs); parent=list(range(n))\n    def root(i):\n        while parent[i] != i:\n            parent[i]=parent[parent[i]]; i=parent[i]\n        return i\n    membros_por_raiz={i:[i] for i in range(n)}\n    def unir(a,b):\n        r1,r2=root(a),root(b)\n        if r1==r2: return\n        # Uma cadeia de ligações não pode juntar documentos contraditórios.\n        left=membros_por_raiz[r1]; right=membros_por_raiz[r2]\n        if any(_conflito(obs[x],obs[y]) for x in left for y in right): return\n        if len(left)<len(right): r1,r2=r2,r1; left,right=right,left\n        parent[r2]=r1\n        membros_por_raiz[r1]=left+right\n        del membros_por_raiz[r2]\n    indices=defaultdict(list)\n    for i,o in enumerate(obs):\n        if o.get("sem_identidade"): continue\n        for k in ("documento","codigo_pap","telefone"):\n            if o[k]: indices[(k,o[k])].append(i)\n    for (k,_), ids in indices.items():\n        for i in range(len(ids)):\n            for j in range(i+1,len(ids)):\n                if _evidencia_forte(obs[ids[i]],obs[ids[j]]): unir(ids[i],ids[j])\n    grupos=defaultdict(list)\n    for i,o in enumerate(obs): grupos[root(i)].append(i)\n    pessoas=[]; mapa={}; bens=[]; pagamentos=[]; pendentes=[]\n    for ids in grupos.values():\n        grupo=[obs[i] for i in ids]\n        prior=sorted(grupo,key=lambda o:(o["fonte"]!="par", not bool(o["documento"]), not bool(o["nome"])))\n        first=prior[0]\n        docs=sorted(set(o["documento"] for o in grupo if o["documento"]))\n        chaves_nominais=sorted((o["nome_norm"],o["telefone"]) for o in grupo if o["nome_norm"] and o["telefone"])\n        codigos=sorted((o["codigo_pap"],o["nome_norm"]) for o in grupo if o["codigo_pap"] and o["nome_norm"])\n        if docs: chave="DOC:"+docs[0]\n        elif codigos: chave="COD:"+"|".join(codigos[0])\n        elif chaves_nominais: chave="TEL:"+"|".join(chaves_nominais[0])\n        else: chave="REF:"+sorted(o["ref"] for o in grupo)[0]\n        codigo="PAP-"+sha256(chave.encode()).hexdigest()[:10].upper()\n        pessoa={"ID":codigo,"Nome":next((o["nome"] for o in prior if o["nome"]),"(sem nome)"),\n                "Documento":next((o["documento"] for o in prior if o["documento"]),""),\n                "Telefone":next((o["telefone"] for o in prior if o["telefone"]),""),\n                "Código PAP":next((o["codigo_pap"] for o in prior if o["codigo_pap"]),""),\n                "Região":next((o["regiao"] for o in prior if o["regiao"]),""),\n                "Sector":next((o["sector"] for o in prior if o["sector"]),""),\n                "Localidade":next((o["localidade"] for o in prior if o["localidade"]),""),\n                "PAR": "Atualizado" if any(o["fonte"]=="par" for o in grupo) else "Sem atualização PAR",\n                "Registos fonte": len(grupo), "Observações": [o["ref"] for o in grupo]}\n        pessoas.append(pessoa)\n        for i in ids:\n            o=obs[i]; mapa[o["ref"]]=codigo\n            for row in bens_de(o): row["PAP"]=codigo; bens.append(row)\n            p=pagamentos_de(o)\n            if p: p["PAP"]=codigo if not o.get("sem_identidade") else "Por conciliar"; pagamentos.append(p)\n        if first.get("sem_identidade"):\n            pendentes.append({"Tipo":"Identidade ausente","Referência":first["ref"],"Detalhe":"Não foi possível identificar PAP nesta submissão"})\n    # As reclamações não são presumidas reclamações do PAP só pelo nome do reclamante.\n    complaints=[]; trat=[]\n    for i, r in enumerate(fontes.get("reclamacoes",[])):\n        if not isinstance(r,dict):continue\n        confid=norm(procurar(r,"confidencial")) in ("sim","yes","true","1")\n        category=txt(procurar(r,"categoria_principal"))\n        detalhes=" ".join(txt(procurar(r,x)) for x in ("social_tipo","ambiental_tipo","outro_tipo"))\n        privacy=confid or any(s in norm(category+" "+detalhes) for s in ("vbg", "violencia", "abuso", "exploracao_sexual", "assedio_sexual"))\n        complaints.append({"ID reclamação":_id_reclamacao(r),"Data":txt(procurar(r,"data_registo","_submission_time")),\n                           "Região":txt(procurar(r,"regiao")),"Sector":txt(procurar(r,"sector")),\n                           "Localidade":txt(procurar(r,"localidade")),\n                           "Categoria": "Reservada" if privacy else category,\n                           "Estado":"Registada", "Prioridade": "Reservada" if privacy else txt(procurar(r,"prioridade_nivel")),\n                           "Privacidade": "Reservada" if privacy else "Normal",\n                           "Referência":referencia(r,"reclamacoes",i)})\n    for i,r in enumerate(fontes.get("tratamentos",[])):\n        if not isinstance(r,dict):continue\n        trat.append({"ID reclamação":_id_reclamacao(r),"Estado":txt(procurar(r,"estado","resultado")),\n                     "Data":txt(procurar(r,"data_resolucao","_submission_time")),\n                     "Responsável":txt(procurar(r,"responsavel_cgr", "responsavel")),\n                     "Referência":referencia(r,"tratamentos",i)})\n    por_recl=defaultdict(list)\n    for t in trat:\n        if t["ID reclamação"]: por_recl[t["ID reclamação"]].append(t)\n    for c in complaints:\n        matches=por_recl.get(c["ID reclamação"],[])\n        if matches:\n            c["Estado"]=matches[-1]["Estado"] or "Com seguimento"\n            c["N.º tratamentos"]=len(matches)\n        else:c["N.º tratamentos"]=0\n    potenciais=[]; byname=defaultdict(list)\n    for p in pessoas:\n        if p["Nome"] != "(sem nome)": byname[nome(p["Nome"])].append(p)\n    for _,lista in byname.items():\n        if len(lista)>1:\n            for a_i in range(len(lista)):\n                for b_i in range(a_i+1,len(lista)):\n                    a,b=lista[a_i],lista[b_i]\n                    if len(potenciais)>=500:break\n                    potenciais.append({"PAP A":a["ID"],"PAP B":b["ID"],"Nome":a["Nome"],\n                                       "Motivo":"Nome igual, identidade não reunida automaticamente",\n                                       "Documentos distintos": bool(a["Documento"] and b["Documento"] and a["Documento"]!=b["Documento"])})\n    for p in pagamentos:\n        if p["Montante (FCFA)"] is None or p["Montante (FCFA)"] <= 0:\n            pendentes.append({"Tipo":"Montante não positivo/inválido","Referência":p["Referência"],"Detalhe":"Rever campo financeiro"})\n    stats={"submissoes":sum(len(v) for v in fontes.values()),"observacoes":len(obs),"pap":len(pessoas),\n           "pap_sem_par":sum(p["PAR"]!="Atualizado" for p in pessoas),\n           "pagamentos":len(pagamentos),\n           "pagamentos_positivos":sum(p["Montante (FCFA)"] is not None and p["Montante (FCFA)"]>0 for p in pagamentos),\n           "pago":sum(p["Montante (FCFA)"] for p in pagamentos if p["Montante (FCFA)"] is not None and p["Montante (FCFA)"]>0),\n           "bens":len(bens),"reclamacoes":len(complaints),"tratamentos":len(trat)}\n    return {"pessoas":pessoas,"bens":bens,"pagamentos":pagamentos,"reclamacoes":complaints,\n            "tratamentos":trat,"duplicados":potenciais,"pendencias":pendentes,\n            "duplicados_submissoes":documentos_duplicados,"stats":stats}\n\n\n\ndef enriquecer_previsoes(resultado: dict, itens: list[dict]) -> dict:\n    """Mantém montantes previstos separados dos pagamentos históricos.\n    Identidade/obrigação só é ligada em caso de código do recibo inequívoco.\n    Não calcula saldo após deduções sem correspondência por obrigação.\n    """\n    previsoes=[]; codigos=set(); repetidos=[]\n    for i,x in enumerate(itens):\n        codigo=txt(x.get("codigo_recibo"))\n        if not codigo: continue\n        if codigo in codigos:\n            repetidos.append({"Código":codigo,"Problema":"Repetição do código na lista de recibos"})\n            continue\n        codigos.add(codigo)\n        previsoes.append({"Código recibo":codigo,\n            "Código mestre origem":txt(x.get("id_pap_v2")),\n            "Nome":txt(x.get("nome_pap")),\n            "Origem":txt(x.get("origem_compensacao")),\n            "Pagador":txt(x.get("entidade_pagadora")) or "PCN",\n            "Categoria":txt(x.get("categoria")),\n            "Bem":txt(x.get("descricao_compensacao")) or txt(x.get("bem_afetado")),\n            "Valor bem":dinheiro(x.get("valor_bem_fcfa")),\n            "Subsistência":dinheiro(x.get("valor_subsistencia_fcfa")),\n            "Previsto (FCFA)":dinheiro(x.get("total_previsto_fcfa")),\n            "Região":txt(x.get("regiao")),"Sector":txt(x.get("sector")),\n            "Localidade":txt(x.get("localidade")),\n            "Documento":documento(x.get("numero_documento")),\n            "Telefone":telefone(x.get("telefone"))})\n    resultado["previsoes"]=previsoes\n    resultado["repetidos_lista"]=repetidos\n    resultado["stats"]["referencias_previstas"]=len(previsoes)\n    resultado["stats"]["total_previsto"]=sum(x["Previsto (FCFA)"] or 0 for x in previsoes)\n    # Não ligar a pessoa por nome, nem substituir o ID histórico pelo ID de lista.\n    por_codigo={}\n    for pag in resultado["pagamentos"]:\n        codigo=pag.get("Código recibo", "")\n        if codigo: por_codigo.setdefault(codigo,[]).append(pag)\n    for x in previsoes:\n        pag=por_codigo.get(x["Código recibo"],[])\n        x["Pagamento registado com mesmo código"] = sum(y["Montante (FCFA)"] or 0 for y in pag if y["Montante (FCFA)"] is not None and y["Montante (FCFA)"]>0)\n        x["Correspondência"] = ("Código coincidente — confirmar obrigação" if pag else "Sem ligação financeira demonstrada")\n    return resultado\n', "<incorporado:motor>", "exec"), _pcn_motor.__dict__)

_pcn_analise = _pcn_types.ModuleType('analise')
_pcn_analise.__file__ = "<incorporado:analise>"
_pcn_sys.modules['analise'] = _pcn_analise
exec(compile('"""Camada de apresentação/reconciliação explicável da V6.\nNão altera as fontes Kobo; não funde PAP apenas por nome.\n"""\nfrom collections import defaultdict, Counter\nfrom hashlib import sha256\nfrom motor import norm, nome, documento, dinheiro, txt\n\n\ndef _n(v):\n    return str(v or \'\').strip().upper().replace(\'/2026\',\'\').strip()\n\n\ndef construir_indice(resultado):\n    """Liga obrigações a PAP apenas por códigos de referência ou documento inequívocos."""\n    pessoas = resultado.get(\'pessoas\', [])\n    por_codigo, por_doc = defaultdict(set), defaultdict(list)\n    for p in pessoas:\n        for token in [_n(p.get(\'Código PAP\'))]:\n            if token: por_codigo[token].add(p[\'ID\'])\n        d = documento(p.get(\'Documento\'))\n        if d: por_doc[d].append(p)\n    previsoes=[]\n    for r in resultado.get(\'previsoes\', []):\n        x=dict(r)\n        refs=[_n(x.get(\'Código recibo\')), _n(x.get(\'Código mestre origem\'))]\n        candidates=set()\n        for c in refs:\n            candidates.update(por_codigo.get(c,set()))\n        if not candidates:\n            # Documento isolado não basta se os nomes contradizem.\n            doc=documento(x.get(\'Documento\'))\n            if doc and nome(x.get(\'Nome\')):\n                candidates.update(p[\'ID\'] for p in por_doc.get(doc,[]) if nome(p.get(\'Nome\'))==nome(x.get(\'Nome\')))\n        x[\'PAP associado\'] = next(iter(candidates)) if len(candidates)==1 else \'\'\n        x[\'Estado associação\'] = \'Associação por referência/documento\' if len(candidates)==1 else (\'Referências ambíguas\' if len(candidates)>1 else \'Sem correspondência demonstrada\')\n        # Comparação conservadora por código de recibo; não descontar outros pagamentos do mesmo PAP.\n        previsto=x.get(\'Previsto (FCFA)\')\n        recebido=x.get(\'Pagamento registado com mesmo código\') or 0\n        x[\'Montante por código (FCFA)\']=recebido\n        if previsto is None:\n            x[\'Situação obrigação\']=\'Avaliação não disponível\'\n        elif recebido>previsto:\n            x[\'Situação obrigação\']=\'Rever valor superior ao previsto\'\n        elif recebido==previsto and recebido>0:\n            x[\'Situação obrigação\']=\'Coincidência total por código — validar\'\n        elif recebido>0:\n            x[\'Situação obrigação\']=\'Pagamento parcial por código — validar\'\n        else:\n            x[\'Situação obrigação\']=\'Sem pagamento associado por código\'\n        previsoes.append(x)\n    return previsoes\n\n\ndef resumo_por_pessoa(resultado, previsoes):\n    por_bens=defaultdict(list); por_pag=defaultdict(list); por_prev=defaultdict(list)\n    for b in resultado.get(\'bens\',[]):por_bens[b.get(\'PAP\',\'\')].append(b)\n    for p in resultado.get(\'pagamentos\',[]):por_pag[p.get(\'PAP\',\'\')].append(p)\n    for c in previsoes:\n        if c.get(\'PAP associado\'):por_prev[c[\'PAP associado\']].append(c)\n    saida=[]\n    for p in resultado.get(\'pessoas\', []):\n        pid=p[\'ID\']; pp=por_pag[pid]; cc=por_prev[pid]\n        x={k:v for k,v in p.items() if k!=\'Observações\'}\n        x[\'N.º bens PAR\']=len(por_bens[pid]);x[\'N.º pagamentos\']=len(pp)\n        x[\'Liquidado registado (FCFA)\']=sum((d.get(\'Montante (FCFA)\') or 0) for d in pp if (d.get(\'Montante (FCFA)\') or 0)>0)\n        x[\'Referências financeiras associadas\']=len(cc)\n        x[\'Previsto associado (FCFA)\']=sum((c.get(\'Previsto (FCFA)\') or 0) for c in cc)\n        saida.append(x)\n    return saida\n\n\ndef estado_reclamacoes(resultado):\n    recl=resultado.get(\'reclamacoes\', [])\n    tratamentos=resultado.get(\'tratamentos\', [])\n    tratados={str(t.get(\'ID reclamação\',\'\')).strip() for t in tratamentos if str(t.get(\'ID reclamação\',\'\')).strip()}\n    ids={str(x.get(\'ID reclamação\',\'\')).strip() for x in recl if str(x.get(\'ID reclamação\',\'\')).strip()}\n    return {\'registadas\':len(recl),\'com_tratamento\':sum(bool(str(x.get(\'ID reclamação\',\'\')).strip() in tratados) for x in recl),\n            \'sem_tratamento\':sum(str(x.get(\'ID reclamação\',\'\')).strip() not in tratados for x in recl),\n            \'tratamentos_orfaos\':sum(str(t.get(\'ID reclamação\',\'\')).strip() not in ids for t in tratamentos)}\n\n\ndef agregados(resultado, previstos):\n    pag=resultado.get(\'pagamentos\',[])\n    pag_por_fonte=defaultdict(lambda:{\'operacoes\':0,\'total\':0.0})\n    for x in pag:\n        k=x.get(\'Fonte\') or \'Não indicado\'; pag_por_fonte[k][\'operacoes\']+=1\n        v=x.get(\'Montante (FCFA)\') or 0\n        if v>0:pag_por_fonte[k][\'total\']+=v\n    previstos_cat=defaultdict(lambda:{\'referencias\':0,\'total\':0.0})\n    for p in previstos:\n        key=(p.get(\'Origem\') or \'Origem não indicada\', p.get(\'Categoria\') or \'Outro\')\n        previstos_cat[key][\'referencias\']+=1\n        previstos_cat[key][\'total\']+=(p.get(\'Previsto (FCFA)\') or 0)\n    return pag_por_fonte, previstos_cat\n\n\ndef incluir_identidades_das_listas(resultado, previsoes):\n    """Exibe PAP recentes não atualizados sem os declarar confirmados no PAR.\n\n    Associa apenas registos com documento+nome ou telefone+nome idênticos;\n    sem isso, conserva uma identidade provisória por recibo.\n    """\n    created={}\n    for rec in previsoes:\n        if rec.get(\'PAP associado\'):\n            continue\n        name=nome(rec.get(\'Nome\'))\n        doc=documento(rec.get(\'Documento\'))\n        phone=str(rec.get(\'Telefone\') or \'\')\n        code=str(rec.get(\'Código recibo\') or \'\')\n        if name and doc: key=\'DOC|\'+doc+\'|\'+name\n        elif name and phone: key=\'TEL|\'+phone+\'|\'+name\n        else: key=\'REC|\'+code\n        if key not in created:\n            uid=\'PAP-LISTA-\'+sha256(key.encode(\'utf-8\')).hexdigest()[:10].upper()\n            person={\'ID\':uid,\'Nome\':rec.get(\'Nome\') or \'(sem nome)\',\n                \'Documento\':doc,\'Telefone\':phone,\'Código PAP\':code,\n                \'Região\':rec.get(\'Região\') or \'\',\'Sector\':rec.get(\'Sector\') or \'\',\n                \'Localidade\':rec.get(\'Localidade\') or \'\',\n                \'PAR\':\'Sem atualização PAR\',\'Registos fonte\':0,\'Observações\':[]}\n            created[key]=person\n            resultado[\'pessoas\'].append(person)\n        pers=created[key]\n        pers[\'Registos fonte\']+=1\n        pers[\'Observações\'].append(\'lista_recibos:\'+code)\n        rec[\'PAP associado\']=pers[\'ID\']\n        rec[\'Estado associação\']=\'Identidade provisória — somente lista recente\'\n    resultado[\'stats\'][\'pap\']=len(resultado[\'pessoas\'])\n    resultado[\'stats\'][\'pap_sem_par\']=sum(p.get(\'PAR\')!=\'Atualizado\' for p in resultado[\'pessoas\'])\n    return previsoes\n', "<incorporado:analise>", "exec"), _pcn_analise.__dict__)

import hmac
import os
import time
from datetime import datetime, timezone
from collections import Counter

import pandas as pd
import plotly.express as px
import streamlit as st

from kobo_api import FORMULARIOS, KoboError, carregar, ler_csv_media
from motor import consolidar, enriquecer_previsoes, nome
from analise import construir_indice, incluir_identidades_das_listas, resumo_por_pessoa, estado_reclamacoes, agregados

st.set_page_config(page_title="PCN | Sistema Integrado V6", page_icon="📊", layout="wide", initial_sidebar_state="expanded")
st.markdown("""<style>
@import url('https://fonts.googleapis.com/css2?family=DM+Sans:wght@400;500;600;700&display=swap');
html, body, [class*="css"], [data-testid="stAppViewContainer"] {font-family:'DM Sans',sans-serif;}
[data-testid="stAppViewContainer"] {background:#f6f8fb;}
[data-testid="stSidebar"] {background:#0f2440;}
[data-testid="stSidebar"] * {color:#e9eff8 !important;}
[data-testid="stSidebar"] div[data-testid="stRadio"] label {padding:8px 4px;}
.block-container {max-width:1500px;padding-top:1.3rem;padding-bottom:2rem;}
h1,h2,h3 {letter-spacing:-.02em;color:#152941;}
h1 {font-size:2rem !important;font-weight:750 !important;}
h2 {font-size:1.34rem !important;}
[data-testid="stMetric"] {background:white;border:1px solid #e4e9f1;border-radius:13px;padding:16px 18px;box-shadow:0 2px 10px rgba(20,38,70,.025);}
[data-testid="stMetricLabel"] {font-size:0.82rem;}
[data-testid="stMetricValue"] {font-size:1.45rem;}
div[data-testid="stVerticalBlockBorderWrapper"] {background:white;border-color:#e1e8f0;border-radius:14px;}
[data-testid="stDataFrame"] {border:1px solid #e6ebf2;border-radius:9px;}
.pcn-kicker {letter-spacing:.11em;text-transform:uppercase;color:#467399;font-size:.72rem;font-weight:700;margin-bottom:.4rem;}
.pcn-hero {background:linear-gradient(105deg,#123454,#1b4b67);padding:20px 25px;color:white;border-radius:16px;margin-bottom:20px;}
.pcn-hero h2 {color:white!important;margin:0;font-size:1.5rem!important;}
.pcn-hero p {color:#d5e4ec;margin:.25rem 0 0;font-size:.87rem;}
.pcn-eyebrow {font-size:.8rem;color:#708296;}
.pcn-pill {background:#e8f1f4;color:#20506e;padding:3px 9px;border-radius:25px;font-size:.75rem;}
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
    pagina=st.radio('Navegação',opcoes,label_visibility='collapsed')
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
        st.exception(exc)
        st.stop()

p=st.session_state['pcn_data']; r=p['raw']; s=r['stats']
prev=p['previstos']; fichas=p['fichas']; pagos=r['pagamentos']; bens=r['bens']
status=p['estado']; falhas=[x for x in status if x.get('Estado')!='Ligado']

st.markdown('<div class="pcn-kicker">PCN / PRAE · Sistema de seguimento V6</div>',unsafe_allow_html=True)
if falhas:
    st.warning(f"{len(falhas)} de 5 ligações Kobo indisponíveis. Alguns indicadores são parciais; consulta 'Ligações Kobo'.")

if pagina=='Visão geral':
    panel_intro('Painel de gestão das compensações','Visão consolidada dos beneficiários, bens afetados, pagamentos e reclamações. Atualização: '+p['atualizado'])
    a,b,c,d=st.columns(4)
    a.metric('Identidades operacionais',f"{s.get('pap',0):,}".replace(',',' '))
    b.metric('Pagamentos registados',s.get('pagamentos_positivos',0))
    c.metric('Valor liquidado no Kobo',money(s.get('pago',0)))
    d.metric('Reclamações recebidas',s.get('reclamacoes',0))
    a,b,c,d=st.columns(4)
    a.metric('Bens do PAR atualizado',s.get('bens',0))
    b.metric('Referências previstas',s.get('referencias_previstas',0))
    c.metric('Montante previsto nas listas',money(s.get('total_previsto',0)))
    d.metric('PAP sem confirmação PAR',s.get('pap_sem_par',0))
    st.caption('Os valores previstos não são um saldo por pagar. Pagamentos positivos registados no Kobo são considerados liquidados, mas só são associados a uma obrigação quando existir correspondência demonstrável.')
    st.divider()
    left,right=st.columns([1.15,1])
    with left:
        section('Compensações por origem e categoria','Valores previstos nas listas de recibos')
        if prev:
            d=pd.DataFrame(prev)
            grouped=d.groupby(['Origem','Categoria'],dropna=False)['Previsto (FCFA)'].sum().reset_index()
            fig=px.bar(grouped,x='Categoria',y='Previsto (FCFA)',color='Origem',barmode='group',
                       labels={'Previsto (FCFA)':'FCFA'},color_discrete_sequence=['#225e79','#cc9a4f'])
            fig.update_layout(margin=dict(l=0,r=0,t=5,b=15),legend_title_text='',height=330,plot_bgcolor='white')
            st.plotly_chart(fig,use_container_width=True)
        else: st.info('Lista prevista ainda não disponível em Media Kobo.')
    with right:
        section('Histórico de pagamentos','Submissões dos formulários anterior e recente')
        if pagos:
            grouped=pd.DataFrame(pagos).groupby('Fonte',dropna=False)['Montante (FCFA)'].sum().reset_index()
            fig=px.bar(grouped,x='Fonte',y='Montante (FCFA)',text_auto='.2s',
                       labels={'Montante (FCFA)':'FCFA'},color_discrete_sequence=['#225e79'])
            fig.update_layout(margin=dict(l=0,r=0,t=5,b=15),height=330,plot_bgcolor='white')
            st.plotly_chart(fig,use_container_width=True)
        else: st.info('Sem pagamentos acessíveis nos formulários Kobo.')
    reclam=estado_reclamacoes(r)
    st.divider()
    section('Reclamações e tratamento')
    x,y,z=st.columns(3)
    x.metric('Reclamações com tratamento',reclam['com_tratamento'])
    y.metric('Sem tratamento identificado',reclam['sem_tratamento'])
    z.metric('Tratamentos sem reclamação ligada',reclam['tratamentos_orfaos'])
    if not viewer:
        section('Últimos registos de pagamento','Não equivale a pagamentos distintos por PAP')
        recent=sorted(pagos,key=lambda x:str(x.get('Data') or ''),reverse=True)[:25]
        table(recent,height=260)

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
