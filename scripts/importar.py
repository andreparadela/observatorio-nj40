#!/usr/bin/env python3
"""Gera a carga do banco do Observatório a partir das duas bases existentes.

Entradas:
  --site      JSON exportado do site (dados/nucleos.json do pacote).
  --planilha  Planilha de mapeamento (.xlsx). Opcional.

Saídas:
  --saida      Arquivo SQL com a carga (pode ser executado mais de uma vez).
  --relatorio  Relatório de conciliação entre as duas bases, em Markdown.

Regras de conciliação:
  - A chave é tribunal + nome completo do núcleo, sem acentos e pontuação.
  - Registro presente nas duas bases: prevalece a ficha do site; a planilha
    acrescenta porte e códigos CNJ. Divergências vão para o relatório.
  - Registro só na planilha: entra como ficha nova, a validar.
  - Nada é marcado como validado pela importação.

Usa apenas a biblioteca padrão do Python 3.
"""

import argparse
from collections import Counter
from datetime import date, timedelta
import json
from pathlib import Path
import re
import sys
import unicodedata
import xml.etree.ElementTree as ET
import zipfile

NS = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
REL = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id"

# Cabeçalhos da planilha (normalizados, pelo início) -> campo interno.
CABECALHOS = [
    ("regiao", "regiao"), ("estado", "uf"), ("uf", "uf"), ("tribunal", "tribunal"),
    ("porte", "porte"), ("nome", "nome"), ("status", "situacao"), ("situacao", "situacao"),
    ("instancia", "grau"), ("grau", "grau"), ("criacao", "criacao"), ("extincao", "extincao"),
    ("ramo", "ramo_direito"), ("especializ", "finalidade"), ("finalidade", "finalidade"),
    ("abrangencia", "abrangencia"), ("territor", "abrangencia"),
    ("consens", "consensualidade"), ("autonom", "autonomo"), ("apoio", "apoio"),
    ("observ", "notas"),
]
OBRIGATORIOS = ("tribunal", "nome", "situacao")

UF_NOME = {"Paraná": "PR"}


# --------------------------------------------------------------------------- util
def sem_acentos(texto):
    return "".join(c for c in unicodedata.normalize("NFD", str(texto))
                   if unicodedata.category(c) != "Mn")


def chave(texto):
    return re.sub(r"[^a-z0-9]+", " ", sem_acentos(texto).lower()).strip()


def slugificar(texto):
    return re.sub(r"[^a-z0-9]+", "-", sem_acentos(texto).lower()).strip("-")


def data_br(texto):
    """Converte 'dd/mm/aaaa' em date; qualquer outra expressão devolve None."""
    m = re.fullmatch(r"\s*(\d{2})/(\d{2})/(\d{4})\s*", str(texto or ""))
    if not m:
        return None
    try:
        return date(int(m[3]), int(m[2]), int(m[1]))
    except ValueError:
        return None


def ramo_do_tribunal(sigla):
    if sigla == "CNJ":
        return "Conselho"
    for prefixo, ramo in (("TRF", "Federal"), ("TRT", "Trabalho"), ("TRE", "Eleitoral"),
                          ("TJM", "Militar"), ("TJ", "Estadual")):
        if sigla.startswith(prefixo):
            return ramo
    return "Superior" if sigla in ("STF", "STJ", "TST", "TSE", "STM") else None


# --------------------------------------------------------------------------- SQL
def q(valor):
    if valor is None or valor == "":
        return "null"
    if isinstance(valor, bool):
        return "true" if valor else "false"
    if isinstance(valor, date):
        return f"'{valor.isoformat()}'"
    if isinstance(valor, int):
        return str(valor)
    if isinstance(valor, (list, tuple)):
        if not valor:
            return "'{}'::text[]"
        return "array[" + ", ".join(q(v) for v in valor) + "]::text[]"
    return "'" + str(valor).replace("'", "''") + "'"


def upsert(tabela, registro, chaves, preservar=()):
    """INSERT ... ON CONFLICT. Colunas em `preservar` não são sobrescritas."""
    colunas = list(registro)
    atualiza = [c for c in colunas if c not in chaves and c not in preservar]
    sql = (f"insert into {tabela} ({', '.join(colunas)}) values "
           f"({', '.join(q(registro[c]) for c in colunas)}) "
           f"on conflict ({', '.join(chaves)}) do ")
    if atualiza:
        sql += "update set " + ", ".join(f"{c} = excluded.{c}" for c in atualiza)
    else:
        sql += "nothing"
    return sql + ";"


# --------------------------------------------------------------------------- xlsx
def coluna_indice(ref):
    letras = re.match(r"[A-Z]+", ref)[0]
    n = 0
    for c in letras:
        n = n * 26 + ord(c) - 64
    return n - 1


def ler_xlsx(caminho):
    """Lê a primeira aba de um .xlsx e devolve uma lista de linhas (listas)."""
    with zipfile.ZipFile(caminho) as z:
        compartilhadas = []
        if "xl/sharedStrings.xml" in z.namelist():
            raiz = ET.fromstring(z.read("xl/sharedStrings.xml"))
            for si in raiz.findall("m:si", NS):
                compartilhadas.append("".join(
                    t.text or "" for t in si.iter(f"{{{NS['m']}}}t")
                    if not _fonetico(si, t)))
        pasta = ET.fromstring(z.read("xl/workbook.xml"))
        rid = pasta.find("m:sheets/m:sheet", NS).get(REL)
        rels = ET.fromstring(z.read("xl/_rels/workbook.xml.rels"))
        alvo = next(r.get("Target") for r in rels if r.get("Id") == rid)
        alvo = alvo.lstrip("/")
        if not alvo.startswith("xl/"):
            alvo = "xl/" + alvo
        aba = ET.fromstring(z.read(alvo))
    linhas = []
    for row in aba.findall("m:sheetData/m:row", NS):
        valores = {}
        for c in row.findall("m:c", NS):
            tipo = c.get("t")
            v = c.find("m:v", NS)
            if tipo == "inlineStr":
                texto = "".join(t.text or "" for t in c.iter(f"{{{NS['m']}}}t"))
            elif v is None or v.text is None:
                texto = ""
            elif tipo == "s":
                texto = compartilhadas[int(v.text)]
            else:
                texto = v.text
                if tipo is None:  # número: pode ser data serial do Excel
                    try:
                        texto = float(texto)
                    except ValueError:
                        pass
            valores[coluna_indice(c.get("r"))] = texto
        numero = int(row.get("r"))
        largura = max(valores) + 1 if valores else 0
        linhas.append((numero, [valores.get(i, "") for i in range(largura)]))
    return linhas


def _fonetico(si, t):
    return any(t in list(rph.iter()) for rph in si.findall("m:rPh", NS))


def texto_celula(valor, eh_data=False):
    if isinstance(valor, float):
        if eh_data and 20000 < valor < 80000:
            return (date(1899, 12, 30) + timedelta(days=int(valor))).strftime("%d/%m/%Y")
        return str(int(valor)) if valor == int(valor) else str(valor)
    return re.sub(r"\s+", " ", str(valor)).strip()


def ler_planilha(caminho, avisos):
    linhas = ler_xlsx(caminho)
    cab_linha, mapa = None, {}
    for numero, valores in linhas:
        normal = [chave(v) if isinstance(v, str) else "" for v in valores]
        if "tribunal" in normal and any(n.startswith("nome") for n in normal):
            cab_linha = numero
            for i, n in enumerate(normal):
                if not n:
                    continue
                campo = next((c for p, c in CABECALHOS if n.replace(" ", "").startswith(p)), None)
                if campo is None:
                    avisos.append(f"Planilha: coluna não reconhecida e ignorada: «{valores[i]}».")
                elif campo in mapa.values():
                    avisos.append(f"Planilha: coluna repetida para «{campo}»: «{valores[i]}» (ignorada).")
                else:
                    mapa[i] = campo
            break
    if cab_linha is None:
        raise ValueError("Planilha: não encontrei a linha de cabeçalho (com «Tribunal» e «Nome»).")
    faltam = [c for c in OBRIGATORIOS if c not in mapa.values()]
    if faltam:
        raise ValueError(f"Planilha: faltam colunas obrigatórias: {', '.join(faltam)}.")
    registros = []
    for numero, valores in linhas:
        if numero <= cab_linha:
            continue
        reg = {"_linha": numero}
        for i, campo in mapa.items():
            bruto = valores[i] if i < len(valores) else ""
            reg[campo] = texto_celula(bruto, eh_data=campo in ("criacao", "extincao"))
        if not reg.get("tribunal") and not reg.get("nome"):
            continue
        if not reg.get("tribunal") or not reg.get("nome"):
            avisos.append(f"Planilha, linha {numero}: sem tribunal ou sem nome; ignorada.")
            continue
        registros.append(reg)
    return registros


def separar_codigos_cnj(nome):
    """'Juízo X (CNJ 90321)' -> ('Juízo X', ['90321'])."""
    codigos = []

    def tira(m):
        codigos.extend(re.findall(r"\d{3,}", m[0]))
        return ""
    limpo = re.sub(r"\(\s*CNJ[^)]*\)", tira, nome, flags=re.I)
    return re.sub(r"\s+", " ", limpo).strip(" -–"), codigos


def grau_planilha(valor):
    v = chave(valor)
    if v.startswith("1") and "2" in v:
        return "1º e 2º graus"
    if v.startswith("1"):
        return "1º grau"
    if v.startswith("2"):
        return "2º grau"
    if v == "nao se aplica":
        return "Não se aplica"
    return "Não identificado"


# --------------------------------------------------------------------------- site
def atos_do_site(base):
    atos, de_para = [], {}
    for ref in base["references"]:
        inst = ref["institution"].strip()
        novo_id = ref["id"] if not ref["id"].isdigit() else f"{slugificar(inst)}-{ref['id']}"
        de_para[ref["id"]] = novo_id
        m = re.search(r"(Resolu[çc][ãa]o|Portaria|Decreto Judici[áa]rio|Provimento|Instru[çc][ãa]o Normativa|"
                      r"Emenda Regimental|Ato)[^\d]{0,25}(\d+(?:[./]\d+)*)", ref["label"], flags=re.I)
        d = re.search(r"Data do documento:\s*(\d{2}/\d{2}/\d{4})", ref["description"])
        atos.append({
            "id": novo_id,
            "tribunal_sigla": inst if re.fullmatch(r"[A-Z0-9]{2,6}", inst) else None,
            "instituicao": inst,
            "rotulo": ref["label"],
            "tipo": m[1] if m else None,
            "numero": m[2] if m else None,
            "data_ato": data_br(d[1]) if d else None,
            "url": ref["url"],
            "descricao": ref["description"],
            "origem": "site v6",
        })
    return atos, de_para


def nucleo_do_site(n, revisao):
    uf = UF_NOME.get(n["state"], n["state"])
    return {
        "id": n["id"], "slug": n["slug"] if n["slug"].startswith(n["tribunal"].lower())
        else f"{n['tribunal'].lower()}-{n['slug']}",
        "tribunal_sigla": n["tribunal"], "uf": uf,
        "nome": n["name"], "identificacao": n["identification"],
        "situacao": n["status"], "grau": n["degree"], "finalidade": n["purpose"],
        "ramo_direito": n["branch"], "apoio": n["support"], "autonomo": n["autonomous"],
        "abrangencia": n["territory"], "consensualidade": n["consent"],
        "criacao_texto": n["creation"], "criacao_data": data_br(n["creation"]),
        "extincao_texto": n["extinction"], "extincao_data": data_br(n["extinction"]),
        "resumo": n["summary"], "descricao": n["paragraphs"],
        "notas_documentais": n["documentaryNotes"], "ressalvas": n["cautionLabels"],
        "criacao_revogada_sem_operacao": n["revokedBeforeConfirmedOperation"],
        "verificado_em": revisao, "origem": "site v6",
    }, {"uf": uf, "regiao": n["region"]}


def nucleo_da_planilha(reg, nome, ids, slugs, origem):
    trib = reg["tribunal"]
    base_slug = f"{trib.lower()}-{slugificar(nome)}"[:90].strip("-")
    slug, i = base_slug, 2
    while slug in slugs:
        slug, i = f"{base_slug}-{i}", i + 1
    slugs.add(slug)
    ident = slug.upper().replace("-", "_")
    ids.add(ident)
    situacao = reg.get("situacao", "")
    return {
        "id": ident, "slug": slug, "tribunal_sigla": trib, "uf": reg.get("uf"),
        "nome": nome, "identificacao": nome,
        "situacao": situacao, "grau": grau_planilha(reg.get("grau", "")),
        "finalidade": reg.get("finalidade"), "ramo_direito": reg.get("ramo_direito"),
        "apoio": reg.get("apoio"), "autonomo": reg.get("autonomo"),
        "abrangencia": reg.get("abrangencia"), "consensualidade": reg.get("consensualidade"),
        "criacao_texto": reg.get("criacao"), "criacao_data": data_br(reg.get("criacao")),
        "extincao_texto": reg.get("extincao"), "extincao_data": data_br(reg.get("extincao")),
        "resumo": None, "descricao": [], "notas_documentais": reg.get("notas"), "ressalvas": [],
        "criacao_revogada_sem_operacao": False, "verificado_em": None, "origem": origem,
    }


# --------------------------------------------------------------------------- principal
def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--site", required=True, type=Path)
    ap.add_argument("--planilha", type=Path)
    ap.add_argument("--saida", required=True, type=Path)
    ap.add_argument("--relatorio", required=True, type=Path)
    ap.add_argument("--json", type=Path,
                    help="grava também a base em JSON, para testar o site sem banco")
    args = ap.parse_args()

    avisos, divergencias = [], []
    base = json.loads(args.site.read_text(encoding="utf-8-sig"))
    revisao = date.fromisoformat(base["updatedAt"])

    tribunais = {}   # sigla -> dados

    def tribunal(sigla, **dados):
        t = tribunais.setdefault(sigla, {"sigla": sigla, "ramo": ramo_do_tribunal(sigla),
                                         "uf": None, "regiao": None, "porte": None})
        for k, v in dados.items():
            if v and not t.get(k):
                t[k] = v

    atos, de_para = atos_do_site(base)
    for a in atos:
        if a["tribunal_sigla"]:
            tribunal(a["tribunal_sigla"])

    nucleos, vinculos, unidades = {}, [], []
    por_chave = {}
    for n in base["nuclei"]:
        reg, local = nucleo_do_site(n, revisao)
        tribunal(reg["tribunal_sigla"], **local)
        nucleos[reg["id"]] = reg
        por_chave[(reg["tribunal_sigla"], chave(reg["identificacao"]))] = reg["id"]
        for ordem, rid in enumerate(n["referenceIds"]):
            vinculos.append({"nucleo_id": reg["id"], "ato_id": de_para[rid],
                             "efeito": "referencia", "ordem": ordem})

    so_planilha, casados = [], set()
    if args.planilha:
        origem = f"planilha {args.planilha.stem}"
        ids, slugs = set(nucleos), {n["slug"] for n in nucleos.values()}
        vistos = Counter()
        for reg in ler_planilha(args.planilha, avisos):
            nome, codigos = separar_codigos_cnj(reg["nome"])
            trib = reg["tribunal"]
            tribunal(trib, uf=None, regiao=reg.get("regiao"), porte=reg.get("porte"))
            k = (trib, chave(nome))
            vistos[k] += 1
            if vistos[k] > 1:
                avisos.append(f"Planilha, linha {reg['_linha']}: nome repetido no {trib}: «{nome}».")
            if chave(reg.get("situacao", "")).endswith("a confirmar"):
                reg["situacao"] = "A confirmar"
            if reg.get("situacao") not in ("Ativo", "Inativo", "A confirmar"):
                avisos.append(f"Planilha, linha {reg['_linha']}: situação «{reg.get('situacao')}» "
                              "não reconhecida; registro ignorado.")
                continue
            nid = por_chave.get(k) if vistos[k] == 1 else None
            if nid:
                casados.add(nid)
                ficha = nucleos[nid]
                for campo, rotulo, valor in (
                        ("situacao", "Situação", reg.get("situacao")),
                        ("grau", "Grau", grau_planilha(reg.get("grau", ""))),
                        ("criacao_texto", "Criação", reg.get("criacao")),
                        ("extincao_texto", "Extinção", reg.get("extincao"))):
                    if valor and chave(valor) != chave(ficha[campo] or ""):
                        divergencias.append((ficha["tribunal_sigla"], ficha["nome"], rotulo,
                                             ficha[campo], valor))
            else:
                ficha = nucleo_da_planilha(reg, nome, ids, slugs, origem)
                nucleos[ficha["id"]] = ficha
                so_planilha.append(ficha)
                nid = ficha["id"]
            for c in codigos:
                unidades.append({"nucleo_id": nid, "codigo": c})

    # ---------------- SQL
    sql = ["-- Carga gerada por scripts/importar.py. Não editar à mão.",
           f"-- Site: {args.site.name}" + (f" | Planilha: {args.planilha.name}" if args.planilha else ""),
           "begin;", ""]
    for t in sorted(tribunais.values(), key=lambda t: t["sigla"]):
        sql.append(upsert("tribunais", t, ["sigla"]))
    sql.append("")
    for a in atos:
        sql.append(upsert("atos", a, ["id"]))
    sql.append("")
    for n in nucleos.values():
        sql.append(upsert("nucleos", n, ["id"]))
    sql.append("")
    for v in vinculos:
        sql.append(upsert("nucleo_ato", v, ["nucleo_id", "ato_id", "efeito"]))
    for u in unidades:
        sql.append(upsert("nucleo_unidade_cnj", u, ["nucleo_id", "codigo"]))
    sql += ["", f"delete from marcos where tribunal_sigla = {q(base['scope'])};"]
    for m in base["timeline"]:
        sql.append("insert into marcos (tribunal_sigla, data, data_texto, titulo, evento, encerramento) values "
                   f"({q(base['scope'])}, {q(date.fromisoformat(m['isoDate']))}, {q(m['date'])}, "
                   f"{q(m['title'])}, {q(m['event'])}, {q(m['inactive'])});")
    sql += ["", "delete from criterios;"]
    for i, c in enumerate(base["criteria"], 1):
        sql.append(f"insert into criterios (ordem, nome, descricao) values ({i}, {q(c['name'])}, {q(c['description'])});")
    sql += ["", "commit;", ""]
    args.saida.write_text("\n".join(sql), encoding="utf-8")

    if args.json:
        atos_por_nucleo, unidades_por_nucleo = {}, {}
        for v in sorted(vinculos, key=lambda v: v["ordem"]):
            atos_por_nucleo.setdefault(v["nucleo_id"], []).append(v["ato_id"])
        for u in unidades:
            unidades_por_nucleo.setdefault(u["nucleo_id"], []).append(u["codigo"])
        local = {
            "tribunais": sorted(tribunais.values(), key=lambda t: t["sigla"]),
            "nucleos": [dict(n, validacao="pendente", atos=atos_por_nucleo.get(n["id"], []),
                             unidades_cnj=unidades_por_nucleo.get(n["id"], []))
                        for n in nucleos.values()],
            "atos": atos,
            "marcos": [{"tribunal_sigla": base["scope"], "data": m["isoDate"], "data_texto": m["date"],
                        "titulo": m["title"], "evento": m["event"], "encerramento": m["inactive"]}
                       for m in base["timeline"]],
            "criterios": [{"ordem": i, "nome": c["name"], "descricao": c["description"]}
                          for i, c in enumerate(base["criteria"], 1)],
        }
        args.json.write_text(json.dumps(local, ensure_ascii=False, default=str), encoding="utf-8")

    # ---------------- relatório
    so_site = [n for n in nucleos.values() if n["origem"] == "site v6" and n["id"] not in casados]
    sem_data = [n for n in nucleos.values() if n["criacao_texto"] and not n["criacao_data"]]
    sessao = [a for a in atos if "jsessionid" in a["url"].lower()]
    r = ["# Relatório de conciliação", "",
         f"Site: `{args.site.name}` (revisão {revisao.strftime('%d/%m/%Y')}). "
         + (f"Planilha: `{args.planilha.name}`." if args.planilha else "Planilha: não informada."), "",
         "## Totais", "",
         f"- Tribunais: {len(tribunais)}",
         f"- Núcleos na carga: {len(nucleos)}",
         f"- Atos e documentos: {len(atos)}",
         f"- Vínculos núcleo–ato: {len(vinculos)}",
         f"- Códigos CNJ extraídos: {len(unidades)}", "",
         "Por tribunal: " + ", ".join(f"{s} {c}" for s, c in sorted(
             Counter(n["tribunal_sigla"] for n in nucleos.values()).items())) + ".", ""]
    if args.planilha:
        r += ["## Conciliação site × planilha", "",
              f"- Presentes nas duas bases: {len(casados)}",
              f"- Só na planilha (fichas novas, a validar): {len(so_planilha)}",
              f"- Só no site: {len(so_site)}", ""]
        if so_site:
            r += ["### Só no site", ""] + [f"- {n['tribunal_sigla']}: {n['identificacao']}" for n in so_site] + [""]
        r += ["### Divergências de conteúdo", ""]
        if divergencias:
            r += ["| Tribunal | Núcleo | Campo | Site | Planilha |", "| --- | --- | --- | --- | --- |"]
            r += [f"| {t} | {n} | {c} | {a} | {b} |" for t, n, c, a, b in divergencias]
        else:
            r.append("Nenhuma.")
        r.append("")
    r += ["## Pontos de atenção", "",
          f"- Núcleos com criação sem data estruturada: {len(sem_data)}",
          f"- Atos com endereço de sessão (jsessionid), sujeitos a expirar: {len(sessao)}",
          f"- Atos sem data identificada: {sum(1 for a in atos if not a['data_ato'])}",
          f"- Atos sem tipo ou número identificados: {sum(1 for a in atos if not a['numero'])}", ""]
    if avisos:
        r += ["## Avisos", ""] + [f"- {a}" for a in avisos] + [""]
    args.relatorio.write_text("\n".join(r), encoding="utf-8")

    print(f"OK: {len(nucleos)} núcleos, {len(atos)} atos, {len(vinculos)} vínculos, "
          f"{len(tribunais)} tribunais. {len(divergencias)} divergências, {len(avisos)} avisos.")
    print(f"SQL: {args.saida}\nRelatório: {args.relatorio}")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (ValueError, OSError, KeyError, zipfile.BadZipFile) as erro:
        print(f"Erro: {erro}", file=sys.stderr)
        sys.exit(1)
