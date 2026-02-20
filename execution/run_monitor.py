"""
run_monitor.py — Execução semanal do monitor de concorrente.

Fluxo:
  1. Busca todos os registros ATIVOS no Airtable  → fonte da verdade
  2. Coleta URLs atuais do sitemap
  3. Calcula delta:
       novo     = sitemap - airtable           → POST  (status: novo)
       removido = airtable_ativo - sitemap     → PATCH (status: removido)
       ativado  = airtable_novo ∩ sitemap      → PATCH (status: ativo)
  4. Gera mensagem WhatsApp
  5. Salva outputs locais
"""

import os
import json
import time
import requests
from datetime import date
from dotenv import load_dotenv
import xml.etree.ElementTree as ET

load_dotenv(".env")

COMPETITOR          = os.getenv("COMPETITOR_NAME")
SITEMAP_URL         = "https://www.imobillenegocios.com.br/sitemap.xml"
AIRTABLE_TOKEN      = os.getenv("AIRTABLE_TOKEN")
AIRTABLE_BASE_ID    = os.getenv("AIRTABLE_BASE_ID")
AIRTABLE_TABLE_NAME = os.getenv("AIRTABLE_TABLE_NAME", "urls")
TELEGRAM_TOKEN      = os.getenv("TELEGRAM_TOKEN")
TELEGRAM_CHAT_ID    = os.getenv("TELEGRAM_CHAT_ID")
TODAY               = str(date.today())

OUTPUT_DIR = "execution/output"
os.makedirs(OUTPUT_DIR, exist_ok=True)

ENDPOINT = f"https://api.airtable.com/v0/{AIRTABLE_BASE_ID}/{AIRTABLE_TABLE_NAME}"
HEADERS  = {
    "Authorization": f"Bearer {AIRTABLE_TOKEN}",
    "Content-Type":  "application/json",
}


# ── SITEMAP ──────────────────────────────────────────────────────────────────

def collect_urls():
    print(f"[COLETA] Buscando sitemap: {SITEMAP_URL}")
    r = requests.get(SITEMAP_URL, timeout=20)
    r.raise_for_status()
    root = ET.fromstring(r.content)
    ns   = {"sm": "http://www.sitemaps.org/schemas/sitemap/0.9"}
    urls = {
        loc.text.strip()
        for loc in root.findall(".//sm:loc", ns)
        if "/imoveis/" in loc.text
    }
    print(f"[COLETA] {len(urls)} URLs no sitemap.")
    return urls


# ── AIRTABLE — LEITURA ───────────────────────────────────────────────────────

def fetch_airtable_records():
    """
    Retorna dict {url: {'id': record_id, 'status': status}}
    para todos os registros que NÃO estão como 'removido'.
    """
    print("[AIRTABLE] Carregando registros ativos...")
    records = {}
    params  = {
        "filterByFormula": "NOT({status}='removido')",
        "fields[]":        ["url", "status"],
        "pageSize":        100,
    }

    while True:
        r = requests.get(ENDPOINT, headers=HEADERS, params=params, timeout=20)
        r.raise_for_status()
        data = r.json()

        for rec in data.get("records", []):
            url = rec["fields"].get("url")
            if url:
                records[url] = {
                    "id":     rec["id"],
                    "status": rec["fields"].get("status", "ativo"),
                }

        offset = data.get("offset")
        if not offset:
            break
        params["offset"] = offset
        time.sleep(0.2)

    print(f"[AIRTABLE] {len(records)} registros carregados.")
    return records


# ── AIRTABLE — ESCRITA ───────────────────────────────────────────────────────

def _post_batch(records):
    r = requests.post(ENDPOINT, headers=HEADERS, json={"records": records}, timeout=20)
    if r.status_code not in (200, 201):
        print(f"[ERRO POST] {r.status_code}: {r.text[:200]}")
        r.raise_for_status()

def _patch_batch(records):
    r = requests.patch(ENDPOINT, headers=HEADERS, json={"records": records}, timeout=20)
    if r.status_code not in (200, 201):
        print(f"[ERRO PATCH] {r.status_code}: {r.text[:200]}")
        r.raise_for_status()

def _run_batches(items, fn, batch_size=10):
    total    = len(items)
    enviados = 0
    for i in range(0, total, batch_size):
        fn(items[i:i + batch_size])
        enviados += min(batch_size, total - i)
        if enviados % 50 == 0 or enviados == total:
            print(f"  {enviados}/{total}")
        if enviados < total:
            time.sleep(0.5)


def insert_new(new_urls):
    if not new_urls:
        return
    print(f"[AIRTABLE] Inserindo {len(new_urls)} novos imóveis...")
    records = [
        {
            "fields": {
                "url":        url,
                "competitor": COMPETITOR,
                "status":     "Novo",
                "first_seen": TODAY,
                "last_seen":  TODAY,
            }
        }
        for url in new_urls
    ]
    _run_batches(records, _post_batch)


def mark_removed(removed_records):
    """removed_records: list de {'id': record_id}"""
    if not removed_records:
        return
    print(f"[AIRTABLE] Marcando {len(removed_records)} imóveis como removido...")
    records = [
        {"id": rec["id"], "fields": {"status": "removido", "last_seen": TODAY}}
        for rec in removed_records
    ]
    _run_batches(records, _patch_batch)


def activate_novo(novo_records):
    """URLs que estavam como 'novo' semana passada e continuam no site → ativo"""
    if not novo_records:
        return
    print(f"[AIRTABLE] Atualizando {len(novo_records)} imóveis de novo → ativo...")
    records = [
        {"id": rec["id"], "fields": {"status": "ativo", "last_seen": TODAY}}
        for rec in novo_records
    ]
    _run_batches(records, _patch_batch)


# ── TELEGRAM ─────────────────────────────────────────────────────────────────

def send_telegram(message):
    if not TELEGRAM_TOKEN or not TELEGRAM_CHAT_ID:
        print("[TELEGRAM] Token ou Chat ID não configurados, pulando.")
        return
    r = requests.post(
        f"https://api.telegram.org/bot{TELEGRAM_TOKEN}/sendMessage",
        json={"chat_id": TELEGRAM_CHAT_ID, "text": message},
        timeout=15,
    )
    if r.status_code == 200:
        print("[TELEGRAM] Mensagem enviada com sucesso.")
    else:
        print(f"[TELEGRAM] Erro {r.status_code}: {r.text[:200]}")


# ── MENSAGEM ──────────────────────────────────────────────────────────────────

def build_message(new_urls, removed_urls):
    lines = [f"📊 *Monitor Concorrente — {COMPETITOR}*", f"📅 {TODAY}", ""]

    if new_urls:
        lines.append(f"🟢 *{len(new_urls)} novo(s) imóvel(is) detectado(s):*")
        for url in sorted(new_urls):
            lines.append(f"  • {url}")
    else:
        lines.append("🟢 Nenhum imóvel novo esta semana.")

    lines.append("")

    if removed_urls:
        lines.append(f"🔴 *{len(removed_urls)} imóvel(is) saiu(ram) do site:*")
        for url in sorted(removed_urls):
            lines.append(f"  • {url}")
    else:
        lines.append("🔴 Nenhum imóvel removido esta semana.")

    return "\n".join(lines)


# ── MAIN ──────────────────────────────────────────────────────────────────────

def main():
    # 1. Carregar estado do Airtable
    airtable_records = fetch_airtable_records()
    airtable_urls    = set(airtable_records.keys())

    # 2. Coletar estado atual do site
    sitemap_urls = collect_urls()

    # 3. Calcular delta
    new_urls     = sitemap_urls - airtable_urls
    removed_urls = airtable_urls - sitemap_urls

    # URLs que eram 'novo' semana passada e continuam no site → viram 'ativo'
    to_activate = [
        airtable_records[url]
        for url in sitemap_urls & airtable_urls
        if airtable_records[url]["status"] == "Novo"
    ]

    # URLs removidas (com record_id para PATCH)
    to_remove = [airtable_records[url] for url in removed_urls]

    print(f"\n[DELTA] Novos: {len(new_urls)} | Removidos: {len(removed_urls)} | Novo→Ativo: {len(to_activate)}\n")

    # 4. Atualizar Airtable
    insert_new(new_urls)
    mark_removed(to_remove)
    activate_novo(to_activate)

    # 5. Gerar mensagem e salvar outputs
    message = build_message(new_urls, removed_urls)

    with open(os.path.join(OUTPUT_DIR, "new_urls.json"), "w") as f:
        json.dump(sorted(new_urls), f, indent=2)

    with open(os.path.join(OUTPUT_DIR, "removed_urls.json"), "w") as f:
        json.dump(sorted(removed_urls), f, indent=2)

    with open(os.path.join(OUTPUT_DIR, "message.txt"), "w") as f:
        f.write(message)

    print("\n" + message)

    send_telegram(message)

    print("\n[FIM] Execução concluída com sucesso.")


if __name__ == "__main__":
    main()
