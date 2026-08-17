import xml.etree.ElementTree as ET
import re
import json


# ==============================================================================
# UTILITÁRIOS
# ==============================================================================

def get_text(parent, path, ns=None, default="N/A"):
    """
    Extrai o texto de uma tag XML de forma segura.

    Exemplo:
        get_text(ide, "nNF")
    """

    if parent is None:
        return default

    try:
        elem = parent.find(path, ns) if ns else parent.find(path)

        if elem is not None and elem.text is not None:
            return elem.text.strip()

    except Exception:
        pass

    return default


def _remover_namespace(root):
    """
    Remove namespaces das tags XML.

    Exemplo:

        {http://www.portalfiscal.inf.br/nfe}NFe

    vira:

        NFe
    """

    for elem in root.iter():
        if "}" in elem.tag:
            elem.tag = elem.tag.split("}", 1)[1]

    return root


def _limpar_conteudo_xml(conteudo):
    """
    Limpa conteúdos que foram recebidos como texto e não como XML puro.

    Trata situações como:

        XML convertido do JSON recebido: <NFe ...>

    ou:

        ```xml
        <NFe ...>
        </NFe>
        ```

    ou ainda conteúdo XML precedido por alguma mensagem.
    """

    if conteudo is None:
        raise ValueError("O conteúdo XML está vazio.")

    # --------------------------------------------------------------------------
    # Se vier como bytes
    # --------------------------------------------------------------------------

    if isinstance(conteudo, bytes):
        try:
            texto = conteudo.decode("utf-8-sig")
        except UnicodeDecodeError:
            try:
                texto = conteudo.decode("latin-1")
            except Exception:
                texto = conteudo.decode("utf-8", errors="replace")
    else:
        texto = str(conteudo)

    # Remove BOM
    texto = texto.lstrip("\ufeff")

    # Remove espaços desnecessários no início/fim
    texto = texto.strip()

    if not texto:
        raise ValueError("O conteúdo do arquivo XML está vazio.")

    # --------------------------------------------------------------------------
    # Caso seja JSON contendo o XML
    # --------------------------------------------------------------------------

    # Algumas integrações retornam algo como:
    #
    # {
    #     "xml": "<NFe ...>"
    # }
    #
    # Tentamos identificar isso sem prejudicar XML normal.

    if texto.startswith("{") or texto.startswith("["):

        try:
            objeto_json = json.loads(texto)

            texto_xml = _procurar_xml_no_json(objeto_json)

            if texto_xml:
                texto = texto_xml.strip()

        except Exception:
            # Se não for JSON válido, continuamos tentando encontrar
            # o XML dentro do texto.
            pass

    # --------------------------------------------------------------------------
    # Remove Markdown / code fence
    # --------------------------------------------------------------------------

    texto = re.sub(r"```(?:xml|XML)?", "", texto)
    texto = texto.replace("```", "")

    texto = texto.strip()

    # --------------------------------------------------------------------------
    # Procura o início real do XML
    # --------------------------------------------------------------------------

    posicoes_inicio = []

    # XML com declaração
    pos_xml = texto.find("<?xml")

    if pos_xml >= 0:
        posicoes_inicio.append(pos_xml)

    # NF-e normal
    for tag in [
        "<NFe",
        "<nfeProc",
        "<procNFe",
        "<NFE",
    ]:
        pos = texto.find(tag)

        if pos >= 0:
            posicoes_inicio.append(pos)

    if not posicoes_inicio:
        trecho = texto[:500].replace("\n", " ")

        raise ValueError(
            "Não foi possível localizar o início do XML da NF-e.\n\n"
            f"Início recebido:\n{trecho}"
        )

    inicio = min(posicoes_inicio)

    # Remove qualquer texto anterior ao XML
    texto = texto[inicio:].strip()

    # --------------------------------------------------------------------------
    # Remove possíveis informações depois do XML
    # --------------------------------------------------------------------------

    # Primeiro tentamos identificar qual é a raiz.
    #
    # NF-e pode ser:
    #
    # <NFe>...</NFe>
    #
    # ou:
    #
    # <nfeProc>...</nfeProc>

    raiz_match = re.search(
        r"<(NFe|nfeProc|procNFe|NFE)(?:\s|>)",
        texto,
        re.IGNORECASE
    )

    if raiz_match:

        nome_raiz = raiz_match.group(1)

        # Procura o fechamento correspondente
        fechamento = re.search(
            rf"</{re.escape(nome_raiz)}\s*>",
            texto,
            re.IGNORECASE
        )

        if fechamento:
            fim = fechamento.end()

            texto = texto[:fim]

    return texto.strip()


def _procurar_xml_no_json(objeto):
    """
    Procura recursivamente uma string XML dentro de um objeto JSON.
    """

    if isinstance(objeto, str):

        texto = objeto.strip()

        if (
            "<NFe" in texto
            or "<nfeProc" in texto
            or "<procNFe" in texto
            or "<?xml" in texto
        ):
            return texto

        return None

    if isinstance(objeto, dict):

        for valor in objeto.values():

            resultado = _procurar_xml_no_json(valor)

            if resultado:
                return resultado

    elif isinstance(objeto, list):

        for valor in objeto:

            resultado = _procurar_xml_no_json(valor)

            if resultado:
                return resultado

    return None


def _carregar_xml(fonte_xml):
    """
    Carrega o XML aceitando:

    - caminho de arquivo
    - pathlib.Path
    - Streamlit UploadedFile
    - BytesIO
    - bytes
    - string contendo XML
    """

    # --------------------------------------------------------------------------
    # Caso seja objeto de arquivo / Streamlit UploadedFile
    # --------------------------------------------------------------------------

    if hasattr(fonte_xml, "read"):

        try:
            fonte_xml.seek(0)
        except Exception:
            pass

        conteudo = fonte_xml.read()

        if not conteudo:
            raise ValueError("O arquivo XML enviado está vazio.")

        texto = _limpar_conteudo_xml(conteudo)

        try:
            return ET.fromstring(texto)

        except ET.ParseError as e:

            trecho = texto[:500].replace("\n", " ")

            raise ValueError(
                "O arquivo foi identificado como XML, mas possui "
                "erro de estrutura/sintaxe.\n\n"
                f"Erro informado pelo Python: {e}\n\n"
                f"Início do XML após limpeza:\n{trecho}"
            ) from e

    # --------------------------------------------------------------------------
    # Caso seja bytes diretamente
    # --------------------------------------------------------------------------

    if isinstance(fonte_xml, bytes):

        texto = _limpar_conteudo_xml(fonte_xml)

        try:
            return ET.fromstring(texto)

        except ET.ParseError as e:

            trecho = texto[:500].replace("\n", " ")

            raise ValueError(
                "O conteúdo informado não possui XML válido.\n\n"
                f"Erro informado pelo Python: {e}\n\n"
                f"Início do conteúdo:\n{trecho}"
            ) from e

    # --------------------------------------------------------------------------
    # Caso seja caminho de arquivo ou string
    # --------------------------------------------------------------------------

    if isinstance(fonte_xml, str):

        # Se a string for um caminho existente
        import os

        if os.path.isfile(fonte_xml):

            try:
                with open(fonte_xml, "rb") as arquivo:
                    conteudo = arquivo.read()

                texto = _limpar_conteudo_xml(conteudo)

                return ET.fromstring(texto)

            except ET.ParseError as e:

                raise ValueError(
                    "O arquivo informado não possui XML válido.\n\n"
                    f"Erro informado pelo Python: {e}"
                ) from e

        # Caso contrário, considera a própria string como conteúdo XML
        texto = _limpar_conteudo_xml(fonte_xml)

        try:
            return ET.fromstring(texto)

        except ET.ParseError as e:

            trecho = texto[:500].replace("\n", " ")

            raise ValueError(
                "O conteúdo informado não possui XML válido.\n\n"
                f"Erro informado pelo Python: {e}\n\n"
                f"Início do conteúdo:\n{trecho}"
            ) from e

    # --------------------------------------------------------------------------
    # Outros objetos compatíveis com ET
    # --------------------------------------------------------------------------

    try:

        if hasattr(fonte_xml, "seek"):
            fonte_xml.seek(0)

        tree = ET.parse(fonte_xml)

        return tree.getroot()

    except ET.ParseError as e:

        raise ValueError(
            "O arquivo informado não é um XML válido.\n\n"
            f"Erro informado pelo Python: {e}"
        ) from e


# ==============================================================================
# 1. EXTRAÇÃO COMPLETA DA NF-e SEFAZ
# ==============================================================================

def extrair_todos_dados_xml_sefaz(fonte_xml):
    """
    Lê e extrai os blocos da NF-e SEFAZ.

    Compatível com:

    - Streamlit UploadedFile
    - arquivo XML físico
    - bytes
    - string contendo XML
    - JSON contendo XML
    - XML precedido por textos como:
      "XML convertido do JSON recebido:"
    """

    root = _carregar_xml(fonte_xml)

    # Remove namespace
    root = _remover_namespace(root)

    # --------------------------------------------------------------------------
    # Localiza infNFe
    # --------------------------------------------------------------------------

    inf_nfe = root.find(".//infNFe")

    if inf_nfe is None:

        # Alguns documentos podem possuir uma estrutura diferente.
        # Tentamos procurar manualmente.

        for elem in root.iter():

            if elem.tag.lower() == "infnfe":
                inf_nfe = elem
                break

    if inf_nfe is None:

        raise ValueError(
            "O XML foi lido corretamente, porém a tag <infNFe> "
            "não foi encontrada.\n\n"
            "Verifique se o arquivo enviado realmente é uma NF-e "
            "modelo 55."
        )

    # --------------------------------------------------------------------------
    # Chave e versão
    # --------------------------------------------------------------------------

    chave_nfe_id = inf_nfe.attrib.get("Id", "")

    if chave_nfe_id:
        chave_nfe_id = chave_nfe_id.replace("NFe", "")

    if not chave_nfe_id:
        chave_nfe_id = "N/A"

    versao_nfe = inf_nfe.attrib.get("versao", "N/A")

    # --------------------------------------------------------------------------
    # IDE
    # --------------------------------------------------------------------------

    ide = inf_nfe.find("ide")

    dados_ide = {
        "cUF": get_text(ide, "cUF"),
        "cNF": get_text(ide, "cNF"),
        "natOp": get_text(ide, "natOp"),
        "mod": get_text(ide, "mod"),
        "serie": get_text(ide, "serie"),
        "nNF": get_text(ide, "nNF"),
        "dhEmi": get_text(ide, "dhEmi"),
        "dhSaiEnt": get_text(ide, "dhSaiEnt"),
        "tpNF": get_text(ide, "tpNF"),
        "idDest": get_text(ide, "idDest"),
        "cMunFG": get_text(ide, "cMunFG"),
    }

    # --------------------------------------------------------------------------
    # EMITENTE
    # --------------------------------------------------------------------------

    emit = inf_nfe.find("emit")

    dados_emitente = {
        "CNPJ": get_text(emit, "CNPJ", default=""),
        "CPF": get_text(emit, "CPF", default=""),
        "xNome": get_text(emit, "xNome", default=""),
        "xFant": get_text(emit, "xFant", default=""),
        "IE": get_text(emit, "IE", default=""),
        "CRT": get_text(emit, "CRT", default=""),
    }

    # --------------------------------------------------------------------------
    # DESTINATÁRIO
    # --------------------------------------------------------------------------

    dest = inf_nfe.find("dest")

    dados_destinatario = {
        "CNPJ": "",
        "CPF": "",
        "xNome": "",
        "IE": "",
    }

    if dest is not None:

        dados_destinatario["CNPJ"] = get_text(
            dest,
            "CNPJ",
            default=""
        )

        dados_destinatario["CPF"] = get_text(
            dest,
            "CPF",
            default=""
        )

        dados_destinatario["xNome"] = get_text(
            dest,
            "xNome",
            default=""
        )

        dados_destinatario["IE"] = get_text(
            dest,
            "IE",
            default=""
        )

    # --------------------------------------------------------------------------
    # ITENS
    # --------------------------------------------------------------------------

    itens = []

    for det in inf_nfe.findall("det"):

        n_item = det.attrib.get("nItem", "")

        prod = det.find("prod")

        if prod is None:
            continue

        item = {
            "nItem": n_item,
            "cProd": get_text(prod, "cProd", default=""),
            "cEAN": get_text(prod, "cEAN", default=""),
            "xProd": get_text(prod, "xProd", default=""),
            "NCM": get_text(prod, "NCM", default=""),
            "CFOP": get_text(prod, "CFOP", default=""),
            "uCom": get_text(prod, "uCom", default=""),
            "qCom": get_text(prod, "qCom", default="0"),
            "vUnCom": get_text(prod, "vUnCom", default="0.00"),
            "vProd": get_text(prod, "vProd", default="0.00"),
            "cEANTrib": get_text(prod, "cEANTrib", default=""),
            "uTrib": get_text(prod, "uTrib", default=""),
            "qTrib": get_text(prod, "qTrib", default="0"),
            "vUnTrib": get_text(prod, "vUnTrib", default="0.00"),
            "indTot": get_text(prod, "indTot", default=""),
        }

        itens.append(item)

    # --------------------------------------------------------------------------
    # TOTAIS
    # --------------------------------------------------------------------------

    icms_tot = inf_nfe.find("total/ICMSTot")

    dados_totais = {
        "vBC": get_text(icms_tot, "vBC", default="0.00"),
        "vICMS": get_text(icms_tot, "vICMS", default="0.00"),
        "vICMSDeson": get_text(icms_tot, "vICMSDeson", default="0.00"),
        "vFCP": get_text(icms_tot, "vFCP", default="0.00"),
        "vBCST": get_text(icms_tot, "vBCST", default="0.00"),
        "vST": get_text(icms_tot, "vST", default="0.00"),
        "vProd": get_text(icms_tot, "vProd", default="0.00"),
        "vFrete": get_text(icms_tot, "vFrete", default="0.00"),
        "vSeg": get_text(icms_tot, "vSeg", default="0.00"),
        "vDesc": get_text(icms_tot, "vDesc", default="0.00"),
        "vII": get_text(icms_tot, "vII", default="0.00"),
        "vIPI": get_text(icms_tot, "vIPI", default="0.00"),
        "vPIS": get_text(icms_tot, "vPIS", default="0.00"),
        "vCOFINS": get_text(icms_tot, "vCOFINS", default="0.00"),
        "vOutro": get_text(icms_tot, "vOutro", default="0.00"),
        "vNF": get_text(icms_tot, "vNF", default="0.00"),
    }

    # --------------------------------------------------------------------------
    # PROTOCOLO
    # --------------------------------------------------------------------------

    inf_prot = root.find(".//protNFe/infProt")

    ch_nfe = get_text(
        inf_prot,
        "chNFe",
        default=""
    )

    # Se o protocolo não tiver a chave, utiliza o Id da infNFe
    if not ch_nfe:
        ch_nfe = chave_nfe_id

    dados_protocolo = {
        "chNFe": ch_nfe,
        "dhRecbto": get_text(
            inf_prot,
            "dhRecbto",
            default=""
        ),
        "nProt": get_text(
            inf_prot,
            "nProt",
            default=""
        ),
        "cStat": get_text(
            inf_prot,
            "cStat",
            default=""
        ),
        "xMotivo": get_text(
            inf_prot,
            "xMotivo",
            default=""
        ),
    }

    # --------------------------------------------------------------------------
    # INFORMAÇÕES ADICIONAIS
    # --------------------------------------------------------------------------

    inf_adic = inf_nfe.find("infAdic")

    inf_cpl = get_text(
        inf_adic,
        "infCpl",
        default=""
    )

    # --------------------------------------------------------------------------
    # RETORNO FINAL
    # --------------------------------------------------------------------------

    return {
        "chave_id": chave_nfe_id,
        "versao": versao_nfe,
        "ide": dados_ide,
        "emitente": dados_emitente,
        "destinatario": dados_destinatario,
        "itens": itens,
        "totais": dados_totais,
        "protocolo": dados_protocolo,
        "infAdic": {
            "infCpl": inf_cpl
        },
    }


# ==============================================================================
# 2. RESUMO OPERACIONAL
# ==============================================================================

def extrair_info_operacional_xml(dados):
    """
    Gera o resumo operacional da NF-e.
    """

    ide = dados.get("ide", {})

    inf_cpl = (
        dados
        .get("infAdic", {})
        .get("infCpl", "")
    )

    nota = ide.get("nNF", "N/A")
    serie = ide.get("serie", "N/A")

    centro_match = re.search(
        r"(?:CENTRO|DEP|DEPOSITO)\b[:\s]*([A-Za-z0-9_-]+)",
        inf_cpl,
        re.IGNORECASE
    )

    viagem_match = re.search(
        r"(?:VIAGEM|VG)\b[:\s]*([0-9]+)",
        inf_cpl,
        re.IGNORECASE
    )

    inicio_match = re.search(
        r"(?:INICIO|INÍCIO)\b[:\s]*([0-9/:\s-]+)",
        inf_cpl,
        re.IGNORECASE
    )

    fechamento_match = re.search(
        r"(?:FECHAMENTO|FIM)\b[:\s]*([0-9/:\s-]+)",
        inf_cpl,
        re.IGNORECASE
    )

    linhas = [
        f"NOTA FISCAL: {nota}",
        f"SÉRIE: {serie}",
        f"CENTRO: {centro_match.group(1) if centro_match else 'N/A'}",
        f"VIAGEM: {viagem_match.group(1) if viagem_match else 'N/A'}",
        f"INÍCIO DA VIAGEM: {inicio_match.group(1) if inicio_match else 'N/A'}",
        f"FECHAMENTO DA VIAGEM: {fechamento_match.group(1) if fechamento_match else 'N/A'}",
        "-" * 50,
        "PRODUTOS:",
    ]

    for item in dados.get("itens", []):

        linhas.append(
            f" - [{item.get('cProd', '')}] "
            f"{item.get('xProd', '')} | "
            f"QTD: {item.get('qCom', '0')} | "
            f"VALOR: R$ {item.get('vProd', '0.00')}"
        )

    return "\n".join(linhas)


# ==============================================================================
# 3. EXIBIÇÃO NO CONSOLE
# ==============================================================================

def exibir_resumo_console(dados):
    """
    Exibe os dados principais no terminal.
    """

    print("\n" + "=" * 70)
    print("IDENTIFICAÇÃO DA NF-e")
    print("=" * 70)

    print(
        f"Chave de Acesso: "
        f"{dados.get('protocolo', {}).get('chNFe', 'N/A')}"
    )

    print(
        f"Número NF     : "
        f"{dados.get('ide', {}).get('nNF', 'N/A')}"
    )

    print(
        f"Série         : "
        f"{dados.get('ide', {}).get('serie', 'N/A')}"
    )

    print(
        f"Data Emissão  : "
        f"{dados.get('ide', {}).get('dhEmi', 'N/A')}"
    )

    print("\n" + "=" * 70)
    print("EMITENTE")
    print("=" * 70)

    print(
        f"Razão Social: "
        f"{dados.get('emitente', {}).get('xNome', 'N/A')}"
    )

    print(
        f"CNPJ: "
        f"{dados.get('emitente', {}).get('CNPJ', 'N/A')}"
    )

    print("\n" + "=" * 70)
    print("DESTINATÁRIO")
    print("=" * 70)

    print(
        f"Nome: "
        f"{dados.get('destinatario', {}).get('xNome', 'N/A')}"
    )

    print(
        f"CNPJ/CPF: "
        f"{dados.get('destinatario', {}).get('CNPJ') or dados.get('destinatario', {}).get('CPF', 'N/A')}"
    )

    print("\n" + "=" * 70)
    print(
        f"PRODUTOS ({len(dados.get('itens', []))} item(ns))"
    )
    print("=" * 70)

    for item in dados.get("itens", []):

        print(
            f"Item {item.get('nItem', '')}: "
            f"{item.get('xProd', '')} | "
            f"Código: {item.get('cProd', '')} | "
            f"Qtd: {item.get('qCom', '0')} "
            f"{item.get('uCom', '')} | "
            f"Valor: R$ {item.get('vProd', '0.00')}"
        )

    print("\n" + "=" * 70)
    print("TOTAIS E PROTOCOLO")
    print("=" * 70)

    print(
        f"Valor Total: "
        f"R$ {dados.get('totais', {}).get('vNF', '0.00')}"
    )

    print(
        f"Status: "
        f"{dados.get('protocolo', {}).get('cStat', 'N/A')} - "
        f"{dados.get('protocolo', {}).get('xMotivo', 'N/A')}"
    )


# ==============================================================================
# 4. CONCILIAÇÃO E GERAÇÃO DE SQL
# ==============================================================================

def _sql_valor(valor):
    """
    Prepara um valor para ser utilizado dentro de SQL.

    Strings recebem aspas.
    None vira NULL.
    Números são mantidos sem aspas quando possível.
    """

    if valor is None:
        return "NULL"

    valor = str(valor)

    if valor.strip() == "":
        return "''"

    # Tenta identificar números decimais
    try:
        float(valor)

        # Não coloca aspas em números
        if re.match(r"^-?\d+(\.\d+)?$", valor.strip()):
            return valor.strip()

    except Exception:
        pass

    return "'" + valor.replace("'", "''") + "'"


def conciliar_e_gerar_sqls(
    dados_xml,
    dados_banco=None,
    tabela_nf=None
):
    """
    Compara o XML com os dados do banco e gera SQL de correção.

    tabela_nf é opcional e foi mantido para compatibilidade com o app.py.

    Estrutura esperada do banco:

        invoice
        invoiceext
        invoiceitem
        invoiceitemext
    """

    chave_acesso = dados_xml.get(
        "protocolo",
        {}
    ).get(
        "chNFe",
        ""
    )

    # --------------------------------------------------------------------------
    # DADOS XML
    # --------------------------------------------------------------------------

    ide = dados_xml.get("ide", {})
    emitente = dados_xml.get("emitente", {})
    destinatario = dados_xml.get("destinatario", {})
    totais = dados_xml.get("totais", {})
    protocolo = dados_xml.get("protocolo", {})

    # --------------------------------------------------------------------------
    # QUERIES DE VERIFICAÇÃO
    # --------------------------------------------------------------------------

    sql_check_count = f"""
SELECT COUNT(*) AS total
FROM invoiceext
WHERE access_key = {_sql_valor(chave_acesso)};
""".strip()

    sql_select_comparativo = f"""
SELECT
    i.invoice_id,
    i.invoice_number,
    i.series,
    i.issuer_name,
    i.total_invoice_amount,
    ie.access_key,
    ie.sefaz_status_code,
    ie.protocol_number
FROM invoice i
INNER JOIN invoiceext ie
    ON i.invoice_id = ie.invoice_id
WHERE ie.access_key = {_sql_valor(chave_acesso)};
""".strip()

    # --------------------------------------------------------------------------
    # MAPEAMENTO INVOICE
    # --------------------------------------------------------------------------

    mapeamento_invoice = {
        "invoice_number": ide.get("nNF", ""),
        "series": ide.get("serie", ""),
        "issue_date": ide.get("dhEmi", ""),
        "issuer_cnpj": emitente.get("CNPJ", ""),
        "issuer_name": emitente.get("xNome", ""),
        "recipient_cnpj": (
            destinatario.get("CNPJ")
            or destinatario.get("CPF")
            or ""
        ),
        "recipient_name": destinatario.get("xNome", ""),
        "total_invoice_amount": totais.get("vNF", "0.00"),
    }

    # --------------------------------------------------------------------------
    # MAPEAMENTO INVOICEEXT
    # --------------------------------------------------------------------------

    mapeamento_invoiceext = {
        "access_key": chave_acesso,
        "sefaz_status_code": protocolo.get("cStat", ""),
        "sefaz_status_reason": protocolo.get("xMotivo", ""),
        "protocol_number": protocolo.get("nProt", ""),
        "protocol_date": protocolo.get("dhRecbto", ""),
        "operation_nature": ide.get("natOp", ""),
        "crt_code": emitente.get("CRT", ""),
        "v_bc_icms": totais.get("vBC", "0.00"),
        "v_icms": totais.get("vICMS", "0.00"),
    }

    # ==============================================================================
    # CENÁRIO 1 - NOTA NÃO ENCONTRADA
    # ==============================================================================

    if dados_banco is None:

        cols_inv = list(mapeamento_invoice.keys())

        vals_inv = [
            _sql_valor(v)
            for v in mapeamento_invoice.values()
        ]

        cols_ext = list(mapeamento_invoiceext.keys())

        vals_ext = [
            _sql_valor(v)
            for v in mapeamento_invoiceext.values()
        ]

        # ----------------------------------------------------------------------
        # ITENS
        # ----------------------------------------------------------------------

        sql_itens = []

        for item in dados_xml.get("itens", []):

            sql_item = f"""
-- Item {item.get('nItem', '')}

INSERT INTO invoiceitem (
    invoice_id,
    item_number,
    product_code,
    product_description,
    ucom,
    qcom,
    vuncom,
    vprod
)
VALUES (
    @new_invoice_id,
    {_sql_valor(item.get('nItem', ''))},
    {_sql_valor(item.get('cProd', ''))},
    {_sql_valor(item.get('xProd', ''))},
    {_sql_valor(item.get('uCom', ''))},
    {_sql_valor(item.get('qCom', '0'))},
    {_sql_valor(item.get('vUnCom', '0.00'))},
    {_sql_valor(item.get('vProd', '0.00'))}
);

SET @new_item_id = SCOPE_IDENTITY();

INSERT INTO invoiceitemext (
    invoice_item_id,
    ncm,
    cfop,
    gtin_ean,
    gtin_ean_trib,
    utrib,
    qtrib,
    vuntrib,
    indtot
)
VALUES (
    @new_item_id,
    {_sql_valor(item.get('NCM', ''))},
    {_sql_valor(item.get('CFOP', ''))},
    {_sql_valor(item.get('cEAN', ''))},
    {_sql_valor(item.get('cEANTrib', ''))},
    {_sql_valor(item.get('uTrib', ''))},
    {_sql_valor(item.get('qTrib', '0'))},
    {_sql_valor(item.get('vUnTrib', '0.00'))},
    {_sql_valor(item.get('indTot', ''))}
);
""".strip()

            sql_itens.append(sql_item)

        # ----------------------------------------------------------------------
        # SCRIPT COMPLETO
        # ----------------------------------------------------------------------

        sql_script_insert = f"""
BEGIN TRANSACTION;

-- ============================================================
-- 1. INSERIR CABEÇALHO DA NOTA
-- ============================================================

INSERT INTO invoice (
    {", ".join(cols_inv)}
)
VALUES (
    {", ".join(vals_inv)}
);

DECLARE @new_invoice_id INT = SCOPE_IDENTITY();
DECLARE @new_item_id INT;

-- ============================================================
-- 2. INSERIR EXTENSÃO DA NOTA
-- ============================================================

INSERT INTO invoiceext (
    invoice_id,
    {", ".join(cols_ext)}
)
VALUES (
    @new_invoice_id,
    {", ".join(vals_ext)}
);

-- ============================================================
-- 3. INSERIR ITENS
-- Quantidade: {len(dados_xml.get("itens", []))} item(ns)
-- ============================================================

{chr(10).join(sql_itens)}

COMMIT TRANSACTION;
""".strip()

        return {
            "status_banco": "NAO_ENCONTRADO",
            "sql_check_count": sql_check_count,
            "sql_select": sql_select_comparativo,
            "divergencias": [],
            "sql_correcao": sql_script_insert,
        }

    # ==============================================================================
    # CENÁRIO 2 - NOTA ENCONTRADA
    # ==============================================================================

    divergencias = []

    updates_invoice = []
    updates_invoiceext = []

    # --------------------------------------------------------------------------
    # COMPARA INVOICE
    # --------------------------------------------------------------------------

    for coluna, valor_xml in mapeamento_invoice.items():

        valor_banco = str(
            dados_banco.get(coluna, "")
        )

        valor_xml_str = str(valor_xml)

        if (
            valor_banco.strip().upper()
            != valor_xml_str.strip().upper()
        ):

            divergencias.append({
                "tabela": "invoice",
                "coluna": coluna,
                "valor_xml": valor_xml,
                "valor_banco": valor_banco,
            })

            updates_invoice.append(
                f"{coluna} = {_sql_valor(valor_xml)}"
            )

    # --------------------------------------------------------------------------
    # COMPARA INVOICEEXT
    # --------------------------------------------------------------------------

    for coluna, valor_xml in mapeamento_invoiceext.items():

        valor_banco = str(
            dados_banco.get(coluna, "")
        )

        valor_xml_str = str(valor_xml)

        if (
            valor_banco.strip().upper()
            != valor_xml_str.strip().upper()
        ):

            divergencias.append({
                "tabela": "invoiceext",
                "coluna": coluna,
                "valor_xml": valor_xml,
                "valor_banco": valor_banco,
            })

            updates_invoiceext.append(
                f"{coluna} = {_sql_valor(valor_xml)}"
            )

    # --------------------------------------------------------------------------
    # GERA UPDATES
    # --------------------------------------------------------------------------

    sql_updates = []

    invoice_id = dados_banco.get(
        "invoice_id",
        "@id"
    )

    if updates_invoice:

        sql_updates.append(
            f"""
UPDATE invoice
SET
    {", ".join(updates_invoice)}
WHERE invoice_id = {_sql_valor(invoice_id)};
""".strip()
        )

    if updates_invoiceext:

        sql_updates.append(
            f"""
UPDATE invoiceext
SET
    {", ".join(updates_invoiceext)},
    updated_at = GETDATE()
WHERE access_key = {_sql_valor(chave_acesso)};
""".strip()
        )

    # --------------------------------------------------------------------------
    # RESULTADO FINAL
    # --------------------------------------------------------------------------

    if sql_updates:

        sql_script_update = f"""
BEGIN TRANSACTION;

{chr(10).join(sql_updates)}

COMMIT TRANSACTION;
""".strip()

    else:

        sql_script_update = f"""
-- ============================================================
-- REGISTRO PERFEITAMENTE CONCILIADO
-- ============================================================
-- Chave NF-e: {chave_acesso}
-- Nenhuma divergência encontrada entre XML e banco.
""".strip()

    return {
        "status_banco": "ENCONTRADO",
        "sql_check_count": sql_check_count,
        "sql_select": sql_select_comparativo,
        "divergencias": divergencias,
        "sql_correcao": sql_script_update,
    }


# ==============================================================================
# 5. TESTE LOCAL
# ==============================================================================

if __name__ == "__main__":

    caminho_do_xml = "nota_teste.xml"

    try:

        print("=" * 70)
        print("TESTE DO EXTRATOR DE XML NF-e")
        print("=" * 70)

        dados_xml = extrair_todos_dados_xml_sefaz(
            caminho_do_xml
        )

        print("\nXML lido com sucesso!")

        exibir_resumo_console(
            dados_xml
        )

        print("\n" + "=" * 70)
        print("TESTE DE CONCILIAÇÃO")
        print("=" * 70)

        simulacao_banco_divergente = {
            "invoice_id": 105,
            "invoice_number": "1",
            "series": "1",
            "issuer_name": "RAZAO SOCIAL ERRADA NO BANCO LTDA",
            "total_invoice_amount": "80.00",
            "sefaz_status_code": "100",
            "protocol_number": "135230000000001",
        }

        resultado = conciliar_e_gerar_sqls(
            dados_xml,
            dados_banco=simulacao_banco_divergente
        )

        print("\n[1. QUERY DE VERIFICAÇÃO]")
        print(resultado["sql_check_count"])

        print("\n[2. QUERY COMPARATIVA]")
        print(resultado["sql_select"])

        if resultado["divergencias"]:

            print(
                f"\n[3. DIVERGÊNCIAS: "
                f"{len(resultado['divergencias'])}]"
            )

            for divergencia in resultado["divergencias"]:

                print(
                    f" - {divergencia['tabela']}."
                    f"{divergencia['coluna']}: "
                    f"Banco='{divergencia['valor_banco']}' | "
                    f"XML='{divergencia['valor_xml']}'"
                )

        print("\n[4. SCRIPT DE CORREÇÃO]")
        print(resultado["sql_correcao"])

    except Exception as e:

        print("\n" + "=" * 70)
        print("ERRO NO TESTE")
        print("=" * 70)

        print(str(e))