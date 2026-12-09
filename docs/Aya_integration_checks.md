# Diagnostic reproductible des interfaces Student 3

État actualisé au 3 décembre : la branche commune publiée
`integration/rihab-student2-cybersoc-ai` (`e6936f9`) a maintenant été vérifiée
directement : cinq sondes passent, seule `EvidenceProvenance` diffère dans OpenAPI.
Les constats sur l'ancien `main` ci-dessous sont historiques. Voir
[le bilan courant](Aya_final_integration.md) pour les tests réels des quatre modes
via LangGraph et le nouvel adaptateur du graphe canonique.

Cette commande sert a verifier les interfaces RAG/agents/backend sur le checkout
ou elle est executee. C'est un outil operateur de diagnostic, pas un agent SOC,
un benchmark, une approbation de sources ou une certification de deploiement.

## Execution

Depuis la racine du depot, dans l'environnement de validation :

```powershell
python -m pip install -r requirements-rag.txt -r backend/requirements.txt
python -m evaluation.integration_checks --output .cache/integration_checks_01.json
```

Le fichier de sortie doit etre nouveau. Une sortie existante n'est jamais
ecrasee ; choisir un autre nom pour la verification suivante. Les empreintes
des fichiers de code concernes sont incluses pour comparer les versions.

## Ce qui est controle

| Controle | Condition attendue |
| --- | --- |
| evidence_across_incidents | Deux incidents peuvent associer le meme evidence_id sans perdre leurs preuves |
| evidence_same_incident | Rejouer l'ajout d'une preuve ne cree pas de doublon |
| failed_investigation | Un resultat failed conserve un job failed et un incident failed |
| cancelled_investigation | Un resultat cancelled ne resout pas l'incident ; l'incident devient failed selon le contrat backend actuel |
| openapi_consistency | Le schema genere en memoire correspond au fichier partage, sans regeneration |
| agent_evidence_handoff | Les quatre modes transmettent le bon mode interne, provenance/trace et les objets Evidence complets avec leurs IDs |

Les controles backend utilisent un nouveau SQLite en memoire pour chaque cas,
avec des alertes et des preuves synthetiques. La factory recoit explicitement
sqlite+pysqlite:// : DATABASE_URL n'est pas utilise pour les connexions. Les
migrations ne sont appliquees qu'a ces bases temporaires, qui sont ensuite fermees.
L'application OpenAPI est construite avec ce store temporaire et un runner mock
explicite ; aucun runner configure dans l'environnement n'est charge.

Le controle agent appelle investigation_agent avec des outils de retrieval
synthetiques remplaces temporairement, puis restaures meme en cas d'exception.
Le chemin Threat Intelligence est bloque dans cette sonde. Cela n'est pas une
execution reelle de LangGraph, de son checkpointer, d'un SLM ou d'une action SOC.
Le script doit etre lance dans son propre processus, pas importe dans un serveur
en train de traiter de vrais incidents.

Le script ne lit pas .env, ne lance aucun service, ne contacte pas Qdrant/Neo4j,
ne modifie aucun artefact OpenAPI/types frontend et n'execute aucune proposition.
Les messages d'exception ne sont pas recopies dans le rapport ; ils peuvent
contenir des URLs, donnees ou identifiants sensibles.

## Interpretation

- passed : la sonde correspondante respecte les attentes avec les fixtures.
- failed : une incompatibilite est detectee ou la sonde rencontre une erreur.
- blocked : un composant/dependance n'est pas disponible dans ce checkout.

Codes de sortie : 0 si toutes les sondes passent ; 1 si au moins une echoue ;
2 si des composants sont indisponibles sans autre echec. all_checks_passed ne
constitue jamais une validation complete de la plateforme. Une dependance absente
ne produit pas de faux succes, et un ImportError de code incompatible est distingue
d'un module simplement absent.

Sur main a caa0a6e, avant integration des correctifs de Student 4 et des agents,
le diagnostic trouve quatre echecs de stockage/statut, OpenAPI conforme et agent
absent. Ce resultat est attendu pour cette ancienne combinaison ; ne pas modifier
les attentes simplement pour rendre le rapport vert.

La sonde a aussi ete executee sur une copie isolee des versions publiees suivantes :

- Student 3 : 8ee1c44 ;
- Student 2 : 857aaae ;
- Student 4 : fc5fac9.

Resultat : cinq sondes passent ; seule la derive OpenAPI EvidenceProvenance reste
en echec. Ce n'est pas le commit local e6936f9 de Rihab et ce n'est pas une fusion
publiee. Les corrections du backend sont detectees sans renommer les preuves.

## Tests et integration de la commande

```powershell
python -m pytest -c pytest-student3.ini tests/test_integration_checks.py -q -p no:cacheprovider
python -m pytest -c pytest-student3.ini -q -p no:cacheprovider
```

Les tests couvrent la perte des objets Evidence, la restauration des outils
remplaces, les dependances absentes, les imports incompatibles, la non-divulgation
des erreurs et l'utilisation exclusive de SQLite temporaire. Ce dernier controle
est optionnel si les dependances backend ne sont pas installees ; il ne fait pas
installer les dependances Student 2 dans la CI Student 3.

La CI execute les tests de la sonde, pas la commande comme un nouveau gate de
deploiement : main n'a pas encore tous les composants integres. Rihab/Student 4
peuvent rejouer la commande avant/apres leurs correctifs et conserver les rapports
dans .cache. Les tests reels Qdrant/Neo4j, le parcours UI/WebSocket, PostgreSQL et
l'evaluation des reponses SLM restent des validations distinctes.

Cette addition ne modifie ni les payloads publics ni les implementations agents,
backend ou frontend. Elle est laissee locale pour revue et publication manuelle.
