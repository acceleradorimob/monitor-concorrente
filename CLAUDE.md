# DOE — Monitor Concorrente

## D — Directives
- Nunca fazer scraping agressivo.
- Delay mínimo de 1.5s entre requisições.
- MAX_PAGES = 30.
- Coletar somente URLs de listagem/sitemap.
- Não acessar páginas individuais de detalhe.
- Normalizar URLs (remover UTM, hash, trailing slash).
- "Nova URL" = não existe no estado persistido.
- Saídas obrigatórias:
  - JSON com novas URLs
  - TXT com mensagem pronta para WhatsApp

## O — Orchestration
1. Detectar estratégia (sitemap.xml ou paginação)
2. Coletar URLs com limite
3. Normalizar + filtrar
4. Comparar com estado salvo
5. Salvar estado atualizado
6. Gerar mensagem

## E — Execution
- Tudo executado via executions/run_monitor.py
- Logs claros
- Falhas interrompem execução
- Output sempre salvo em /executions/output