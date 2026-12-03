#!/usr/bin/env bash
# LocalAI — outil d'exploitation du POC (Linux, macOS, WSL).
# Usage : ./scripts/localai.sh <commande> [options]
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

PROJECT=localai
VOLUME_MODELES="${PROJECT}_ollama_data"

info()  { printf '\033[1;34m[localai]\033[0m %s\n' "$*"; }
ok()    { printf '\033[1;32m[localai]\033[0m %s\n' "$*"; }
warn()  { printf '\033[1;33m[localai]\033[0m %s\n' "$*" >&2; }
fail()  { printf '\033[1;31m[localai]\033[0m %s\n' "$*" >&2; exit 1; }

usage() {
  cat <<'EOF'
Commandes :
  install [--offline]   Prépare .env, télécharge les images et le modèle, démarre la stack
  start                 Démarre la stack
  stop                  Arrête la stack (les données sont conservées)
  status                État des services et modèles chargés
  logs [service]        Journaux (ollama, n8n, n8n-import)
  pull [modele]         Télécharge un modèle (défaut : LOCALAI_MODEL du .env)
  test                  Test de bout en bout : appelle le workflow de synthèse
  reimport              Réimporte workflows et credential (ÉCRASE les modifications faites dans n8n)
  bundle                Crée un bundle hors ligne signé par empreintes (images + modèles)
  restore <dossier>     Restaure un bundle sur une machine sans Internet
EOF
}

charger_env() {
  [ -f .env ] || fail "Fichier .env absent : lancez d'abord './scripts/localai.sh install'."
  set -a; # shellcheck disable=SC1091
  . ./.env; set +a
}

verifier_docker() {
  command -v docker >/dev/null || fail "Docker est introuvable. Installez Docker Engine (ou Podman avec docker compose)."
  docker compose version >/dev/null 2>&1 || fail "Le plugin 'docker compose' est introuvable."
  docker info >/dev/null 2>&1 || fail "Le démon Docker ne répond pas. Est-il démarré ?"
}

generer_cle() {
  if command -v openssl >/dev/null; then openssl rand -hex 32
  else od -An -tx1 -N32 /dev/urandom | tr -d ' \n'; fi
}

preparer_env() {
  if [ ! -f .env ]; then
    cp .env.example .env
    local cle; cle="$(generer_cle)"
    sed -i.bak "s/^N8N_ENCRYPTION_KEY=.*/N8N_ENCRYPTION_KEY=${cle}/" .env && rm -f .env.bak
    chmod 600 .env
    ok ".env créé avec une clé de chiffrement n8n neuve (sauvegardez ce fichier)."
  else
    info ".env existant conservé."
  fi
}

ollama_conteneur() { [[ ",${COMPOSE_PROFILES:-}," == *",ollama-conteneur,"* ]]; }

attendre_url() { # url, libellé, secondes
  local url=$1 libelle=$2 max=${3:-180} t=0
  until curl -fsS -o /dev/null "$url"; do
    sleep 3; t=$((t+3))
    [ $t -ge "$max" ] && fail "$libelle ne répond pas après ${max}s (voir : ./scripts/localai.sh logs)."
  done
}

cmd_pull() {
  charger_env
  local modele="${1:-$LOCALAI_MODEL}"
  info "Téléchargement du modèle ${modele} (plusieurs Go, une seule fois)..."
  if ollama_conteneur; then
    docker compose exec -T ollama ollama pull "$modele"
  elif command -v ollama >/dev/null; then
    ollama pull "$modele"
  else
    fail "Ollama natif introuvable sur l'hôte. Installez-le ou utilisez COMPOSE_PROFILES=ollama-conteneur."
  fi
  ok "Modèle ${modele} disponible."
}

cmd_install() {
  local offline=0
  [ "${1:-}" = "--offline" ] && offline=1
  verifier_docker
  preparer_env
  charger_env
  if [ $offline -eq 0 ]; then
    info "Téléchargement des images épinglées (ollama ${OLLAMA_VERSION}, n8n ${N8N_VERSION})..."
    docker compose pull
  fi
  info "Démarrage de la stack..."
  docker compose up -d
  if [ $offline -eq 0 ]; then cmd_pull; fi
  attendre_url "http://localhost:${N8N_PORT}/healthz" "n8n" 240
  ok "Stack prête."
  cat <<EOF

  n8n        : http://localhost:${N8N_PORT}   (créez le compte propriétaire au premier accès)
  Modèle     : ${LOCALAI_MODEL}
  Test rapide: ./scripts/localai.sh test

EOF
}

cmd_status() {
  charger_env
  docker compose ps
  echo
  if ollama_conteneur; then
    info "Modèles installés :"; docker compose exec -T ollama ollama list || true
    info "Modèles chargés en mémoire :"; docker compose exec -T ollama ollama ps || true
  fi
}

cmd_test() {
  charger_env
  local url="http://localhost:${N8N_PORT}/webhook/synthese"
  info "Appel de ${url} (sur CPU, comptez 10 à 60 s, plus au premier appel)..."
  local debut fin
  debut=$(date +%s)
  curl -fsS -X POST "$url" -H 'Content-Type: application/json' --max-time 600 \
    -d '{"format":"puces","texte":"La direction lance un POC d IA souveraine fonctionnant entièrement en local. Les modèles tournent sur les postes du bureau grâce à Ollama, et les automatisations sont construites dans n8n. En cas de coupure d Internet, les usages vitaux comme la synthèse de documents et la recherche documentaire doivent continuer à fonctionner. Le pilote durera trois mois avec une vingtaine d utilisateurs."}' \
    || fail "Le workflow n'a pas répondu. Vérifiez qu'il est actif dans n8n et que le modèle est téléchargé."
  fin=$(date +%s)
  echo
  ok "Réponse reçue en $((fin-debut)) s."
}

cmd_reimport() {
  charger_env
  warn "Les workflows importés vont être écrasés par ceux du dépôt."
  LOCALAI_FORCE_IMPORT=1 docker compose run --rm n8n-import
  docker compose restart n8n
  ok "Réimport terminé."
}

sha_cmd() { if command -v sha256sum >/dev/null; then echo "sha256sum"; else echo "shasum -a 256"; fi; }

cmd_bundle() {
  verifier_docker
  charger_env
  local dossier
  dossier="bundle/localai-$(date +%Y%m%d-%H%M)"
  mkdir -p "$dossier"
  local images=("n8nio/n8n:${N8N_VERSION}")
  ollama_conteneur && images+=("ollama/ollama:${OLLAMA_VERSION}")
  info "Export des images : ${images[*]}"
  docker save -o "$dossier/images.tar" "${images[@]}"
  if ollama_conteneur; then
    info "Export des modèles (volume ${VOLUME_MODELES})..."
    docker run --rm -v "${VOLUME_MODELES}:/data:ro" -v "$ROOT/$dossier:/out" \
      "ollama/ollama:${OLLAMA_VERSION}" tar czf /out/ollama-modeles.tgz -C /data .
  else
    warn "Ollama natif : exportez vos modèles depuis ~/.ollama/models manuellement."
  fi
  info "Copie de la configuration du dépôt..."
  tar czf "$dossier/depot.tgz" --exclude=./bundle --exclude=./.git --exclude=./.env .
  local fichiers=(images.tar depot.tgz)
  [ -f "$dossier/ollama-modeles.tgz" ] && fichiers+=(ollama-modeles.tgz)
  # shellcheck disable=SC2046
  (cd "$dossier" && $(sha_cmd) "${fichiers[@]}" > SHA256SUMS)
  ok "Bundle prêt : $dossier"
  info "Copiez ce dossier sur la machine cible (clé USB chiffrée), puis : ./scripts/localai.sh restore <dossier>"
}

cmd_restore() {
  local dossier="${1:-}"
  [ -n "$dossier" ] && [ -d "$dossier" ] || fail "Usage : ./scripts/localai.sh restore <dossier-du-bundle>"
  verifier_docker
  info "Vérification des empreintes..."
  (cd "$dossier" && $(sha_cmd) -c SHA256SUMS) || fail "Empreintes invalides : bundle corrompu ou modifié, restauration refusée."
  info "Chargement des images..."
  docker load -i "$dossier/images.tar"
  if [ -f "$dossier/ollama-modeles.tgz" ]; then
    info "Restauration des modèles dans le volume ${VOLUME_MODELES}..."
    docker volume create "$VOLUME_MODELES" >/dev/null
    preparer_env; charger_env
    docker run --rm -v "${VOLUME_MODELES}:/data" -v "$(cd "$dossier" && pwd):/in:ro" \
      "ollama/ollama:${OLLAMA_VERSION}" tar xzf /in/ollama-modeles.tgz -C /data
  fi
  cmd_install --offline
}

commande="${1:-}"; shift || true
case "$commande" in
  install)  cmd_install "$@" ;;
  start)    verifier_docker; charger_env; docker compose up -d; ok "Démarrée : http://localhost:${N8N_PORT}" ;;
  stop)     verifier_docker; docker compose stop; ok "Arrêtée." ;;
  status)   verifier_docker; cmd_status ;;
  logs)     docker compose logs -f --tail=100 "$@" ;;
  pull)     verifier_docker; cmd_pull "$@" ;;
  test)     cmd_test ;;
  reimport) verifier_docker; cmd_reimport ;;
  bundle)   cmd_bundle ;;
  restore)  cmd_restore "$@" ;;
  ""|-h|--help|help) usage ;;
  *) usage; fail "Commande inconnue : $commande" ;;
esac
