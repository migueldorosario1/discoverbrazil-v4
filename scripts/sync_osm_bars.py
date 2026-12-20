#!/usr/bin/env python3
"""
sync_osm_bars.py — Coletor OpenStreetMap (ODbL) via Overpass API (sequencial limpo)
para o Mapa Nacional de Bares e Botecos do Discover Brazil.
Roda de forma 100% independente (zero LLM / custo zero), em micro-bboxes boêmios
das 10 capitais brasileiras.
"""
import json
import os
import sys
import time
import urllib.parse
import urllib.request
from datetime import datetime, timezone

OVERPASS_URL = "https://maps.mail.ru/osm/tools/overpass/api/interpreter"

# Micro-bboxes (~3 km x 3 km) focados nos bairros boêmios principais de cada capital
CITIES = [
    ("rio-de-janeiro", "Rio de Janeiro", "RJ", [
        (-22.926, -43.195, -22.898, -43.170),  # Lapa, Santa Teresa, Centro
        (-22.986, -43.208, -22.958, -43.176),  # Copacabana, Ipanema, Botafogo
    ]),
    ("sao-paulo", "São Paulo", "SP", [
        (-23.564, -46.658, -23.538, -46.632),  # Bixiga, Centro, Santa Cecília, República
        (-23.568, -46.698, -23.546, -46.674),  # Pinheiros, Vila Madalena
    ]),
    ("salvador", "Salvador", "BA", [
        (-12.988, -38.522, -12.962, -38.498),  # Pelourinho, Santo Antônio, Barris
        (-13.018, -38.504, -12.996, -38.480),  # Rio Vermelho, Barra
    ]),
    ("recife-olinda", "Recife & Olinda", "PE", [
        (-8.068, -34.894, -8.044, -34.868),    # Recife Antigo, Boa Vista, Santo Amaro
        (-8.024, -34.860, -8.006, -34.844),    # Olinda Cidade Alta
    ]),
    ("belo-horizonte", "Belo Horizonte", "MG", [
        (-19.938, -43.948, -19.910, -43.912),  # Centro, Savassi, Santa Tereza
    ]),
    ("belem", "Belém", "PA", [
        (-1.466, -48.506, -1.442, -48.480),    # Cidade Velha, Campina, Nazaré, Reduto
    ]),
    ("porto-alegre", "Porto Alegre", "RS", [
        (-30.046, -51.232, -30.024, -51.204),  # Cidade Baixa, Bom Fim, Centro
    ]),
    ("curitiba", "Curitiba", "PR", [
        (-25.442, -49.286, -25.418, -49.260),  # Largo da Ordem, Centro, Batel
    ]),
    ("florianopolis", "Florianópolis", "SC", [
        (-27.606, -48.558, -27.584, -48.536),  # Centro Leste, Centro
    ]),
    ("manaus", "Manaus", "AM", [
        (-3.138, -60.034, -3.112, -60.010),    # Centro, Largo São Sebastião, Praça 14
    ]),
]


def query_bbox(bbox, limit=80):
    s, w, n, e = bbox
    q = f'[out:json][timeout:22];node["amenity"="bar"]["name"]({s},{w},{n},{e});out {limit};'
    body = urllib.parse.urlencode({"data": q}).encode("utf-8")
    for attempt in range(2):
        req = urllib.request.Request(
            OVERPASS_URL,
            data=body,
            headers={"User-Agent": "DiscoverBrazilBot/1.0 (https://www.discoverbrazil.news)"},
        )
        try:
            with urllib.request.urlopen(req, timeout=28) as resp:
                txt = resp.read().decode("utf-8", errors="ignore")
                if resp.status == 200 and txt.lstrip().startswith("{"):
                    return json.loads(txt).get("elements", [])
        except Exception as exc:
            print(f"[warn] attempt {attempt+1} {bbox}: {exc}", file=sys.stderr)
            time.sleep(1.5)
    return []


def normalize(slug, city_name, state, elements, seen):
    items = []
    for el in elements:
        tags = el.get("tags") or {}
        name = (tags.get("name") or "").strip()
        if not name or len(name) < 2 or name.lower() in ("bar", "boteco", "pub"):
            continue
        lat, lng = el.get("lat"), el.get("lon")
        if lat is None or lng is None:
            continue
        key = (name.lower(), round(float(lat), 4), round(float(lng), 4))
        if key in seen:
            continue
        seen.add(key)

        street = (tags.get("addr:street") or "").strip()
        hnum = (tags.get("addr:housenumber") or "").strip()
        address = f"{street}, {hnum}" if street and hnum else street
        suburb = (tags.get("addr:suburb") or tags.get("addr:neighbourhood") or "").strip()
        website = (tags.get("website") or tags.get("contact:website") or tags.get("contact:instagram") or "").strip()
        if website and not website.startswith("http"):
            website = f"https://www.instagram.com/{website.lstrip('@')}/" if website.startswith("@") else f"https://{website}"

        item = {
            "id": f"osm-n{el.get('id')}",
            "name": name,
            "city": slug,
            "cityName": city_name,
            "state": state,
            "amenity": tags.get("amenity", "bar"),
            "lat": round(float(lat), 5),
            "lng": round(float(lng), 5),
        }
        if suburb:
            item["neighborhood"] = suburb
        if address:
            item["address"] = address
        if tags.get("opening_hours"):
            item["hours"] = tags["opening_hours"]
        if website:
            item["website"] = website
        items.append(item)
    return items


def main():
    out_path = sys.argv[1] if len(sys.argv) > 1 else "/home/miguel/discoverbrazil-v4/public/data/osm_bars_brazil.json"
    only_cities = set(sys.argv[2:]) if len(sys.argv) > 2 else None

    existing_by_city = {}
    if os.path.exists(out_path):
        try:
            prev = json.load(open(out_path, encoding="utf-8"))
            for b in prev.get("bars", []):
                existing_by_city.setdefault(b["city"], []).append(b)
        except Exception:
            pass

    all_bars = []
    counts = {}

    for idx, (slug, city_name, state, bboxes) in enumerate(CITIES):
        prev_list = existing_by_city.get(slug, [])
        if only_cities and slug not in only_cities:
            counts[slug] = len(prev_list)
            all_bars.extend(prev_list)
            continue

        seen = set()
        city_bars = []
        for b in prev_list:
            key = (b["name"].lower(), round(float(b["lat"]), 4), round(float(b["lng"]), 4))
            seen.add(key)
            city_bars.append(b)

        added = 0
        for bbox in bboxes:
            els = query_bbox(bbox, limit=80)
            new_items = normalize(slug, city_name, state, els, seen)
            city_bars.extend(new_items)
            added += len(new_items)
            time.sleep(0.5)
        counts[slug] = len(city_bars)
        all_bars.extend(city_bars)
        print(f"[{idx+1}/{len(CITIES)}] {city_name} ({state}): {len(city_bars)} bares OSM (+{added} novos)", flush=True)

    payload = {
        "schema_version": "v1",
        "source": "OpenStreetMap contributors (ODbL) via Overpass API",
        "updated_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "total": len(all_bars),
        "counts_by_city": counts,
        "bars": all_bars,
    }
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, separators=(",", ":"))
    print(f"OK: {len(all_bars)} bares salvos em {out_path} ({os.path.getsize(out_path)//1024} KB)")


if __name__ == "__main__":
    main()
