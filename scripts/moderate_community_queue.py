#!/usr/bin/env python3
"""
Moderador Autônomo (Camada 1 Determinística) da Comunidade Discover Brazil (/community).
Lê itens `status=pending` nas tabelas `forum_threads` e `forum_replies` do Supabase,
aplica filtro anti-spam/anti-golpes/anti-exposição de telefone e aprova ou rejeita automaticamente.

Requer em ambiente ou ~/cofre_intake/*.env:
  - SUPABASE_URL (ou PUBLIC_SUPABASE_URL)
  - SUPABASE_SERVICE_ROLE_KEY

Se as variáveis ainda não estiverem configuradas, encerra limpo (exit 0) sem erro.
"""

import argparse
import glob
import json
import os
import re
import sys
import urllib.error
import urllib.request

LINK_RE = re.compile(r"(https?://|www\.|t\.me/|wa\.me/|bit\.ly|tinyurl\.com)", re.I)
SPAM_RE = re.compile(
    r"\b(bitcoin|crypto|cripto|tigrinho|bet365|aposta|pix garantido|ganhe dinheiro|renda extra|cassino|forex|viagra)\b",
    re.I,
)
PHONE_RE = re.compile(r"\b\d{8,}\b")


def load_env_candidates():
    vals = dict(os.environ)
    for path in sorted(glob.glob(os.path.expanduser("~/cofre_intake/*.env"))):
        try:
            with open(path, encoding="utf-8") as f:
                for line in f:
                    line = line.strip()
                    if not line or line.startswith("#") or "=" not in line:
                        continue
                    k, v = line.split("=", 1)
                    k = k.strip()
                    v = v.strip().strip('"').strip("'")
                    vals.setdefault(k, v)
        except Exception:
            pass
    return vals


def evaluate_text(title, body, alias):
    joined = f"{alias or ''} {title or ''} {body or ''}"
    if LINK_RE.search(joined):
        return "rejected", "external_link_blocked"
    if SPAM_RE.search(joined):
        return "rejected", "spam_or_scam_keyword"
    digits_only = re.sub(r"[\s\-\(\)\+]", "", joined)
    if PHONE_RE.search(digits_only):
        return "rejected", "phone_or_personal_number_exposed"
    if len((body or "").strip()) < 10:
        return "rejected", "body_too_short"
    return "approved", "layer1_clean_pass"


def supabase_req(url, service_key, method="GET", payload=None):
    headers = {
        "apikey": service_key,
        "Authorization": f"Bearer {service_key}",
        "Content-Type": "application/json",
        "User-Agent": "DiscoverBrazilModerator/1.0",
    }
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    with urllib.request.urlopen(req, timeout=20) as resp:
        raw = resp.read().decode("utf-8").strip()
        return json.loads(raw) if raw else None


def moderate_table(base_url, service_key, table, dry_run=False):
    endpoint = f"{base_url}/rest/v1/{table}?status=eq.pending&order=created_at.asc&limit=50"
    rows = supabase_req(endpoint, service_key) or []
    stats = {"approved": 0, "rejected": 0}
    for row in rows:
        decision, reason = evaluate_text(row.get("title", ""), row.get("body", ""), row.get("author_alias", ""))
        stats[decision] += 1
        if dry_run:
            print(f"[DRY-RUN {table}] id={row.get('id')} -> {decision} ({reason})")
            continue
        patch_url = f"{base_url}/rest/v1/{table}?id=eq.{row['id']}"
        body = {"status": decision}
        if table == "forum_threads":
            body["moderation_note"] = reason
        supabase_req(patch_url, service_key, method="PATCH", payload=body)
        print(f"[{table}] id={row.get('id')} -> {decision} ({reason})")
    return stats


def main():
    parser = argparse.ArgumentParser(description="Moderador Camada 1 da Comunidade Discover Brazil")
    parser.add_argument("--dry-run", action="store_true", help="Apenas simula decisões sem alterar o banco")
    args = parser.parse_args()

    env = load_env_candidates()
    base_url = (env.get("SUPABASE_URL") or env.get("PUBLIC_SUPABASE_URL") or "").rstrip("/")
    service_key = env.get("SUPABASE_SERVICE_ROLE_KEY") or ""

    if not base_url or not service_key:
        print("MODERADOR_STANDBY: SUPABASE_URL ou SUPABASE_SERVICE_ROLE_KEY ausentes em ~/cofre_intake/*.env (nada a fazer).")
        return 0

    try:
        t_stats = moderate_table(base_url, service_key, "forum_threads", dry_run=args.dry_run)
        r_stats = moderate_table(base_url, service_key, "forum_replies", dry_run=args.dry_run)
        print(
            f"RESUMO MODERAÇÃO: threads(aprov={t_stats['approved']}, rej={t_stats['rejected']}) | "
            f"replies(aprov={r_stats['approved']}, rej={r_stats['rejected']})"
        )
        return 0
    except urllib.error.URLError as exc:
        print(f"[warn] falha de conexão com Supabase: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
