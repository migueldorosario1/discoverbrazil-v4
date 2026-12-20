#!/usr/bin/env python3
"""
sync_google_places.py — Sincronizador oficial Google Places API (New) para o Discover Brazil.
- Busca place_id, nota (rating), contagem de avaliações (userRatingCount),
  link oficial Google Maps (googleMapsUri), site do bar (websiteUri) e horários.
- Cache inteligente de 30 dias por bar + teto diário (--max-calls) para operar
  dentro do crédito gratuito mensal da Google Maps Platform.
- 100% independente de Antigravity/ZCode; roda via cron na nuvem ou sob demanda.
"""
import argparse
import glob
import json
import os
import shutil
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone

PLACES_SEARCH_URL = "https://places.googleapis.com/v1/places:searchText"
FIELD_MASK = ",".join([
    "places.id",
    "places.displayName",
    "places.rating",
    "places.userRatingCount",
    "places.googleMapsUri",
    "places.websiteUri",
    "places.priceLevel",
    "places.regularOpeningHours.weekdayDescriptions",
])


def load_api_key():
    for env_name in ("GOOGLE_PLACES_API_KEY", "GOOGLE_MAPS_API_KEY"):
        val = os.environ.get(env_name, "").strip()
        if val:
            return val
    intake_files = sorted(glob.glob("/home/miguel/cofre_intake/*.env")) + [
        "/home/miguel/espaco_agentes/caio_discoverbrazil/.env",
    ]
    for path in intake_files:
        if not os.path.isfile(path):
            continue
        with open(path, encoding="utf-8", errors="ignore") as f:
            for line in f:
                line = line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                k, v = line.split("=", 1)
                if k.strip() in ("GOOGLE_PLACES_API_KEY", "GOOGLE_MAPS_API_KEY"):
                    cleaned = v.strip().strip('"').strip("'")
                    if cleaned:
                        return cleaned
    return ""


def is_cache_fresh(gp_obj, ttl_days):
    if not isinstance(gp_obj, dict):
        return False
    if gp_obj.get("status") != "ok" or not gp_obj.get("updated_utc"):
        return False
    try:
        dt = datetime.strptime(gp_obj["updated_utc"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
        return datetime.now(timezone.utc) - dt < timedelta(days=ttl_days)
    except Exception:
        return False


def query_google_places(api_key, bar):
    text_query = f"{bar['name']}, {bar.get('neighborhood', '')}, {bar['cityName']}, {bar['state']}, Brazil"
    payload = {
        "textQuery": text_query,
        "maxResultCount": 1,
        "languageCode": "pt-BR",
        "locationBias": {
            "circle": {
                "center": {"latitude": float(bar["lat"]), "longitude": float(bar["lng"])},
                "radius": 1500.0,
            }
        },
    }
    req = urllib.request.Request(
        PLACES_SEARCH_URL,
        data=json.dumps(payload).encode("utf-8"),
        method="POST",
        headers={
            "Content-Type": "application/json",
            "X-Goog-Api-Key": api_key,
            "X-Goog-FieldMask": FIELD_MASK,
        },
    )
    with urllib.request.urlopen(req, timeout=15) as resp:
        data = json.loads(resp.read().decode("utf-8"))
        places = data.get("places") or []
        return places[0] if places else None


def main():
    parser = argparse.ArgumentParser(description="Sincronizador Google Places API (New) do Discover Brazil")
    parser.add_argument(
        "--file",
        default="/home/miguel/discoverbrazil-v4/src/data/curated_bars.json",
        help="Caminho do curated_bars.json",
    )
    parser.add_argument("--city", default="", help="Filtrar por slug de cidade (ex.: rio-de-janeiro)")
    parser.add_argument("--ttl-days", type=int, default=30, help="Validade do cache em dias (padrão: 30)")
    parser.add_argument("--max-calls", type=int, default=25, help="Teto de chamadas por execução (segurança de cota)")
    parser.add_argument("--dry-run", action="store_true", help="Mostra o que seria sincronizado sem chamar a API")
    args = parser.parse_args()

    with open(args.file, encoding="utf-8") as f:
        data = json.load(f)

    bars = data.get("bars", [])
    candidates = []
    for bar in bars:
        if args.city and bar.get("city") != args.city:
            continue
        if not is_cache_fresh(bar.get("google_places"), args.ttl_days):
            candidates.append(bar)

    api_key = load_api_key()
    print(f"Total curados: {len(bars)} | Pendentes (cache > {args.ttl_days}d): {len(candidates)} | Teto: {args.max_calls}")

    if args.dry_run:
        print("[DRY-RUN] Chave configurada:", "SIM" if api_key else "NÃO (aguardando GOOGLE_PLACES_API_KEY em ~/cofre_intake/)")
        for b in candidates[: args.max_calls]:
            print(f"  - {b['id']} | {b['name']} ({b['cityName']}, {b['state']})")
        return 0

    if not api_key:
        print(
            "[AVISO] GOOGLE_PLACES_API_KEY não encontrada no ambiente nem em ~/cofre_intake/*.env. "
            "Nenhuma chamada feita; o site segue exibindo links diretos do Google Maps em modo fallback.",
            file=sys.stderr,
        )
        return 0

    now_str = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    updated = 0
    errors = 0

    for bar in candidates[: args.max_calls]:
        try:
            place = query_google_places(api_key, bar)
            if place:
                gp = {
                    "place_id": place.get("id"),
                    "rating": place.get("rating"),
                    "user_ratings_total": place.get("userRatingCount"),
                    "maps_url": place.get("googleMapsUri"),
                    "website_url": place.get("websiteUri"),
                    "price_level": place.get("priceLevel"),
                    "hours": (place.get("regularOpeningHours") or {}).get("weekdayDescriptions"),
                    "updated_utc": now_str,
                    "status": "ok",
                }
                bar["google_places"] = gp
                if place.get("websiteUri") and not bar.get("website"):
                    bar["website"] = place["websiteUri"]
                updated += 1
                print(f"[OK] {bar['name']}: ★ {gp['rating']} ({gp['user_ratings_total']} avaliações)", flush=True)
            else:
                bar["google_places"] = {
                    "place_id": None,
                    "rating": None,
                    "user_ratings_total": None,
                    "updated_utc": now_str,
                    "status": "not_found",
                }
                print(f"[MISS] {bar['name']}: sem correspondência exata", flush=True)
        except urllib.error.HTTPError as exc:
            errors += 1
            print(f"[ERR] {bar['name']}: HTTP {exc.code}", file=sys.stderr)
            if exc.code in (403, 429):
                print("[STOP] Cota/permissão atingida — encerrando lote com segurança.", file=sys.stderr)
                break
        except Exception as exc:
            errors += 1
            print(f"[ERR] {bar['name']}: {exc}", file=sys.stderr)
        time.sleep(0.25)

    if updated > 0:
        backup = f"{args.file}.bak_{datetime.now(timezone.utc).strftime('%Y%m%d_%H%M%S')}"
        shutil.copy2(args.file, backup)
        data["updated"] = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        with open(args.file, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        print(f"Salvo {args.file} ({updated} atualizados, {errors} erros; backup em {backup})")
    else:
        print(f"Sem alterações gravadas (updated={updated}, errors={errors}).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
