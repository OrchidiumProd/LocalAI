# LocalAI — IA souveraine 100 % locale (POC v1)

Un environnement d'IA qui tourne entièrement sur un poste de bureau, sans connexion Internet après installation :

- **Ollama** pour l'inférence, avec **Gemma 4** (Google, Apache 2.0) ;
- **n8n** pour les agents et les automatisations, avec trois workflows prêts à l'emploi ;
- des scripts pour installer, tester, et **reconstruire l'environnement hors ligne** à partir d'un bundle vérifié par empreintes.

Ce POC valide la stack sur le poste de référence (portable i7-1265U, 32 Go, sans GPU). Il prépare la v2 : passerelle de routage, RAG, serveur d'équipe GPU.

## Démarrage rapide

Prérequis : Docker avec `docker compose` (Docker Desktop, Rancher Desktop ou Podman Desktop sous Windows ; vérifiez la politique de licences de votre organisation), environ 15 Go d'espace disque, Internet **uniquement pour l'installation**.

```bash
# Linux, macOS, WSL
./scripts/localai.sh install
./scripts/localai.sh test
```

```powershell
# Windows
powershell -ExecutionPolicy Bypass -File scripts\localai.ps1 install
powershell -ExecutionPolicy Bypass -File scripts\localai.ps1 test
```

Puis ouvrez <http://localhost:5678>, créez le compte propriétaire n8n : les workflows sont déjà là.

## Ce qui est fourni

| Workflow | Usage | Appel |
| --- | --- | --- |
| Assistant local | Chat avec mémoire courte | Bouton « Open chat » dans l'éditeur, ou <http://localhost:5678/webhook/a6c1f0e2-4b7d-4c1a-9e3f-5d2b8c7a1e40/chat> |
| Synthèse de document | Résumé en puces ou en paragraphe | `POST /webhook/synthese` `{ "texte": "...", "format": "puces" }` |
| Notes de release | Notes de version en Markdown à partir des commits | `POST /webhook/release` `{ "projet": "...", "version": "...", "commits": "..." }` |

Exemple :

```bash
curl -X POST http://localhost:5678/webhook/release -H 'Content-Type: application/json' \
  -d '{"projet":"annotation-tool","version":"1.4.0","commits":"fix: export COCO\nfeat: raccourcis clavier\nfeat: filtre par classe"}'
```

## Choisir le modèle

Dans `.env`, variable `LOCALAI_MODEL`, puis `./scripts/localai.sh pull` et `reimport` si vous changez le modèle des workflows.

| Tag Ollama | Taille | Profil | Pour qui |
| --- | --- | --- | --- |
| `gemma4:e2b` | ~4,6 Go | Survie | Machines modestes, mode dégradé |
| `gemma4:e4b` | ~6,6 Go | **Défaut** | Poste de référence sans GPU |
| `gemma4:26b-a4b-it-qat` | ~16 Go | Plus | Poste avec GPU ou beaucoup de RAM libre |

Mesurez sur votre machine avec le banc : voir [bench/README.md](bench/README.md).

## Ollama natif (option Windows et macOS)

Sous Windows et macOS, Docker exécute les conteneurs dans une machine virtuelle : Ollama installé nativement est souvent plus rapide et peut utiliser le GPU intégré. Dans `.env` :

```ini
COMPOSE_PROFILES=
OLLAMA_BASE_URL=http://host.docker.internal:11434
```

Installez Ollama sur l'hôte, définissez `OLLAMA_NO_CLOUD=1` dans les variables d'environnement Windows, puis relancez `install`.

## Fonctionnement hors ligne

1. Sur une machine connectée, après `install` : `./scripts/localai.sh bundle` crée `bundle/localai-<date>/` (images, modèles, configuration, `SHA256SUMS`).
2. Copiez ce dossier sur la machine isolée (support chiffré).
3. `./scripts/localai.sh restore bundle/localai-<date>` : les empreintes sont vérifiées, la restauration est refusée si un fichier a été modifié.

Isolement réseau, télémétrie coupée et test « Wi-Fi coupé » : [governance/isolement.md](governance/isolement.md).

## Commandes

| Commande | Effet |
| --- | --- |
| `install [--offline]` | Crée `.env` (clé de chiffrement), télécharge images et modèle, démarre |
| `start`, `stop`, `status`, `logs` | Exploitation courante |
| `pull [modèle]` | Télécharge un modèle |
| `test` | Appel de bout en bout du workflow de synthèse, avec chronomètre |
| `reimport` | Réimporte les workflows du dépôt (**écrase** les modifications faites dans n8n) |
| `bundle`, `restore <dossier>` | Préparation et restauration hors ligne |

## Arborescence

```
compose.yaml          Ollama + n8n, versions épinglées, ports liés à 127.0.0.1
.env.example          Modèle, versions, ports (copié en .env à l'installation)
scripts/              localai.sh (Linux/macOS/WSL), localai.ps1 (Windows)
n8n/import.sh         Import unique de la credential Ollama et des workflows
n8n/workflows/        Workflows du POC (JSON n8n)
bench/                Banc de mesure : débit, latence, tâches simples notées à l'aveugle
governance/           Registre des modèles, licences, checklist d'isolement
```

## Sécurité et limites connues

- n8n et Ollama n'écoutent que sur `127.0.0.1` : rien n'est exposé au réseau du bureau.
- Les webhooks n'ont **pas d'authentification** dans cette v1 : ne pas les exposer au-delà du poste.
- Sur CPU, un long document met plusieurs dizaines de secondes avant la première réponse ; les workflows refusent les textes de plus de 24 000 caractères.
- n8n est sous Sustainable Use License (« fair-code ») : usage interne autorisé, revente ou hébergement pour des tiers interdits. À faire valider par le juridique : [governance/licences.md](governance/licences.md).
- Recommandations ANSSI suivies dans le POC : journalisation des exécutions (historique n8n), pas d'action automatique à effet de bord, versions épinglées.

## Feuille de route

- **v1 (ce dépôt)** : stack locale, 3 workflows, bundle hors ligne, banc de mesure.
- **v2** : passerelle de routage (repli poste → mode survie, killswitch), RAG documentaire local, Langfuse, authentification des webhooks.
- **v3** : profil serveur d'équipe (vLLM, Mistral Small 4) sur VM GPU de l'infra groupe.
