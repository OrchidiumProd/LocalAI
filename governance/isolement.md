# Checklist d'isolement réseau

Objectif : prouver que le POC fonctionne sans Internet et qu'aucun composant ne sort du poste.
Cette checklist se rejoue à chaque changement de version, et avant toute démonstration.

Les noms de variables d'environnement n8n sont donnés d'après la documentation générale de n8n.
**À vérifier contre la version réellement déployée** (`docker compose exec n8n n8n --version`) et
contre la documentation de cette version : un nom absent ou renommé est silencieusement ignoré.

## 1. Configuration

### 1.1 n8n : couper la télémétrie et les appels externes

Ces variables sont fixées dans `compose.yaml` (bloc `x-n8n-env`), conformément à la page
« Isolate n8n » de la documentation n8n :

- [ ] `N8N_DIAGNOSTICS_ENABLED=false` (télémétrie)
- [ ] `N8N_VERSION_NOTIFICATIONS_ENABLED=false` (vérification de version)
- [ ] `N8N_TEMPLATES_ENABLED=false` (bibliothèque de modèles en ligne)
- [ ] `EXTERNAL_FRONTEND_HOOKS_URLS`, `N8N_DIAGNOSTICS_CONFIG_FRONTEND`, `N8N_DIAGNOSTICS_CONFIG_BACKEND` vides
- [ ] `N8N_HIRING_BANNER_ENABLED=false`, `N8N_PERSONALIZATION_ENABLED=false`
- [ ] `N8N_DISABLED_MODULES=mcp-registry` : sans elle, n8n 2.49.9 interroge `api.n8n.io/api/mcp-servers`
      au démarrage, malgré les variables ci-dessus (constaté au test d'intégration du 3 décembre 2026 ;
      avec la variable, aucun appel sortant relevé dans les journaux). À revérifier à chaque montée de version.
- [ ] Contrôle : `docker compose exec n8n env | grep -E 'DIAGNOSTICS|TEMPLATES|VERSION_NOTIF'`

### 1.2 Ollama : pas de passerelle cloud, écoute locale

- [ ] `OLLAMA_NO_CLOUD=1` défini pour le service Ollama (désactive les modèles cloud et la recherche web).
      Contrôle : `docker compose logs ollama | grep -i "cloud disabled"` doit afficher `true`.
- [ ] Ollama en conteneur : il écoute sur toutes les interfaces **du conteneur**, c'est la publication
      `127.0.0.1:11434` du port qui limite l'accès au poste. Ollama natif : laisser `OLLAMA_HOST` à sa
      valeur par défaut (`127.0.0.1:11434`) et définir `OLLAMA_NO_CLOUD=1` dans les variables Windows.
- [ ] Aucun modèle cloud présent : `ollama list` ne doit montrer que des modèles téléchargés localement.

### 1.3 Ports : liés à 127.0.0.1 uniquement

Dans `compose.yaml`, chaque port publié est lié à la boucle locale :

```yaml
ports:
  - "127.0.0.1:5678:5678"   # n8n, uniquement depuis le poste
```

- [ ] Aucun port publié sans préfixe `127.0.0.1:`.
- [ ] Vérification : `netstat -ano | findstr LISTENING` (Windows) ou `ss -ltn` (Linux).
      Les ports 5678 et 11434 doivent apparaître comme `127.0.0.1:<port>`, jamais `0.0.0.0:<port>`
      ni `[::]:<port>`.
- [ ] Pare-feu Windows : aucune règle entrante ouverte pour ces ports.

### 1.4 Réseau Docker

- [ ] État v1 : le réseau Docker du POC **n'est pas** déclaré `internal`. Un réseau `internal` interdit
      la publication de ports vers l'hôte et le téléchargement des modèles ; l'isolement repose donc sur
      la configuration ci-dessus et, sur poste isolé, sur l'absence de réseau (installation par bundle).
- [ ] Piste v2 : réseau `internal` entre n8n et Ollama, avec un mandataire inverse comme seul point
      d'entrée publié. À tester, notamment avec Ollama natif (`host.docker.internal`).

## 2. Test de coupure réseau

Ce test prouve que le chat et les webhooks répondent sans Internet.

1. [ ] Démarrer la pile : `docker compose up -d`, attendre que les services soient « healthy ».
2. [ ] Vérifier le fonctionnement en ligne (référence) :
       - ouvrir l'éditeur n8n sur `http://127.0.0.1:5678` ;
       - exécuter un workflow de chat qui appelle Ollama, et noter la réponse.
3. [ ] **Couper la connexion Internet** : désactiver le Wi-Fi et débrancher le câble Ethernet
       s'il est utilisé. Vérifier l'absence de connexion : `Test-NetConnection 1.1.1.1 -Port 443`
       doit échouer (PowerShell).
4. [ ] Rejouer le chat : le workflow doit répondre comme à l'étape 2.
5. [ ] Appeler un webhook local, par exemple :
       ```powershell
       scripts\localai.ps1 test
       ```
       (ou `./scripts/localai.sh test`) : le workflow de synthèse doit répondre avec un résumé.
6. [ ] Relever les journaux n8n : aucune erreur de type « getaddrinfo », « ENOTFOUND » ou « timeout »
       lors du test. Si une erreur apparaît, un composant tente encore de sortir : la trouver et la couper.
7. [ ] Rétablir la connexion et consigner la date, la version de n8n, la version d'Ollama et le résultat.

Résultat du test (à remplir) :

| Date | Versions (n8n / Ollama) | Chat hors ligne | Webhook hors ligne | Erreurs réseau dans les journaux | Par |
|---|---|---|---|---|---|
|  |  |  |  |  |  |

## 3. Vérifier qu'aucun conteneur n'a de connexion sortante établie

Principe : lister les connexions TCP en état `ESTABLISHED` de chaque conteneur, et ne garder que
celles dont la destination est locale (boucle locale ou réseau Docker interne).

### 3.1 Liste des conteneurs

```bash
docker compose ps --format "{{.Name}}"
```

### 3.2 Connexions établies par conteneur (méthode robuste, sans outil dans l'image)

Le conteneur est observé depuis l'hôte, avec une image d'outils qui partage son espace réseau.
Nécessite Docker et l'accès à l'image `nicolaka/netshoot` (à télécharger une fois, en dehors du test,
puis à vérifier).

```bash
for c in $(docker compose ps --format "{{.Name}}"); do
  echo "== $c =="
  docker run --rm --net "container:$c" nicolaka/netshoot ss -tnp state established
done
```

Attendu : aucune ligne dont l'adresse distante est publique. Seules sont acceptables les destinations
`127.0.0.1`, `::1`, ou les adresses du réseau Docker interne (plages privées 172.x, 10.x, 192.168.x
définies par `compose.yaml`).

### 3.3 Variante si l'image de n8n contient `ss` ou `netstat`

```bash
docker compose exec n8n sh -c "command -v ss >/dev/null && ss -tn state established || netstat -tn 2>/dev/null"
```

Si la commande ne renvoie rien, ce n'est pas une preuve : l'outil est peut-être absent. Utiliser alors 3.2.

### 3.4 Ollama (hors conteneur, sur l'hôte Windows)

```powershell
Get-Process -Name "ollama*" -ErrorAction SilentlyContinue |
  ForEach-Object { Get-NetTCPConnection -OwningProcess $_.Id -State Established -ErrorAction SilentlyContinue } |
  Select-Object LocalAddress, LocalPort, RemoteAddress, RemotePort
```

Attendu : aucune `RemoteAddress` publique. Une connexion vers un serveur d'Ollama distant est un écart à traiter.

## 4. Contrôles périodiques

- [ ] À chaque mise à jour de n8n ou d'Ollama : rejouer les sections 1, 2 et 3.
- [ ] Au moins une fois par mois, si le POC tourne : rejouer la section 3.
- [ ] Tout écart est consigné dans le tableau ci-dessous, avec sa correction.

| Date | Écart constaté | Cause | Correction | Vérifié par |
|---|---|---|---|---|
|  |  |  |  |  |

## 5. Limites connues

- Ce test prouve l'absence de connexion pendant la fenêtre de test. Il ne prouve pas l'absence de
  tentative de connexion pendant les autres périodes. La surveillance continue relève d'un autre outil (pare-feu).
- Un pare-feu applicatif sur le poste (règles sortantes par processus) est la protection la plus solide
  contre une régression. Hors périmètre de cette checklist, à décider avec la DSI.
