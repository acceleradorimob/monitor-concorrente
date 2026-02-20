"""
seed.py — Execução única para popular o Airtable com o baseline completo.
Insere todas as URLs atuais do sitemap com status: ativo.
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
TODAY               = str(date.today())

ENDPOINT = f"https://api.airtable.com/v0/{AIRTABLE_BASE_ID}/{AIRTABLE_TABLE_NAME}"
HEADERS  = {
    "Authorization": f"Bearer {AIRTABLE_TOKEN}",
    "Content-Type":  "application/json",
}


def collect_urls():
    print(f"[COLETA] Buscando sitemap: {SITEMAP_URL}")
    r = requests.get(SITEMAP_URL, timeout=20)
    r.raise_for_status()
    root = ET.fromstring(r.content)
    ns   = {"sm": "http://www.sitemaps.org/schemas/sitemap/0.9"}
    urls = [
        loc.text.strip()
        for loc in root.findall(".//sm:loc", ns)
        if "/imoveis/" in loc.text
    ]
    print(f"[COLETA] {len(urls)} URLs encontradas.")
    return urls


def seed():
    urls = collect_urls()
    total    = len(urls)
    enviados = 0

    print(f"\n[SEED] Iniciando inserção de {total} URLs no Airtable...")
    print(f"[SEED] Tempo estimado: ~{round(total / 10 * 0.5 / 60, 1)} minutos\n")

    for i in range(0, total, 10):
        batch = urls[i:i + 10]
        records = [
            {
                "fields": {
                    "url":        url,
                    "competitor": COMPETITOR,
                    "status":     "ativo",
                    "first_seen": TODAY,
                    "last_seen":  TODAY,
                }
            }
            for url in batch
        ]

        r = requests.post(ENDPOINT, headers=HEADERS, json={"records": records}, timeout=20)
        if r.status_code not in (200, 201):
            print(f"[ERRO] {r.status_code}: {r.text[:200]}")
            r.raise_for_status()

        enviados += len(batch)
        if enviados % 200 == 0 or enviados == total:
            print(f"  {enviados}/{total} enviados...")

        time.sleep(0.5)

    print(f"\n[SEED] Concluído. {enviados} imóveis no Airtable com status: ativo.")


if __name__ == "__main__":
    seed()
