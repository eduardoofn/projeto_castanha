"""
🌰 Caju Analytics — custo, clima e tarifaço da castanha de caju (Brasil × Mundo)
Streamlit + Supabase (Postgres) · Plotly · HTML/CSS · menu superior

Rodar localmente:  streamlit run app.py
"""
from __future__ import annotations

import datetime as dt
import warnings
from functools import partial

import numpy as np
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import requests
import streamlit as st
from sqlalchemy import text

import etl

warnings.filterwarnings("ignore")
st.set_page_config(page_title="Caju Analytics", page_icon="🌰", layout="wide", initial_sidebar_state="collapsed")

# =============================================================================
# 1. IDENTIDADE VISUAL
# =============================================================================
TINTA, TINTA2, BORDA = "#1E2A26", "#5F6E68", "#E7DFD2"
VERDE, VERDE_ESC, LARANJA = "#1F7A4D", "#143F2F", "#E07A2E"
CINZA = "#A3ADA8"
CAT = ["#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac", "#008a17", "#6a4ce2", "#ec4647"]  # validada
SEQ = [[0, "#EEF6F1"], [0.2, "#CDE6D6"], [0.45, "#8EC6A2"], [0.7, "#469D6C"], [1, "#0F4A2E"]]
DIV_CHUVA = [[0, "#B5462F"], [0.5, "#EFEFEF"], [1, "#257de0"]]
CORES_CENARIO = {"Base": "#7C8A84", "Clima": "#f47230", "Tarifaço": "#257de0", "Combinado": "#6a4ce2"}

st.markdown("""
<style>
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&family=Fraunces:opsz,wght@9..144,600;9..144,700&display=swap');
:root{--verde:#1F7A4D;--verde-esc:#143F2F;--laranja:#E07A2E;--creme:#FBF7F0;--areia:#F3EADB;
      --tinta:#1E2A26;--tinta2:#5F6E68;--borda:#E7DFD2;}
html, body, [class*="css"], .stMarkdown{font-family:'Inter',system-ui,sans-serif;}
[data-testid="stSidebar"]{background:var(--creme);}
header[data-testid="stHeader"]{background:rgba(251,247,240,.92);backdrop-filter:blur(6px);
      border-bottom:1px solid var(--borda);}
.block-container{padding-top:4.2rem;padding-bottom:2.5rem;max-width:1360px;}
.hero{background:linear-gradient(115deg,var(--verde-esc) 0%,var(--verde) 70%,#3F8F63 100%);color:#fff;
      border-radius:18px;padding:18px 24px;margin:4px 0 12px;position:relative;overflow:hidden;}
.hero:after{content:"";position:absolute;right:-70px;top:-80px;width:260px;height:260px;border-radius:50%;
      background:radial-gradient(circle,rgba(224,122,46,.5),transparent 68%);}
.hero h1{font-family:'Fraunces',serif;font-size:1.7rem;margin:0;color:#fff;line-height:1.15;}
.hero p{margin:.3rem 0 0;opacity:.9;font-size:.93rem;max-width:880px;}
.kpi{background:#fff;border:1px solid var(--borda);border-radius:14px;padding:12px 15px;height:100%;
      box-shadow:0 1px 2px rgba(20,63,47,.05);}
.kpi .rot{font-size:.7rem;color:var(--tinta2);text-transform:uppercase;letter-spacing:.05em;font-weight:600;}
.kpi .val{font-size:1.3rem;font-weight:700;color:var(--tinta);margin-top:3px;line-height:1.2;}
.kpi .sub{font-size:.76rem;color:var(--tinta2);margin-top:3px;}
.pos{color:#0F7B3E;font-weight:600}.neg{color:#B42318;font-weight:600}
.secao{font-family:'Fraunces',serif;font-size:1.15rem;color:var(--verde-esc);margin:18px 0 6px;
      border-left:4px solid var(--laranja);padding-left:10px;}
.nota{background:var(--areia);border-radius:10px;padding:10px 14px;font-size:.85rem;color:var(--tinta);margin:6px 0 10px;}
.chip{display:inline-block;background:#fff;border:1px solid var(--borda);border-radius:999px;padding:3px 11px;
      margin:3px 5px 3px 0;font-size:.76rem;color:var(--tinta);}
.chip b{color:var(--verde);}
div[data-testid="stPlotlyChart"]{background:#fff;border:1px solid var(--borda);border-radius:14px;padding:4px 6px;}
.rodape{color:var(--tinta2);font-size:.74rem;margin-top:26px;border-top:1px solid var(--borda);padding-top:10px;}
.check{font-size:.9rem;line-height:1.9}
@media (max-width:640px){
  .block-container{padding-left:.7rem;padding-right:.7rem;padding-top:3.6rem;}
  .hero{padding:14px 16px;border-radius:14px}.hero h1{font-size:1.25rem}.hero p{font-size:.82rem}
  .kpi .val{font-size:1.1rem}.secao{font-size:1.02rem}
}
</style>
""", unsafe_allow_html=True)


# =============================================================================
# 2. FORMATAÇÃO E COMPONENTES
# =============================================================================
def br(x, dec: int = 0) -> str:
    if x is None or (isinstance(x, (float, np.floating)) and not np.isfinite(x)):
        return "—"
    return f"{x:,.{dec}f}".replace(",", "§").replace(".", ",").replace("§", ".")


def compacto(x, prefixo: str = "", dec: int = 1) -> str:
    if x is None or not np.isfinite(x):
        return "—"
    for lim, suf in ((1e9, " bi"), (1e6, " mi"), (1e3, " mil")):
        if abs(x) >= lim:
            return f"{prefixo}{br(x / lim, dec)}{suf}"
    return f"{prefixo}{br(x, 0)}"


def var_pct(a, b):
    try:
        return a / b - 1 if b and np.isfinite(b) and np.isfinite(a) else np.nan
    except Exception:
        return np.nan


def kpi(rotulo, valor, delta=None, sub="", inverter=False) -> str:
    d = ""
    if delta is not None and np.isfinite(delta):
        bom = (delta >= 0) != inverter
        d = f'<span class="{"pos" if bom else "neg"}">{"▲" if delta >= 0 else "▼"} {br(abs(delta) * 100, 1)}%</span> '
    return f'<div class="kpi"><div class="rot">{rotulo}</div><div class="val">{valor}</div><div class="sub">{d}{sub}</div></div>'


def linha_kpis(cards):
    for col, html in zip(st.columns(len(cards)), cards):
        col.markdown(html, unsafe_allow_html=True)


def secao(t):
    st.markdown(f'<div class="secao">{t}</div>', unsafe_allow_html=True)


def nota(t):
    st.markdown(f'<div class="nota">{t}</div>', unsafe_allow_html=True)


def hero(titulo, sub):
    st.markdown(f'<div class="hero"><h1>{titulo}</h1><p>{sub}</p></div>', unsafe_allow_html=True)


def estilo(fig, titulo=None, h=340, legenda=True):
    fig.update_layout(
        height=h, template="plotly_white", separators=",.",
        title=dict(text=titulo, x=0.01, font=dict(size=14, color=TINTA)) if titulo else None,
        margin=dict(l=6, r=6, t=44 if titulo else 12, b=58 if legenda else 6),
        font=dict(family="Inter, sans-serif", color=TINTA, size=12),
        legend=dict(orientation="h", yanchor="top", y=-0.16, x=0, title=None, font=dict(size=11)),
        showlegend=legenda, hoverlabel=dict(bgcolor="white", font_size=12, bordercolor=BORDA),
        paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)", barcornerradius=4, bargap=0.28,
        dragmode=False,
    )
    fig.update_xaxes(showgrid=False, linecolor="#DADADA", tickfont=dict(color=TINTA2), title=None)
    fig.update_yaxes(gridcolor="#F0F0F0", zeroline=False, tickfont=dict(color=TINTA2), title_font=dict(color=TINTA2))
    fig.update_traces(selector=dict(type="scatter", mode="lines"), line=dict(width=2.2))
    return fig


CFG_PLOTLY = {"displayModeBar": False, "scrollZoom": False}
try:  # opcional, só para ambientes sem acesso ao cdn.plot.ly
    CFG_PLOTLY["topojsonURL"] = st.secrets["app"]["topojson_url"]
except Exception:
    pass


def grafico(fig, **kw):
    st.plotly_chart(fig, width="stretch", config=CFG_PLOTLY, **kw)


def mapa_cores(entidades):
    m = {e: CAT[i] for i, e in enumerate(entidades[: len(CAT)])}
    m["Outros"] = CINZA
    return m


def barras_h(df, x, y, titulo, destacar=(), h=360, fmt="%{x:,.0f}", key=None, on_select=None):
    cores = [LARANJA if v in destacar else VERDE for v in df[y]]
    fig = go.Figure(go.Bar(x=df[x], y=df[y], orientation="h", marker_color=cores, customdata=df[[y]],
                           hovertemplate=f"%{{y}}<br>{fmt}<extra></extra>"))
    fig.update_yaxes(autorange="reversed", showgrid=False)
    fig.update_xaxes(showgrid=True, gridcolor="#F0F0F0")
    kw = dict(key=key, on_select=on_select, selection_mode="points") if key else {}
    grafico(estilo(fig, titulo, h=h, legenda=False), **kw)


# =============================================================================
# 3. CONEXÃO (sem cache de falhas) E CARGA
# =============================================================================
CONSULTAS = {
    "pam": "SELECT ano, cod_uf, uf, uf_nome, regiao, area_colhida_ha, qtd_t, rendimento_kg_ha, valor_mil_reais FROM pam_producao",
    "comex": "SELECT ano, mes, ncm, produto, uf, pais, fob_usd, kg_liquido FROM comex_exportacao",
    "fao": "SELECT dominio, iso3, pais, item_cod, item, elemento, unidade, ano, valor FROM fao_indicadores",
    "clima": "SELECT ano, mes, local, pais_iso3, uf, lat, lon, precip_mm, et0_mm, temp_media_c, temp_max_c FROM clima_mensal",
    "bcb": "SELECT data, serie, descricao, valor FROM indicadores_bcb",
    "tarifa": "SELECT inicio, fim, aliquota_caju_pct, aliquota_geral_brasil_pct, descricao, fonte FROM tarifa_eua ORDER BY inicio",
    "log": "SELECT fonte, executado_em, linhas, status, mensagem, duracao_s FROM etl_log ORDER BY executado_em DESC LIMIT 50",
}


@st.cache_resource(show_spinner=False)
def obter_engine():
    eng = etl.get_engine()  # se falhar, a exceção NÃO é cacheada
    with eng.connect() as c:
        c.execute(text("SELECT 1"))
    return eng


@st.cache_data(ttl=3600, show_spinner="Carregando dados do Supabase…")
def carregar_banco() -> dict:
    eng = obter_engine()
    out = {}
    for k, sql in CONSULTAS.items():
        try:
            out[k] = pd.read_sql(sql, eng)
        except Exception:
            out[k] = pd.DataFrame()  # tabela ainda não criada
    return out


def tela_sem_conexao(erro: Exception):
    hero("Configuração do banco", "O app não conseguiu se conectar ao Supabase. Veja abaixo o que foi encontrado.")
    msg = str(erro).split("\n")[0][:300]
    st.error(f"**Erro:** {msg}")
    try:
        secoes = list(st.secrets.keys())
    except Exception:
        secoes = []
    cfg = etl._ler_config_secrets() or {}
    itens = [
        ("Secrets encontrados no app", bool(secoes), ", ".join(secoes) or "nenhum — cole em Settings → Secrets"),
        ("Seção [connections.supabase]", bool(cfg), "ok" if cfg else "não encontrada"),
        ("Campos preenchidos", bool(cfg), ", ".join(k for k in cfg if k != "password") +
         (" + password" if cfg.get("password") else " (sem password)") if cfg else "—"),
        ("Host do pooler (IPv4)", "pooler.supabase.com" in str(cfg.get("host", cfg.get("url", ""))),
         str(cfg.get("host", "—"))),
    ]
    html = "".join(f"<div>{'✅' if ok else '❌'} <b>{rot}:</b> {det}</div>" for rot, ok, det in itens)
    st.markdown(f'<div class="nota check">{html}</div>', unsafe_allow_html=True)
    st.markdown("**Modelo para colar em Manage app → Settings → Secrets:**")
    st.code('''[connections.supabase]
dialect  = "postgresql"
driver   = "psycopg2"
host     = "aws-0-sa-east-1.pooler.supabase.com"
port     = 5432
database = "postgres"
username = "postgres.SEU_PROJECT_REF"
password = "SUA_SENHA"
query    = { sslmode = "require" }

[app]
admin_password = "sua-senha-admin"''', language="toml")
    if st.button("🔄 Tentar de novo", type="primary"):
        st.cache_resource.clear()
        st.cache_data.clear()
        st.rerun()
    st.stop()


def preparar(D: dict) -> dict:
    D = {k: (v.copy() if isinstance(v, pd.DataFrame) else v) for k, v in D.items()}
    for k in CONSULTAS:
        D.setdefault(k, pd.DataFrame())
    p = D["pam"]
    if not p.empty:
        for c in ("area_colhida_ha", "qtd_t", "rendimento_kg_ha", "valor_mil_reais"):
            p[c] = pd.to_numeric(p[c], errors="coerce")
        p["cod_str"] = p["cod_uf"].astype(int).astype(str)
    b, cambio = D["bcb"], pd.Series(dtype=float)
    if not b.empty:
        b["data"] = pd.to_datetime(b["data"])
        b["valor"] = pd.to_numeric(b["valor"], errors="coerce")
        cambio = b[b["serie"] == 3698].set_index("data")["valor"].sort_index()
        cambio.index = cambio.index.to_period("M").to_timestamp()
        cambio = cambio.groupby(level=0).mean()
    D["cambio"] = cambio
    c = D["comex"]
    if not c.empty:
        c["fob_usd"] = pd.to_numeric(c["fob_usd"], errors="coerce").fillna(0)
        c["kg_liquido"] = pd.to_numeric(c["kg_liquido"], errors="coerce").fillna(0)
        c["data"] = pd.to_datetime(dict(year=c["ano"], month=c["mes"], day=1))
        c["regiao"] = c["uf"].map(etl.REGIAO_POR_UF).fillna("Não declarada")
        tx = cambio.reindex(c["data"]).ffill().bfill().to_numpy() if not cambio.empty else np.full(len(c), np.nan)
        c["fob_brl"] = c["fob_usd"] * tx
        c["pais"] = c["pais"].fillna("Não declarado")
    f = D["fao"]
    if not f.empty:
        f["valor"] = pd.to_numeric(f["valor"], errors="coerce")
        f["ano"] = f["ano"].astype(int)
    cl = D["clima"]
    if not cl.empty:
        for col in ("precip_mm", "et0_mm", "temp_media_c", "temp_max_c"):
            cl[col] = pd.to_numeric(cl[col], errors="coerce")
        cl["data"] = pd.to_datetime(dict(year=cl["ano"], month=cl["mes"], day=1))
    t = D["tarifa"]
    if not t.empty:
        t["inicio"] = pd.to_datetime(t["inicio"])
        t["fim"] = pd.to_datetime(t["fim"])
        t["fim_ef"] = t["fim"].fillna(pd.Timestamp(dt.date.today()))
        for col in ("aliquota_caju_pct", "aliquota_geral_brasil_pct"):
            t[col] = pd.to_numeric(t[col], errors="coerce")
    return D


# =============================================================================
# 4. FILTROS GLOBAIS (barra superior) + CROSS-FILTER
# =============================================================================
FILTROS_PADRAO = {"f_regioes": [], "f_ufs": [], "f_produtos": [], "f_paises": [], "f_moeda": "US$",
                  "f_paises_mundo": [], "f_local": None}
UFS_SIGLAS = [v[0] for v in etl.UFS.values()]
COD_PARA_SIGLA = {str(k): v[0] for k, v in etl.UFS.items()}


def _pontos(chave):
    estado = st.session_state.get(chave)
    try:
        return estado["selection"]["points"]
    except Exception:
        return []


def cb_grafico(chave, filtro, opcoes, traduz=None):
    vals = []
    for p in _pontos(chave):
        cd = p.get("customdata")
        v = cd[0] if isinstance(cd, (list, tuple)) and cd else (cd or p.get("location") or p.get("y"))
        v = (traduz or {}).get(str(v), v)
        if v in opcoes and v not in vals:
            vals.append(v)
    if vals:
        st.session_state[filtro] = vals


def cb_tabela(chave, filtro, valores):
    try:
        linhas = st.session_state[chave]["selection"]["rows"]
    except Exception:
        linhas = []
    if linhas:
        st.session_state[filtro] = [valores[i] for i in linhas if i < len(valores)]


def limpar_filtros(padrao):
    for k, v in FILTROS_PADRAO.items():
        st.session_state[k] = v
    st.session_state["f_anos"] = padrao


def barra_filtros(D):
    anos = sorted(set(D["pam"].get("ano", pd.Series(dtype=int)).tolist()
                      + D["comex"].get("ano", pd.Series(dtype=int)).tolist()))
    a_min, a_max = (int(min(anos)), int(max(anos))) if anos else (2005, dt.date.today().year)
    a_max = max(a_max, a_min + 1)
    padrao = (max(a_min, a_max - 10), a_max)
    for k, v in FILTROS_PADRAO.items():
        st.session_state.setdefault(k, v)
    st.session_state.setdefault("f_anos", padrao)
    lo, hi = st.session_state["f_anos"]
    st.session_state["f_anos"] = (max(a_min, min(lo, a_max)), min(a_max, max(hi, a_min)))
    paises = (D["comex"].groupby("pais")["fob_usd"].sum().sort_values(ascending=False).index.tolist()
              if not D["comex"].empty else [])
    st.session_state["f_paises"] = [p for p in st.session_state["f_paises"] if p in paises]

    c1, c2, c3 = st.columns([1.1, 5, 1.1], vertical_alignment="center")
    with c1.popover("🎛️ Filtros", width="stretch"):
        st.slider("Período", a_min, a_max, key="f_anos")
        st.multiselect("Região", ["Nordeste", "Norte", "Centro-Oeste", "Sudeste", "Sul"], key="f_regioes",
                       placeholder="Todas")
        st.multiselect("UF", UFS_SIGLAS, key="f_ufs", placeholder="Todas (ou clique no mapa)")
        st.multiselect("Produto", list(etl.NCMS.values()), key="f_produtos", placeholder="Ambos")
        st.multiselect("Destino das exportações", paises, key="f_paises", placeholder="Todos")
        st.segmented_control("Moeda", ["US$", "R$"], key="f_moeda")
    with c2:
        chips()
    c3.button("↺ Limpar", on_click=limpar_filtros, args=(padrao,), width="stretch")


def chips():
    a0, a1 = st.session_state["f_anos"]
    partes = [f"<span class='chip'>📅 <b>{a0}–{a1}</b></span>"]
    for rot, k in (("Região", "f_regioes"), ("UF", "f_ufs"), ("Produto", "f_produtos"), ("Destino", "f_paises")):
        if st.session_state[k]:
            v = st.session_state[k]
            partes.append(f"<span class='chip'>{rot} <b>{', '.join(map(str, v[:3]))}{'…' if len(v) > 3 else ''}</b></span>")
    partes.append(f"<span class='chip'>💱 <b>{st.session_state['f_moeda'] or 'US$'}</b></span>")
    st.markdown("".join(partes), unsafe_allow_html=True)


def ufs_ativas():
    ufs = set(st.session_state["f_ufs"]) or None
    if st.session_state["f_regioes"]:
        por_reg = {u for u, r in etl.REGIAO_POR_UF.items() if r in st.session_state["f_regioes"]}
        ufs = (ufs & por_reg) if ufs else por_reg
    return ufs


def f_pam(p):
    if p.empty:
        return p
    p = p[p["ano"].between(*st.session_state["f_anos"])]
    u = ufs_ativas()
    return p[p["uf"].isin(u)] if u else p


def f_comex(c, paises=True, anos=True):
    if c.empty:
        return c
    if anos:
        c = c[c["ano"].between(*st.session_state["f_anos"])]
    u = ufs_ativas()
    if u:
        c = c[c["uf"].isin(u)]
    if st.session_state["f_produtos"]:
        c = c[c["produto"].isin(st.session_state["f_produtos"])]
    if paises and st.session_state["f_paises"]:
        c = c[c["pais"].isin(st.session_state["f_paises"])]
    return c


def col_valor():
    return ("fob_brl", "R$") if st.session_state["f_moeda"] == "R$" else ("fob_usd", "US$")


# =============================================================================
# 5. MAPAS
# =============================================================================
@st.cache_data(ttl=86400, show_spinner=False)
def geo_ufs():
    """Malha das UFs: IBGE (oficial) com reserva no GitHub; coordenadas arredondadas p/ carregar rápido."""
    gj = None
    try:
        r = requests.get("https://servicodados.ibge.gov.br/api/v3/malhas/paises/BR",
                         params={"formato": "application/vnd.geo+json", "intrarregiao": "UF", "qualidade": "minima"},
                         timeout=20)
        r.raise_for_status()
        gj = r.json()
    except Exception:
        try:
            r = requests.get("https://raw.githubusercontent.com/codeforamerica/click_that_hood/master/public/data/"
                             "brazil-states.geojson", timeout=30)
            r.raise_for_status()
            gj = r.json()
            for f in gj["features"]:
                f["properties"]["codarea"] = str(f["properties"].get("codigo_ibg") or
                                                 etl.SIGLA_PARA_COD.get(f["properties"].get("sigla"), ""))
        except Exception:
            return None, {}

    def arred(c):
        return [arred(x) for x in c] if isinstance(c[0], list) else [round(c[0], 2), round(c[1], 2)]
    for f in gj["features"]:
        f["geometry"]["coordinates"] = arred(f["geometry"]["coordinates"])
    centros = {}
    for f in gj["features"]:
        geom = f["geometry"]
        polys = geom["coordinates"] if geom["type"] == "MultiPolygon" else [geom["coordinates"]]
        anel = max((p[0] for p in polys), key=len)
        xs, ys = zip(*anel)
        centros[str(f["properties"]["codarea"])] = (float(np.mean(xs)), float(np.mean(ys)))
    return gj, centros


def mapa_brasil(df, valor, rotulo, titulo, key, fmt=",.0f"):
    """Mapa por UF: fundo cinza p/ todas as UFs, cor por valor, siglas e contorno laranja nas filtradas."""
    gj, centros = geo_ufs()
    if not gj:
        return False
    todas = pd.DataFrame({"cod_str": list(COD_PARA_SIGLA), "uf": list(COD_PARA_SIGLA.values())})
    d = todas.merge(df[["cod_str", valor]], on="cod_str", how="left")
    com = d.dropna(subset=[valor])
    fig = go.Figure()
    fig.add_trace(go.Choropleth(geojson=gj, featureidkey="properties.codarea", locations=d["cod_str"],
                                z=np.zeros(len(d)), colorscale=[[0, "#F2EEE7"], [1, "#F2EEE7"]], showscale=False,
                                marker_line_color="white", marker_line_width=1, customdata=d[["uf"]],
                                hovertemplate="%{customdata[0]}: sem produção<extra></extra>"))
    fig.add_trace(go.Choropleth(
        geojson=gj, featureidkey="properties.codarea", locations=com["cod_str"], z=com[valor], colorscale=SEQ,
        marker_line_color="white", marker_line_width=1.2, customdata=com[["uf"]],
        hovertemplate=f"<b>%{{customdata[0]}}</b><br>{rotulo}: %{{z:{fmt}}}<extra></extra>",
        colorbar=dict(orientation="h", x=0.5, xanchor="center", y=-0.02, thickness=9, len=0.55,
                      tickfont=dict(size=10, color=TINTA2), outlinewidth=0)))
    sel = d[d["uf"].isin(st.session_state["f_ufs"])]
    if not sel.empty:
        fig.add_trace(go.Choropleth(geojson=gj, featureidkey="properties.codarea", locations=sel["cod_str"],
                                    z=np.ones(len(sel)), colorscale=[[0, "rgba(0,0,0,0)"], [1, "rgba(0,0,0,0)"]],
                                    showscale=False, marker_line_color=LARANJA, marker_line_width=3,
                                    customdata=sel[["uf"]], hoverinfo="skip"))
    lab = com[com["cod_str"].isin(centros)]
    escuro = (lab[valor] - lab[valor].min()) / max(lab[valor].max() - lab[valor].min(), 1e-9) > 0.55
    fig.add_trace(go.Scattergeo(lon=[centros[c][0] for c in lab["cod_str"]], lat=[centros[c][1] for c in lab["cod_str"]],
                                text=lab["uf"], mode="text", customdata=lab[["uf"]], hoverinfo="skip",
                                textfont=dict(size=10, color=np.where(escuro, "white", TINTA).tolist(),
                                              family="Inter")))
    fig.update_geos(fitbounds="geojson", visible=False, projection_type="mercator", bgcolor="rgba(0,0,0,0)")
    estilo(fig, titulo, h=470, legenda=False)
    fig.update_layout(margin=dict(l=0, r=0, t=40, b=0))
    grafico(fig, key=key, on_select=partial(cb_grafico, key, "f_ufs", UFS_SIGLAS, COD_PARA_SIGLA),
            selection_mode="points")
    return True


def mapa_mundo(df, rotulo, titulo, key, opcoes):
    fig = go.Figure(go.Choropleth(
        locations=df["iso3"], z=df["valor"], colorscale=SEQ, customdata=df[["pais"]],
        marker_line_color="white", marker_line_width=0.5,
        hovertemplate=f"<b>%{{customdata[0]}}</b><br>{rotulo}: %{{z:,.0f}}<extra></extra>",
        colorbar=dict(orientation="h", x=0.5, xanchor="center", y=0.02, thickness=9, len=0.5,
                      tickfont=dict(size=10, color=TINTA2), outlinewidth=0)))
    bra = df[df["iso3"] == "BRA"]
    if not bra.empty:
        fig.add_trace(go.Choropleth(locations=bra["iso3"], z=[1], showscale=False, hoverinfo="skip",
                                    colorscale=[[0, "rgba(0,0,0,0)"], [1, "rgba(0,0,0,0)"]],
                                    marker_line_color=LARANJA, marker_line_width=2.2, customdata=bra[["pais"]]))
    fig.update_geos(projection_type="natural earth", showframe=False, showcoastlines=False, showcountries=True,
                    countrycolor="white", showland=True, landcolor="#ECE7DE", showocean=True, oceancolor="#F6F9FB",
                    lataxis_range=[-48, 75], bgcolor="rgba(0,0,0,0)")
    estilo(fig, titulo, h=430, legenda=False)
    fig.update_layout(margin=dict(l=0, r=0, t=40, b=0))
    grafico(fig, key=key, on_select=partial(cb_grafico, key, "f_paises_mundo", opcoes), selection_mode="points")


# =============================================================================
# 6. PREVISÃO
# =============================================================================
def prever(y, h, sazonal=12):
    y = np.asarray(y, dtype=float)
    y = y[np.isfinite(y)]
    if len(y) < 4:
        return (np.full(h, np.nan),) * 3
    try:
        from statsmodels.tsa.holtwinters import ExponentialSmoothing

        usa = bool(sazonal) and len(y) >= 2 * sazonal + 2
        m = ExponentialSmoothing(y, trend="add", damped_trend=True, seasonal="add" if usa else None,
                                 seasonal_periods=sazonal if usa else None,
                                 initialization_method="estimated").fit()
        fc, resid = np.asarray(m.forecast(h)), y - np.asarray(m.fittedvalues)
    except Exception:
        t = np.arange(len(y))
        a, b = np.polyfit(t, y, 1)
        fc, resid = a * np.arange(len(y), len(y) + h) + b, y - (a * t + b)
    banda = 1.96 * np.nanstd(resid) * np.sqrt(np.arange(1, h + 1))
    fc = np.maximum(fc, 0)
    return fc, np.maximum(fc - banda, 0), fc + banda


def grafico_previsao(hist, fut, fc, li, ls, titulo, cor=VERDE):
    hist = hist.iloc[-36:]
    fig = go.Figure([
        go.Scatter(x=list(fut) + list(fut)[::-1], y=list(ls) + list(li)[::-1], fill="toself",
                   fillcolor="rgba(224,122,46,.14)", line=dict(width=0), hoverinfo="skip", name="Faixa provável"),
        go.Scatter(x=hist.index, y=hist.values, mode="lines", name="Histórico", line=dict(color=cor)),
        go.Scatter(x=fut, y=fc, mode="lines", name="Previsão", line=dict(color=LARANJA, dash="dash")),
    ])
    return estilo(fig, titulo, h=320)


# =============================================================================
# 7. PÁGINAS
# =============================================================================
def sem_dados(fonte):
    st.info(f"Ainda não há dados de **{fonte}** no banco. Rode `python etl.py --fontes {fonte}` "
            "ou use a página **Atualizar**.")


def pagina_visao_geral():
    hero("Castanha de caju · Brasil × Mundo",
         "Produção, exportações, preços, clima e tarifaço — dados públicos do IBGE, MDIC, FAO, NASA e BCB.")
    p, c = f_pam(D["pam"]), f_comex(D["comex"])
    vcol, moeda = col_valor()
    cards = []
    if not p.empty:
        an = p.groupby("ano")[["qtd_t", "valor_mil_reais"]].sum()
        u, a = an.iloc[-1], (an.iloc[-2] if len(an) > 1 else None)
        cards += [kpi(f"Produção {an.index[-1]}", f"{compacto(u['qtd_t'])} t",
                      var_pct(u["qtd_t"], a["qtd_t"]) if a is not None else None, "vs ano anterior"),
                  kpi("Valor da produção", compacto(u["valor_mil_reais"] * 1000, "R$ "),
                      var_pct(u["valor_mil_reais"], a["valor_mil_reais"]) if a is not None else None, "IBGE")]
    if not c.empty:
        fim = c["data"].max()
        u12 = c[c["data"] > fim - pd.DateOffset(months=12)]
        a12 = c[(c["data"] <= fim - pd.DateOffset(months=12)) & (c["data"] > fim - pd.DateOffset(months=24))]
        pr = u12["fob_usd"].sum() / max(u12["kg_liquido"].sum(), 1)
        pr0 = a12["fob_usd"].sum() / max(a12["kg_liquido"].sum(), 1)
        todos = f_comex(D["comex"], paises=False)
        t12 = todos[todos["data"] > fim - pd.DateOffset(months=12)]
        sh = t12.loc[t12["pais"] == "Estados Unidos", "fob_usd"].sum() / max(t12["fob_usd"].sum(), 1)
        cards += [kpi("Exportações · 12 meses", compacto(u12[vcol].sum(), moeda + " "),
                      var_pct(u12[vcol].sum(), a12[vcol].sum()), f"até {fim:%m/%Y}"),
                  kpi("Preço exportado", f"US$ {br(pr, 2)}/kg", var_pct(pr, pr0), "FOB médio"),
                  kpi("Fatia dos EUA", f"{br(sh * 100, 1)}%", None, "do valor exportado")]
    if not cards:
        sem_dados("pam")
        return
    linha_kpis(cards)

    if not c.empty:
        secao("Exportações")
        gran = st.segmented_control("Ver por", ["Mês", "Ano"], default="Mês", key="vg_gran")
        chave = "ano" if gran == "Ano" else "data"
        s = c.groupby(chave).agg(v=(vcol, "sum"), kg=("kg_liquido", "sum"), usd=("fob_usd", "sum")).reset_index()
        s["preco"] = s["usd"] / s["kg"].replace(0, np.nan)
        e, d = st.columns(2)
        with e:
            fig = go.Figure(go.Bar(x=s[chave], y=s["v"], marker_color=VERDE,
                                   hovertemplate=f"%{{x}}<br>{moeda} %{{y:,.0f}}<extra></extra>"))
            grafico(estilo(fig, f"Valor exportado ({moeda})", legenda=False))
        with d:
            fig = go.Figure(go.Scatter(x=s[chave], y=s["preco"], mode="lines", line=dict(color=LARANJA, width=2.4),
                                       hovertemplate="%{x}<br>US$ %{y:.2f}/kg<extra></extra>"))
            grafico(estilo(fig, "Preço médio (US$/kg)", legenda=False))

    e, d = st.columns(2)
    if not p.empty:
        with e:
            an = p.groupby("ano", as_index=False)["qtd_t"].sum()
            fig = go.Figure(go.Bar(x=an["ano"], y=an["qtd_t"], marker_color="#469D6C",
                                   hovertemplate="%{x}: %{y:,.0f} t<extra></extra>"))
            grafico(estilo(fig, "Produção brasileira (t)", legenda=False))
    if not c.empty:
        with d:
            dest = (f_comex(D["comex"], paises=False).groupby("pais", as_index=False)[vcol].sum()
                    .sort_values(vcol, ascending=False).head(8))
            barras_h(dest, vcol, "pais", "Principais destinos · toque para filtrar", st.session_state["f_paises"],
                     h=340, fmt=moeda + " %{x:,.0f}", key="g_dest",
                     on_select=partial(cb_grafico, "g_dest", "f_paises", D["comex"]["pais"].unique().tolist()))


def pagina_brasil():
    hero("Brasil por estado", "Onde se produz castanha de caju. Toque num estado do mapa para filtrar o app inteiro.")
    p = f_pam(D["pam"])
    if p.empty:
        sem_dados("pam")
        return
    metricas = {"qtd_t": "Produção (t)", "area_colhida_ha": "Área colhida (ha)",
                "rendimento_kg_ha": "Rendimento (kg/ha)", "valor_mil_reais": "Valor (mil R$)"}
    e, d = st.columns([2, 1])
    met = e.segmented_control("Indicador", list(metricas), format_func=metricas.get, default="qtd_t",
                              key="br_met") or "qtd_t"
    anos = sorted(p["ano"].unique(), reverse=True)
    ano = d.selectbox("Ano", anos, key="br_ano")
    agg = "mean" if met == "rendimento_kg_ha" else "sum"
    pa = (p[p["ano"] == ano].groupby(["uf", "uf_nome", "cod_str", "regiao"], as_index=False)[met].agg(agg)
          .sort_values(met, ascending=False))
    tot = pa[met].sum()
    ne = pa.loc[pa["regiao"] == "Nordeste", met].sum() / tot if tot and agg == "sum" else np.nan
    linha_kpis([
        kpi(f"{'Total' if agg == 'sum' else 'Média'} {ano}", br(tot if agg == "sum" else pa[met].mean()), None,
            metricas[met]),
        kpi("Maior estado", pa.iloc[0]["uf_nome"], None,
            f"{br(pa.iloc[0][met] / tot * 100, 1)}% do total" if agg == "sum" else br(pa.iloc[0][met])),
        kpi("Nordeste", f"{br(ne * 100, 1)}%" if np.isfinite(ne) else "—", None, "da produção"),
        kpi("Estados produtores", str(int((pa[met] > 0).sum())), None, str(ano)),
    ])
    e, d = st.columns([1.25, 1])
    with e:
        if not mapa_brasil(pa, met, metricas[met], f"{metricas[met]} · {ano}", key="g_mapa_uf"):
            st.warning("Malha do IBGE indisponível agora — use o ranking.")
    with d:
        barras_h(pa.head(12), met, "uf", "Ranking · toque para filtrar", st.session_state["f_ufs"], h=470,
                 key="g_rank_uf", on_select=partial(cb_grafico, "g_rank_uf", "f_ufs", UFS_SIGLAS))

    secao("Evolução por região")
    reg = p.groupby(["ano", "regiao"], as_index=False)[met].agg(agg)
    ordem = D["pam"].groupby("regiao")["qtd_t"].sum().sort_values(ascending=False).index.tolist()
    fig = px.line(reg, x="ano", y=met, color="regiao", color_discrete_map=mapa_cores(ordem),
                  category_orders={"regiao": ordem}, labels={met: metricas[met], "regiao": ""})
    grafico(estilo(fig, None, h=300))

    secao("Tabela por estado · selecione linhas para filtrar")
    tab = (p.groupby(["uf", "uf_nome", "regiao"], as_index=False)
           .agg(qtd_t=("qtd_t", "sum"), area=("area_colhida_ha", "sum"), valor=("valor_mil_reais", "sum"))
           .sort_values("qtd_t", ascending=False).reset_index(drop=True))
    tab["rend"] = tab["qtd_t"] / tab["area"].replace(0, np.nan) * 1000
    tab["part"] = tab["qtd_t"] / tab["qtd_t"].sum()
    st.dataframe(tab, hide_index=True, width="stretch", key="t_ufs", selection_mode="multi-row",
                 on_select=partial(cb_tabela, "t_ufs", "f_ufs", tab["uf"].tolist()),
                 column_config={"uf": "UF", "uf_nome": "Estado", "regiao": "Região",
                                "qtd_t": st.column_config.NumberColumn("Produção (t)", format="localized"),
                                "area": st.column_config.NumberColumn("Área (ha)", format="localized"),
                                "valor": st.column_config.NumberColumn("Valor (mil R$)", format="localized"),
                                "rend": st.column_config.NumberColumn("kg/ha", format="%.0f"),
                                "part": st.column_config.ProgressColumn("Participação", format="percent",
                                                                        min_value=0, max_value=1)})


def pagina_mundo():
    hero("Mercado mundial", "Quem produz e quanto vale a castanha de caju no mundo (FAOSTAT).")
    f = D["fao"]
    if f.empty:
        sem_dados("fao")
        return
    f = f[f["ano"].between(st.session_state["f_anos"][0] - 5, st.session_state["f_anos"][1])]
    paises = f[(f["iso3"].str.len() == 3) & (f["iso3"] != "WLD")]
    prod = paises[(paises["dominio"] == "QCL") & (paises["elemento"] == "Production")]
    if prod.empty:
        sem_dados("fao")
        return
    ano = st.selectbox("Ano", sorted(prod["ano"].unique(), reverse=True), key="mu_ano")
    pa = prod[prod["ano"] == ano].sort_values("valor", ascending=False)
    mundo = prod.groupby("ano")["valor"].sum()
    bra = prod[prod["iso3"] == "BRA"].set_index("ano")["valor"]
    pos = pa.reset_index(drop=True).index[pa["iso3"].reset_index(drop=True) == "BRA"]
    linha_kpis([
        kpi(f"Produção mundial {ano}", f"{compacto(mundo.get(ano, np.nan))} t",
            var_pct(mundo.get(ano, np.nan), mundo.get(ano - 1, np.nan)), "castanha com casca"),
        kpi("Maior produtor", pa.iloc[0]["pais"], None, f"{br(pa.iloc[0]['valor'] / mundo.get(ano) * 100, 1)}% do total"),
        kpi("Brasil", f"{pos[0] + 1}º lugar" if len(pos) else "—",
            var_pct(bra.get(ano, np.nan), bra.get(ano - 1, np.nan)),
            f"{br(bra.get(ano, np.nan) / mundo.get(ano) * 100, 1)}% do mundo"),
    ])
    opcoes = paises["pais"].dropna().unique().tolist()
    e, d = st.columns([1.5, 1])
    with e:
        mapa_mundo(pa, "Produção (t)", f"Produção por país · {ano}", "g_mapa_mundo", opcoes)
    with d:
        barras_h(pa.head(10), "valor", "pais", "Top 10 · toque para comparar", st.session_state["f_paises_mundo"],
                 h=430, key="g_top_mundo", on_select=partial(cb_grafico, "g_top_mundo", "f_paises_mundo", opcoes))

    st.session_state["f_paises_mundo"] = [x for x in st.session_state["f_paises_mundo"] if x in opcoes][:6]
    padrao = list(dict.fromkeys(pa["pais"].head(4).tolist() + ["Brazil"]))
    st.multiselect("Comparar países (até 6)", opcoes, key="f_paises_mundo", max_selections=6,
                   placeholder="Padrão: 4 maiores + Brasil")
    sel = st.session_state["f_paises_mundo"] or padrao
    ordem = prod.groupby("pais")["valor"].sum().sort_values(ascending=False).index.tolist()
    cores = mapa_cores([x for x in ordem if x in sel])
    e, d = st.columns(2)
    with e:
        fig = px.line(prod[prod["pais"].isin(sel)], x="ano", y="valor", color="pais", color_discrete_map=cores,
                      labels={"valor": "t", "pais": ""})
        grafico(estilo(fig, "Produção (t)"))
    tcl = paises[(paises["dominio"] == "TCL") & (paises["item_cod"] == "230")]
    with d:
        if not tcl.empty:
            v = tcl[tcl["elemento"] == "Export value"].groupby(["pais", "ano"])["valor"].sum()
            q = tcl[tcl["elemento"] == "Export quantity"].groupby(["pais", "ano"])["valor"].sum()
            uv = (v / q.replace(0, np.nan)).rename("usd_kg").reset_index().dropna()  # mil US$ / t = US$/kg
            fig = px.line(uv[uv["pais"].isin(sel)], x="ano", y="usd_kg", color="pais", color_discrete_map=cores,
                          labels={"usd_kg": "US$/kg", "pais": ""})
            grafico(estilo(fig, "Preço de exportação da amêndoa (US$/kg)"))
        else:
            st.info("Sem dados de comércio (TCL) ainda.")


def elasticidade_clima():
    cl, p = D["clima"], D["pam"]
    if cl.empty or p.empty:
        return np.nan, np.nan, 0, pd.DataFrame()
    br_ = cl[cl["pais_iso3"] == "BRA"]
    an = br_.groupby(["local", "uf", "ano"]).agg(precip=("precip_mm", "sum"), n=("mes", "nunique")).reset_index()
    an = an[an["n"] == 12].groupby(["uf", "ano"], as_index=False)["precip"].mean()
    m = an.merge(p[["uf", "ano", "rendimento_kg_ha"]], on=["uf", "ano"]).dropna()
    m = m[(m["precip"] > 0) & (m["rendimento_kg_ha"] > 0)]
    if len(m) < 8:
        return np.nan, np.nan, len(m), m
    m["chuva_pct"] = (m["precip"] / m.groupby("uf")["precip"].transform("mean") - 1) * 100
    m["rend_pct"] = (m["rendimento_kg_ha"] / m.groupby("uf")["rendimento_kg_ha"].transform("mean") - 1) * 100
    beta = np.polyfit(np.log1p(m["chuva_pct"] / 100), np.log1p(m["rend_pct"] / 100), 1)[0]
    r2 = np.corrcoef(m["chuva_pct"], m["rend_pct"])[0, 1] ** 2
    return float(beta), float(r2), len(m), m


def pagina_clima():
    hero("Clima nos polos produtores", "Chuva e temperatura onde o caju é colhido, e quanto a seca derruba o rendimento.")
    cl = D["clima"]
    if cl.empty:
        sem_dados("clima")
        return
    lc = cl.drop_duplicates("local")[["local", "pais_iso3"]]
    locais = lc[lc["pais_iso3"] == "BRA"]["local"].tolist() + lc[lc["pais_iso3"] != "BRA"]["local"].tolist()
    if st.session_state["f_local"] not in locais:
        st.session_state["f_local"] = locais[0]
    e, d = st.columns([2, 1])
    e.selectbox("Local", locais, key="f_local")
    var = d.segmented_control("Variável", ["Chuva", "Temperatura"], default="Chuva", key="cl_var") or "Chuva"
    col = "precip_mm" if var == "Chuva" else "temp_max_c"
    un = "mm" if var == "Chuva" else "°C"
    loc = st.session_state["f_local"]
    base = cl[cl["local"] == loc].sort_values("data").copy()
    base["media_mes"] = base.groupby("mes")[col].transform("mean")
    base["anom"] = base[col] - base["media_mes"]
    a0, a1 = st.session_state["f_anos"]
    per = base[base["ano"].between(a0, a1)]
    ult = base[base["data"] > base["data"].max() - pd.DateOffset(months=12)]
    agg = "sum" if var == "Chuva" else "mean"
    hist_an = base[base.groupby("ano")["mes"].transform("nunique") == 12].groupby("ano")[col].agg(agg)
    v12 = ult[col].agg(agg)
    pior = hist_an.idxmin() if var == "Chuva" and not hist_an.empty else (hist_an.idxmax() if not hist_an.empty else None)
    linha_kpis([
        kpi("Últimos 12 meses", f"{br(v12, 0 if var == 'Chuva' else 1)} {un}", var_pct(v12, hist_an.mean()),
            "vs média histórica"),
        kpi("Média anual", f"{br(hist_an.mean(), 0 if var == 'Chuva' else 1)} {un}", None,
            f"{hist_an.index.min()}–{hist_an.index.max()}" if not hist_an.empty else ""),
        kpi("Ano mais seco" if var == "Chuva" else "Ano mais quente", str(pior) if pior else "—", None,
            f"{br(hist_an.get(pior, np.nan), 0 if var == 'Chuva' else 1)} {un}"),
    ])
    e, d = st.columns([1.5, 1])
    with e:
        fig = go.Figure(go.Bar(x=per["data"], y=per["anom"],
                               marker=dict(color=per["anom"], colorscale=DIV_CHUVA if var == "Chuva" else DIV_CHUVA[::-1],
                                           cmid=0, showscale=False),
                               hovertemplate=f"%{{x|%m/%Y}}<br>%{{y:+,.1f}} {un} vs média<extra></extra>"))
        grafico(estilo(fig, f"Acima/abaixo da média do mês ({un})", legenda=False))
    with d:
        anos_ok = sorted(base["ano"].unique(), reverse=True)
        ano_ref = st.selectbox("Comparar ano", anos_ok, key="cl_ano")
        comp = base.groupby("mes")[col].mean().rename("Média").to_frame().join(
            base[base["ano"] == ano_ref].set_index("mes")[col].rename(str(ano_ref)))
        fig = go.Figure([go.Bar(x=comp.index, y=comp["Média"], name="Média", marker_color="#D5D9D6"),
                         go.Bar(x=comp.index, y=comp[str(ano_ref)], name=str(ano_ref), marker_color=CAT[0])])
        fig.update_xaxes(tickmode="array", tickvals=list(range(1, 13)),
                         ticktext=["J", "F", "M", "A", "M", "J", "J", "A", "S", "O", "N", "D"])
        grafico(estilo(fig, f"{ano_ref} × média", h=280))

    secao("Seca × rendimento dos cajueirais (Brasil)")
    beta, r2, n, m = elasticidade_clima()
    if np.isfinite(beta):
        st.session_state["beta_clima"] = round(beta, 2)
        e, d = st.columns([1.5, 1])
        with e:
            fig = px.scatter(m, x="chuva_pct", y="rend_pct", color="uf", trendline="ols", trendline_scope="overall",
                             trendline_color_override=TINTA, color_discrete_map=mapa_cores(sorted(m["uf"].unique())),
                             hover_data={"ano": True}, labels={"chuva_pct": "chuva vs média (%)",
                                                               "rend_pct": "rendimento vs média (%)", "uf": ""})
            fig.update_traces(marker=dict(size=9, line=dict(width=1.5, color="white")), selector=dict(mode="markers"))
            fig.add_hline(y=0, line_color="#DDD")
            fig.add_vline(x=0, line_color="#DDD")
            grafico(estilo(fig, "Cada ponto = um estado num ano"))
        with d:
            linha_kpis([kpi("Sensibilidade à chuva", br(beta, 2), None, f"R² {br(r2, 2)} · {n} pontos")])
            nota(f"Em média, <b>10% menos chuva</b> no ano ⇒ <b>~{br(abs(beta) * 10, 1)}% "
                 f"{'menos' if beta > 0 else 'mais'} castanha por hectare</b>. Esse número alimenta o cenário de seca "
                 "em <b>Previsões</b>. Pragas, idade dos pomares e preço também pesam.")
    else:
        nota("Ainda não há anos suficientes de clima + produção para estimar o efeito da seca.")


def pagina_tarifaco():
    hero("Tarifaço dos EUA", "O efeito das tarifas americanas nas vendas de castanha de caju do Brasil.")
    t, c = D["tarifa"], f_comex(D["comex"], paises=False, anos=False)
    vcol, moeda = col_valor()
    if c.empty or t.empty:
        sem_dados("comex")
        return
    atual = t.iloc[-1]
    nota(f"<b>Hoje</b> (desde {atual['inicio']:%d/%m/%Y}): castanha de caju paga <b>{br(atual['aliquota_caju_pct'])}%</b> "
         f"extra nos EUA; a tarifa geral sobre o Brasil é <b>{br(atual['aliquota_geral_brasil_pct'])}%</b>. "
         f"{atual['descricao']}.")
    us = c[c["pais"] == "Estados Unidos"].groupby("data")[vcol].sum()
    tot = c.groupby("data")[vcol].sum()
    share = (us.reindex(tot.index).fillna(0) / tot.replace(0, np.nan) * 100)
    tarifados = t[t["aliquota_caju_pct"] > 0]

    def janela(i, f_):
        return share[(share.index >= i) & (share.index <= f_)].mean()
    ini_t = tarifados["inicio"].min() if not tarifados.empty else None
    cards = []
    if ini_t is not None:
        cards += [kpi("Fatia EUA · antes", f"{br(janela(ini_t - pd.DateOffset(months=12), ini_t), 1)}%", None,
                      "12 meses antes"),
                  kpi("Fatia EUA · com tarifa", f"{br(janela(ini_t, tarifados['fim_ef'].max()), 1)}%", None,
                      "média do período")]
    cards.append(kpi("Fatia EUA · últimos 3 meses", f"{br(share.tail(3).mean(), 1)}%", None, "do valor exportado"))
    linha_kpis(cards)

    e, d = st.columns([1, 1.6])
    with e:
        pts = t[t["inicio"] >= "2024-01-01"]
        fig = go.Figure()
        for col_, nome, cor, dash in (("aliquota_geral_brasil_pct", "Geral Brasil", CAT[0], "dot"),
                                      ("aliquota_caju_pct", "Castanha de caju", LARANJA, "solid")):
            fig.add_trace(go.Scatter(x=list(pts["inicio"]) + [pts["fim_ef"].iloc[-1]],
                                     y=list(pts[col_]) + [pts[col_].iloc[-1]], mode="lines", line_shape="hv",
                                     name=nome, line=dict(color=cor, dash=dash, width=2.4),
                                     hovertemplate="%{x|%d/%m/%Y}: %{y}%<extra></extra>"))
        grafico(estilo(fig, "Tarifa extra nos EUA (%)"))
    with d:
        m = us[us.index >= "2023-01-01"]
        fig = go.Figure(go.Bar(x=m.index, y=m.values, marker_color=VERDE,
                               hovertemplate=f"%{{x|%m/%Y}}<br>{moeda} %{{y:,.0f}}<extra></extra>"))
        for _, r in tarifados.iterrows():
            fig.add_vrect(x0=r["inicio"], x1=r["fim_ef"], fillcolor=LARANJA, opacity=0.13, line_width=0,
                          annotation_text=f"{br(r['aliquota_caju_pct'])}%", annotation_position="top left",
                          annotation_font_color=TINTA2)
        grafico(estilo(fig, f"Vendas para os EUA ({moeda}) · faixa = tarifa", legenda=False))

    if tarifados.empty:
        return
    secao("Quanto se perdeu")
    us_uf = c[c["pais"] == "Estados Unidos"].groupby(["uf", "data"])[vcol].sum().unstack(0).fillna(0)
    meses_t = [m_ for m_ in us_uf.index if any((m_ >= r["inicio"].to_period("M").to_timestamp()) and m_ <= r["fim_ef"]
                                              for _, r in tarifados.iterrows())]
    if not meses_t:
        st.info("Sem meses tarifados com dados.")
        return
    i0 = min(meses_t)
    pre = us_uf[(us_uf.index < i0) & (us_uf.index >= i0 - pd.DateOffset(months=12))].sum()
    pre0 = us_uf[(us_uf.index < i0 - pd.DateOffset(months=12)) & (us_uf.index >= i0 - pd.DateOffset(months=24))].sum()
    tend = (pre / pre0.replace(0, np.nan)).clip(0.5, 1.5).fillna(1)
    reg = []
    for m_ in meses_t:
        cf = us_uf[us_uf.index.isin([m_ - pd.DateOffset(years=k) for k in (1, 2, 3)])].mean() * tend
        for uf in us_uf.columns:
            reg.append({"data": m_, "uf": uf, "esperado": cf[uf], "realizado": us_uf.loc[m_, uf]})
    pr = pd.DataFrame(reg)
    pr["perda"] = pr["esperado"] - pr["realizado"]
    mens = pr.groupby("data")[["esperado", "realizado", "perda"]].sum()
    linha_kpis([
        kpi("Perda estimada", compacto(pr["perda"].sum(), moeda + " "), None, f"{len(meses_t)} meses com tarifa"),
        kpi("Queda nas vendas aos EUA", f"{br(pr['perda'].sum() / max(mens['esperado'].sum(), 1) * 100, 1)}%",
            None, "vs sem tarifa"),
    ])
    e, d = st.columns([1.5, 1])
    with e:
        fig = go.Figure([go.Bar(x=mens.index, y=mens["esperado"], name="Sem tarifa (estimado)", marker_color="#D5D9D6"),
                         go.Bar(x=mens.index, y=mens["realizado"], name="Realizado", marker_color=CAT[0])])
        grafico(estilo(fig, f"Vendas aos EUA ({moeda})"))
    with d:
        pu = pr.groupby("uf", as_index=False)["perda"].sum().sort_values("perda", ascending=False)
        pu = pu[pu["perda"] > 0]
        barras_h(pu, "perda", "uf", "Perda por estado", st.session_state["f_ufs"], h=340,
                 fmt=moeda + " %{x:,.0f}", key="g_perda_uf",
                 on_select=partial(cb_grafico, "g_perda_uf", "f_ufs", UFS_SIGLAS))
    nota("“Sem tarifa” = média do mesmo mês nos 3 anos anteriores, ajustada pela tendência pré-tarifa. "
         "A linha do tempo das tarifas está na tabela <code>tarifa_eua</code> — confira nas fontes oficiais.")


def pagina_previsoes():
    hero("Previsões & cenários", "Para onde vão volume e preço — e quanto se perde com seca, tarifaço ou os dois.")
    c = f_comex(D["comex"])
    vcol, moeda = col_valor()
    if c.empty or c["data"].nunique() < 18:
        st.info("São necessários pelo menos 18 meses de exportações com os filtros atuais.")
        return
    mens = c.groupby("data").agg(kg=("kg_liquido", "sum"), usd=("fob_usd", "sum")).asfreq("MS").fillna(0)
    mens["preco"] = (mens["usd"] / mens["kg"].replace(0, np.nan)).interpolate().bfill()
    h = st.select_slider("Horizonte", [6, 12, 18, 24, 36], value=12, key="pv_h", format_func=lambda x: f"{x} meses")
    fut = pd.date_range(mens.index[-1] + pd.offsets.MonthBegin(1), periods=h, freq="MS")
    kg_fc, kg_li, kg_ls = prever(mens["kg"], h)
    pr_fc, pr_li, pr_ls = prever(mens["preco"], h)
    e, d = st.columns(2)
    with e:
        grafico(grafico_previsao(mens["kg"] / 1000, fut, kg_fc / 1000, kg_li / 1000, kg_ls / 1000, "Volume (t/mês)"))
    with d:
        grafico(grafico_previsao(mens["preco"], fut, pr_fc, pr_li, pr_ls, "Preço (US$/kg)", cor=CAT[0]))

    beta0 = st.session_state.get("beta_clima")
    if beta0 is None:
        beta0 = elasticidade_clima()[0]
    beta0 = float(np.clip(beta0 if beta0 is not None and np.isfinite(beta0) else 0.6, 0.05, 2.0))
    tar0 = float(D["tarifa"]["aliquota_geral_brasil_pct"].iloc[-1]) if not D["tarifa"].empty else 50.0
    secao("Cenários")
    e, d = st.columns(2)
    anom = e.slider("🌦️ Seca: chuva abaixo da média (%)", 0, 70, 35, key="pv_anom") * -1
    tar = d.slider("🇺🇸 Tarifa extra nos EUA (%)", 0, 100, int(tar0 or 50), key="pv_tar") / 100
    with st.expander("Ajustar premissas avançadas"):
        a, b, cc = st.columns(3)
        beta = a.number_input("Sensibilidade chuva→produção", 0.0, 3.0, round(beta0, 2), 0.05, key="pv_beta")
        flex = a.slider("Repasse ao preço (%)", 0, 100, 30, key="pv_flex") / 100
        elas = b.slider("Elasticidade da demanda EUA", -4.0, 0.0, -1.5, 0.1, key="pv_elas")
        absorve = b.slider("Tarifa absorvida pelo exportador (%)", 0, 100, 30, key="pv_abs") / 100
        redir = cc.slider("Volume perdido vendido a outros (%)", 0, 100, 60, key="pv_redir") / 100
        desc = cc.slider("Desconto nessas vendas (%)", 0, 40, 8, key="pv_desc") / 100

    u12 = c[c["data"] > c["data"].max() - pd.DateOffset(months=12)]
    s_us = u12.loc[u12["pais"] == "Estados Unidos", "kg_liquido"].sum() / max(u12["kg_liquido"].sum(), 1)
    fx = (D["cambio"].iloc[-1] if not D["cambio"].empty else 5.5) if moeda == "R$" else 1.0

    def tarifar(kg, p):
        kg_us, kg_out = kg * s_us, kg * (1 - s_us)
        kg_us_t = np.maximum(kg_us * (1 + elas * tar * (1 - absorve)), 0)
        p_us = p * (1 + tar * (1 - absorve)) / (1 + tar)
        perdido = kg_us - kg_us_t
        return kg_us_t * p_us + kg_out * p + perdido * redir * p * (1 - desc)

    choque = beta * anom / 100
    kg_cl, pr_cl = kg_fc * (1 + choque), pr_fc * (1 - choque * flex)
    rec = {"Base": kg_fc * pr_fc * fx, "Clima": kg_cl * pr_cl * fx,
           "Tarifaço": tarifar(kg_fc, pr_fc) * fx, "Combinado": tarifar(kg_cl, pr_cl) * fx}
    base = rec["Base"].sum()
    linha_kpis([kpi("Receita prevista (base)", compacto(base, moeda + " "), None, f"próximos {h} meses")] +
               [kpi(f"Prejuízo · {k}", compacto(base - rec[k].sum(), moeda + " "), (rec[k].sum() - base) / base, "vs base")
                for k in ("Clima", "Tarifaço", "Combinado")])
    e, d = st.columns([1, 1])
    with e:
        tot = pd.DataFrame({"cen": list(rec), "v": [v.sum() for v in rec.values()]})
        fig = go.Figure(go.Bar(x=tot["cen"], y=tot["v"], marker_color=[CORES_CENARIO[k] for k in tot["cen"]],
                               text=[compacto(v) for v in tot["v"]], textposition="outside",
                               hovertemplate=f"%{{x}}<br>{moeda} %{{y:,.0f}}<extra></extra>"))
        fig.update_yaxes(range=[0, tot["v"].max() * 1.18])
        grafico(estilo(fig, f"Receita total por cenário ({moeda})", legenda=False))
    with d:
        sh = u12.groupby("uf")[vcol].sum()
        sh = sh / sh.sum()
        us = u12[u12["pais"] == "Estados Unidos"].groupby("uf")[vcol].sum()
        us = us / max(us.sum(), 1)
        reg = pd.DataFrame({"uf": sh.index,
                            "perda": (base - rec["Clima"].sum()) * sh.values
                            + (base - rec["Tarifaço"].sum()) * us.reindex(sh.index).fillna(0).values})
        barras_h(reg.sort_values("perda", ascending=False).head(8), "perda", "uf",
                 "Prejuízo combinado por estado", st.session_state["f_ufs"], h=340, fmt=moeda + " %{x:,.0f}")
    nota(f"Seca de {abs(anom)}% ⇒ volume <b>{br(choque * 100, 1)}%</b> e preço <b>{br(-choque * flex * 100, 1)}%</b> · "
         f"EUA compram <b>{br(s_us * 100, 1)}%</b> do volume (12 meses). O prejuízo por estado é rateado pela receita.")

    p = f_pam(D["pam"])
    if not p.empty and p["ano"].nunique() >= 6:
        secao("Safra: produção prevista e quebra com seca")
        an = p.groupby("ano")[["qtd_t", "valor_mil_reais"]].sum()
        fc, _, _ = prever(an["qtd_t"], 3, sazonal=None)
        preco_t = an["valor_mil_reais"].iloc[-3:].sum() * 1000 / an["qtd_t"].iloc[-3:].sum()
        anos_f = range(an.index.max() + 1, an.index.max() + 4)
        tb = pd.DataFrame({"Ano": list(anos_f), "Prevista (t)": fc, "Com seca (t)": fc * (1 + choque),
                           "Quebra (t)": -fc * choque, "Prejuízo ao produtor (R$)": -fc * choque * preco_t})
        st.dataframe(tb, hide_index=True, width="stretch", column_config={
            k: st.column_config.NumberColumn(format="localized") for k in tb.columns if k != "Ano"})


def pagina_dados():
    hero("Dados", "As tabelas do banco, com os filtros aplicados. Pesquise e baixe em CSV.")
    a0, a1 = st.session_state["f_anos"]
    tabs = {"Produção (IBGE)": f_pam(D["pam"]).drop(columns=["cod_str"], errors="ignore"),
            "Exportações (MDIC)": f_comex(D["comex"]),
            "Mundo (FAO)": D["fao"][D["fao"]["ano"].between(a0, a1)] if not D["fao"].empty else D["fao"],
            "Clima": D["clima"][D["clima"]["ano"].between(a0, a1)] if not D["clima"].empty else D["clima"],
            "Câmbio/IPCA": D["bcb"], "Tarifas EUA": D["tarifa"], "Log de cargas": D["log"]}
    for aba, (nome, df) in zip(st.tabs(list(tabs)), tabs.items()):
        with aba:
            busca = st.text_input("🔎 Buscar", key=f"busca_{nome}")
            if busca and not df.empty:
                txt = df.select_dtypes(include="object").astype(str)
                df = df[txt.apply(lambda s: s.str.contains(busca, case=False, na=False)).any(axis=1)]
            st.caption(f"{br(len(df))} linhas")
            st.dataframe(df, width="stretch", hide_index=True, height=440)
            st.download_button("⬇️ CSV", df.to_csv(index=False, sep=";", decimal=",").encode("utf-8-sig"),
                               file_name=f"{nome.split(' ')[0].lower()}.csv", mime="text/csv", key=f"dl_{nome}")


def pagina_atualizar():
    hero("Atualizar dados", "Busca os dados nas APIs públicas e grava no Supabase (sem duplicar).")
    try:
        senha = st.secrets["app"]["admin_password"]
    except Exception:
        senha = None
    if not senha:
        st.warning("Defina `[app] admin_password` nos secrets para liberar esta página.")
        return
    if st.text_input("Senha de administrador", type="password", key="adm_pw") != senha:
        return
    e, d = st.columns([2, 1])
    fontes = e.multiselect("Fontes", list(etl.FONTES), default=["comex", "pam", "bcb", "tarifa", "clima"],
                           key="adm_fontes", help="FAO em lote é pesada: prefira rodar no computador.")
    ano_ini = d.number_input("Ano inicial", 1997, dt.date.today().year, 2005, key="adm_ano")
    completo = st.checkbox("Recarga completa (ignora o incremental)", key="adm_completo")
    a, b = st.columns(2)
    if a.button("🛠️ Criar/atualizar tabelas", width="stretch"):
        try:
            etl.criar_schema(obter_engine())
            st.success("Tabelas ok.")
        except Exception as ex:
            st.error(f"Falhou: {ex}")
    if b.button("🚀 Rodar carga", type="primary", width="stretch"):
        with st.status("Executando…", expanded=True) as status:
            res = etl.executar(fontes, int(ano_ini), engine=obter_engine(), log=status.write, completo=completo)
            ok = all(v["status"] == "ok" for v in res.values())
            status.update(label="Concluído" if ok else "Concluído com erros", state="complete" if ok else "error")
        st.dataframe(pd.DataFrame(res).T, width="stretch")
        carregar_banco.clear()


# =============================================================================
# 8. MAIN
# =============================================================================
try:
    D = preparar(carregar_banco())
except Exception as erro:
    tela_sem_conexao(erro)

vazio = all(D[k].empty for k in ("pam", "comex", "fao"))
nav = st.navigation([
    st.Page(pagina_visao_geral, title="Visão geral", icon=":material/dashboard:", url_path="inicio", default=True),
    st.Page(pagina_brasil, title="Brasil", icon=":material/map:", url_path="brasil"),
    st.Page(pagina_mundo, title="Mundo", icon=":material/public:", url_path="mundo"),
    st.Page(pagina_clima, title="Clima", icon=":material/partly_cloudy_day:", url_path="clima"),
    st.Page(pagina_tarifaco, title="Tarifaço", icon=":material/gavel:", url_path="tarifaco"),
    st.Page(pagina_previsoes, title="Previsões", icon=":material/trending_up:", url_path="previsoes"),
    st.Page(pagina_dados, title="Dados", icon=":material/table:", url_path="dados"),
    st.Page(pagina_atualizar, title="Atualizar", icon=":material/sync:", url_path="atualizar"),
], position="top")

if vazio and nav.url_path != "atualizar":
    st.warning("🔌 Conectado ao Supabase, mas as tabelas estão vazias. Rode `python etl.py` "
               "ou vá em **Atualizar** para fazer a primeira carga.")
if nav.url_path not in ("atualizar",):
    barra_filtros(D)
nav.run()
st.markdown('<div class="rodape">Fontes: IBGE/PAM 5457 · MDIC Comex Stat (NCM 0801.31/0801.32) · FAOSTAT · '
            'NASA POWER + Open-Meteo · Banco Central SGS. Previsões são estimativas estatísticas.</div>',
            unsafe_allow_html=True)
