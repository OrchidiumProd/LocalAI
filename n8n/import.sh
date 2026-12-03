#!/bin/sh
# Exécuté par le service n8n-import (image n8n) au démarrage de la stack.
# Importe une seule fois la credential Ollama et les workflows du dépôt.
set -eu

MARK=/home/node/.n8n/.localai-import-v1

if [ -f "$MARK" ] && [ "${LOCALAI_FORCE_IMPORT:-0}" != "1" ]; then
  echo "[localai] Workflows déjà importés (forcer : ./scripts/localai.sh reimport)."
  exit 0
fi

echo "[localai] Import de la credential Ollama (${OLLAMA_BASE_URL})..."
CRED=/tmp/localai-credentials.json
printf '[{"id":"localaiOllama01","name":"Ollama local","type":"ollamaApi","data":{"baseUrl":"%s"}}]\n' \
  "${OLLAMA_BASE_URL}" > "$CRED"
n8n import:credentials --input="$CRED"
rm -f "$CRED"

echo "[localai] Import des workflows..."
n8n import:workflow --separate --input=/import/workflows

# Publication des workflows à webhook pour qu'ils répondent sans clic dans l'éditeur.
# (n8n 2.x : publish:workflow remplace update:workflow --active, déprécié)
if [ -f /import/workflows-actifs.txt ]; then
  grep -v '^#' /import/workflows-actifs.txt | while read -r id _; do
    [ -n "$id" ] || continue
    echo "[localai] Publication du workflow ${id}"
    n8n publish:workflow --id="${id}" || echo "[localai] Publication impossible pour ${id} : à faire dans l'éditeur (bouton Publish)."
  done
fi

touch "$MARK"
echo "[localai] Import terminé."
