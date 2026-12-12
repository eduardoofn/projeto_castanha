/* Caju Analytics · PWA
   Lê as views app_* do Supabase (REST, somente leitura), guarda cópia offline e desenha as telas. */
"use strict";

const CFG = window.CAJU_CONFIG || {};
const VIEWS = ["app_export_mensal", "app_export_uf_12m", "app_destinos_12m", "app_producao_uf",
               "app_mundo", "app_mundo_total", "app_clima_anual", "app_tarifa"];
const CACHE_KEY = "caju-dados-v1";
const VERDE = "#1F7A4D", LARANJA = "#E07A2E", AZUL = "#257de0", CINZA = "#D5D9D6";
const CAT = ["#257de0", "#f47230", "#00b894", "#f2a600", "#6a4ce2", "#ee7fac"];
const MESES = ["jan", "fev", "mar", "abr", "mai", "jun", "jul", "ago", "set", "out", "nov", "dez"];
const NOME_UF = {AC:"Acre",AL:"Alagoas",AP:"Amapá",AM:"Amazonas",BA:"Bahia",CE:"Ceará",DF:"Distrito Federal",
  ES:"Espírito Santo",GO:"Goiás",MA:"Maranhão",MT:"Mato Grosso",MS:"Mato Grosso do Sul",MG:"Minas Gerais",PA:"Pará",
  PB:"Paraíba",PR:"Paraná",PE:"Pernambuco",PI:"Piauí",RJ:"Rio de Janeiro",RN:"Rio Grande do Norte",
  RS:"Rio Grande do Sul",RO:"Rondônia",RR:"Roraima",SC:"Santa Catarina",SP:"São Paulo",SE:"Sergipe",TO:"Tocantins"};
// posição [coluna, linha] de cada UF numa grade 7×8 que lembra o mapa do Brasil
const GRADE = {RR:[2,0],AP:[4,0],AM:[1,1],PA:[3,1],MA:[4,1],CE:[5,1],RN:[6,1],AC:[0,2],RO:[1,2],MT:[2,2],TO:[3,2],
  PI:[4,2],PE:[5,2],PB:[6,2],GO:[2,3],DF:[3,3],BA:[4,3],SE:[5,3],AL:[6,3],MS:[2,4],MG:[3,4],ES:[4,4],PR:[2,5],
  SP:[3,5],RJ:[4,5],SC:[2,6],RS:[2,7]};
const PAIS_PT = {"Côte d'Ivoire":"Costa do Marfim","India":"Índia","Viet Nam":"Vietnã","Cambodia":"Camboja",
  "Brazil":"Brasil","Nigeria":"Nigéria","United Republic of Tanzania":"Tanzânia","Benin":"Benin",
  "Guinea-Bissau":"Guiné-Bissau","Indonesia":"Indonésia","Ghana":"Gana","Burkina Faso":"Burkina Faso",
  "Mozambique":"Moçambique","Philippines":"Filipinas","Guinea":"Guiné","Mali":"Mali","Togo":"Togo",
  "Sri Lanka":"Sri Lanka","Senegal":"Senegal","Kenya":"Quênia","Thailand":"Tailândia"};

const $ = (s) => document.querySelector(s);
const nf = (d = 0) => new Intl.NumberFormat("pt-BR", {minimumFractionDigits: d, maximumFractionDigits: d});
const fmt = (v, d = 0) => (v == null || !isFinite(v)) ? "—" : nf(d).format(v);
function compacto(v, pre = "") {
  if (v == null || !isFinite(v)) return "—";
  const a = Math.abs(v);
  if (a >= 1e9) return `${pre}${fmt(v / 1e9, 1)} bi`;
  if (a >= 1e6) return `${pre}${fmt(v / 1e6, 1)} mi`;
  if (a >= 1e3) return `${pre}${fmt(v / 1e3, 1)} mil`;
  return pre + fmt(v);
}
const varPct = (a, b) => (b && isFinite(a) && isFinite(b)) ? a / b - 1 : null;
function delta(v) {
  if (v == null || !isFinite(v)) return "";
  return `<span class="${v >= 0 ? "pos" : "neg"}">${v >= 0 ? "▲" : "▼"} ${fmt(Math.abs(v) * 100, 1)}%</span> `;
}
const kpi = (r, v, d, s) => `<div class="kpi"><div class="r">${r}</div><div class="v">${v}</div><div class="s">${delta(d)}${s || ""}</div></div>`;
const nomePais = (p) => PAIS_PT[p] || p;
const num = (rows, ...cols) => rows.forEach(r => cols.forEach(c => { r[c] = r[c] == null ? null : Number(r[c]); }));

// ------------------------------------------------------------------ dados
async function rest(view) {
  const base = `${CFG.SUPABASE_URL.replace(/\/$/, "")}/rest/v1/${view}?select=*`;
  const passo = 1000;
  let tudo = [];
  for (let de = 0; ; de += passo) {
    const r = await fetch(base, {headers: {apikey: CFG.SUPABASE_ANON_KEY, Authorization: `Bearer ${CFG.SUPABASE_ANON_KEY}`,
                                           Range: `${de}-${de + passo - 1}`, "Range-Unit": "items"}});
    if (!r.ok) throw new Error(`${view}: HTTP ${r.status}`);
    const linhas = await r.json();
    tudo = tudo.concat(linhas);
    if (linhas.length < passo) break;
  }
  return tudo;
}

async function carregar(forcar = false) {
  const cache = JSON.parse(localStorage.getItem(CACHE_KEY) || "null");
  if (cache && !forcar && Date.now() - cache.t < 6 * 3600e3) return cache;
  try {
    const res = await Promise.all(VIEWS.map(rest));
    const dados = {t: Date.now(), d: Object.fromEntries(VIEWS.map((v, i) => [v, res[i]]))};
    localStorage.setItem(CACHE_KEY, JSON.stringify(dados));
    aviso(null);
    return dados;
  } catch (e) {
    if (cache) {
      aviso(`Sem conexão — mostrando dados salvos em ${new Date(cache.t).toLocaleString("pt-BR")}.`);
      return cache;
    }
    throw e;
  }
}

function aviso(t) {
  const el = $("#aviso");
  el.hidden = !t;
  if (t) { el.textContent = t; setTimeout(() => { el.hidden = true; }, 6000); }
}

// ------------------------------------------------------------------ gráficos
const graficos = {};
function grafico(id, cfg) {
  if (graficos[id]) graficos[id].destroy();
  const base = {
    responsive: true, maintainAspectRatio: false, animation: {duration: 350},
    interaction: {mode: "index", intersect: false},
    plugins: {legend: {display: cfg.legenda || false, position: "bottom", labels: {boxWidth: 10, font: {size: 11}}},
              tooltip: {callbacks: {label: (c) => `${c.dataset.label ? c.dataset.label + ": " : ""}${cfg.tip ? cfg.tip(c.parsed.y) : fmt(c.parsed.y)}`}}},
    scales: {x: {grid: {display: false}, ticks: {maxRotation: 0, autoSkip: true, maxTicksLimit: 6, font: {size: 10}}},
             y: {grid: {color: "#F0F0F0"}, border: {display: false}, beginAtZero: cfg.zero !== false,
                 ticks: {font: {size: 10}, callback: (v) => compacto(v)}}},
  };
  graficos[id] = new Chart(document.getElementById(id), {type: cfg.tipo || "bar", data: cfg.data,
    options: Object.assign(base, cfg.opcoes || {})});
}
const cartao = (tit, id, extra = "") => `<div class="cartao"><div class="tit">${tit}</div><div class="grafico"><canvas id="${id}"></canvas></div>${extra}</div>`;

// ------------------------------------------------------------------ telas
let D = {}, estado = {ufSel: "CE", anoBr: null, local: null};

function telaInicio() {
  const ex = [...D.app_export_mensal].sort((a, b) => a.ano - b.ano || a.mes - b.mes);
  const el = $("#t-inicio");
  if (!ex.length) { el.innerHTML = `<div class="vazio">Sem dados de exportação ainda.</div>`; return; }
  const ult = ex.slice(-12), ant = ex.slice(-24, -12);
  const soma = (a, c) => a.reduce((s, r) => s + (r[c] || 0), 0);
  const v12 = soma(ult, "fob_usd"), v0 = soma(ant, "fob_usd");
  const p12 = v12 / Math.max(soma(ult, "kg"), 1), p0 = v0 / Math.max(soma(ant, "kg"), 1);
  const sh = soma(ult, "fob_eua") / Math.max(v12, 1);
  const prod = agrupar(D.app_producao_uf, "ano", "qtd_t");
  const anos = Object.keys(prod).map(Number).sort();
  const ua = anos.at(-1);
  const destinos = [...D.app_destinos_12m].sort((a, b) => b.fob_usd - a.fob_usd);
  const maxD = destinos[0]?.fob_usd || 1;
  el.innerHTML = `
    <h2>Castanha de caju</h2><p class="sub">Brasil × mundo · produção, exportações e tarifaço</p>
    <div class="kpis">
      ${kpi("Exportações 12m", compacto(v12, "US$ "), varPct(v12, v0), "vs 12m anteriores")}
      ${kpi("Preço exportado", `US$ ${fmt(p12, 2)}/kg`, varPct(p12, p0), "FOB médio")}
      ${kpi(`Produção ${ua || ""}`, `${compacto(prod[ua])} t`, varPct(prod[ua], prod[ua - 1]), "IBGE")}
      ${kpi("Fatia dos EUA", `${fmt(sh * 100, 1)}%`, null, "do valor exportado")}
    </div>
    ${cartao("Exportações por mês (US$)", "gExp")}
    ${cartao("Preço médio (US$/kg)", "gPreco")}
    <h3>Para onde vai (12 meses)</h3>
    <div class="cartao"><ul class="lista">${destinos.map(d => `
      <li><span>${d.pais}</span><b>${compacto(d.fob_usd, "US$ ")}</b><div class="barra"><i style="width:${d.fob_usd / maxD * 100}%"></i></div></li>`).join("")}
    </ul></div>`;
  const u24 = ex.slice(-24);
  const rot = u24.map(r => `${MESES[r.mes - 1]}/${String(r.ano).slice(2)}`);
  grafico("gExp", {data: {labels: rot, datasets: [{data: u24.map(r => r.fob_usd), backgroundColor: VERDE, borderRadius: 4}]},
                   tip: (v) => compacto(v, "US$ ")});
  grafico("gPreco", {tipo: "line", zero: false, tip: (v) => `US$ ${fmt(v, 2)}/kg`,
    data: {labels: rot, datasets: [{data: u24.map(r => r.fob_usd / Math.max(r.kg, 1)), borderColor: LARANJA,
                                    borderWidth: 2.5, pointRadius: 0, tension: .3}]},
    opcoes: {scales: {x: {grid: {display: false}, ticks: {maxTicksLimit: 6, font: {size: 10}, maxRotation: 0}},
                      y: {grid: {color: "#F0F0F0"}, ticks: {font: {size: 10}, callback: (v) => fmt(v, 1)}}}}});
}

function agrupar(rows, chave, col) {
  return rows.reduce((o, r) => { o[r[chave]] = (o[r[chave]] || 0) + (r[col] || 0); return o; }, {});
}

function corEscala(t) {  // 0..1 → verde claro→escuro
  const stops = [[238, 246, 241], [142, 198, 162], [70, 157, 108], [15, 74, 46]];
  const x = Math.max(0, Math.min(1, t)) * (stops.length - 1), i = Math.min(Math.floor(x), stops.length - 2), f = x - i;
  const c = stops[i].map((v, k) => Math.round(v + (stops[i + 1][k] - v) * f));
  return {bg: `rgb(${c})`, txt: t > 0.55 ? "#fff" : "#1E2A26"};
}

function telaBrasil() {
  const el = $("#t-brasil");
  const P = D.app_producao_uf;
  if (!P.length) { el.innerHTML = `<div class="vazio">Sem dados de produção ainda.</div>`; return; }
  const anos = [...new Set(P.map(r => r.ano))].sort((a, b) => b - a);
  estado.anoBr = estado.anoBr || anos[0];
  const doAno = P.filter(r => r.ano === estado.anoBr);
  const porUf = Object.fromEntries(doAno.map(r => [r.uf, r]));
  const total = doAno.reduce((s, r) => s + r.qtd_t, 0);
  const max = Math.max(...doAno.map(r => r.qtd_t), 1);
  const ranking = [...doAno].sort((a, b) => b.qtd_t - a.qtd_t);
  if (!porUf[estado.ufSel]) estado.ufSel = ranking[0]?.uf;
  const sel = porUf[estado.ufSel];
  const exp = Object.fromEntries(D.app_export_uf_12m.map(r => [r.uf, r]));
  const tiles = Object.entries(GRADE).map(([uf, [c, l]]) => {
    const r = porUf[uf];
    const k = r ? corEscala(Math.sqrt(r.qtd_t / max)) : {bg: "#F0ECE5", txt: "#9AA5A0"};
    return `<button class="uf ${uf === estado.ufSel ? "sel" : ""}" data-uf="${uf}"
      style="grid-column:${c + 1};grid-row:${l + 1};background:${k.bg};color:${k.txt}">${uf}${r ? `<small>${fmt(r.qtd_t / total * 100, 0)}%</small>` : ""}</button>`;
  }).join("");
  el.innerHTML = `
    <h2>Brasil por estado</h2><p class="sub">Toque num estado para ver os detalhes</p>
    <div class="chips">${anos.slice(0, 12).map(a => `<button class="chip ${a === estado.anoBr ? "ativo" : ""}" data-ano="${a}">${a}</button>`).join("")}</div>
    <div class="cartao"><div class="tit">Produção ${estado.anoBr} · ${compacto(total)} t</div>
      <div class="grade">${tiles}</div><div class="legenda">menos<i></i>mais</div></div>
    ${sel ? `<h3>${sel.uf_nome}</h3>
    <div class="kpis">
      ${kpi("Produção", `${compacto(sel.qtd_t)} t`, varPct(sel.qtd_t, (P.find(r => r.uf === sel.uf && r.ano === estado.anoBr - 1) || {}).qtd_t), "vs ano anterior")}
      ${kpi("Participação", `${fmt(sel.qtd_t / total * 100, 1)}%`, null, "do Brasil")}
      ${kpi("Rendimento", `${fmt(sel.rendimento_kg_ha)} kg/ha`, null, `${compacto(sel.area_colhida_ha)} ha`)}
      ${kpi("Exportou (12m)", exp[sel.uf] ? compacto(exp[sel.uf].fob_usd, "US$ ") : "—", null, exp[sel.uf] ? `${compacto(exp[sel.uf].kg / 1000)} t` : "sem registro")}
    </div>${cartao(`Produção de ${sel.uf} por ano (t)`, "gUf")}` : ""}
    <h3>Ranking ${estado.anoBr}</h3>
    <div class="cartao"><ul class="lista">${ranking.slice(0, 10).map(r => `
      <li><span>${r.uf_nome}</span><b>${compacto(r.qtd_t)} t</b><div class="barra"><i style="width:${r.qtd_t / max * 100}%"></i></div></li>`).join("")}</ul></div>`;
  el.querySelectorAll("[data-uf]").forEach(b => b.onclick = () => { estado.ufSel = b.dataset.uf; telaBrasil(); });
  el.querySelectorAll("[data-ano]").forEach(b => b.onclick = () => { estado.anoBr = Number(b.dataset.ano); telaBrasil(); });
  if (sel) {
    const serie = P.filter(r => r.uf === sel.uf).sort((a, b) => a.ano - b.ano);
    grafico("gUf", {data: {labels: serie.map(r => r.ano), datasets: [{data: serie.map(r => r.qtd_t),
      backgroundColor: serie.map(r => r.ano === estado.anoBr ? LARANJA : VERDE), borderRadius: 4}]}, tip: (v) => `${fmt(v)} t`});
  }
}

function telaMundo() {
  const el = $("#t-mundo");
  const M = D.app_mundo;
  if (!M.length) { el.innerHTML = `<div class="vazio">Sem dados da FAO ainda.</div>`; return; }
  const ua = Math.max(...M.map(r => r.ano));
  const tot = Object.fromEntries(D.app_mundo_total.map(r => [r.ano, r.valor]));
  const doAno = M.filter(r => r.ano === ua).sort((a, b) => b.valor - a.valor);
  const max = doAno[0].valor;
  const bra = doAno.find(r => r.iso3 === "BRA");
  const posBr = bra ? doAno.indexOf(bra) + 1 : null;
  const top = doAno.slice(0, 4).map(r => r.iso3);
  if (!top.includes("BRA")) top.push("BRA");
  const anos = [...new Set(M.map(r => r.ano))].sort();
  el.innerHTML = `
    <h2>Mercado mundial</h2><p class="sub">Produção de castanha com casca · FAOSTAT ${ua}</p>
    <div class="kpis">
      ${kpi("Produção mundial", `${compacto(tot[ua])} t`, varPct(tot[ua], tot[ua - 1]), String(ua))}
      ${kpi("Maior produtor", nomePais(doAno[0].pais), null, `${fmt(doAno[0].valor / tot[ua] * 100, 1)}% do total`)}
      ${kpi("Brasil", posBr ? `${posBr}º lugar` : "—", null, bra ? `${fmt(bra.valor / tot[ua] * 100, 1)}% do mundo` : "")}
      ${kpi("Top 3 juntos", `${fmt(doAno.slice(0, 3).reduce((s, r) => s + r.valor, 0) / tot[ua] * 100, 0)}%`, null, "da produção")}
    </div>
    <h3>Maiores produtores</h3>
    <div class="cartao"><ul class="lista">${doAno.map(r => `
      <li class="${r.iso3 === "BRA" ? "br" : ""}"><span>${nomePais(r.pais)}</span><b>${compacto(r.valor)} t</b>
      <div class="barra"><i style="width:${r.valor / max * 100}%"></i></div></li>`).join("")}</ul></div>
    ${cartao("Evolução (t)", "gMundo")}`;
  grafico("gMundo", {tipo: "line", legenda: true, tip: (v) => `${fmt(v)} t`, data: {labels: anos,
    datasets: top.map((iso, i) => {
      const s = M.filter(r => r.iso3 === iso);
      return {label: nomePais(s[0]?.pais || iso), data: anos.map(a => (s.find(r => r.ano === a) || {}).valor ?? null),
              borderColor: iso === "BRA" ? LARANJA : CAT[[0, 2, 3, 4, 5][i] ?? 0], borderWidth: iso === "BRA" ? 3 : 2,
              pointRadius: 0, tension: .25, spanGaps: true};
    })}});
}

function telaTarifa() {
  const el = $("#t-tarifa");
  const T = [...D.app_tarifa].map(r => ({...r, ini: new Date(r.inicio), fim: r.fim ? new Date(r.fim) : new Date()}))
                             .sort((a, b) => a.ini - b.ini);
  const ex = [...D.app_export_mensal].sort((a, b) => a.ano - b.ano || a.mes - b.mes);
  if (!T.length || !ex.length) { el.innerHTML = `<div class="vazio">Sem dados de tarifa/exportação ainda.</div>`; return; }
  const atual = T.at(-1);
  const tarifaNo = (d) => (T.find(t => d >= new Date(t.ini.getFullYear(), t.ini.getMonth(), 1) && d <= t.fim) || {}).aliquota_caju_pct || 0;
  const u = ex.filter(r => r.ano >= new Date().getFullYear() - 3);
  const rot = u.map(r => `${MESES[r.mes - 1]}/${String(r.ano).slice(2)}`);
  const comTarifa = u.filter(r => tarifaNo(new Date(r.ano, r.mes - 1, 1)) > 0);
  const semTarifa = u.filter(r => tarifaNo(new Date(r.ano, r.mes - 1, 1)) === 0);
  const media = (a, c) => a.length ? a.reduce((s, r) => s + r[c], 0) / a.length : NaN;
  const shareCom = media(comTarifa, "fob_eua") / media(comTarifa, "fob_usd");
  const shareSem = media(semTarifa, "fob_eua") / media(semTarifa, "fob_usd");
  const queda = varPct(media(comTarifa, "fob_eua"), media(semTarifa, "fob_eua"));
  el.innerHTML = `
    <h2>Tarifaço dos EUA</h2><p class="sub">Como as tarifas americanas afetaram as vendas</p>
    <div class="nota"><b>Hoje</b> (desde ${atual.ini.toLocaleDateString("pt-BR")}): castanha de caju paga
      <b>${fmt(atual.aliquota_caju_pct)}%</b> extra; tarifa geral sobre o Brasil: <b>${fmt(atual.aliquota_geral_brasil_pct)}%</b>.<br>${atual.descricao || ""}</div>
    <div class="kpis" style="margin-top:10px">
      ${kpi("Vendas aos EUA com tarifa", comTarifa.length ? compacto(media(comTarifa, "fob_eua"), "US$ ") + "/mês" : "—",
            queda, "vs meses sem tarifa")}
      ${kpi("Fatia EUA", `${fmt(shareCom * 100, 1)}%`, null, `com tarifa · ${fmt(shareSem * 100, 1)}% sem`)}
    </div>
    ${cartao("Vendas aos EUA (US$) · laranja = mês com tarifa", "gEua")}
    ${cartao("Tarifa extra sobre a castanha (%)", "gTar")}`;
  grafico("gEua", {data: {labels: rot, datasets: [{data: u.map(r => r.fob_eua), borderRadius: 4,
    backgroundColor: u.map(r => tarifaNo(new Date(r.ano, r.mes - 1, 1)) > 0 ? LARANJA : VERDE)}]}, tip: (v) => compacto(v, "US$ ")});
  const pts = T.filter(t => t.fim >= new Date(2024, 0, 1));
  const lbl = pts.map(t => t.ini.toLocaleDateString("pt-BR", {month: "short", year: "2-digit"}));
  grafico("gTar", {tipo: "line", legenda: true, tip: (v) => `${fmt(v)}%`, data: {labels: [...lbl, "hoje"], datasets: [
    {label: "Castanha de caju", data: [...pts.map(t => t.aliquota_caju_pct), atual.aliquota_caju_pct], stepped: true, borderColor: LARANJA, borderWidth: 2.5, pointRadius: 3},
    {label: "Geral Brasil", data: [...pts.map(t => t.aliquota_geral_brasil_pct), atual.aliquota_geral_brasil_pct], stepped: true, borderColor: AZUL, borderDash: [4, 4], borderWidth: 2, pointRadius: 0}]}});
}

function telaClima() {
  const el = $("#t-clima");
  const C = D.app_clima_anual;
  if (!C.length) { el.innerHTML = `<div class="vazio">Sem dados de clima ainda.</div>`; return; }
  const locais = [...new Set(C.map(r => r.local))].sort((a, b) =>
    (C.find(r => r.local === a).pais_iso3 !== "BRA") - (C.find(r => r.local === b).pais_iso3 !== "BRA") || a.localeCompare(b));
  estado.local = estado.local && locais.includes(estado.local) ? estado.local : locais[0];
  const s = C.filter(r => r.local === estado.local).sort((a, b) => a.ano - b.ano);
  const media = s.reduce((a, r) => a + r.precip_mm, 0) / s.length;
  const seco = s.reduce((m, r) => r.precip_mm < m.precip_mm ? r : m, s[0]);
  const ult = s.at(-1);
  el.innerHTML = `
    <h2>Clima</h2><p class="sub">Chuva anual nos polos produtores</p>
    <select id="selLocal">${locais.map(l => `<option ${l === estado.local ? "selected" : ""}>${l}</option>`).join("")}</select>
    <div class="kpis" style="margin-top:10px">
      ${kpi(`Chuva ${ult.ano}`, `${fmt(ult.precip_mm)} mm`, varPct(ult.precip_mm, media), "vs média")}
      ${kpi("Média anual", `${fmt(media)} mm`, null, `${s[0].ano}–${ult.ano}`)}
      ${kpi("Ano mais seco", String(seco.ano), null, `${fmt(seco.precip_mm)} mm`)}
      ${kpi("Temp. máx. média", `${fmt(ult.temp_max_c, 1)}°C`, null, String(ult.ano))}
    </div>
    ${cartao("Chuva por ano (mm) · vermelho = abaixo da média", "gChuva")}
    <div class="nota">Anos secos derrubam a florada do cajueiro e o rendimento da safra seguinte.</div>`;
  $("#selLocal").onchange = (e) => { estado.local = e.target.value; telaClima(); };
  grafico("gChuva", {tip: (v) => `${fmt(v)} mm`, data: {labels: s.map(r => r.ano), datasets: [{data: s.map(r => r.precip_mm),
    borderRadius: 4, backgroundColor: s.map(r => r.precip_mm < media * 0.85 ? "#C4553B" : r.precip_mm > media * 1.15 ? AZUL : CINZA)}]}});
}

const TELAS = {inicio: telaInicio, brasil: telaBrasil, mundo: telaMundo, tarifa: telaTarifa, clima: telaClima};
let telaAtual = "inicio";
function mostrar(nome) {
  telaAtual = nome;
  document.querySelectorAll(".tela").forEach(t => t.classList.toggle("ativa", t.id === `t-${nome}`));
  document.querySelectorAll(".abas button").forEach(b => b.classList.toggle("ativa", b.dataset.tela === nome));
  try { TELAS[nome](); } catch (e) { console.error(e); $(`#t-${nome}`).innerHTML = `<div class="vazio">Erro ao desenhar: ${e.message}</div>`; }
  window.scrollTo({top: 0});
  if (location.hash.slice(1) !== nome) history.replaceState(null, "", `#${nome}`);
}

// ------------------------------------------------------------------ início
async function iniciar(forcar = false) {
  const btn = $("#btnAtualizar");
  if (!CFG.SUPABASE_URL || CFG.SUPABASE_URL.includes("SEU_PROJECT")) {
    $("#t-inicio").innerHTML = `<div class="vazio"><h2>Configure o app</h2>Edite <b>config.js</b> com a URL e a
      chave <i>anon</i> do seu projeto Supabase e rode <b>sql/mobile_api.sql</b>.</div>`;
    $("#ate").textContent = "não configurado";
    return;
  }
  btn.classList.add("girando");
  if (!Object.keys(D).length) $("#t-inicio").innerHTML = `<div class="kpis">${'<div class="esqueleto"></div>'.repeat(4)}</div>`;
  try {
    const dados = await carregar(forcar);
    D = dados.d;
    num(D.app_export_mensal, "ano", "mes", "fob_usd", "kg", "fob_eua", "kg_eua");
    num(D.app_export_uf_12m, "fob_usd", "kg");
    num(D.app_destinos_12m, "fob_usd");
    num(D.app_producao_uf, "ano", "qtd_t", "area_colhida_ha", "rendimento_kg_ha", "valor_mil_reais");
    num(D.app_mundo, "ano", "valor");
    num(D.app_mundo_total, "ano", "valor");
    num(D.app_clima_anual, "ano", "precip_mm", "temp_max_c");
    num(D.app_tarifa, "aliquota_caju_pct", "aliquota_geral_brasil_pct");
    const ex = D.app_export_mensal.reduce((m, r) => (r.ano * 12 + r.mes > m.ano * 12 + m.mes ? r : m), {ano: 0, mes: 0});
    $("#ate").textContent = ex.ano ? `dados até ${MESES[ex.mes - 1]}/${ex.ano}` : "sem dados";
    mostrar(telaAtual);
  } catch (e) {
    $("#t-inicio").innerHTML = `<div class="vazio"><h2>Não deu para carregar</h2>${e.message}<br><br>
      Confira o <b>config.js</b> e se o <b>sql/mobile_api.sql</b> foi executado no Supabase.</div>`;
  } finally { btn.classList.remove("girando"); }
}

document.querySelectorAll(".abas button").forEach(b => b.onclick = () => mostrar(b.dataset.tela));
$("#btnAtualizar").onclick = () => iniciar(true);
window.addEventListener("hashchange", () => { const t = location.hash.slice(1); if (t in TELAS && t !== telaAtual && Object.keys(D).length) mostrar(t); });
telaAtual = location.hash.slice(1) in TELAS ? location.hash.slice(1) : "inicio";

// instalação (Android/desktop) e dica no iPhone
let pedidoInstalar = null;
window.addEventListener("beforeinstallprompt", (e) => { e.preventDefault(); pedidoInstalar = e; $("#btnInstalar").hidden = false; });
$("#btnInstalar").onclick = async () => { if (!pedidoInstalar) return; pedidoInstalar.prompt(); await pedidoInstalar.userChoice; $("#btnInstalar").hidden = true; };
const ios = /iphone|ipad|ipod/i.test(navigator.userAgent), instalado = matchMedia("(display-mode: standalone)").matches || navigator.standalone;
if (ios && !instalado && !localStorage.getItem("caju-dica-ios")) { $("#dicaIos").hidden = false; localStorage.setItem("caju-dica-ios", "1"); }

if ("serviceWorker" in navigator) navigator.serviceWorker.register("sw.js").catch(() => {});
window.addEventListener("load", () => iniciar());
