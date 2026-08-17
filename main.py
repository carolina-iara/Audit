import pandas as pd

# ==============================================================================
# PYODBC
# ==============================================================================

try:
    import pyodbc

    HAS_PYODBC = True

except ImportError:
    HAS_PYODBC = False


# ==============================================================================
# CONFIGURAÇÕES
# ==============================================================================

DEFAULT_DRIVER = "ODBC Driver 17 for SQL Server"


# ==============================================================================
# FUNÇÃO AUXILIAR - ESCAPAR IDENTIFICADORES SQL SERVER
# ==============================================================================

def _escapar_identificador(nome):
    """
    Escapa nomes de tabelas e colunas para SQL Server.

    Exemplo:
        cliente -> [cliente]
    """

    if nome is None:
        raise ValueError("Nome do identificador não pode ser vazio.")

    nome = str(nome).strip()

    if not nome:
        raise ValueError("Nome do identificador não pode ser vazio.")

    # Protege contra fechamento prematuro de colchetes.
    nome = nome.replace("]", "]]")

    return f"[{nome}]"


# ==============================================================================
# CONEXÃO COM SQL SERVER
# ==============================================================================

def conectar_sql_server(
    server,
    database,
    auth_type,
    user="",
    password="",
    driver=DEFAULT_DRIVER,
):
    """
    Estabelece conexão com SQL Server usando pyodbc.

    Parâmetros:
        server:
            Servidor ou hostname.

        database:
            Nome do banco.

        auth_type:
            "Windows" ou "SQL".

        user:
            Usuário quando autenticação SQL.

        password:
            Senha quando autenticação SQL.

        driver:
            Driver ODBC instalado na máquina.

    Retorna:
        Conexão pyodbc aberta.
    """

    if not HAS_PYODBC:
        raise ImportError(
            "A biblioteca 'pyodbc' não está instalada. "
            "Instale com: pip install pyodbc"
        )

    if not server:
        raise ValueError(
            "O servidor do banco de dados não foi informado."
        )

    if not database:
        raise ValueError(
            "O nome do banco de dados não foi informado."
        )

    driver = driver or DEFAULT_DRIVER

    auth_type_normalizado = str(
        auth_type
    ).strip().lower()

    # --------------------------------------------------------------------------
    # AUTENTICAÇÃO WINDOWS
    # --------------------------------------------------------------------------

    if auth_type_normalizado in (
        "windows",
        "windows (credenciais de rede)",
    ):

        connection_string = (
            f"DRIVER={{{driver}}};"
            f"SERVER={server};"
            f"DATABASE={database};"
            f"Trusted_Connection=yes;"
        )

    # --------------------------------------------------------------------------
    # AUTENTICAÇÃO SQL SERVER
    # --------------------------------------------------------------------------

    elif auth_type_normalizado in (
        "sql",
        "sql server",
        "usuário / senha sql",
        "usuario / senha sql",
    ):

        if not user:
            raise ValueError(
                "O usuário do SQL Server não foi informado."
            )

        connection_string = (
            f"DRIVER={{{driver}}};"
            f"SERVER={server};"
            f"DATABASE={database};"
            f"UID={user};"
            f"PWD={password};"
        )

    else:

        raise ValueError(
            f"Tipo de autenticação inválido: {auth_type}. "
            "Use 'Windows' ou 'SQL'."
        )

    try:

        return pyodbc.connect(
            connection_string,
            timeout=10,
        )

    except pyodbc.Error as e:

        raise ConnectionError(
            f"Não foi possível conectar ao SQL Server. "
            f"Servidor: {server} | Banco: {database} | "
            f"Driver: {driver} | Erro: {e}"
        ) from e


# ==============================================================================
# LISTAR TABELAS DO BANCO
# ==============================================================================

def listar_tabelas_banco(conn):
    """
    Retorna uma lista com as tabelas disponíveis no banco conectado.
    """

    if conn is None:
        raise ValueError(
            "A conexão com o banco não foi informada."
        )

    sql = """
        SELECT
            TABLE_SCHEMA,
            TABLE_NAME
        FROM INFORMATION_SCHEMA.TABLES
        WHERE TABLE_TYPE = 'BASE TABLE'
        ORDER BY
            TABLE_SCHEMA,
            TABLE_NAME;
    """

    try:

        cursor = conn.cursor()

        cursor.execute(sql)

        tabelas = []

        for row in cursor.fetchall():

            schema = row[0]
            tabela = row[1]

            # Mantemos schema.tabela para evitar ambiguidades.
            tabelas.append(
                f"{schema}.{tabela}"
            )

        cursor.close()

        return tabelas

    except Exception as e:

        raise RuntimeError(
            f"Erro ao listar tabelas do banco: {e}"
        ) from e


# ==============================================================================
# LISTAR COLUNAS DE UMA TABELA
# ==============================================================================

def listar_colunas_tabela(conn, tabela):
    """
    Retorna as colunas de uma tabela.

    Aceita:
        tabela
        schema.tabela
    """

    if conn is None:
        raise ValueError(
            "A conexão com o banco não foi informada."
        )

    if not tabela:
        raise ValueError(
            "A tabela não foi informada."
        )

    tabela = str(tabela).strip()

    # --------------------------------------------------------------------------
    # Se vier schema.tabela, separa os dois.
    # --------------------------------------------------------------------------

    if "." in tabela:

        partes = tabela.split(".", 1)

        schema = partes[0].strip()
        nome_tabela = partes[1].strip()

    else:

        schema = "dbo"
        nome_tabela = tabela

    sql = """
        SELECT
            COLUMN_NAME
        FROM INFORMATION_SCHEMA.COLUMNS
        WHERE TABLE_SCHEMA = ?
          AND TABLE_NAME = ?
        ORDER BY ORDINAL_POSITION;
    """

    try:

        cursor = conn.cursor()

        cursor.execute(
            sql,
            schema,
            nome_tabela,
        )

        colunas = [
            row[0]
            for row in cursor.fetchall()
        ]

        cursor.close()

        return colunas

    except Exception as e:

        raise RuntimeError(
            f"Erro ao listar colunas da tabela "
            f"{schema}.{nome_tabela}: {e}"
        ) from e


# ==============================================================================
# CONSULTA DATAFRAME
# ==============================================================================

def consultar_dataframe(conn, query, params=None):
    """
    Executa uma consulta SQL e retorna um pandas.DataFrame.

    Esta função deve ser utilizada principalmente para SELECTs.
    """

    if conn is None:
        raise ValueError(
            "A conexão com o banco não foi informada."
        )

    if not query or not str(query).strip():
        raise ValueError(
            "A consulta SQL não pode estar vazia."
        )

    query = str(query).strip()

    # --------------------------------------------------------------------------
    # Bloqueio básico para evitar que a consulta livre execute DML.
    #
    # O app foi projetado para consultas SELECT.
    # --------------------------------------------------------------------------

    primeira_palavra = (
        query.lstrip()
        .split(None, 1)[0]
        .upper()
        if query.strip()
        else ""
    )

    comandos_permitidos = (
        "SELECT",
        "WITH",
    )

    if primeira_palavra not in comandos_permitidos:

        raise ValueError(
            "A consulta livre permite apenas comandos SELECT "
            "ou consultas iniciadas com WITH."
        )

    try:

        if params:

            return pd.read_sql(
                query,
                conn,
                params=params,
            )

        return pd.read_sql(
            query,
            conn,
        )

    except Exception as e:

        raise RuntimeError(
            f"Erro ao executar consulta SQL: {e}"
        ) from e


# ==============================================================================
# BUSCAR NOTA REAL NO BANCO
# ==============================================================================

def buscar_nota_banco_real(
    conn,
    tabela,
    coluna_chave,
    chave_xml,
    de_para=None,
):
    """
    Busca a nota fiscal no banco usando a chave de acesso do XML.

    Parâmetros:
        conn:
            Conexão pyodbc.

        tabela:
            Tabela selecionada pelo usuário.

        coluna_chave:
            Coluna que contém a chave de acesso.

        chave_xml:
            Chave de acesso de 44 dígitos encontrada no XML.

        de_para:
            Dicionário opcional para mapear campos do banco.

    Retorna:
        dict com os dados encontrados.

        None caso a nota não seja encontrada.
    """

    if conn is None:
        raise ValueError(
            "A conexão com o banco não foi informada."
        )

    if not tabela:
        raise ValueError(
            "A tabela não foi informada."
        )

    if not coluna_chave:
        raise ValueError(
            "A coluna da chave não foi informada."
        )

    if not chave_xml:
        raise ValueError(
            "A chave de acesso do XML não foi encontrada."
        )

    tabela = str(tabela).strip()
    coluna_chave = str(coluna_chave).strip()

    # --------------------------------------------------------------------------
    # Tratamento do schema
    # --------------------------------------------------------------------------

    if "." in tabela:

        partes = tabela.split(".", 1)

        schema = partes[0].strip()
        nome_tabela = partes[1].strip()

    else:

        schema = "dbo"
        nome_tabela = tabela

    tabela_sql = (
        f"{_escapar_identificador(schema)}."
        f"{_escapar_identificador(nome_tabela)}"
    )

    coluna_sql = _escapar_identificador(
        coluna_chave
    )

    # --------------------------------------------------------------------------
    # Fazemos SELECT * porque o usuário pode ter uma estrutura diferente
    # da estrutura fixa utilizada anteriormente.
    # --------------------------------------------------------------------------

    sql = f"""
        SELECT TOP 1 *
        FROM {tabela_sql}
        WHERE {coluna_sql} = ?
    """

    try:

        cursor = conn.cursor()

        cursor.execute(
            sql,
            str(chave_xml),
        )

        row = cursor.fetchone()

        if row is None:

            cursor.close()

            return None

        # ----------------------------------------------------------------------
        # Monta dicionário coluna -> valor
        # ----------------------------------------------------------------------

        nomes_colunas = [
            column[0]
            for column in cursor.description
        ]

        dados = dict(
            zip(
                nomes_colunas,
                row,
            )
        )

        cursor.close()

        # ----------------------------------------------------------------------
        # Se houver mapeamento configurado no app, podemos adicionar os campos
        # normalizados utilizados pela conciliação.
        # ----------------------------------------------------------------------

        if de_para:

            dados_normalizados = dados.copy()

            for campo_xml, coluna_banco in de_para.items():

                if not coluna_banco:
                    continue

                if coluna_banco in dados:

                    dados_normalizados[
                        campo_xml
                    ] = dados[coluna_banco]

            return dados_normalizados

        return dados

    except Exception as e:

        raise RuntimeError(
            f"Erro ao buscar a nota pela chave "
            f"'{chave_xml}' na tabela "
            f"'{schema}.{nome_tabela}': {e}"
        ) from e


# ==============================================================================
# TESTE SIMPLES DE CONEXÃO
# ==============================================================================

def testar_conexao(conn):
    """
    Executa um SELECT simples para validar a conexão.
    """

    if conn is None:
        return False

    try:

        cursor = conn.cursor()

        cursor.execute(
            "SELECT 1"
        )

        resultado = cursor.fetchone()

        cursor.close()

        return resultado is not None

    except Exception:

        return False


# ==============================================================================
# INFORMAÇÕES DA CONEXÃO
# ==============================================================================

def obter_info_conexao(conn):
    """
    Retorna informações básicas da conexão atual.
    """

    if conn is None:
        raise ValueError(
            "A conexão não foi informada."
        )

    try:

        cursor = conn.cursor()

        cursor.execute(
            """
            SELECT
                @@SERVERNAME AS servidor,
                DB_NAME() AS banco,
                SUSER_SNAME() AS usuario,
                @@VERSION AS versao_sql
            """
        )

        row = cursor.fetchone()

        colunas = [
            column[0]
            for column in cursor.description
        ]

        cursor.close()

        return dict(
            zip(
                colunas,
                row,
            )
        )

    except Exception as e:

        raise RuntimeError(
            f"Erro ao obter informações da conexão: {e}"
        ) from e