#!/usr/bin/env bash
# =============================================================================
# Discover Brazil 2.0 — Orquestrador Autônomo 24/7 (Zero dependência AGY/ZCode)
# Repositório exclusivo: migueldorosario1/discoverbrazil-v4
# Cláusula §150: ZERO toque em código/servidor d'O Cafezinho ou outros portais.
# Uso:
#   bash scripts/run_discoverbrazil_cron.sh [--dry-run] [--with-osm] [--with-places]
# =============================================================================
set -euo pipefail

REPO_DIR="${DISCOVERBRAZIL_REPO:-/home/miguel/discoverbrazil-v4}"
NODE22_BIN="${NODE22_BIN:-/home/miguel/.local/node22/bin}"
LOG_DIR="${DISCOVERBRAZIL_LOG_DIR:-/tmp/discoverbrazil_logs}"
LOCK_FILE="/tmp/discoverbrazil_cron.lock"

DRY_RUN=0
WITH_OSM=0
WITH_PLACES=0

for arg in "$@"; do
  case "$arg" in
    --dry-run) DRY_RUN=1 ;;
    --with-osm) WITH_OSM=1 ;;
    --with-places) WITH_PLACES=1 ;;
    *) echo "[erro] flag desconhecida: $arg" >&2; exit 2 ;;
  esac
done

mkdir -p "$LOG_DIR"
LOG_FILE="$LOG_DIR/cron_24x7.log"

log() {
  printf '[%s] %s\n' "$(date '+%Y-%m-%d %H:%M:%S %Z')" "$*" | tee -a "$LOG_FILE"
}

# Trava exclusiva contra sobreposição
exec 9>"$LOCK_FILE"
if ! flock -n 9; then
  log "SKIP: outra execução já detém $LOCK_FILE"
  exit 0
fi

cd "$REPO_DIR"
log "=== INÍCIO CICLO 24/7 (dry_run=$DRY_RUN osm=$WITH_OSM places=$WITH_PLACES) ==="

# 1. Sincronizar repo apenas se não for dry-run e árvore estiver limpa
if [[ "$DRY_RUN" -eq 0 ]]; then
  if [[ -z "$(git status --porcelain)" ]]; then
    git pull --ff-only origin main >>"$LOG_FILE" 2>&1 || log "WARN: git pull falhou, seguindo com HEAD local"
  else
    log "WARN: árvore Git já tinha mudanças locais antes do ciclo"
  fi
fi

# 2. Espelho Leve de Turismo & Entretenimento (100% HTTP GET público, US$ 0,00)
MIRROR_ARGS=(--max-posts 3)
if [[ "$DRY_RUN" -eq 1 ]]; then
  MIRROR_ARGS+=(--dry-run)
fi
log "Rodando sync_cafezinho_turismo.py ${MIRROR_ARGS[*]}"
python3 scripts/sync_cafezinho_turismo.py "${MIRROR_ARGS[@]}" 2>&1 | tee -a "$LOG_FILE"

# 3. Enriquecimento semanal de bares OpenStreetMap (opcional ou domingo às 03h)
if [[ "$WITH_OSM" -eq 1 ]]; then
  if [[ "$DRY_RUN" -eq 1 ]]; then
    log "[DRY-RUN] pularia execução pesada de sync_osm_bars.py (validando apenas sintaxe)"
    python3 -m py_compile scripts/sync_osm_bars.py
  else
    log "Rodando sync_osm_bars.py (merge aditivo seguro)"
    python3 scripts/sync_osm_bars.py 2>&1 | tee -a "$LOG_FILE" || log "WARN: sync_osm_bars.py retornou erro"
  fi
fi

# 4. Sincronização Google Places API (opcional, somente se GOOGLE_PLACES_API_KEY estiver configurada)
if [[ "$WITH_PLACES" -eq 1 ]]; then
  PLACES_ARGS=(--max-calls 15)
  [[ "$DRY_RUN" -eq 1 ]] && PLACES_ARGS+=(--dry-run)
  log "Rodando sync_google_places.py ${PLACES_ARGS[*]}"
  python3 scripts/sync_google_places.py "${PLACES_ARGS[@]}" 2>&1 | tee -a "$LOG_FILE" || log "WARN: sync_google_places.py indisponível/sem chave"
fi

# 5. Moderação da fila Supabase da Comunidade (se SUPABASE_URL + SERVICE_ROLE existirem)
if [[ -f scripts/moderate_community_queue.py ]]; then
  MOD_ARGS=()
  [[ "$DRY_RUN" -eq 1 ]] && MOD_ARGS+=(--dry-run)
  python3 scripts/moderate_community_queue.py "${MOD_ARGS[@]}" 2>&1 | tee -a "$LOG_FILE" || true
fi

if [[ "$DRY_RUN" -eq 1 ]]; then
  log "=== FIM DRY-RUN (nenhuma escrita ou push realizado) ==="
  exit 0
fi

# 6. Demand gate de build/deploy: só compila e publica se houver conteúdo/dado real alterado (não apenas timestamp)
CHANGED="$(git status --porcelain src/content/blog/ src/data/curated_bars.json public/hero/ public/data/osm_bars_brazil.json)"
if [[ -z "$CHANGED" ]]; then
  log "DEMAND GATE: nenhuma novidade de conteúdo/dados para publicar. Encerrando com custo zero."
  exit 0
fi

# 7. Guardrail pétreo: CafezinhoGroupBar.astro v2.1 intocável
if ! git diff --exit-code src/components/CafezinhoGroupBar.astro >/dev/null 2>&1; then
  log "ABORT: CafezinhoGroupBar.astro foi alterada indevidamente!"
  exit 1
fi

# 8. Build obrigatório com Node 22 + verificação anti-vazamento
log "Novidades detectadas — iniciando build Astro (Node 22)"
PATH="$NODE22_BIN:$PATH" npm run build >>"$LOG_FILE" 2>&1

if grep -rnE "Your name here|Lakes Region|controle\.ocafezinho\.com|ai-viewports" dist/ >/dev/null 2>&1; then
  log "ABORT: verificação anti-vazamento falhou em dist/!"
  exit 1
fi

# 9. Commit e push (dispara auto-deploy Vercel)
git add src/content/blog/ src/data/espelho_state.json src/data/curated_bars.json public/hero/ public/data/osm_bars_brazil.json 2>/dev/null || true
if [[ -n "$(git diff --cached --name-only)" ]]; then
  git commit -m "chore(cron): automated content & data sync ($(date '+%Y-%m-%d %H:%M'))" >>"$LOG_FILE" 2>&1
  git push origin main >>"$LOG_FILE" 2>&1
  log "PUBLICADO COM SUCESSO: $(git rev-parse --short HEAD)"
else
  log "Nenhuma mudança staged após verificação."
fi
log "=== FIM CICLO 24/7 ==="
