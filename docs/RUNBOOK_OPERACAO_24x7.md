# Discover Brazil 2.0 — Runbook Operacional 24/7

Este documento descreve como o **Discover Brazil** (`https://www.discoverbrazil.news/`, repositório `migueldorosario1/discoverbrazil-v4`) opera de forma **100% independente** de sessões de IA (Antigravity / ZCode), com custo de infraestrutura mínimo e deploy automático na Vercel.

---

## 1. Arquitetura em Produção

- **Frontend + PWA:** Astro 6 (estático ultrarrápido na Vercel) · Bilíngue `PT-BR` + `EN` (`BaseHead.astro`).
- **Barra de Rede:** `src/components/CafezinhoGroupBar.astro` v2.1 (**intocável**; checada automaticamente antes de qualquer commit no cron).
- **Rotas principais:**
  - `/` — Capa editorial bilíngue + mapa interativo compacto + atalhos de ferramentas + reportagens recentes.
  - `/map` — Mapa Interativo do Brasil (MapLibre GL JS + OpenFreeMap Liberty + fallback CARTO Voyager, custo zero).
  - `/bars` e `/bars/[id]` — Mapa Nacional de Bares e Botecos (**352 bares**: 299 OpenStreetMap + 53 bares emblemáticos históricos, culturais e políticos em 10 capitais), Avaliação Dupla (Nota Editorial Discover Brazil × Google Places) e **Minha Caderneta de Favoritos** (`localStorage`).
  - `/safety` — Índice de Segurança Prático (10 capitais, 34 bairros, semáforo Dia × Noite, DEAT/DELTUR, telefones 190/192/193/180/100).
  - `/toolkit` — Guia de Sobrevivência (PIX/Wise, eSIM, Uber/99, tomadas, etiqueta, SUS), **Tradutor de 36 Gírias Regionais**, Clima ao Vivo (Open-Meteo) e Calendário Cultural.
  - `/notebook` — Caderno Vivo com crônicas bilíngues (anedotas urbanas, rotas de música ao vivo e praias reais).
  - `/community` — Comunidade & Fórum Moderado (12 salas por cidade, mural *Combine um Bar* ligado aos 53 bares curados, escudo anti-golpes e schema SQL pronto para Supabase).
  - `/offline`, `/manifest.webmanifest`, `/sw.js` — PWA instalável com modo offline e telefones de emergência.

---

## 2. Automação 24/7 (Zero Dependência de IA)

O wrapper `scripts/run_discoverbrazil_cron.sh` orquestra todas as rotinas com `flock` (evita concorrência) e **demand gate** (só executa `npm run build` + `git push` se houver conteúdo ou dado realmente novo):

1. **Espelho Leve Turismo & Entretenimento (`scripts/sync_cafezinho_turismo.py`):**
   - Consome apenas `HTTP GET` público da REST API (`ocafezinho.com/wp-json/wp/v2/posts?categories=18896,79,78,663&_embed=1`, custo **US$ 0,00**, zero escrita no WordPress).
   - Aplica filtro temático estrito (exclui política partidária e entretenimento estrangeiro puro), baixa capas em `public/hero/`, sanitiza HTML, registra estado em `src/data/espelho_state.json` e credita com link canônico `https://www.ocafezinho.com/...`.
2. **Coleta OpenStreetMap (`scripts/sync_osm_bars.py`, semanal):**
   - Atualiza `public/data/osm_bars_brazil.json` via Overpass API em modo **merge aditivo seguro** (nunca apaga bares já salvos em caso de timeout).
3. **Sincronização Google Places API (`scripts/sync_google_places.py`, opcional):**
   - Atualiza `google_places` em `src/data/curated_bars.json` respeitando cache de 30 dias, FieldMask mínimo e teto `--max-calls`.
4. **Moderador da Comunidade (`scripts/moderate_community_queue.py`, opcional):**
   - Processa a fila `status=pending` do Supabase (Camada 1 determinística anti-links/anti-spam/anti-telefone).

### Exemplo de Crontab 24/7 (Linux / Servidor)

```cron
# A cada 6 horas: Espelho Leve (US$ 0,00) + Moderação (se Supabase ativo) + Build/Push só se houver novidade
15 */6 * * * bash /home/miguel/discoverbrazil-v4/scripts/run_discoverbrazil_cron.sh

# Domingo às 03:40: Enriquecimento semanal de bares OpenStreetMap + Google Places (se chave ativa)
40 3 * * 0 bash /home/miguel/discoverbrazil-v4/scripts/run_discoverbrazil_cron.sh --with-osm --with-places
```

### Validação Manual (Dry-Run Seguro)

```bash
cd /home/miguel/discoverbrazil-v4
bash scripts/run_discoverbrazil_cron.sh --dry-run --with-osm --with-places
```

---

## 3. Como Ativar os 2 Recursos Opcionais (Plug-and-Play)

### A. Google Places API (Notas 1–5★ ao vivo nos 53 bares)
1. Gere uma chave na Google Cloud Console restrita à **Places API (New)** com alerta de orçamento mensal.
2. Salve `GOOGLE_PLACES_API_KEY=...` em `~/cofre_intake/cofre_intake.env`.
3. Rode um teste seguro: `python3 scripts/sync_google_places.py --dry-run` e depois `python3 scripts/sync_google_places.py --max-calls 60`.

### B. Comunidade Multi-Dispositivo (Supabase + PostGIS + RLS)
1. Crie um projeto gratuito no Supabase e execute `supabase/schema_community.sql` no SQL Editor.
2. Cadastre na Vercel as variáveis de ambiente:
   - `PUBLIC_SUPABASE_URL`
   - `PUBLIC_SUPABASE_ANON_KEY`
3. Para ativar a moderação automática em cron, adicione `SUPABASE_URL` e `SUPABASE_SERVICE_ROLE_KEY` em `~/cofre_intake/cofre_intake.env`.
4. A página `/community` detecta automaticamente as variáveis e muda de *Modo Curado + Caderno Local* para *Comunidade Ao Vivo* sem precisar alterar código.
