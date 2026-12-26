#!/usr/bin/env python3
"""
sync_cafezinho_turismo.py — Espelho Leve Turismo & Entretenimento (O Cafezinho -> Discover Brazil).
- 100% leitura HTTP GET pública na REST API do WordPress (US$ 0,00; zero toque no WP §150).
- Categorias monitoradas: 18896 (Turismo), 79 (Cultura), 78 (Cinema), 663 (Música).
- Filtro editorial estrito: apenas turismo, viagens, cultura, música, cinema e eventos do Brasil;
  descarta política partidária pura e Hollywood sem vínculo brasileiro.
- Demand gate local em src/data/espelho_state.json (se não há post novo aprovado, sai com 0).
- 100% independente de Antigravity/ZCode; roda via cron ou sob demanda.
"""
import argparse
import html
import json
import os
import re
import sys
import unicodedata
import urllib.request
from datetime import datetime, timezone

WP_FEED_URL = (
    "https://www.ocafezinho.com/wp-json/wp/v2/posts"
    "?categories=18896,79,78,663&_embed=1&per_page=15"
)

POLITICS_BLOCK_RE = re.compile(
    r"\b(PL\b|projeto de lei|senador|deputad[oa]|congresso|câmara dos deputados|"
    r"stf|supremo|lula|bolsonaro|cleitinho|tarcísio|trump|biden|posse|eleiç[ãõ]|"
    r"partido|ministro|veto|caneta de|impeachment|cpi|tse|governador|prefeito|guerra|otan)\b",
    re.I,
)

HOLLYWOOD_ONLY_RE = re.compile(
    r"\b(duna|vingadores|avengers|doutor destino|marvel|star wars|silo\b|justwatch|"
    r"box office|bilheteria mundial|netflix global|oscar de hollywood)\b",
    re.I,
)

BRAZIL_ANCHOR_RE = re.compile(
    r"\b(brasil|brasileir[oa]s?|carnaval|blocos|balneário camboriú|"
    r"rio de janeiro|carioca|são paulo|paulist[ao]|salvador|bahia|baian[oa]|recife|olinda|marco zero|"
    r"pernambuc|belém|pará|paraense|amazôn|raoni|belo horizonte|\bbh\b|minas gerais|mineir[oa]|"
    r"florianópolis|santa catarina|procon-sc|curitiba|paraná|porto alegre|rio grande do sul|gaúch[oa]|"
    r"manaus|fortaleza|ceará|cearense|paraty|ouro preto|fóz do iguaçu|iguaçu|pantanal|lençóis maranhenses|"
    r"nordeste|nordestin[oa]|sudeste|centro-oeste|maranhão|alagoas|maceió|natal|joão pessoa|aracaju|"
    r"samba|choro|forró|frevo|carimbó|bossa nova|mpb|tropicália|mutantes|racionais|boteco|"
    r"cinema brasileiro|filme brasileiro|feito pipa|flamengo|maracanã|marta|padilha|"
    r"baile do menino deus|círio de nazaré|parintins|cultura brasileira)\b",
    re.I,
)


def slugify(text):
    norm = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode("ascii")
    norm = re.sub(r"[^a-zA-Z0-9]+", "-", norm.lower()).strip("-")
    return norm[:64].strip("-") or "post"


def strip_html(raw):
    text = re.sub(r"<script[^>]*>.*?</script>", "", raw or "", flags=re.S | re.I)
    text = re.sub(r"<style[^>]*>.*?</style>", "", text, flags=re.S | re.I)
    text = re.sub(r"<[^>]+>", " ", text)
    text = html.unescape(text)
    return re.sub(r"\s+", " ", text).strip()


def clean_wp_content(raw_html):
    body = raw_html or ""
    body = re.sub(r"https?://controle\.ocafezinho\.com", "https://www.ocafezinho.com", body)
    body = re.sub(r"<script[^>]*>.*?</script>", "", body, flags=re.S | re.I)
    body = re.sub(r"<style[^>]*>.*?</style>", "", body, flags=re.S | re.I)
    # Remove divs vazias de insercao de anuncios do WordPress (Ad Inserter) e marcadores internos
    body = re.sub(r"<div[^>]*class=['\"][^'\"]*ai-viewports[^'\"]*['\"][^>]*>.*?</div>", "", body, flags=re.S | re.I)
    body = re.sub(r"<!--\s*CONTENT END \d+\s*-->", "", body, flags=re.I)
    body = re.sub(r"\n{3,}", "\n\n", body)
    body = body.strip()
    return body


def classify_post(title, excerpt_txt, categories):
    if POLITICS_BLOCK_RE.search(title):
        return False, "politica_partidaria_no_titulo"
    if HOLLYWOOD_ONLY_RE.search(title) and not re.search(r"\b(turismo|carnaval|show|balneário|rio|salvador|bh|recife|belém)\b", title, re.I):
        return False, "entretenimento_estrangeiro_sem_turismo_br"
    if BRAZIL_ANCHOR_RE.search(title):
        return True, "cat_turismo_brasil" if 18896 in categories else "cultura_turismo_brasil"
    if BRAZIL_ANCHOR_RE.search(excerpt_txt) and not POLITICS_BLOCK_RE.search(excerpt_txt):
        return True, "cat_turismo_brasil_resumo" if 18896 in categories else "cultura_brasil_resumo"
    if 18896 in categories:
        return False, "turismo_estrangeiro_fora_do_brasil"
    return False, "fora_do_recorte_tematico_brasil"


def download_hero(img_url, wp_id, public_hero_dir):
    if not img_url:
        return None
    img_url = img_url.replace("controle.ocafezinho.com", "www.ocafezinho.com")
    ext = ".jpg"
    lower = img_url.lower().split("?")[0]
    for cand in (".webp", ".png", ".jpeg", ".jpg"):
        if lower.endswith(cand):
            ext = ".jpg" if cand == ".jpeg" else cand
            break
    filename = f"cafezinho-{wp_id}{ext}"
    dest = os.path.join(public_hero_dir, filename)
    req = urllib.request.Request(img_url, headers={"User-Agent": "DiscoverBrazilMirror/1.0"})
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            ctype = (resp.headers.get("Content-Type") or "").lower()
            if resp.status != 200 or not ctype.startswith("image/"):
                return None
            data = resp.read()
            if len(data) < 4096:
                return None
            os.makedirs(public_hero_dir, exist_ok=True)
            with open(dest, "wb") as f:
                f.write(data)
            return f"/hero/{filename}"
    except Exception as exc:
        print(f"[warn] imagem wp_id={wp_id}: {exc}", file=sys.stderr)
        return None


def yaml_escape(val):
    return json.dumps(str(val or "").strip(), ensure_ascii=False)


def main():
    parser = argparse.ArgumentParser(description="Espelho Leve Turismo & Entretenimento Cafezinho -> Discover Brazil")
    parser.add_argument("--repo", default="/home/miguel/discoverbrazil-v4", help="Raiz do discoverbrazil-v4")
    parser.add_argument("--max-posts", type=int, default=4, help="Máximo de posts novos por rodada")
    parser.add_argument("--dry-run", action="store_true", help="Apenas testa filtro sem gravar")
    args = parser.parse_args()

    state_path = os.path.join(args.repo, "src", "data", "espelho_state.json")
    blog_dir = os.path.join(args.repo, "src", "content", "blog")
    hero_dir = os.path.join(args.repo, "public", "hero")

    state = {"schema_version": "v1", "last_run_utc": None, "seen_ids": {}, "published_ids": []}
    if os.path.isfile(state_path):
        try:
            state = json.load(open(state_path, encoding="utf-8"))
        except Exception:
            pass

    req = urllib.request.Request(WP_FEED_URL, headers={"User-Agent": "DiscoverBrazilMirror/1.0"})
    with urllib.request.urlopen(req, timeout=20) as resp:
        posts = json.loads(resp.read().decode("utf-8"))

    seen_ids = state.setdefault("seen_ids", {})
    published_ids = state.setdefault("published_ids", [])
    seen_topic_tokens = set()

    created = []
    skipped = []

    for p in posts:
        wp_id = int(p["id"])
        wp_key = str(wp_id)
        if wp_key in seen_ids:
            continue

        title = html.unescape(p["title"]["rendered"]).strip()
        excerpt_txt = strip_html(p.get("excerpt", {}).get("rendered", ""))
        if not excerpt_txt:
            excerpt_txt = strip_html(p.get("content", {}).get("rendered", ""))[:220]
        description = excerpt_txt[:220].rstrip(" ,;:") + ("..." if len(excerpt_txt) > 220 else "")
        cats = p.get("categories") or []
        pub_date = (p.get("date") or datetime.now(timezone.utc).strftime("%Y-%m-%d"))[:10]
        link = (p.get("link") or "").replace("controle.ocafezinho.com", "www.ocafezinho.com")

        ok, reason = classify_post(title, excerpt_txt, cats)
        if not ok:
            skipped.append((wp_id, reason, title))
            if not args.dry_run:
                seen_ids[wp_key] = {"status": "rejected", "reason": reason, "title": title, "date": pub_date}
            continue

        # Evita espelhar duas matérias sobre o mesmo evento no mesmo lote (ex. Shakira Balneário)
        sig_words = [w for w in re.findall(r"[a-zA-ZÀ-ÿ]{5,}", title.lower()) if w not in ("brasil", "sobre", "entre", "depois", "antes", "ainda", "agora")]
        topic_key = tuple(sorted(set(sig_words))[:3])
        if any(len(set(sig_words) & set(prev)) >= 2 for prev in seen_topic_tokens):
            skipped.append((wp_id, "duplicata_assunto_no_lote", title))
            if not args.dry_run:
                seen_ids[wp_key] = {"status": "rejected", "reason": "duplicata_assunto_no_lote", "title": title, "date": pub_date}
            continue

        if len(created) >= args.max_posts:
            continue

        fm_list = (p.get("_embedded") or {}).get("wp:featuredmedia") or []
        fm = fm_list[0] if fm_list else {}
        img_url = fm.get("source_url", "")
        img_alt = strip_html(fm.get("alt_text") or title)[:160]
        img_caption = strip_html((fm.get("caption") or {}).get("rendered", ""))[:180]

        if args.dry_run:
            print(f"[DRY-RUN APROVADO] #{wp_id} ({reason}) | {pub_date} | {title}")
            seen_topic_tokens.add(topic_key)
            created.append(wp_id)
            continue

        hero_local = download_hero(img_url, wp_id, hero_dir)
        if not hero_local:
            skipped.append((wp_id, "sem_imagem_valida", title))
            seen_ids[wp_key] = {"status": "rejected", "reason": "sem_imagem_valida", "title": title, "date": pub_date}
            continue

        seen_topic_tokens.add(topic_key)
        slug = f"{pub_date.replace('-', '')}-{slugify(title)}"
        md_path = os.path.join(blog_dir, f"{slug}.md")
        body_html = clean_wp_content(p.get("content", {}).get("rendered", ""))

        tags = ["brazil", "culture"]
        if 18896 in cats or re.search(r"turismo|carnaval|praia|viagem|balneário", title, re.I):
            tags.append("brazil-tourism")
        if 663 in cats or re.search(r"música|show|samba|racionais|carnaval", title, re.I):
            tags.append("music")
        if 78 in cats or re.search(r"filme|documentário|trailer|cinema|festival", title, re.I):
            tags.append("cinema")

        frontmatter = "\n".join([
            "---",
            f"title: {yaml_escape(title)}",
            f"description: {yaml_escape(description)}",
            f"pubDate: {yaml_escape(pub_date)}",
            f"wp_id: {wp_id}",
            f"heroImage: {yaml_escape(hero_local)}",
            f"hero_credit: {yaml_escape(img_caption or 'Reprodução / O Cafezinho')}",
            f"alt: {yaml_escape(img_alt or title)}",
            f"tags: {json.dumps(tags, ensure_ascii=False)}",
            'lang: "pt-br"',
            'categoria_macro: "Culture & Travel"',
            'source_name: "O Cafezinho"',
            f"source_url: {yaml_escape(link)}",
            'author: "Discover Brazil Editorial"',
            "draft: false",
            "---",
            "",
        ])

        credit_box = (
            '\n\n<hr />\n'
            '<p class="espelho-origem"><em>'
            'Publicado originalmente em <strong>O Cafezinho</strong> (rede Cafezinho Media Group). '
            f'<a href="{link}" target="_blank" rel="noopener">Leia a matéria original em ocafezinho.com ↗</a>'
            '</em></p>\n'
        )

        with open(md_path, "w", encoding="utf-8") as f:
            f.write(frontmatter + body_html + credit_box)

        seen_ids[wp_key] = {
            "status": "published",
            "reason": reason,
            "slug": slug,
            "title": title,
            "date": pub_date,
            "source_url": link,
        }
        published_ids.append(wp_id)
        created.append(wp_id)
        print(f"[PUBLICADO] #{wp_id} -> {slug}.md ({hero_local})")

    if not args.dry_run and (created or skipped):
        state["last_run_utc"] = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        os.makedirs(os.path.dirname(state_path), exist_ok=True)
        with open(state_path, "w", encoding="utf-8") as f:
            json.dump(state, f, ensure_ascii=False, indent=2)

    print(f"RESUMO ESPELHO: criados={len(created)} | descartados={len(skipped)}")
    for wid, rsn, ttl in skipped:
        print(f"  [skip] #{wid} ({rsn}): {ttl}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
