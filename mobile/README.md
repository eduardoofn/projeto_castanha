# 📱 Caju Analytics — app mobile (PWA)

App instalável no celular (Android e iPhone), sem loja. Lê o mesmo Supabase do dashboard,
**somente leitura**, e funciona offline com os últimos dados baixados.

## Telas
Início (KPIs, exportações, preço, destinos) · Brasil (mapa em grade das UFs, toque para detalhar) ·
Mundo (ranking e evolução) · Tarifaço (vendas aos EUA com meses tarifados em destaque) · Clima (chuva anual).

## Como publicar (10 min)
1. **Supabase → SQL Editor:** rode `sql/mobile_api.sql` (cria as views `app_*` e libera só leitura).
2. **Supabase → Project Settings → API:** copie a *Project URL* e a chave **anon public** para `mobile/config.js`.
   A chave anon é pública por natureza; ela só enxerga o que o SQL liberou. Nunca use a `service_role`.
3. **GitHub:** faça push. Em *Settings → Pages → Source*, escolha **GitHub Actions**. O workflow
   `.github/workflows/pwa.yml` publica a pasta `mobile/` em `https://SEU_USUARIO.github.io/SEU_REPO/`.
   (Alternativa: arraste a pasta `mobile/` em app.netlify.com/drop.)

## Como instalar no celular
- **Android (Chrome):** abra o link → botão **Instalar** no topo do app (ou menu ⋮ → *Instalar app*).
- **iPhone (Safari):** abra o link → **Compartilhar** → **Adicionar à Tela de Início**.

## Testar no computador
```bash
cd mobile && python -m http.server 8080   # abra http://localhost:8080
```

## Atualizar o app depois de mudar arquivos
Troque a versão em `sw.js` (`caju-shell-v2` → `v3`) para os celulares baixarem a nova versão.

## Quer na Play Store?
Dá para empacotar este PWA como app Android (Trusted Web Activity) com o
[Bubblewrap](https://github.com/GoogleChromeLabs/bubblewrap) ou o [PWABuilder](https://www.pwabuilder.com/),
sem reescrever nada.
