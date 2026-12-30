> Historical verification dated 2026-12-02, preserved from main. Current state: [2026-12-03 final integration](Aya_final_integration.md).

# Verification Student 3 pour Rihab - 2026-12-02

## Portee exacte

Le commit local de Rihab `e6936f9` n'est pas accessible dans les references
publiees. Les verifications ci-dessous utilisent une composition isolee des
modules de leurs proprietaires, sans fusionner ni modifier le checkout courant :

| Module | Reference publiee inspectee |
| --- | --- |
| Student 3 | feature/aya-answer-evaluation-handoff, `8ee1c44` |
| Student 2 | feature/student2-langgraph, `857aaae` |
| Student 4 | feature/student4-live-fixes, `fc5fac9` |

Ce n'est pas une certification du commit local de Rihab, ni un test complet de
la plateforme deployee. Elle doit rejouer les commandes sur sa branche candidate.
Aucun commit, push, changement de contrat partage ou execution de reponse SOC
n'a ete effectue. Les donnees SQL des tests sont temporaires ; les appels aux
index et graphes existants sont en lecture seule.

## 1. EvidenceProvenance

Le modele cible reste celui confirme le 2026-12-01. Les quatre types officiels
official_attack_excerpt, official_attack_relationship,
official_vulnerability_excerpt et official_cve_cwe_relationship exigent :

- review_status = pending_source_review ;
- validation_status = pinned_snapshot_matched ;
- reviewed_on absent ou null.

project_authored_summary exige development_source_checked, manifest_matched et
une date reviewed_on non nulle au format YYYY-MM-DD. Evidence sans provenance
reste supportee. Les empreintes prouvent une correspondance avec les snapshots
epingles, pas une approbation independante des sources.

La comparaison du schema genere en memoire avec le fichier enregistre confirme
que seul EvidenceProvenance differe ; les chemins API sont identiques. Les
artefacts partages n'ont pas ete regeneres. Student 4 doit coordonner OpenAPI et
types frontend depuis la branche contenant le modele accepte.

## 2. Compatibilite avec le nouveau backend

Les corrections publiees repondent aux problemes identifies precedemment :

- Migration 0003 : unicite de (incident_id, evidence_id), sans renommer les IDs
  stables des sources. La migration doit etre appliquee a la base cible.
- Ajout idempotent : la premiere copie stockee dans un incident est conservee.
  Le score/horodatage stocke ne doit donc pas etre interprete comme le resultat
  frais de chaque nouvelle requete ; l'evaluation conserve les sorties de chaque
  retrieval separement.
- Resultats failed/cancelled : l'incident devient failed, aucune proposition
  n'est laissee en attente d'approbation pour cette investigation.
- check_outcome controle les identifiants du job/incident, les preuves citees et
  la coherence des propositions avant stockage.

Les Evidence et leurs metadonnees sont compatibles avec ces controles. Aucune
modification de leur structure ou des identifiants de source n'est necessaire
pour ces corrections. Les tests de stockage et du runner corriges passent dans
la composition isolee, sous reserve du blocage OpenAPI connu.

Student 2 preserve maintenant retrieved_evidence, demande include_provenance=True
et propage trace_id. Pour reconstruire une Evidence depuis ce dictionnaire JSON,
utiliser la validation JSON, par exemple :

```python
Evidence.model_validate_json(json.dumps(item))
```

Le modele strict attend un datetime en validation Python ; une chaine ISO issue
de model_dump(mode="json") doit etre deserialisee dans le mode JSON approprie.
Le runner doit retourner les objets Evidence complets avec les memes IDs que le
resultat et les propositions, pas seulement une liste d'IDs.

## 3. Modes prets et configuration

| Mode outil | Etat verifie localement | Prerequis |
| --- | --- | --- |
| no_rag | Appel reel passe, contexte vide attendu | Aucun service de retrieval |
| vector | Appel reel passe, provenance et trace conservees | Qdrant, collection initialisee, runtime requirements-vector.txt et cache du modele epingle |
| graph | Appel reel passe, provenance et trace conservees | Neo4j et namespace de demonstration initialise |
| hybrid | Appel reel passe, provenance et trace conservees | Les prerequis vector et graph |

Les outils d'integration sont rag.tools.rag_tool pour no_rag/vector/hybrid et
rag.tools.knowledge_graph_tool pour graph. Student 2 traduit deja vector_rag,
graph_rag et hybrid_rag vers ces valeurs ; aucun renommage public n'est requis.
Il s'agit d'outils Python avec workers, pas d'un nouvel endpoint HTTP RAG.

Les services utilises ici sont les Qdrant 1.12.6 et Neo4j 5.26 existants du projet
compose.rag.yml. Leur fonctionnement ne certifie pas une autre instance, un autre
volume ou un deploiement Qdrant authentifie : y verifier QDRANT_API_KEY et les
identifiants Neo4j. Ne pas effacer de volumes pour resoudre un conflit de ports.

Le parcours reel LangGraph -> outil -> validation check_outcome du backend a
egalement passe pour no_rag et graph_rag. Pour ce controle de transport seulement,
classification/confidence/model_id etaient des fixtures explicites : aucun SLM
n'a ete appele. Les appels reels vector/hybrid ont passe separement avec le
runtime d'embeddings epingle ; leur parcours complet via LangGraph reste a
rejouer dans l'environnement commun disposant de toutes les dependances.
L'installation supplementaire d'embeddings dans l'environnement jetable a ete
interrompue pendant un telechargement tres lent, sans modifier le venv utilisateur.

## 4. Sources officielles et graphes

Les controles en lecture seule suivants correspondent aux empreintes epinglees :

| Composant | Contenu du sous-ensemble | Statut |
| --- | --- | --- |
| ATT&CK 20.1 | 9 techniques, 23 chunks, index Qdrant de 23 points et graphe de 33 noeuds/23 relations | Verifie techniquement, preview opt-in |
| Malware ATT&CK | 20 logiciels et 20 relations USES, graphe de 53 noeuds/43 relations | Verifie techniquement, preview opt-in graph/hybrid |
| CWE 4.21 | 6 definitions, graphe de 7 noeuds/4 relations | Staging verifie |
| CVE/CWE | 2 CVE, 4 assertions de faiblesse dans les sources, 3 liens vers les CWE du sous-ensemble ; graphe de 9 noeuds/7 relations | Staging verifie, lookup explicite graph opt-in |

Ce sont des sous-ensembles importes depuis les sources officielles epinglees,
pas les catalogues complets et pas une synchronisation NVD. Les donnees restent
pending_source_review. Verifier les hashes ou les graphes n'accorde aucune revue
independante, preuve de fraicheur ou autorisation de production.

Configuration serveur, desactivee par defaut :

- RETRIEVAL_CORPUS=official_attack20_1_preview pour les techniques officielles.
- OFFICIAL_MALWARE_GRAPH=1 avec ce profil pour les relations malware en graph/hybrid.
- OFFICIAL_VULNERABILITY_GRAPH=1 avec ce profil pour CVE/CWE en graph uniquement.

Le profil development conserve neuf resumes rediges pour le projet et des
incidents synthetiques. Le Threat Intelligence tool en mode offline utilise des
fixtures redigees, distinctes des imports officiels. Le mode live, optionnel et
borne, n'a pas ete appele ici. Une relation de connaissance n'est pas une preuve
qu'un hote observe est infecte ou vulnerable.

Le graphe d'incidents et l'adaptateur de visualisation utilisent encore les IDs
synthetiques demo-inc-ssh/demo-inc-phishing. Les IDs reels du backend doivent
etre relies par une ingestion autorisee et idempotente ; ne pas remplacer les
IDs reels par les IDs de demonstration pour faire passer une integration.

## 5. Resultats des tests et commandes recommandees

Sur la composition publiee, Windows/Python 3.11 :

- Student 3 complet, dependances de base : 326 passed, 12 skipped. Les skips
  concernent les integrations/services ou dependances optionnelles.
- Student 2 publie : 54 passed. Le chiffre 61 de Rihab concerne son autre commit
  local ; ces deux resultats ne portent pas sur la meme version exacte.
- Backend cible, correctifs et Live Events : 207 passed, 80 skipped, 1 failed,
  1 deselected. L'echec est test_openapi_file_is_up_to_date[sqlite] ; PostgreSQL
  n'a pas ete lance ici. Le test reseau Windows de serveur injoignable a ete
  deselectionne apres avoir bloque le premier lancement global.
- Appels reels locaux : les quatre modes de retrieval et CVE offline passent.
- Verification des quatre graphes officiels et de l'index ATT&CK : passe.

Un premier lancement global interrompu ne constitue pas une suite complete
reussie. Les resultats ci-dessus sont les lancements cibles termines. Il n'y a
pas de nouveau resultat scientifique ni de validation HTTP/UI/SLM de bout en bout.

A rejouer sur la branche d'integration exacte, depuis sa racine :

```powershell
$env:RETRIEVAL_CORPUS = 'development'
$env:OFFICIAL_MALWARE_GRAPH = '0'
$env:OFFICIAL_VULNERABILITY_GRAPH = '0'
$env:HF_HUB_OFFLINE = '1'
python -m pytest -c pytest-student3.ini -q -p no:cacheprovider
python -m rag.model_lock verify
python -m rag.status --output .cache/student3_status.json
python -m rag.demo --output .cache/student3_demo.json
```

Pour activer les tests optionnels, il faut les services et le cache verifies :

```powershell
$env:CYBERSOC_GRAPH_INTEGRATION = '1'
$env:CYBERSOC_EMBEDDING_INTEGRATION = '1'
python -m pytest -c pytest-student3.ini -q -p no:cacheprovider
python -m knowledge_graph.official_stage verify
python -m knowledge_graph.malware_stage verify
python -m knowledge_graph.cwe_stage verify
python -m knowledge_graph.cve_cwe_stage verify
python -m rag.attack_index verify
```

Rejouer aussi la CI Student 2, les tests Student 4 evidence_per_incident,
failed_results, runner_checks, runner_output_in_store, Live Events, loader et
settings, puis la CI PostgreSQL/migrations. Apres accord Student 4, regenerer
OpenAPI/types frontend, verifier la difference, typechecker et tester le frontend,
puis rejouer le controle OpenAPI sans le contourner.

## Conclusion pour l'integration

Les composants RAG/KG/TI sont techniquement prets pour leur branche d'integration
avec les prerequis ci-dessus. Les corrections backend ne demandent pas de
nouvelle structure Evidence ni de nouveaux IDs de source cote Student 3.

Restent a finaliser : les artefacts partages, le vrai runner branche sur le
backend avec metadonnees issues du modele, les liens Neo4j des incidents reels,
le parcours UI/evenements complet, la revue des sources officielles et
l'evaluation finale independante. Aya reste responsable de l'adaptation de
l'ingestion du graphe et des evaluations retrieval/evidence, en coordination avec
les proprietaires. Le projet complet n'est donc pas declare termine.

Document prepare localement pour revue ; aucune publication automatique.
