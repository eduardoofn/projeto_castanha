# 🌰 Caju Analytics

Dashboard em **Streamlit** (HTML + CSS + Plotly) para analisar custo, produção, exportações, clima e o
**tarifaço** dos EUA sobre a castanha de caju, no Brasil e no mundo, com previsões e simulação de prejuízos.
Os dados vêm de **APIs públicas** e ficam gravados no **Supabase (Postgres)**.

## Estrutura

```
caju_analytics/
├── app.py                         # dashboard (todas as páginas)
├── etl.py                         # coleta das APIs → upsert no Supabase
├── sql/schema.sql                 # tabelas (rodar 1x no Supabase)
├── requirements.txt
├── .streamlit/
│   ├── config.toml                # tema
│   └── secrets.toml.example       # modelo de credenciais (copie p/ secrets.toml)
├── sql/mobile_api.sql             # views + leitura pública p/ o app mobile
├── mobile/                        # app mobile (PWA) instalável — veja mobile/README.md
├── .github/workflows/etl.yml      # carga mensal automática (opcional)
├── .github/workflows/pwa.yml      # publica o PWA no GitHub Pages
└── .gitignore                     # ignora o secrets.toml
```

## Fontes (todas públicas, sem chave)

| Fonte | API | O que traz | Granularidade |
|---|---|---|---|
| IBGE · PAM | `servicodados.ibge.gov.br/api/v3/agregados/5457` | produção, área, rendimento e valor (castanha de caju, cód. 40143) | anual × UF |
| MDIC · Comex Stat | `api-comexstat.mdic.gov.br/general` | exportações FOB e kg, NCM 0801.31 / 0801.32 | mensal × UF × país |
| FAOSTAT | API nova `faostatservices.fao.org` (token) → API antiga → bulk `bulks-faostat.fao.org` | produção mundial (QCL), comércio (TCL), preço ao produtor (PP) | anual × país |
| NASA POWER + Open-Meteo | `power.larc.nasa.gov` (mensal) + `archive-api.open-meteo.com` (meses recentes) | chuva e temperatura em 14 polos (ET0 nos meses recentes) | mensal |
| Banco Central | `api.bcb.gov.br` SGS 3698 e 433 | dólar médio mensal e IPCA | mensal |
| Tarifas EUA | tabela de referência em `etl.py` | linha do tempo das alíquotas (editável no Supabase) | por período |

## Passo a passo

1. **Supabase** → crie o projeto → *SQL Editor* → cole e rode `sql/schema.sql`.
2. **Credenciais** → copie `.streamlit/secrets.toml.example` para `.streamlit/secrets.toml` e preencha
   com a string do **Session pooler** (Project Settings → Database). Use o pooler: o Streamlit Cloud não
   conecta via IPv6 na conexão direta.
3. **Instalar e carregar**
   ```bash
   pip install -r requirements.txt
   python etl.py                    # carga completa (2005 → hoje)
   python etl.py --fontes comex --ano-ini 2023   # só uma fonte
   python etl.py --clima brasil     # clima só dos 5 polos brasileiros
   python etl.py --completo         # ignora o incremental e recarrega tudo
   ```
4. **Rodar** → `streamlit run app.py`
5. **Streamlit Cloud** → suba o repositório **sem** o `secrets.toml` → *Settings → Secrets* → cole o
   conteúdo do seu `secrets.toml`.

**FAOSTAT:** crie uma conta gratuita no [Developer Portal](https://www.fao.org/faostat/en/#developer-portal) e preencha `[fao]` no secrets. Sem conta, o ETL baixa os arquivos em lote (o de comércio passa de algumas centenas de MB): rode `python etl.py --fontes fao` localmente ou no GitHub Actions, não no Streamlit Cloud.

**Carga incremental:** a partir da 2ª execução, cada fonte busca só a partir do último ano gravado − 1.

Se a conexão falhar, o app mostra uma tela de diagnóstico com o que encontrou nos secrets.
A página **Atualizar dados** roda o ETL pelo próprio app (protegida por `[app] admin_password`).

## Páginas

- **Visão geral** · KPIs, exportações mensal/anual, preço FOB, produção, top destinos
- **Brasil regional** · mapa por UF, ranking, regiões, mapa de calor UF × ano, tabela selecionável
- **Mundo** · mapa mundial, top produtores, participação do Brasil, preço de exportação e ao produtor
- **Clima** · anomalias de chuva, balanço hídrico, temperatura e **elasticidade chuva → rendimento**
- **Tarifaço** · linha do tempo, faixas de tarifa, fatia dos EUA, antes/durante/depois, **perda estimada por UF**
- **Previsões & cenários** · Holt-Winters + cenários Base / Clima / Tarifaço / Combinado, prejuízo mensal, anual e por UF
- **Dados** · tabelas filtradas + CSV · **Atualizar dados** · ETL pelo app

**Menu no topo e filtros sincronizados:** os filtros do botão 🎛️ Filtros valem para todas as páginas, e clicar em barras,
mapas ou linhas de tabela atualiza esses mesmos filtros (por exemplo, clicar no CE filtra o app inteiro).
