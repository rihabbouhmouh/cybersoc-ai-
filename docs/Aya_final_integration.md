# Student 3 — intégration finale, 3 décembre 2026

> **Update 7 December:** PRs #7 (provenance artifacts) and #8 (Student 3) have
> merged into the shared branch at `b649f83`. OpenAPI consistency now passes.
> The results below remain the historical 3 December snapshot. See
> [current completion status and follow-up checks](Aya_independent_work_complete.md)
> for the Qwen transport isolation fix and remaining shared acceptance work.

État vérifié sur la branche locale `feature/aya-final-integration`, créée à partir
de `integration/rihab-student2-cybersoc-ai` au commit
`e6936f9d539fed1e02f1562e75848a8b105256dc`. Cette branche regroupe seulement les
dernières additions Student 3. Aucun commit ni push de ces additions n'a été fait
par l'assistant ; Aya doit les relire avant publication et une éventuelle PR vers
la branche d'intégration commune.

## Fonctionnement et limites actuels

| Composant | Vérification actuelle | Raccordement ou validation restant |
| --- | --- | --- |
| No-RAG, Vector, Graph, Hybrid | Services locaux réels et parcours `LangGraphRunner` → outils RAG → `check_outcome` → stockage Evidence SQLite temporaire | Parcours HTTP/UI et environnement de déploiement commun |
| Evidence | Objets complets, IDs source réutilisables entre incidents, insertion idempotente et provenance conservés | Synchronisation des artefacts publics par Student 4 |
| `trace_id` | Conservé quand fourni dans `InvestigationRequest` | Politique d'origine côté `SqlStore.create_job`/HTTP à confirmer avec Student 4 et Rihab |
| Graphe des incidents canoniques | Adaptateur autorisé, idempotent, borné, testé avec IDs backend | Hook backend après persistance et route/frontend par Student 4 |
| Sources officielles | Sous-ensembles, hashes, index et staging vérifiables | Revue indépendante ; restent preview opt-in |
| Évaluation des quatre modes | Même jeu de développement figé, métriques et empreintes enregistrées | Jeu final indépendant et revue des réponses d'un vrai SLM |

Les anciens problèmes de perte des Evidence/provenance côté agent et
d'unicité globale des Evidence IDs sont corrigés dans la base commune. Les
investigations `failed`/`cancelled` sont également prises en charge. Le diagnostic
offline actuel trouve cinq sondes conformes ; seule la dérive OpenAPI
`EvidenceProvenance` reste détectée. Les paths et les autres schémas sont identiques.

## Prérequis et commandes du parcours réel

Depuis la racine du dépôt, utiliser Python 3.11 et un environnement isolé contenant
`requirements.txt` (agents/équipe), `backend/requirements.txt`, `requirements-rag.txt` et
`requirements-vector.txt` (runtime d'embeddings CPU épinglé). Ne pas ajouter
LangGraph aux dépendances de la CI offline Student 3 pour collecter des tests
Student 2 : `pytest-student3.ini` conserve une liste explicite des modules possédés.

```powershell
python -m pip install -r requirements.txt -r backend/requirements.txt -r requirements-vector.txt
docker compose -f compose.rag.yml config --quiet
docker compose -f compose.rag.yml up -d
docker compose -f compose.rag.yml ps
python -m rag.model_lock verify
```

Qdrant est accessible par défaut sur `localhost:6333` et Neo4j via
`bolt://localhost:7687`, base `neo4j` (Browser sur `localhost:7474`). La configuration
privée existante `.env` fournit les identifiants et éventuels overrides ; ne pas
la publier. Les paramètres Qdrant existants et leurs protections restent utilisés.
Le cache épinglé doit être préparé avant le fonctionnement offline : si absent,
`python -m rag.model_lock download` télécharge explicitement les fichiers du lock,
puis `verify` vérifie versions et hashes. `HF_HUB_OFFLINE=1` interdit le recours
implicite à un téléchargement pendant les validations.

| Usage | Collection Qdrant / namespace Neo4j |
| --- | --- |
| Vecteurs du corpus de développement, 9 documents | `soc_seed_bge_small_v1` (`QDRANT_VECTOR_COLLECTION` si explicitement configuré) |
| Graphe de démonstration | `student3_graph_demo_v1` (`NEO4J_RETRIEVAL_NAMESPACE` si explicitement configuré) |
| Chunks officiels ATT&CK, preview | `soc_attack20_1_bge_chunks_v1` |
| Techniques/chunks ATT&CK en staging | `student3_attack20_1_stage_v1` |
| Malware et relations ATT&CK en staging | `student3_attack20_1_malware_stage_v1` |
| CWE en staging | `student3_cwe4_21_stage_v1` |
| CVE/CWE en staging | `student3_cve_cwe_stage_v2` |
| Nouvel adaptateur d'incidents réels, à initialiser par opérateur | `student3_soc_incidents_v1` |

Initialiser les données de développement si elles ne sont pas déjà présentes,
avec les droits d'écriture appropriés :

```powershell
$env:RETRIEVAL_CORPUS = 'development'
$env:OFFICIAL_MALWARE_GRAPH = '0'
$env:OFFICIAL_VULNERABILITY_GRAPH = '0'
$env:HF_HUB_OFFLINE = '1'
python -m rag.cli ingest
python -m rag.cli graph-init
python -m rag.cli graph-status
```

Ces commandes ne remplacent pas l'initialisation autorisée du nouvel adaptateur
canonique, décrite dans [le guide de raccordement](Aya_canonical_incidents.md).

La validation réelle des quatre modes utilise deux incidents temporaires par mode :

```powershell
python -m evaluation.live_retrieval_checks --run-live --output .cache/live_transport_new.json
```

Le fichier de sortie doit être nouveau. Huit contrôles ont passé localement :
Evidence complètes, provenance, trace fournie, validation backend et double
insertion idempotente. Le backend utilisé ici est une base SQLite temporaire ;
Qdrant, Neo4j, le runtime d'embeddings et le runner LangGraph sont réels. Les
incidents, la classification et la confiance sont des fixtures de transport
explicitement synthétiques. Aucun SLM n'est appelé et aucune action n'est exécutée.
Ce résultat ne valide ni la qualité d'un modèle, ni le serveur HTTP/UI/WebSocket,
ni PostgreSQL. Les connexions/services configurés doivent être disponibles ; un
échec ne se transforme pas en succès ou en résultat No-RAG de secours.

Le `trace_id` est vérifié à partir d'une `InvestigationRequest` qui le contient.
Dans cette base commune, `SqlStore.create_job` construit encore cette requête sans
`trace_id` : le test ne certifie donc pas sa propagation depuis une alerte HTTP.
Rihab et Student 4 doivent convenir du trace parent à utiliser, notamment si un
incident rassemble plusieurs événements. Aucun fichier de leur périmètre n'est
modifié ici pour imposer ce choix.

## Contrat de provenance et revue des artefacts

`tests/test_provenance_integration.py` vérifie la frontière du modèle partagé :

- Résumé rédigé par le projet : `development_source_checked`, `manifest_matched`,
  `reviewed_on` obligatoire au format date valide `YYYY-MM-DD`.
- Quatre content kinds officiels (extraits/relations ATT&CK, vulnérabilités,
  relations CVE/CWE) : `pending_source_review`, `pinned_snapshot_matched`, date
  absente ou null. Un hash correspondant n'accorde pas une approbation.
- Evidence historiques sans provenance toujours acceptées ; cohérence du hash
  avec le texte et du lien MITRE avec la référence conservée.

Les contraintes croisées sont exécutées par les validateurs Python ; le seul
type généré `reviewed_on?: string | null` ne suffit pas à les exprimer. La revue
de Student 4 doit conserver ces règles runtime, les types/types de contenu
acceptés et la compatibilité des Evidence historiques. Ne pas renommer les IDs.

La consultation des PR ouvertes du 3 décembre n'a trouvé aucune PR de
synchronisation vers `integration/rihab-student2-cybersoc-ai` (seule la PR #6
`feature/student4-live-fixes` vers `main` était ouverte). La revue du diff généré
demandée par Rihab reste donc en attente de cette PR. Aucun artefact OpenAPI ou
frontend n'a été régénéré par cette intervention.

## Sources utilisables et preview

La démonstration stable utilise les neuf résumés de développement rédigés par le
projet et les incidents synthétiques, explicitement présentés comme tels. Le
lookup CVE offline est aussi une fixture rédigée par le projet, séparée des imports
officiels ; il n'établit pas qu'un incident SSH est vulnérable à ce CVE.

Les données officielles sont importées depuis les sources épinglées et vérifiées,
mais leur revue indépendante n'a pas été accordée :

| Sous-ensemble | État local attendu |
| --- | --- |
| ATT&CK 20.1 | 9 techniques, 23 chunks ; index Qdrant 23 points ; graphe 33 nœuds / 23 arêtes |
| ATT&CK malware | 20 logiciels malware, 20 relations `USES` ; graphe combiné 53 nœuds / 43 arêtes |
| CWE 4.21 | 6 définitions ; graphe 7 nœuds / 4 arêtes |
| CVE/CWE | 2 CVE, 4 assertions de faiblesse, 3 liens dans le sous-ensemble ; graphe 9 nœuds / 7 arêtes |

Vérifications sans promotion du statut des sources :

```powershell
python -m rag.attack_index verify
python -m knowledge_graph.official_stage verify
python -m knowledge_graph.malware_stage verify
python -m knowledge_graph.cwe_stage verify
python -m knowledge_graph.cve_cwe_stage verify
```

Les imports sont des sous-ensembles, pas des bases ATT&CK/CVE/CWE complètes et pas
un miroir NVD. La preview ATT&CK est sélectionnée explicitement par
`RETRIEVAL_CORPUS=official_attack20_1_preview`. Le middleware malware nécessite
`OFFICIAL_MALWARE_GRAPH=1` pour graph/hybrid ; la preview vulnérabilités nécessite
`OFFICIAL_VULNERABILITY_GRAPH=1` et fonctionne en mode graph. Ces options restent
désactivées par défaut. Aucune association vulnérabilité-hôte n'est inférée.
Les manifests, hashes et tests empêchent les mutations silencieuses ; une revue
humaine indépendante des sources reste à réaliser avant de changer leurs statuts.

## Comparaison reproductible de développement

Résultat enregistré dans
[`evaluation/results/integration_development_20261203.json`](../evaluation/results/integration_development_20261203.json).
Même dataset de 12 cas, corpus de 9 documents et `k=3` pour les quatre modes.
SHA-256 du dataset :
`e83e65877b8137e78c2c8ccbe872a90b1a1aad6266b1a4dd6d6100b817847e97`.
Le rapport contient aussi les empreintes du code, du corpus, des fixtures et du
lock d'embeddings, les versions et les résultats par cas.

| Mode | Recall@3 | MRR@3 | Latence médiane locale (ms) |
| --- | ---: | ---: | ---: |
| No-RAG | 0,0000 | 0,0000 | 0,016 |
| Vector | 0,9583 | 0,9444 | 8 253,50 |
| Graph | 1,0000 | 0,9583 | 21,21 |
| Hybrid | 1,0000 | 1,0000 | 8 282,52 |

```powershell
python -m rag.cli evaluate --mode no_rag --top-k 3 --output .cache/check_no_rag.json
python -m rag.cli evaluate --mode vector --top-k 3 --output .cache/check_vector.json
python -m rag.cli evaluate --mode graph --top-k 3 --output .cache/check_graph.json
python -m rag.cli evaluate --mode hybrid --top-k 3 --output .cache/check_hybrid.json
```

Ces scores comparent les références pertinentes étiquetées par le projet ; ce ne
sont pas des scores de classification SLM. Graph utilise des ancres de termes
curées, pas la topologie d'un incident réel pour ces IDs d'évaluation. Les requêtes
et labels ont servi au développement : aucune généralisation indépendante n'est
démontrée. Une passe mesurée par cas après warmup, avec les coûts du chemin local
de retrieval, ne constitue pas un benchmark de charge ni une mesure TTFT.
No-RAG ne fournit aucune Evidence, donc ses scores de retrieval nuls sont attendus.

Le protocole de dataset figé et le runner avec attestation de revue existent déjà
(`evaluation.reviewed_runner`). Le jeu final indépendant, son attestation réelle,
les sorties d'un SLM servi et la revue indépendante du support des réponses ne
sont pas fournis par cette validation. Les fixtures de transport ne doivent pas
être réutilisées pour déclarer ces livrables terminés.

## Validation et responsabilités finales

```powershell
# Offline : aucun opt-in de services.
python -m pytest -c pytest-student3.ini -q -p no:cacheprovider

# Services et artefacts locaux disponibles ; tests synthétiques autorisés.
$env:CYBERSOC_GRAPH_INTEGRATION = '1'
$env:CYBERSOC_EMBEDDING_INTEGRATION = '1'
$env:CYBERSOC_INCIDENT_GRAPH_INTEGRATION = '1'
$env:CYBERSOC_LIVE_RUNNER_INTEGRATION = '1'
python -m pytest -c pytest-student3.ini -q -p no:cacheprovider

python -m rag.export_schemas
git diff --exit-code -- contracts/jsonschema
python -m evaluation.integration_checks --output .cache/integration_after_review.json
```

Le diagnostic doit actuellement signaler la dérive OpenAPI connue ; ne pas
changer les attentes pour le rendre vert. Résultats locaux de la passe finale :

| Exécution | Résultat |
| --- | --- |
| Student 3, services et cache réels, quatre opt-ins activés | **395 passed**, aucun skip |
| Student 3, environnement neuf avec seulement `requirements-rag.txt`, offline | **376 passed, 19 skipped** |
| Student 2, onze modules de tests de la branche commune | **61 passed** |
| Contrats/API/runner/Evidence backend ciblés | **169 passed, 42 skipped, 2 deselected** |
| Diagnostic des frontières agents/backend/OpenAPI | **5 sondes conformes, 1 dérive OpenAPI connue** |
| Export `rag.export_schemas` | Aucun changement de `contracts/jsonschema` |
| Index ATT&CK et quatre graphes officiels, commandes `verify` | Tous vérifiés, aucune approbation accordée |

Les 42 skips backend sont les variantes PostgreSQL non configurées ; les deux
déselections sont les variantes du contrôle OpenAPI déjà vérifié séparément par
le diagnostic. Les 19 skips de la suite offline correspondent aux tests opt-in de
services/embeddings et à la sonde SQLite quand ses dépendances optionnelles sont
absentes. Les 18 tests du nouvel adaptateur canonique sont inclus dans la suite
complète ; ils ne s'ajoutent pas au total de 395.

Le reçu public
[`integration_services_20261203.json`](../evaluation/results/integration_services_20261203.json)
enregistre la portée, les compteurs et les empreintes des nouveaux modules.
Exécution locale Windows : une première passe restreinte empêchait `taskkill`
d'arrêter les descendants appartenant au test. Le contrôle a ensuite passé hors
de cette restriction, ainsi que la suite complète autorisée ; aucune attente de
test n'a été affaiblie. La nouvelle révision n'a pas encore été exécutée dans la
CI Ubuntu hébergée, puisqu'elle n'est pas publiée.

Les tests PostgreSQL, l'interface et les vrais modèles restent des validations
distinctes, même si Rihab dispose déjà de résultats backend/frontend.

- **Student 3 :** publier après revue ces adaptateurs, tests et rapports ; participer
  à la revue du diff de provenance ; mener la comparaison finale lorsque les
  données/revues réelles sont disponibles.
- **Student 4 :** PR de synchronisation OpenAPI/types, autorisation et hook
  d'ingestion depuis le stockage backend, route/vue du graphe canonique, validation
  HTTP/UI et politique de trace avec Rihab.
- **Student 2 / responsable modèle :** vrai `metadata_provider`, SLM configuré,
  classification/confiance issues du modèle, parcours intégré complet et gestion
  du trace parent. Rihab confirme qu'elle prend son provider en charge.
- **Relecteurs :** revue indépendante des sources, pertinence des cas finaux et
  support des réponses générées. Ne pas signer une attestation sans cette revue.

Une démo peut montrer les quatre modes, le graphe synthétique et la conservation
des Evidence dès maintenant. Présenter le nouvel adaptateur canonique comme testé
au niveau service tant que la route de Student 4 n'est pas raccordée ; présenter
les sources officielles comme preview et les scores comme développement. Le
parcours final alerte → modèle → validation humaine → sandbox et le temps total
de cinq minutes doivent être répétés avec l'équipe après intégration.
