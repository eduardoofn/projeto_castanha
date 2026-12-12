"""
ETL · Caju Analytics
====================
Coleta dados públicos sobre castanha de caju e grava no PostgreSQL (Supabase).

Fontes
------
- pam    → IBGE/SIDRA, PAM tabela 5457 (produção anual por UF)
- comex  → MDIC Comex Stat (exportações mensais NCM 0801.31 / 0801.32 por UF e país)
- fao    → FAOSTAT (produção mundial, comércio e preço ao produtor)
- clima  → Open-Meteo Archive / ERA5 (chuva, ET0 e temperatura mensais em polos produtores)
- bcb    → Banco Central SGS (dólar PTAX média mensal e IPCA)
- tarifa → linha do tempo das tarifas dos EUA (tabela de referência)

Uso
---
    python etl.py --criar-schema                 # cria as tabelas
    python etl.py                                # carga completa (2005 → hoje)
    python etl.py --fontes comex clima --ano-ini 2018

Credenciais: lidas de .streamlit/secrets.toml  ([connections.supabase])
             ou da variável de ambiente DATABASE_URL.
"""
from __future__ import annotations

import argparse
import datetime as dt
import os
import re
import time
import unicodedata
import warnings
from pathlib import Path
from typing import Callable, Iterable

import pandas as pd
import requests
from requests.adapters import HTTPAdapter
from sqlalchemy import MetaData, Table, create_engine, text
from sqlalchemy.engine import URL, Engine
from urllib3.util.retry import Retry

try:
    import tomllib
except ModuleNotFoundError:  # Python < 3.11
    import tomli as tomllib

BASE_DIR = Path(__file__).resolve().parent

# ---------------------------------------------------------------------------
# Referências
# ---------------------------------------------------------------------------
UFS: dict[int, tuple[str, str, str]] = {
    11: ("RO", "Rondônia", "Norte"), 12: ("AC", "Acre", "Norte"), 13: ("AM", "Amazonas", "Norte"),
    14: ("RR", "Roraima", "Norte"), 15: ("PA", "Pará", "Norte"), 16: ("AP", "Amapá", "Norte"),
    17: ("TO", "Tocantins", "Norte"), 21: ("MA", "Maranhão", "Nordeste"), 22: ("PI", "Piauí", "Nordeste"),
    23: ("CE", "Ceará", "Nordeste"), 24: ("RN", "Rio Grande do Norte", "Nordeste"),
    25: ("PB", "Paraíba", "Nordeste"), 26: ("PE", "Pernambuco", "Nordeste"), 27: ("AL", "Alagoas", "Nordeste"),
    28: ("SE", "Sergipe", "Nordeste"), 29: ("BA", "Bahia", "Nordeste"), 31: ("MG", "Minas Gerais", "Sudeste"),
    32: ("ES", "Espírito Santo", "Sudeste"), 33: ("RJ", "Rio de Janeiro", "Sudeste"),
    35: ("SP", "São Paulo", "Sudeste"), 41: ("PR", "Paraná", "Sul"), 42: ("SC", "Santa Catarina", "Sul"),
    43: ("RS", "Rio Grande do Sul", "Sul"), 50: ("MS", "Mato Grosso do Sul", "Centro-Oeste"),
    51: ("MT", "Mato Grosso", "Centro-Oeste"), 52: ("GO", "Goiás", "Centro-Oeste"),
    53: ("DF", "Distrito Federal", "Centro-Oeste"),
}
SIGLA_PARA_COD = {v[0]: k for k, v in UFS.items()}
REGIAO_POR_UF = {v[0]: v[2] for v in UFS.values()}
NOME_UF_POR_SIGLA = {v[0]: v[1] for v in UFS.values()}

NCMS = {"08013100": "Com casca", "08013200": "Sem casca (amêndoa)"}

# Polos produtores monitorados (clima)
LOCAIS = [
    # Brasil
    {"local": "Pacajus (CE)", "pais_iso3": "BRA", "uf": "CE", "lat": -4.17, "lon": -38.46},
    {"local": "Beberibe (CE)", "pais_iso3": "BRA", "uf": "CE", "lat": -4.18, "lon": -38.13},
    {"local": "Serra do Mel (RN)", "pais_iso3": "BRA", "uf": "RN", "lat": -5.17, "lon": -37.03},
    {"local": "Picos (PI)", "pais_iso3": "BRA", "uf": "PI", "lat": -7.08, "lon": -41.47},
    {"local": "Barreirinhas (MA)", "pais_iso3": "BRA", "uf": "MA", "lat": -2.75, "lon": -42.83},
    # Mundo
    {"local": "Korhogo (Costa do Marfim)", "pais_iso3": "CIV", "uf": None, "lat": 9.46, "lon": -5.63},
    {"local": "Bondoukou (Costa do Marfim)", "pais_iso3": "CIV", "uf": None, "lat": 8.04, "lon": -2.80},
    {"local": "Binh Phuoc (Vietnã)", "pais_iso3": "VNM", "uf": None, "lat": 11.75, "lon": 106.72},
    {"local": "Kollam (Índia)", "pais_iso3": "IND", "uf": None, "lat": 8.89, "lon": 76.61},
    {"local": "Ratnagiri (Índia)", "pais_iso3": "IND", "uf": None, "lat": 16.99, "lon": 73.31},
    {"local": "Kampong Thom (Camboja)", "pais_iso3": "KHM", "uf": None, "lat": 12.71, "lon": 104.89},
    {"local": "Mtwara (Tanzânia)", "pais_iso3": "TZA", "uf": None, "lat": -10.27, "lon": 40.18},
    {"local": "Parakou (Benin)", "pais_iso3": "BEN", "uf": None, "lat": 9.34, "lon": 2.63},
    {"local": "Ogbomosho (Nigéria)", "pais_iso3": "NGA", "uf": None, "lat": 8.13, "lon": 4.24},
]

SERIES_BCB = {3698: "Dólar PTAX venda – média mensal (R$/US$)", 433: "IPCA – variação mensal (%)"}

# Linha do tempo das tarifas dos EUA sobre a castanha de caju brasileira.
# Compilada de notícias/ordens executivas — CONFIRA nas fontes oficiais e edite no Supabase se precisar.
TARIFAS_EUA = [
    ("1997-01-01", "2025-04-04", 0.0, 0.0,
     "Sem tarifa adicional (alíquota NMF da castanha de caju nos EUA é zero)", "USITC HTS 0801.31/0801.32"),
    ("2025-04-05", "2025-08-05", 10.0, 10.0,
     "Tarifa 'recíproca' global de 10% (abr/2025)", "Ordem executiva de 02/04/2025"),
    ("2025-08-06", "2025-11-12", 50.0, 50.0,
     "Tarifaço: +40% sobre produtos do Brasil (total 50%)", "Ordem executiva de 30/07/2025"),
    ("2025-11-13", "2026-07-21", 0.0, 50.0,
     "Castanha de caju retirada dos 40% (ordem de 20/11/2025, retroativa a 13/11) e isenta da recíproca",
     "Casa Branca, 20/11/2025"),
    ("2026-07-22", None, 0.0, 25.0,
     "Nova tarifa de 25% sobre produtos brasileiros — castanha de caju na lista de isenções",
     "Lista de isenções EUA, jul/2026"),
]


# ---------------------------------------------------------------------------
# Infra: conexão, HTTP e upsert
# ---------------------------------------------------------------------------
def _secrets_disponiveis() -> list[dict]:
    """Fontes de configuração, em ordem: st.secrets (Streamlit/Cloud) e .streamlit/secrets.toml."""
    fontes = []
    try:
        from streamlit.runtime import exists as _st_rodando

        if _st_rodando():
            import streamlit as st

            try:
                fontes.append(st.secrets.to_dict())
            except Exception:
                fontes.append({k: st.secrets[k] for k in st.secrets})
    except Exception:
        pass
    arq = BASE_DIR / ".streamlit" / "secrets.toml"
    if arq.exists():
        try:
            fontes.append(tomllib.loads(arq.read_text(encoding="utf-8")))
        except Exception as e:
            warnings.warn(f"secrets.toml inválido: {e}")
    return fontes


def _ler_config_secrets() -> dict | None:
    """Aceita [connections.supabase] (padrão) e variações comuns, para evitar erro de digitação."""
    for cfg in _secrets_disponiveis():
        for k in ("DATABASE_URL", "database_url", "SUPABASE_DB_URL"):
            if cfg.get(k):
                return {"url": cfg[k]}
        conns = cfg.get("connections") or cfg.get("connection") or {}
        for nome in ("supabase", "postgresql", "postgres", "sql", "db"):
            if isinstance(conns.get(nome), dict):
                return dict(conns[nome])
        for nome in ("supabase", "postgres", "postgresql", "database", "db"):
            bloco = cfg.get(nome)
            if isinstance(bloco, dict) and ("host" in bloco or "url" in bloco):
                return dict(bloco)
    return None


def get_engine(url: str | None = None) -> Engine:
    url = url or os.getenv("DATABASE_URL")
    if not url:
        cfg = _ler_config_secrets()
        if not cfg:
            raise RuntimeError(
                "Credenciais não encontradas. Crie .streamlit/secrets.toml (veja secrets.toml.example) "
                "ou defina DATABASE_URL."
            )
        if cfg.get("url"):
            url = cfg["url"]
        else:
            faltando = [k for k in ("host", "password") if not cfg.get(k)] + \
                ([] if (cfg.get("username") or cfg.get("user")) else ["username"])
            if faltando:
                raise RuntimeError(f"Faltam campos em [connections.supabase]: {', '.join(faltando)}")
            url = URL.create(
                drivername=f"{cfg.get('dialect', 'postgresql')}+{cfg.get('driver', 'psycopg2')}",
                username=cfg.get("username") or cfg.get("user"),
                password=str(cfg["password"]),
                host=str(cfg["host"]).strip(),
                port=int(cfg.get("port", 5432)),
                database=cfg.get("database") or cfg.get("dbname") or "postgres",
                query={k: str(v) for k, v in dict(cfg.get("query", {}) or {}).items()},
            )
    return create_engine(url, pool_pre_ping=True, pool_recycle=1800, connect_args=(
        {"connect_timeout": 15} if str(url).startswith("postgresql") else {}))


def _sessao_http() -> requests.Session:
    s = requests.Session()
    retry = Retry(
        total=5, backoff_factor=2, status_forcelist=(429, 500, 502, 503, 504),
        allowed_methods=frozenset(["GET", "POST"]), respect_retry_after_header=True,
    )
    s.mount("https://", HTTPAdapter(max_retries=retry))
    s.headers["User-Agent"] = "caju-analytics/1.0 (+streamlit)"
    return s


HTTP = _sessao_http()


def _chunks(seq: list, n: int) -> Iterable[list]:
    for i in range(0, len(seq), n):
        yield seq[i : i + n]


def _num(v) -> float | None:
    """Converte valores das APIs ('-', '...', 'X', '1.234,5', None) em float."""
    if v is None:
        return None
    if isinstance(v, (int, float)):
        return float(v)
    s = str(v).strip()
    if s in {"", "-", "--", "...", "X", "x", "null", "None"}:
        return None
    try:
        return float(s)
    except ValueError:
        try:
            return float(s.replace(".", "").replace(",", "."))
        except ValueError:
            return None


def _sem_acento(s: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKD", str(s)) if not unicodedata.combining(c)).lower().strip()


_UF_POR_NOME = {_sem_acento(v[1]): v[0] for v in UFS.values()}


def _uf_sigla(v) -> str:
    if v is None:
        return "ND"
    s = str(v).strip()
    if s.upper() in SIGLA_PARA_COD:
        return s.upper()
    if s.isdigit() and int(s) in UFS:
        return UFS[int(s)][0]
    return _UF_POR_NOME.get(_sem_acento(s), "ND")


def upsert(engine: Engine, tabela: str, df: pd.DataFrame, pk: list[str]) -> int:
    """INSERT ... ON CONFLICT DO UPDATE em lotes (Postgres; SQLite também, para testes)."""
    if df is None or df.empty:
        return 0
    tbl = Table(tabela, MetaData(), autoload_with=engine)
    cols = [c.name for c in tbl.columns if c.name in df.columns]
    df = df[cols].drop_duplicates(subset=pk, keep="last")
    registros = df.astype(object).where(pd.notnull(df), None).to_dict("records")

    if engine.dialect.name == "postgresql":
        from sqlalchemy.dialects.postgresql import insert
    else:
        from sqlalchemy.dialects.sqlite import insert

    with engine.begin() as con:
        for lote in _chunks(registros, 1000):
            stmt = insert(tbl).values(lote)
            atualizar = {c: stmt.excluded[c] for c in cols if c not in pk}
            if "atualizado_em" in tbl.columns:
                atualizar["atualizado_em"] = text("CURRENT_TIMESTAMP")
            stmt = stmt.on_conflict_do_update(index_elements=pk, set_=atualizar) if atualizar \
                else stmt.on_conflict_do_nothing(index_elements=pk)
            con.execute(stmt)
    return len(registros)


def criar_schema(engine: Engine | None = None) -> None:
    engine = engine or get_engine()
    sql = (BASE_DIR / "sql" / "schema.sql").read_text(encoding="utf-8")
    with engine.begin() as con:
        con.exec_driver_sql(sql)


# ---------------------------------------------------------------------------
# Coletores
# ---------------------------------------------------------------------------
Log = Callable[[str], None]


def coletar_pam(ano_ini: int, ano_fim: int, log: Log = print) -> pd.DataFrame:
    base = "https://servicodados.ibge.gov.br/api/v3/agregados/5457"
    periodos = HTTP.get(f"{base}/periodos", timeout=60).json()
    anos = [p["id"] for p in periodos if ano_ini <= int(p["id"]) <= ano_fim]
    variaveis = {"214": "qtd_t", "216": "area_colhida_ha", "112": "rendimento_kg_ha", "215": "valor_mil_reais"}
    linhas = []
    for lote in _chunks(anos, 8):
        url = f"{base}/periodos/{'|'.join(lote)}/variaveis/{'|'.join(variaveis)}"
        r = HTTP.get(url, params={"localidades": "N3[all]", "classificacao": "782[40143]"}, timeout=180)
        r.raise_for_status()
        for var in r.json():
            col = variaveis[str(var["id"])]
            for res in var.get("resultados", []):
                for s in res.get("series", []):
                    cod = int(s["localidade"]["id"])
                    for ano, val in s["serie"].items():
                        linhas.append({"ano": int(ano), "cod_uf": cod, "var": col, "valor": _num(val)})
        log(f"  PAM: anos {lote[0]}–{lote[-1]} ok")
    if not linhas:
        return pd.DataFrame()
    df = (pd.DataFrame(linhas).pivot(index=["ano", "cod_uf"], columns="var", values="valor")
          .reindex(columns=list(variaveis.values())).reset_index())
    df = df[df["cod_uf"].isin(UFS)]
    df["uf"] = df["cod_uf"].map(lambda c: UFS[c][0])
    df["uf_nome"] = df["cod_uf"].map(lambda c: UFS[c][1])
    df["regiao"] = df["cod_uf"].map(lambda c: UFS[c][2])
    return df


_MESES_PT = {_sem_acento(m): i for i, m in enumerate(
    ["janeiro", "fevereiro", "março", "abril", "maio", "junho", "julho",
     "agosto", "setembro", "outubro", "novembro", "dezembro"], start=1)}


def _mes(v) -> int | None:
    if v is None:
        return None
    s = str(v).strip()
    m = re.match(r"^(\d{1,2})", s)
    if m:
        return int(m.group(1))
    return _MESES_PT.get(_sem_acento(s.split(".")[-1].strip()))


def _pega(d: dict, *chaves):
    low = {k.lower(): v for k, v in d.items()}
    for c in chaves:
        if c.lower() in low:
            return low[c.lower()]
    return None


def _post_comex(body: dict) -> list[dict]:
    url = "https://api-comexstat.mdic.gov.br/general?language=pt"
    try:
        r = HTTP.post(url, json=body, timeout=180)
    except requests.exceptions.SSLError:
        # A API do MDIC já teve cadeia de certificado incompleta; tenta com o bundle do certifi.
        import certifi
        r = HTTP.post(url, json=body, timeout=180, verify=certifi.where())
    r.raise_for_status()
    dados = r.json().get("data", {})
    if isinstance(dados, list):
        dados = dados[0] if dados else {}
    return dados.get("list", []) if isinstance(dados, dict) else []


def coletar_comex(ano_ini: int, ano_fim: int, log: Log = print) -> pd.DataFrame:
    hoje = dt.date.today()
    linhas = []
    for ano in range(max(ano_ini, 1997), min(ano_fim, hoje.year) + 1):
        mes_fim = 12 if ano < hoje.year else max(hoje.month - 1, 1)
        body = {
            "flow": "export",
            "monthDetail": True,
            "period": {"from": f"{ano}-01", "to": f"{ano}-{mes_fim:02d}"},
            "filters": [{"filter": "ncm", "values": list(NCMS)}],
            "details": ["ncm", "state", "country"],
            "metrics": ["metricFOB", "metricKG"],
        }
        for it in _post_comex(body):
            ncm_raw = str(_pega(it, "coNcm", "ncm", "noNcmpt") or "")
            ncm = re.sub(r"\D", "", ncm_raw)[:8]
            if ncm not in NCMS:
                ncm = "08013200" if "sem casca" in ncm_raw.lower() else "08013100"
            linhas.append({
                "ano": int(_pega(it, "year", "coAno")),
                "mes": _mes(_pega(it, "monthNumber", "coMes", "month")),
                "ncm": ncm,
                "produto": NCMS[ncm],
                "uf": _uf_sigla(_pega(it, "state", "sgUf", "noUf", "coUf", "uf")),
                "pais": str(_pega(it, "country", "noPaispt", "noPais", "pais") or "Não declarado"),
                "fob_usd": _num(_pega(it, "metricFOB", "vlFob")),
                "kg_liquido": _num(_pega(it, "metricKG", "kgLiquido")),
            })
        log(f"  Comex: {ano} ok")
        time.sleep(3)  # a API tem limite de requisições por minuto
    df = pd.DataFrame(linhas)
    if df.empty:
        return df
    df = df.dropna(subset=["mes"])
    return (df.groupby(["ano", "mes", "ncm", "produto", "uf", "pais"], as_index=False)
              [["fob_usd", "kg_liquido"]].sum(min_count=1))


# ---------------------------------------------------------------------------
# FAOSTAT — 3 caminhos, em ordem:
#   1) API nova (faostatservices.fao.org, exige conta gratuita → token Bearer)
#   2) API antiga (fenixservices.fao.org, sem login — instável/descontinuada)
#   3) Download em lote (bulks-faostat.fao.org, sem login — arquivos grandes, mas confiável)
# ---------------------------------------------------------------------------
FAO_API_NOVA = "https://faostatservices.fao.org/api/v1"
FAO_API_ANTIGA = "https://fenixservices.fao.org/faostat/api/v1"
FAO_BULK = "https://bulks-faostat.fao.org/production/{arq}"
FAO_CONSULTAS = {  # domínio → (itens, arquivo bulk)
    "QCL": ("217", "Production_Crops_Livestock_E_All_Data_(Normalized).zip"),
    "TCL": ("217,230", "Trade_CropsLivestock_E_All_Data_(Normalized).zip"),
    "PP": ("217", "Prices_E_All_Data_(Normalized).zip"),
}
_FAO_TOKEN: dict = {}


def _fao_credenciais() -> dict:
    """[fao] no secrets (token OU username/password) ou variáveis FAOSTAT_*."""
    cfg = {}
    try:
        from streamlit.runtime import exists as _st_rodando
        if _st_rodando():
            import streamlit as st
            if "fao" in st.secrets:
                cfg = dict(st.secrets["fao"])
    except Exception:
        pass
    if not cfg:
        arq = BASE_DIR / ".streamlit" / "secrets.toml"
        if arq.exists():
            cfg = dict(tomllib.loads(arq.read_text(encoding="utf-8")).get("fao", {}))
    for k, env in (("token", "FAOSTAT_API_TOKEN"), ("username", "FAOSTAT_USERNAME"),
                   ("password", "FAOSTAT_PASSWORD")):
        cfg.setdefault(k, os.getenv(env))
    return {k: v for k, v in cfg.items() if v}


def _fao_token() -> str | None:
    cred = _fao_credenciais()
    if cred.get("username") and cred.get("password"):
        if _FAO_TOKEN.get("expira", 0) > time.time() + 60:
            return _FAO_TOKEN["token"]
        r = HTTP.post(f"{FAO_API_NOVA}/auth/login", timeout=60,
                      data={"username": cred["username"], "password": cred["password"]})
        r.raise_for_status()
        auth = r.json()["AuthenticationResult"]
        _FAO_TOKEN.update(token=auth["AccessToken"], expira=time.time() + int(auth.get("ExpiresIn", 3600)))
        return _FAO_TOKEN["token"]
    return cred.get("token")  # token fixo expira em ~1h


def _fao_linha(it: dict, dom: str, item_padrao: str) -> dict | None:
    chave_area = next((k for k in it if "iso3" in k.lower()), None) or \
        next((k for k in it if k.lower().startswith("area code") and "m49" not in k.lower()), None)
    chave_item = next((k for k in it if k.lower().startswith("item code") and "cpc" not in k.lower()), None)
    meses = it.get("Months")
    if meses not in (None, "", "Annual value"):
        return None
    pais = it.get("Area")
    iso = str(it.get(chave_area) or "").strip() if chave_area else ""
    if pais == "World":
        iso = "WLD"
    if not re.fullmatch(r"[A-Z]{3}", iso or ""):
        iso = "WLD" if pais == "World" else "AGG:" + _sem_acento(pais or "")[:15]
    return {"dominio": dom, "iso3": iso[:20], "pais": pais,
            "item_cod": str(it.get(chave_item) or item_padrao), "item": it.get("Item"),
            "elemento": it.get("Element"), "unidade": it.get("Unit"),
            "ano": int(it.get("Year")), "valor": _num(it.get("Value"))}


def _fao_api(base: str, dom: str, itens: str, anos: str, token: str | None) -> list[dict]:
    params = {"item": itens, "year": anos, "area_cs": "ISO3", "item_cs": "FAO", "show_codes": "true",
              "show_unit": "true", "show_flags": "false", "null_values": "false",
              "output_type": "objects", "limit": "-1"}
    headers = {"Accept": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    r = HTTP.get(f"{base}/en/data/{dom}", params=params, headers=headers, timeout=300)
    r.raise_for_status()
    return r.json().get("data", [])


def _m49_para_iso3() -> dict[str, str]:
    try:
        import pycountry
        return {c.numeric: c.alpha_3 for c in pycountry.countries}
    except ImportError:
        return {}


def _fao_bulk(dom: str, itens: str, ano_ini: int, ano_fim: int, log: Log) -> pd.DataFrame:
    """Baixa o ZIP em streaming para um arquivo temporário e lê o CSV em blocos, filtrando só o caju."""
    import tempfile
    import zipfile

    arq = FAO_CONSULTAS[dom][1]
    codigos = {int(i) for i in itens.split(",")}
    with tempfile.TemporaryDirectory() as tmp:
        caminho = Path(tmp) / "fao.zip"
        with HTTP.get(FAO_BULK.format(arq=arq), stream=True, timeout=900) as r:
            r.raise_for_status()
            total = 0
            with open(caminho, "wb") as fh:
                for bloco in r.iter_content(chunk_size=1 << 20):
                    fh.write(bloco)
                    total += len(bloco)
        log(f"  FAO {dom}: bulk baixado ({total / 1e6:,.0f} MB), filtrando…")
        with zipfile.ZipFile(caminho) as z:
            nome_csv = next(n for n in z.namelist() if n.endswith(".csv") and "All_Data" in n)
            partes = []
            with z.open(nome_csv) as fh:
                for ch in pd.read_csv(fh, chunksize=500_000, encoding="latin-1", dtype=str, low_memory=False):
                    ch = ch[pd.to_numeric(ch["Item Code"], errors="coerce").isin(codigos)]
                    ano = pd.to_numeric(ch["Year"], errors="coerce")
                    partes.append(ch[(ano >= ano_ini) & (ano <= ano_fim)])
    df = pd.concat(partes, ignore_index=True) if partes else pd.DataFrame()
    if df.empty:
        return df
    m49 = _m49_para_iso3()
    cod = df.get("Area Code (M49)", pd.Series(index=df.index, dtype=str)).astype(str).str.lstrip("'").str.zfill(3)
    df["Area Code (ISO3)"] = cod.map(m49)
    if "Months" in df.columns:
        df = df[df["Months"].isin(["Annual value"]) | df["Months"].isna()]
    linhas = [_fao_linha(r, dom, itens.split(",")[0]) for r in df.to_dict("records")]
    return pd.DataFrame([x for x in linhas if x])


def coletar_fao(ano_ini: int, ano_fim: int, log: Log = print) -> pd.DataFrame:
    ano_fim = min(ano_fim, dt.date.today().year - 1)  # FAO publica com ~1 ano de defasagem
    anos = ",".join(str(a) for a in range(ano_ini, ano_fim + 1))
    try:
        token = _fao_token()
    except Exception as e:
        token = None
        log(f"  FAO: login na API nova falhou ({e}) — seguindo sem token")
    frames, falhas = [], []
    for dom, (itens, _) in FAO_CONSULTAS.items():
        df = pd.DataFrame()
        tentativas = ([("API nova", FAO_API_NOVA)] if token else []) + [("API antiga", FAO_API_ANTIGA)]
        for rotulo, base in tentativas:
            try:
                dados = _fao_api(base, dom, itens, anos, token if base == FAO_API_NOVA else None)
                df = pd.DataFrame([x for x in (_fao_linha(it, dom, itens.split(",")[0]) for it in dados) if x])
                if not df.empty:
                    log(f"  FAO {dom}: {len(df)} registros via {rotulo}")
                    break
            except Exception as e:
                log(f"  FAO {dom}: {rotulo} indisponível ({str(e)[:90]})")
        if df.empty:
            try:
                df = _fao_bulk(dom, itens, ano_ini, ano_fim, log)
                log(f"  FAO {dom}: {len(df)} registros via download em lote")
            except Exception as e:
                falhas.append(f"{dom}: {e}")
                log(f"  FAO {dom}: download em lote falhou ({str(e)[:120]})")
        frames.append(df)
        time.sleep(0.6)  # API nova: limite de 2 req/s
    out = pd.concat(frames, ignore_index=True) if frames else pd.DataFrame()
    if out.empty and falhas:
        raise RuntimeError("FAOSTAT indisponível em todos os caminhos: " + " | ".join(falhas))
    return out


# ---------------------------------------------------------------------------
# CLIMA — rápido:
#   • histórico: NASA POWER, endpoint MENSAL → 1 requisição leve por local, em paralelo
#   • meses recentes que o POWER ainda não fechou: Open-Meteo, só o trecho que falta
#   • Open-Meteo sem esperas longas: em 429 aguarda no máx. 60 s uma vez e segue
# ---------------------------------------------------------------------------
CLIMA_ESCOPO = os.getenv("CLIMA_ESCOPO", "todos")  # "brasil" = só polos brasileiros
_HTTP_LEVE = requests.Session()
_HTTP_LEVE.mount("https://", HTTPAdapter(max_retries=Retry(
    total=3, backoff_factor=1, status_forcelist=(500, 502, 503, 504), allowed_methods=frozenset(["GET"]))))
_HTTP_LEVE.headers["User-Agent"] = "caju-analytics/1.0"


def _locais_clima() -> list[dict]:
    return [l for l in LOCAIS if CLIMA_ESCOPO != "brasil" or l["pais_iso3"] == "BRA"]


def _power_mensal(loc: dict, ano_ini: int, ano_fim: int) -> pd.DataFrame:
    """NASA POWER (MERRA-2) mensal. Tenta ano_fim; se o ano ainda não fechou, recua um ano."""
    url = "https://power.larc.nasa.gov/api/temporal/monthly/point"
    for fim in (ano_fim, ano_fim - 1, ano_fim - 2):
        if fim < ano_ini:
            break
        r = _HTTP_LEVE.get(url, timeout=120, params={
            "parameters": "PRECTOTCORR,T2M,T2M_MAX", "community": "AG", "format": "JSON",
            "latitude": loc["lat"], "longitude": loc["lon"], "start": ano_ini, "end": fim})
        if r.status_code in (400, 422):  # fim fora do intervalo disponível
            continue
        r.raise_for_status()
        js = r.json()
        par = js["properties"]["parameter"]
        unid = {k: str(v.get("units", "")).lower() for k, v in js.get("parameters", {}).items()}
        fill = js.get("header", {}).get("fill_value", -999)
        linhas = []
        for chave, prec in par["PRECTOTCORR"].items():
            ano, mes = int(chave[:4]), int(chave[4:])
            if mes == 13:  # média anual
                continue
            def v(nome):
                x = par.get(nome, {}).get(chave)
                return None if x is None or x == fill or x <= -998 else float(x)
            p = v("PRECTOTCORR")
            if p is not None and "day" in unid.get("PRECTOTCORR", "mm/day"):
                p *= pd.Period(f"{ano}-{mes:02d}").days_in_month  # mm/dia → mm/mês
            linhas.append({"ano": ano, "mes": mes, "precip_mm": p, "temp_media_c": v("T2M"),
                           "temp_max_c": v("T2M_MAX"), "et0_mm": None, "dias": None})
        return pd.DataFrame(linhas)
    return pd.DataFrame()


def _openmeteo_mensal(loc: dict, ini: dt.date, fim: dt.date, log: Log) -> pd.DataFrame:
    if ini > fim:
        return pd.DataFrame()
    params = {"latitude": loc["lat"], "longitude": loc["lon"], "start_date": ini.isoformat(),
              "end_date": fim.isoformat(), "timezone": "UTC",
              "daily": "precipitation_sum,temperature_2m_mean,temperature_2m_max,et0_fao_evapotranspiration"}
    for tentativa in range(2):
        r = _HTTP_LEVE.get("https://archive-api.open-meteo.com/v1/archive", params=params, timeout=120)
        if r.status_code == 429:
            espera = min(int(r.headers.get("Retry-After", 30) or 30), 60)
            if tentativa == 0:
                log(f"    Open-Meteo pediu pausa; aguardando {espera}s…")
                time.sleep(espera)
                continue
            log(f"    Open-Meteo: limite atingido, pulando {loc['local']} (roda de novo depois)")
            return pd.DataFrame()
        r.raise_for_status()
        d = pd.DataFrame(r.json()["daily"])
        d["time"] = pd.to_datetime(d["time"])
        return (d.groupby([d["time"].dt.year.rename("ano"), d["time"].dt.month.rename("mes")])
                  .agg(precip_mm=("precipitation_sum", "sum"), et0_mm=("et0_fao_evapotranspiration", "sum"),
                       temp_media_c=("temperature_2m_mean", "mean"), temp_max_c=("temperature_2m_max", "mean"),
                       dias=("time", "count")).reset_index())
    return pd.DataFrame()


def coletar_clima(ano_ini: int, ano_fim: int, log: Log = print) -> pd.DataFrame:
    from concurrent.futures import ThreadPoolExecutor, as_completed

    hoje = dt.date.today()
    ano_fim = min(ano_fim, hoje.year)
    locais = _locais_clima()

    def um_local(loc):
        try:
            m = _power_mensal(loc, max(ano_ini, 1981), ano_fim)
            fonte = "NASA POWER"
        except Exception as e:
            m, fonte = pd.DataFrame(), f"POWER falhou ({str(e)[:60]})"
        return loc, m, fonte

    frames = []
    with ThreadPoolExecutor(max_workers=6) as pool:
        resultados = [f.result() for f in as_completed(pool.submit(um_local, l) for l in locais)]

    for loc, m, fonte in resultados:
        # o que o POWER não cobriu (meses recentes ou falha) vem da Open-Meteo, só o pedaço que falta
        validos = m.dropna(subset=["precip_mm"]).sort_values(["ano", "mes"]) if not m.empty else m
        if validos.empty:
            ini_om = dt.date(max(ano_ini, 1950), 1, 1)
        else:
            u = validos.iloc[-1]
            ini_om = (pd.Timestamp(int(u["ano"]), int(u["mes"]), 1) + pd.offsets.MonthBegin(1)).date()
            m = validos
        fim_om = hoje - dt.timedelta(days=6)
        recente = _openmeteo_mensal(loc, ini_om, fim_om, log) if ini_om <= fim_om else pd.DataFrame()
        if not recente.empty:
            fonte += f" + Open-Meteo ({len(recente)} meses)"
            time.sleep(1)
        m = pd.concat([m, recente], ignore_index=True)
        if m.empty:
            log(f"  Clima: {loc['local']} sem dados")
            continue
        for k in ("local", "pais_iso3", "uf", "lat", "lon"):
            m[k] = loc[k]
        frames.append(m)
        log(f"  Clima: {loc['local']} ok · {fonte}")
    df = pd.concat(frames, ignore_index=True) if frames else pd.DataFrame()
    if not df.empty:  # mês corrente incompleto fica de fora
        df = df[~((df["ano"] == hoje.year) & (df["mes"] >= hoje.month))]
        df = df[df["ano"] >= ano_ini]
    return df


def coletar_bcb(ano_ini: int, ano_fim: int, log: Log = print) -> pd.DataFrame:
    frames = []
    for cod, desc in SERIES_BCB.items():
        for a0 in range(ano_ini, ano_fim + 1, 10):  # SGS limita janelas de 10 anos
            a1 = min(a0 + 9, ano_fim)
            r = HTTP.get(
                f"https://api.bcb.gov.br/dados/serie/bcdata.sgs.{cod}/dados",
                params={"formato": "json", "dataInicial": f"01/01/{a0}", "dataFinal": f"31/12/{a1}"},
                timeout=60,
            )
            if r.status_code == 404:
                continue
            r.raise_for_status()
            d = pd.DataFrame(r.json())
            if d.empty:
                continue
            d["data"] = pd.to_datetime(d["data"], format="%d/%m/%Y").dt.date
            d["valor"] = d["valor"].map(_num)
            d["serie"], d["descricao"] = cod, desc
            frames.append(d[["data", "serie", "descricao", "valor"]])
        log(f"  BCB {cod} ok")
    return pd.concat(frames, ignore_index=True) if frames else pd.DataFrame()


def coletar_tarifa(ano_ini: int, ano_fim: int, log: Log = print) -> pd.DataFrame:
    df = pd.DataFrame(TARIFAS_EUA, columns=["inicio", "fim", "aliquota_caju_pct",
                                            "aliquota_geral_brasil_pct", "descricao", "fonte"])
    df["inicio"] = pd.to_datetime(df["inicio"]).dt.date
    df["fim"] = pd.to_datetime(df["fim"]).dt.date
    df["fim"] = df["fim"].astype(object).where(df["fim"].notna(), None)
    return df


FONTES: dict[str, tuple[Callable, str, list[str]]] = {
    "pam": (coletar_pam, "pam_producao", ["ano", "cod_uf"]),
    "comex": (coletar_comex, "comex_exportacao", ["ano", "mes", "ncm", "uf", "pais"]),
    "fao": (coletar_fao, "fao_indicadores", ["dominio", "iso3", "item_cod", "elemento", "ano"]),
    "clima": (coletar_clima, "clima_mensal", ["ano", "mes", "local"]),
    "bcb": (coletar_bcb, "indicadores_bcb", ["data", "serie"]),
    "tarifa": (coletar_tarifa, "tarifa_eua", ["inicio"]),
}


def _registrar_log(engine: Engine, fonte, linhas, status, msg, dur):
    try:
        with engine.begin() as con:
            con.execute(
                text("INSERT INTO etl_log (fonte, linhas, status, mensagem, duracao_s) "
                     "VALUES (:f, :l, :s, :m, :d)"),
                {"f": fonte, "l": linhas, "s": status, "m": msg, "d": round(dur, 1)},
            )
    except Exception as e:
        warnings.warn(f"Não consegui gravar o log: {e}")


INCREMENTAIS = {"comex", "clima", "bcb", "pam", "fao"}  # recarregam só os últimos anos


def _ultimo_ano(engine: Engine, tabela: str) -> int | None:
    col = "EXTRACT(YEAR FROM data)" if tabela == "indicadores_bcb" else "ano"
    try:
        with engine.connect() as con:
            v = con.execute(text(f"SELECT MAX({col}) FROM {tabela}")).scalar()
        return int(v) if v is not None else None
    except Exception:
        return None


def executar(fontes: list[str] | None = None, ano_ini: int = 2005, ano_fim: int | None = None,
             engine: Engine | None = None, log: Log = print, completo: bool = False) -> dict:
    """completo=False → incremental: se a tabela já tem dados, busca só a partir de (último ano − 1)."""
    engine = engine or get_engine()
    ano_fim = ano_fim or dt.date.today().year
    resultado = {}
    for nome in fontes or list(FONTES):
        coletor, tabela, pk = FONTES[nome]
        t0 = time.time()
        ini = ano_ini
        if not completo and nome in INCREMENTAIS:
            ult = _ultimo_ano(engine, tabela)
            if ult:
                ini = max(ano_ini, ult - 1)
        log(f"▶ {nome} → {tabela} ({ini}–{ano_fim}{'' if ini == ano_ini else ', incremental'})")
        try:
            df = coletor(ini, ano_fim, log)
            n = upsert(engine, tabela, df, pk)
            status, msg = "ok", f"{n} linhas gravadas"
        except Exception as e:
            n, status, msg = 0, "erro", f"{type(e).__name__}: {e}"[:500]
        dur = time.time() - t0
        _registrar_log(engine, nome, n, status, msg, dur)
        resultado[nome] = {"status": status, "linhas": n, "mensagem": msg, "segundos": round(dur, 1)}
        log(f"  {'✅' if status == 'ok' else '❌'} {nome}: {msg} ({dur:.0f}s)")
    return resultado


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="ETL Caju Analytics → Supabase")
    ap.add_argument("--fontes", nargs="*", choices=list(FONTES), help="padrão: todas")
    ap.add_argument("--ano-ini", type=int, default=2005)
    ap.add_argument("--ano-fim", type=int, default=None)
    ap.add_argument("--criar-schema", action="store_true", help="cria as tabelas antes da carga")
    ap.add_argument("--so-schema", action="store_true", help="só cria as tabelas e sai")
    ap.add_argument("--completo", action="store_true", help="ignora o incremental e recarrega tudo")
    ap.add_argument("--clima", choices=["todos", "brasil"], default=None,
                    help="'brasil' = só os 5 polos brasileiros (mais rápido)")
    a = ap.parse_args()
    if a.clima:
        CLIMA_ESCOPO = a.clima
    eng = get_engine()
    if a.criar_schema or a.so_schema:
        criar_schema(eng)
        print("Schema criado/atualizado.")
    if not a.so_schema:
        executar(a.fontes, a.ano_ini, a.ano_fim, eng, completo=a.completo)
