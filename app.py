import streamlit as st
import pandas as pd
import re

# ==============================================================================
# IMPORTS
# ==============================================================================

from extrator import (
    extrair_todos_dados_xml_sefaz,
    extrair_info_operacional_xml,
    conciliar_e_gerar_sqls
)

from main import (
    conectar_sql_server,
    buscar_nota_banco_real,
    listar_tabelas_banco,
    listar_colunas_tabela,
    consultar_dataframe
)


# ==============================================================================
# CONFIGURAÇÃO DA PÁGINA
# ==============================================================================

st.set_page_config(
    page_title="Conciliador & Gerador de Scripts Fiscal",
    layout="wide"
)

st.title("📄 Audit & Conciliador de Notas Fiscais (SEFAZ v4.00)")


# ==============================================================================
# PARÂMETROS DISPONÍVEIS PARA OS MODELOS
# ==============================================================================

PARAMETROS_DISPONIVEIS = {
    "cidcompany": "Empresa (cidcompany)",
    "cidbranchinvoice": "Filial / Centro (cidbranchinvoice)",
    "cidinvoice": "Número da Nota (cidinvoice)",
    "cserie": "Série (cserie)",
    "pedido_original": "Pedido/Nota Original",
    "novo_pedido": "Novo Pedido / Nota Nova",
    "invoice": "Invoice",
    "serie": "Série",
    "centro": "Centro",
    "cidproduct": "Código do Produto (cidproduct)",
    "nseq": "Sequência (nseq)",
    "chave_acesso": "Chave de Acesso",
    "cnpj_emit": "CNPJ Emitente"
}


# ==============================================================================
# TEMPLATES PADRÃO
# ==============================================================================

if "templates_sql" not in st.session_state:
    st.session_state.templates_sql = {

        "Order com duas notas": {
            "descricao": "Gera os scripts para desmembrar o pedido duplicado criando uma cópia no banco.",

            "parametros": [
                "cidcompany",
                "cidbranchinvoice",
                "cidinvoice",
                "cserie",
                "pedido_original",
                "novo_pedido"
            ],

            "sql_count": """SELECT COUNT(*) AS total_linhas_afetadas 
FROM tb_pedidos 
WHERE cidcompany = '{cidcompany}' 
  AND cidbranchinvoice = '{cidbranchinvoice}' 
  AND corder_id = '{pedido_original}';""",

            "sql": """INSERT INTO tb_pedidos (cidcompany, cidbranchinvoice, corder_id, valor_pedido, cliente)
SELECT cidcompany, cidbranchinvoice, '{novo_pedido}', valor_pedido, cliente
FROM tb_pedidos
WHERE cidcompany = '{cidcompany}' 
  AND cidbranchinvoice = '{cidbranchinvoice}' 
  AND corder_id = '{pedido_original}';

UPDATE tb_notas_fiscais
SET corder_id = '{novo_pedido}'
WHERE cidcompany = '{cidcompany}'
  AND cidbranchinvoice = '{cidbranchinvoice}'
  AND cidinvoice = '{cidinvoice}'
  AND cserie = '{cserie}';"""
        },

        "Diferença Sequencial": {
            "descricao": "Ajusta a sequência e vinculação quando há salto de numeração no ERP.",

            "parametros": [
                "invoice",
                "serie",
                "centro",
                "cidproduct",
                "nseq"
            ],

            "sql_count": """SELECT COUNT(*) AS total_linhas_afetadas
FROM tb_notas_fiscais
WHERE invoice = '{invoice}'
  AND serie = '{serie}'
  AND centro = '{centro}'
  AND cidproduct = '{cidproduct}'
  AND nseq = '{nseq}';""",

            "sql": """UPDATE tb_notas_fiscais
SET cseq_status = 'AJUSTADO',
    nseq = '{nseq}'
WHERE invoice = '{invoice}'
  AND serie = '{serie}'
  AND centro = '{centro}'
  AND cidproduct = '{cidproduct}'
  AND nseq = '{nseq}';"""
        }
    }


# ==============================================================================
# ESTADO DA CONEXÃO
# ==============================================================================

if "conexao_ok" not in st.session_state:
    st.session_state.conexao_ok = False

if "tabelas" not in st.session_state:
    st.session_state.tabelas = []

if "qtd_afetada_tmp" not in st.session_state:
    st.session_state.qtd_afetada_tmp = None


# ==============================================================================
# MENU PRINCIPAL
# ==============================================================================

opcao_menu = st.sidebar.radio(
    "MENU PRINCIPAL",
    [
        "1. Auditoria XML / SQL",
        "2. Configurações",
        "3. Sobre / Licença"
    ]
)


# ==============================================================================
# MENU 1 - AUDITORIA XML / SQL
# ==============================================================================

if opcao_menu == "1. Auditoria XML / SQL":

    st.title("📄 Auditoria SEFAZ XML e Gerador SQL")

    # --------------------------------------------------------------------------
    # CONEXÃO
    # --------------------------------------------------------------------------

    if not st.session_state.conexao_ok:
        st.info(
            "ℹ️ O banco de dados não está conectado. "
            "Você pode conectar em Configurações."
        )

    # --------------------------------------------------------------------------
    # UPLOAD XML
    # --------------------------------------------------------------------------

    arquivo_xml = st.file_uploader(
        "Arraste e solte o XML da Nota Fiscal aqui",
        type=["xml"]
    )

    if arquivo_xml is not None:

        try:

            dados_xml = extrair_todos_dados_xml_sefaz(arquivo_xml)

            chave_xml = dados_xml.get("protocolo", {}).get("chNFe", "")

            st.success(
                f"XML processado com sucesso! Chave: `{chave_xml}`"
            )

            tab_resumo, tab_auditoria, tab_console = st.tabs(
                [
                    "📌 Resumo da NF-e",
                    "🔍 Conciliação Visual",
                    "🛠️ Gerador de Scripts & Chamados"
                ]
            )

            # ==================================================================
            # TAB 1 - RESUMO
            # ==================================================================

            with tab_resumo:

                st.subheader("📋 Resumo Operacional da Nota Fiscal")

                texto_copia = extrair_info_operacional_xml(dados_xml)

                st.code(
                    texto_copia,
                    language="text"
                )

                with st.expander(
                    "🔍 Ver Detalhes Completos dos Itens do XML"
                ):

                    st.dataframe(
                        pd.DataFrame(dados_xml.get("itens", [])),
                        use_container_width=True
                    )

            # ==================================================================
            # TAB 2 - AUDITORIA / CONCILIAÇÃO
            # ==================================================================

            with tab_auditoria:

                if not st.session_state.conexao_ok:

                    st.warning(
                        "⚠️ Conecte ao SQL Server em Configurações "
                        "para consultar os dados do banco."
                    )

                else:

                    conn = None

                    try:

                        # ------------------------------------------------------
                        # CONFIGURAÇÃO SALVA
                        # ------------------------------------------------------

                        cfg = st.session_state.get(
                            "config_bd",
                            {}
                        )

                        db_server = cfg.get("server", "localhost")
                        db_name = cfg.get("database", "db_fiscal")
                        db_auth = cfg.get("auth_type", "Windows")
                        db_user = cfg.get("user", "")
                        db_pass = cfg.get("password", "")
                        db_driver = cfg.get(
                            "driver",
                            "ODBC Driver 17 for SQL Server"
                        )
                        db_port = cfg.get("port", "")

                        # ------------------------------------------------------
                        # TABELA
                        # ------------------------------------------------------

                        if not st.session_state.tabelas:

                            conn_tmp = conectar_sql_server(
                                db_server,
                                db_port,
                                db_name,
                                db_auth,
                                db_user,
                                db_pass
                            )

                            st.session_state.tabelas = (
                                listar_tabelas_banco(conn_tmp)
                            )

                            conn_tmp.close()

                        tabela_selecionada = st.selectbox(
                            "Tabela de NFs",
                            st.session_state.tabelas
                        )

                        # ------------------------------------------------------
                        # COLUNAS
                        # ------------------------------------------------------

                        conn_tmp = conectar_sql_server(
                            db_server,
                            db_port,
                            db_name,
                            db_auth,
                            db_user,
                            db_pass
                        )

                        colunas = listar_colunas_tabela(
                            conn_tmp,
                            tabela_selecionada
                        )

                        conn_tmp.close()

                        col_chave = st.selectbox(
                            "Coluna da Chave de Acesso",
                            colunas
                        )

                        # ------------------------------------------------------
                        # MAPEAMENTO
                        # ------------------------------------------------------

                        st.markdown("### 📐 Mapeamento XML × Banco")

                        de_para = {}

                        map_fields = {
                            "cnpj_emitente": "CNPJ Emitente",
                            "razao_emitente": "Razão Social Emitente",
                            "numero_nf": "Número da NF",
                            "serie": "Série",
                            "valor_total": "Valor Total",
                            "n_protocolo": "Nº Protocolo",
                            "status_sefaz": "Status SEFAZ"
                        }

                        cols_map = ["(Não Mapear)"] + colunas

                        for campo_k, label_v in map_fields.items():

                            selecionado = st.selectbox(
                                label_v,
                                cols_map,
                                key=f"map_{campo_k}"
                            )

                            de_para[campo_k] = (
                                ""
                                if selecionado == "(Não Mapear)"
                                else selecionado
                            )

                        # ------------------------------------------------------
                        # CONSULTA
                        # ------------------------------------------------------

                        conn = conectar_sql_server(
                            db_server,
                            db_port,
                            db_name,
                            db_auth,
                            db_user,
                            db_pass
                        )

                        dados_banco = buscar_nota_banco_real(
                            conn,
                            tabela_selecionada,
                            col_chave,
                            chave_xml,
                            de_para
                        )

                        resultado = conciliar_e_gerar_sqls(
                            dados_xml,
                            dados_banco=dados_banco,
                            tabela_nf=tabela_selecionada
                        )

                        if resultado["status_banco"] == "NAO_ENCONTRADO":

                            st.error(
                                "❌ Nota Fiscal NÃO encontrada "
                                "no banco de dados!"
                            )

                        elif resultado["divergencias"]:

                            st.warning(
                                f"⚠️ Encontradas "
                                f"{len(resultado['divergencias'])} "
                                f"divergência(s)!"
                            )

                            st.dataframe(
                                pd.DataFrame(
                                    resultado["divergencias"]
                                ),
                                use_container_width=True
                            )

                        else:

                            st.success(
                                "✅ Nota Fiscal perfeitamente "
                                "conciliada com o banco de dados!"
                            )

                        st.subheader(
                            "Script Sugerido para o Chamado"
                        )

                        st.code(
                            resultado["sql_correcao"],
                            language="sql"
                        )

                    finally:

                        if conn is not None:
                            conn.close()

            # ==================================================================
            # TAB 3 - GERADOR DE SCRIPTS & CHAMADOS
            # ==================================================================

            with tab_console:

                sub_tab_templates, sub_tab_livre = st.tabs(
                    [
                        "📋 Gerar Script para Chamado",
                        "🔍 Consulta Livre (SELECT)"
                    ]
                )

                # ==============================================================
                # GERADOR
                # ==============================================================

                with sub_tab_templates:

                    st.subheader(
                        "Gerador de Script & Validação de Impacto"
                    )

                    nome_tmpl = st.selectbox(
                        "Selecione o Cenário de Erro",
                        list(
                            st.session_state.templates_sql.keys()
                        )
                    )

                    tmpl_atual = (
                        st.session_state.templates_sql[nome_tmpl]
                    )

                    st.caption(
                        f"ℹ️ {tmpl_atual.get('descricao', '')}"
                    )

                    # ----------------------------------------------------------
                    # PARÂMETROS DO MODELO
                    # ----------------------------------------------------------

                    parametros_modelo = tmpl_atual.get(
                        "parametros",
                        []
                    )

                    valores = {}

                    if parametros_modelo:

                        st.markdown(
                            "##### 📝 Parâmetros para Substituição"
                        )

                        colunas_parametros = st.columns(3)

                        for idx, parametro in enumerate(
                            parametros_modelo
                        ):

                            label = PARAMETROS_DISPONIVEIS.get(
                                parametro,
                                parametro
                            )

                            valor_padrao = ""

                            # --------------------------------------------------
                            # Valores vindos automaticamente do XML
                            # --------------------------------------------------

                            if parametro == "cidinvoice":
                                valor_padrao = str(
                                    dados_xml["ide"].get(
                                        "nNF",
                                        ""
                                    )
                                )

                            elif parametro == "cserie":
                                valor_padrao = str(
                                    dados_xml["ide"].get(
                                        "serie",
                                        ""
                                    )
                                )

                            elif parametro == "serie":
                                valor_padrao = str(
                                    dados_xml["ide"].get(
                                        "serie",
                                        ""
                                    )
                                )

                            elif parametro == "chave_acesso":
                                valor_padrao = str(
                                    dados_xml["protocolo"].get(
                                        "chNFe",
                                        ""
                                    )
                                )

                            elif parametro == "cnpj_emit":
                                valor_padrao = str(
                                    dados_xml["emitente"].get(
                                        "CNPJ",
                                        ""
                                    )
                                )

                            valores[parametro] = (
                                colunas_parametros[
                                    idx % 3
                                ].text_input(
                                    label,
                                    value=valor_padrao,
                                    key=f"param_{nome_tmpl}_{parametro}"
                                )
                            )

                    # ----------------------------------------------------------
                    # SUBSTITUIÇÃO DOS PARÂMETROS
                    # ----------------------------------------------------------

                    sql_count_original = tmpl_atual.get(
                        "sql_count",
                        ""
                    )

                    sql_original = tmpl_atual.get(
                        "sql",
                        ""
                    )

                    sql_count_gerado = sql_count_original
                    sql_final_gerado = sql_original

                    for chave, valor in valores.items():

                        sql_count_gerado = (
                            sql_count_gerado.replace(
                                "{" + chave + "}",
                                str(valor)
                            )
                        )

                        sql_final_gerado = (
                            sql_final_gerado.replace(
                                "{" + chave + "}",
                                str(valor)
                            )
                        )

                    # ==========================================================
                    # MODELO DO CHAMADO
                    # ==========================================================

                    st.markdown("---")

                    st.markdown(
                        "##### 📋 1. Modelo do Chamado Pronto"
                    )

                    # ----------------------------------------------------------
                    # Remove comentários SQL do arquivo final
                    # ----------------------------------------------------------

                    def remover_comentarios_sql(sql):

                        # Remove comentários de linha --
                        sql = re.sub(
                            r"--[^\r\n]*",
                            "",
                            sql
                        )

                        # Remove comentários /* ... */
                        sql = re.sub(
                            r"/\*.*?\*/",
                            "",
                            sql,
                            flags=re.DOTALL
                        )

                        # Remove linhas vazias
                        linhas = [
                            linha.strip()
                            for linha in sql.splitlines()
                            if linha.strip()
                        ]

                        return "\n".join(linhas)

                    sql_sem_comentarios = (
                        remover_comentarios_sql(
                            sql_final_gerado
                        )
                    )

                    # ----------------------------------------------------------
                    # TEXTO DO CHAMADO
                    # ----------------------------------------------------------

                    texto_chamado_pronto = (
                        sql_sem_comentarios
                    )

                    st.code(
                        texto_chamado_pronto,
                        language="sql"
                    )

                    # ----------------------------------------------------------
                    # DOWNLOAD
                    # ----------------------------------------------------------

                    cidinvoice_nome = valores.get(
                        "cidinvoice",
                        dados_xml["ide"].get("nNF", "")
                    )

                    cserie_nome = valores.get(
                        "cserie",
                        dados_xml["ide"].get("serie", "")
                    )

                    centro_nome = valores.get(
                        "cidbranchinvoice",
                        valores.get(
                            "centro",
                            ""
                        )
                    )

                    nome_arquivo_txt = (
                        f"White Martins - "
                        f"{nome_tmpl} - "
                        f"NF {cidinvoice_nome} - "
                        f"Serie {cserie_nome} - "
                        f"Centro {centro_nome}.txt"
                    )

                    st.download_button(
                        label="📥 Baixar Script (.txt)",
                        data=texto_chamado_pronto,
                        file_name=nome_arquivo_txt,
                        mime="text/plain"
                    )

                    # ==========================================================
                    # VALIDAÇÃO DE LINHAS AFETADAS
                    # ==========================================================

                    st.markdown("---")

                    st.markdown(
                        "##### 🔍 2. Validar Linhas Afetadas no Banco "
                        "(SELECT COUNT)"
                    )

                    if not sql_count_original:

                        st.warning(
                            "⚠️ Este modelo não possui um SELECT COUNT "
                            "cadastrado."
                        )

                    else:

                        st.code(
                            sql_count_gerado,
                            language="sql"
                        )

                        if st.button(
                            "📊 Consultar Qtd. de Linhas Afetadas",
                            key=f"count_{nome_tmpl}"
                        ):

                            if not st.session_state.conexao_ok:

                                st.warning(
                                    "Conecte ao banco em "
                                    "Configurações antes de executar "
                                    "a validação."
                                )

                            else:

                                try:

                                    cfg = (
                                        st.session_state[
                                            "config_bd"
                                        ]
                                    )

                                    conn = conectar_sql_server(
                                        cfg.get(
                                            "server",
                                            "localhost"
                                        ),
                                        cfg.get(
                                            "port",
                                            ""
                                        ),
                                        cfg.get(
                                            "database",
                                            "db_fiscal"
                                        ),
                                        cfg.get(
                                            "auth_type",
                                            "Windows"
                                        ),
                                        cfg.get(
                                            "user",
                                            ""
                                        ),
                                        cfg.get(
                                            "password",
                                            ""
                                        )
                                    )

                                    df_count = consultar_dataframe(
                                        conn,
                                        sql_count_gerado
                                    )

                                    conn.close()

                                    if (
                                        df_count is not None
                                        and not df_count.empty
                                    ):

                                        qtd = df_count.iloc[0, 0]

                                        st.session_state[
                                            "qtd_afetada_tmp"
                                        ] = int(qtd)

                                        st.success(
                                            f"✅ Quantidade de linhas "
                                            f"afetadas: **{int(qtd)}**"
                                        )

                                    else:

                                        st.warning(
                                            "A consulta não retornou "
                                            "um valor de quantidade."
                                        )

                                except Exception as e:

                                    st.error(
                                        "Erro ao executar SELECT COUNT: "
                                        f"{e}"
                                    )

                    # ----------------------------------------------------------
                    # RESULTADO DA VALIDAÇÃO
                    # ----------------------------------------------------------

                    if (
                        st.session_state.get(
                            "qtd_afetada_tmp"
                        ) is not None
                    ):

                        st.info(
                            "📊 Linhas encontradas pelo SELECT COUNT: "
                            f"**{st.session_state['qtd_afetada_tmp']}**"
                        )

                # ==============================================================
                # CONSULTA LIVRE
                # ==============================================================

                with sub_tab_livre:

                    st.subheader(
                        "🔍 Consulta Livre (SELECT)"
                    )

                    cfg = st.session_state.get(
                        "config_bd",
                        {}
                    )

                    if st.session_state.tabelas:

                        tabela_default = (
                            st.session_state.tabelas[0]
                        )

                    else:

                        tabela_default = "tb_notas_fiscais"

                    q_default = (
                        f"SELECT TOP 10 * "
                        f"FROM {tabela_default}"
                    )

                    query_livre = st.text_area(
                        "Digite sua query SELECT de consulta:",
                        value=q_default
                    )

                    if st.button(
                        "▶️ Executar Consulta"
                    ):

                        if not st.session_state.conexao_ok:

                            st.warning(
                                "Conecte ao banco em "
                                "Configurações primeiro."
                            )

                        else:

                            try:

                                conn = conectar_sql_server(
                                    cfg.get(
                                        "server",
                                        "localhost"
                                    ),
                                    cfg.get(
                                        "port",
                                        ""
                                    ),
                                    cfg.get(
                                        "database",
                                        "db_fiscal"
                                    ),
                                    cfg.get(
                                        "auth_type",
                                        "Windows"
                                    ),
                                    cfg.get(
                                        "user",
                                        ""
                                    ),
                                    cfg.get(
                                        "password",
                                        ""
                                    )
                                )

                                df_res = consultar_dataframe(
                                    conn,
                                    query_livre
                                )

                                st.dataframe(
                                    df_res,
                                    use_container_width=True
                                )

                                conn.close()

                            except Exception as e:

                                st.error(
                                    f"Erro na query: {e}"
                                )

        except Exception as e:

            st.error(
                f"❌ Erro ao ler o arquivo XML: {e}"
            )


# ==============================================================================
# MENU 2 - CONFIGURAÇÕES
# ==============================================================================

elif opcao_menu == "2. Configurações":

    st.title("⚙️ Configurações")

    tab_bd, tab_templates = st.tabs(
        [
            "🔌 Banco de Dados",
            "📋 Modelos de Scripts"
        ]
    )

    # ==========================================================================
    # CONFIGURAÇÃO DO BANCO
    # ==========================================================================

    with tab_bd:

        st.subheader(
            "🔌 Conexão SQL Server"
        )

        if "config_bd" not in st.session_state:

            st.session_state.config_bd = {
                "server": "localhost",
                "port": "",
                "database": "db_fiscal",
                "auth_type": "Windows",
                "user": "",
                "password": "",
                "driver": "ODBC Driver 17 for SQL Server"
            }

        cfg = st.session_state.config_bd

        auth_type = st.selectbox(
            "Tipo de Autenticação",
            [
                "Windows",
                "SQL"
            ],
            index=(
                0
                if cfg.get("auth_type") == "Windows"
                else 1
            )
        )

        server = st.text_input(
            "Servidor / Host",
            value=cfg.get(
                "server",
                "localhost"
            )
        )

        port = st.text_input(
            "Porta",
            value=cfg.get(
                "port",
                ""
            )
        )

        database = st.text_input(
            "Nome do Banco",
            value=cfg.get(
                "database",
                "db_fiscal"
            )
        )

        user = ""
        password = ""

        if auth_type == "SQL":

            user = st.text_input(
                "Usuário",
                value=cfg.get(
                    "user",
                    ""
                )
            )

            password = st.text_input(
                "Senha",
                value=cfg.get(
                    "password",
                    ""
                ),
                type="password"
            )

        driver = st.selectbox(
            "Driver ODBC",
            [
                "ODBC Driver 17 for SQL Server",
                "SQL Server"
            ],
            index=(
                0
                if cfg.get("driver")
                == "ODBC Driver 17 for SQL Server"
                else 1
            )
        )

        if st.button(
            "⚡ Conectar ao Banco de Dados"
        ):

            try:

                conn = conectar_sql_server(
                    server,
                    port,
                    database,
                    auth_type,
                    user,
                    password
                )

                st.session_state.config_bd = {
                    "server": server,
                    "port": port,
                    "database": database,
                    "auth_type": auth_type,
                    "user": user,
                    "password": password,
                    "driver": driver
                }

                st.session_state.tabelas = (
                    listar_tabelas_banco(conn)
                )

                conn.close()

                st.session_state.conexao_ok = True

                st.success(
                    "✅ Conectado ao banco com sucesso!"
                )

            except Exception as e:

                st.session_state.conexao_ok = False

                st.error(
                    f"❌ Erro na conexão: {e}"
                )

    # ==========================================================================
    # CONFIGURAÇÃO DOS MODELOS
    # ==========================================================================

    with tab_templates:

        st.subheader(
            "📋 Cadastro e Configuração dos Modelos de Scripts"
        )

        st.caption(
            "Aqui você define quais parâmetros pertencem a cada tipo "
            "de correção e quais SQLs serão utilizados."
        )

        templates = st.session_state.templates_sql

        # ----------------------------------------------------------------------
        # MODELO EXISTENTE
        # ----------------------------------------------------------------------

        st.markdown(
            "### ✏️ Editar Modelo Existente"
        )

        nome_editar = st.selectbox(
            "Selecione o modelo",
            list(templates.keys()),
            key="modelo_editar_config"
        )

        modelo = templates[nome_editar]

        descricao_edit = st.text_input(
            "Descrição",
            value=modelo.get(
                "descricao",
                ""
            ),
            key="descricao_edit"
        )

        st.markdown(
            "#### Parâmetros utilizados neste modelo"
        )

        parametros_atuais = modelo.get(
            "parametros",
            []
        )

        parametros_selecionados = st.multiselect(
            "Selecione os parâmetros",
            options=list(
                PARAMETROS_DISPONIVEIS.keys()
            ),
            default=parametros_atuais,
            format_func=lambda x: PARAMETROS_DISPONIVEIS[x],
            key="parametros_modelo_edit"
        )

        st.markdown(
            "#### SELECT COUNT para validação"
        )

        sql_count_edit = st.text_area(
            "SQL usado para contar as linhas afetadas",
            value=modelo.get(
                "sql_count",
                ""
            ),
            height=160,
            key="sql_count_edit"
        )

        st.markdown(
            "#### SQL Final da Correção"
        )

        sql_edit = st.text_area(
            "Script SQL",
            value=modelo.get(
                "sql",
                ""
            ),
            height=220,
            key="sql_edit"
        )

        if st.button(
            "💾 Salvar Alterações do Modelo",
            type="primary"
        ):

            templates[nome_editar] = {
                "descricao": descricao_edit,
                "parametros": parametros_selecionados,
                "sql_count": sql_count_edit,
                "sql": sql_edit
            }

            st.session_state.templates_sql = templates

            st.success(
                f"✅ Modelo '{nome_editar}' atualizado com sucesso!"
            )

        # ----------------------------------------------------------------------
        # NOVO MODELO
        # ----------------------------------------------------------------------

        st.markdown("---")

        st.markdown(
            "### ➕ Cadastrar Novo Modelo"
        )

        novo_nome = st.text_input(
            "Nome do novo cenário",
            placeholder="Ex: Ajuste de CFOP Incorreto"
        )

        nova_descricao = st.text_input(
            "Descrição do cenário"
        )

        novos_parametros = st.multiselect(
            "Parâmetros deste modelo",
            options=list(
                PARAMETROS_DISPONIVEIS.keys()
            ),
            format_func=lambda x: PARAMETROS_DISPONIVEIS[x],
            key="novos_parametros"
        )

        novo_sql_count = st.text_area(
            "SELECT COUNT para validação",
            height=150,
            placeholder=(
                "SELECT COUNT(*) AS total_linhas_afetadas "
                "FROM tabela "
                "WHERE campo = '{parametro}';"
            )
        )

        novo_sql = st.text_area(
            "SQL Final da Correção",
            height=200,
            placeholder=(
                "UPDATE tabela "
                "SET campo = 'valor' "
                "WHERE campo = '{parametro}';"
            )
        )

        if st.button(
            "➕ Cadastrar Modelo"
        ):

            if not novo_nome:

                st.warning(
                    "Informe o nome do modelo."
                )

            elif not novo_sql:

                st.warning(
                    "Informe o SQL final da correção."
                )

            else:

                if novo_nome in templates:

                    st.warning(
                        "Já existe um modelo com esse nome."
                    )

                else:

                    templates[novo_nome] = {
                        "descricao": nova_descricao,
                        "parametros": novos_parametros,
                        "sql_count": novo_sql_count,
                        "sql": novo_sql
                    }

                    st.session_state.templates_sql = templates

                    st.success(
                        f"✅ Modelo '{novo_nome}' cadastrado!"
                    )


# ==============================================================================
# MENU 3 - SOBRE
# ==============================================================================

elif opcao_menu == "3. Sobre / Licença":

    st.title("ℹ️ Sobre o Sistema")

    st.markdown(
        """
**Módulo Unificado de Auditoria SEFAZ XML,
Gerador SQL e Validação de Banco de Dados**

- **Versão:** 2.0.0
- **Arquitetura:** Streamlit / Python / SQL Server
- **Módulos:** Leitura XML SEFAZ, extração de parâmetros,
  gerador de queries SELECT, exportação de `.sql`
  e conciliação de registros.

---

### 👩‍💻 Desenvolvido por

**Carolina Iara**

**GitHub:**  
https://github.com/carolina-iara/
"""
    )