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
├── .github/workflows/etl.yml      # carga mensal automática (opcional)
└── .gitignore                     # ignora o secrets.toml
```

## Fontes (todas públicas, sem chave)

| Fonte | API | O que traz | Granularidade |
|---|---|---|---|
| IBGE · PAM | `servicodados.ibge.gov.br/api/v3/agregados/5457` | produção, área, rendimento e valor (castanha de caju, cód. 40143) | anual × UF |
| MDIC · Comex Stat | `api-comexstat.mdic.gov.br/general` | exportações FOB e kg, NCM 0801.31 / 0801.32 | mensal × UF × país |
| FAOSTAT | `fenixservices.fao.org/faostat/api/v1` | produção mundial (QCL), comércio (TCL), preço ao produtor (PP) | anual × país |
| Open-Meteo | `archive-api.open-meteo.com/v1/archive` | chuva, ET0 e temperatura (ERA5) em 14 polos produtores | diária → mensal |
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
   ```
4. **Rodar** → `streamlit run app.py`
5. **Streamlit Cloud** → suba o repositório **sem** o `secrets.toml` → *Settings → Secrets* → cole o
   conteúdo do seu `secrets.toml`.

Sem dados no banco, o app abre em **modo demonstração** (dados sintéticos, sinalizados) para você navegar.
A página **Atualizar dados** roda o ETL pelo próprio app (protegida por `[app] admin_password`).

## Páginas

- **Visão geral** · KPIs, exportações mensal/anual, preço FOB, produção, top destinos
- **Brasil regional** · mapa por UF, ranking, regiões, mapa de calor UF × ano, tabela selecionável
- **Mundo** · mapa mundial, top produtores, participação do Brasil, preço de exportação e ao produtor
- **Clima** · anomalias de chuva, balanço hídrico, temperatura e **elasticidade chuva → rendimento**
- **Tarifaço** · linha do tempo, faixas de tarifa, fatia dos EUA, antes/durante/depois, **perda estimada por UF**
- **Previsões & cenários** · Holt-Winters + cenários Base / Clima / Tarifaço / Combinado, prejuízo mensal, anual e por UF
- **Dados** · tabelas filtradas + CSV · **Atualizar dados** · ETL pelo app

**Filtros sincronizados:** os filtros da barra lateral valem para todas as páginas, e clicar em barras,
mapas ou linhas de tabela atualiza esses mesmos filtros (por exemplo, clicar no CE filtra o app inteiro).
