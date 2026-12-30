# Graphe des incidents canoniques — raccordement Student 4

État du 3 décembre 2026, sur `feature/aya-final-integration`, base commune
`e6936f9`. Implémentation : `knowledge_graph/canonical_incidents.py`.

Cet adaptateur Python interne conserve les identifiants du backend et écrit une
topologie d'incident dans un namespace distinct des graphes de démonstration et
des sources officielles. Il n'ajoute aucune route HTTP, aucun outil exécutable par
un modèle et aucun nouveau champ aux contrats publics.

## Mapping explicite

| Donnée persistée par le backend | Stockage Neo4j | Projection publique existante |
| --- | --- | --- |
| `Incident.incident_id` | `SOCIncident.id` | `IncidentGraphResult.incident_id` |
| Identifiant `alert_id` renvoyé par `SqlStore.add_alert` | `Alert.id` | Nœud `Alert`, `data.entity_id` |
| `AlertEvent.event_id` | `SOCEvent.id`, `Alert.event_id` | Interne, pas un nouveau type de nœud public |
| `Incident.alert_ids` | Liste des **event IDs** de l'incident | Sert à vérifier la couverture exacte des bindings |
| `AlertEvent.alert.source_ip` | `IP.id`, `IP -SOURCE_OF-> Alert` | Types existants `IP` et `SOURCE_OF` |
| `AlertEvent.alert.target_host_id` | `Host.id`, `Alert -TARGETS-> Host` | Types existants `Host` et `TARGETS` |

`SOCIncident -HAS_ALERT-> Alert -FROM_EVENT-> SOCEvent` reste interne.
`AlertBinding` associe explicitement un `alert_id` backend à l'événement persisté.
L'adaptateur ne déduit jamais qu'un alert ID est égal à un event ID. Le snapshot
doit couvrir exactement les événements de l'incident, sans doublon, avec au plus
100 alertes. Les identifiants sont conservés tels quels, y compris des apostrophes.

Il n'invente ni utilisateur, ni technique, ni malware, ni vulnérabilité à partir du
titre d'une alerte. Le résumé brut de l'événement n'est pas copié dans le graphe ;
un hash de l'événement validé permet de détecter une réécriture de son identité.
Ce hash peut inclure des données confidentielles à faible entropie : garder les
propriétés internes et les accès DB privés, sans les exposer au navigateur.

## Autorisation et initialisation

Le namespace par défaut est `student3_soc_incidents_v1`, configurable via
`NEO4J_INCIDENT_NAMESPACE`. Seuls les noms `student3_soc_[a-z0-9_]{1,65}` sont
acceptés. Les anciens namespaces de démonstration et de sources sont refusés.
Les scopes synthétique et réel ne peuvent pas être mélangés dans un namespace.

Les lectures, écritures et créations de schéma sont refusées par défaut. Le
serveur fournit des fonctions d'autorisation qui doivent retourner exactement
`True` pour l'opération et l'identifiant demandés. Une propriété JSON
`authorized: true` ne donne aucun droit et est rejetée. Ces fonctions doivent
consulter le contexte authentifié et les droits de l'application ; ne jamais les
construire à partir d'une décision du modèle ou d'un booléen client.

L'initialisation privilégiée est séparée de l'ingestion :

```python
from knowledge_graph.canonical_incidents import (
    AlertBinding, IncidentSnapshot, connect_canonical_graph,
)

# server_write_policy et server_read_policy viennent de l'application authentifiée.
# write_policy(operation, identity): opération "schema" + namespace OU "ingest" + incident_id.
# read_policy(incident_id): droit de consulter cet incident précis.
graph = connect_canonical_graph(
    write=True, authorize_write=server_write_policy,
    authorize_read=server_read_policy,
)
try:
    # Opérateur de déploiement uniquement, une fois. Pas dans chaque requête HTTP.
    graph.initialize(synthetic=False)

    # Charger incident et (alert_id, event) depuis le stockage backend autorisé.
    # persisted_bindings ne provient pas directement du corps JSON du client.
    snapshot = IncidentSnapshot(
        incident=persisted_incident,
        alerts=[AlertBinding(alert_id=alert_id, event=event)
                for alert_id, event in persisted_bindings],
        synthetic=False,
    )
    receipt = graph.ingest(snapshot)
finally:
    graph.close()
```

Les noms `server_write_policy`, `persisted_incident` et `persisted_bindings` sont
des points de raccordement à implémenter côté backend, pas des fonctions déjà
fournies par Student 3. Après l'initialisation, employer les identifiants DB de
l'application sans privilège de schéma. `NEO4J_INGEST_USER/PASSWORD` sont utilisés
pour les connexions d'écriture et `NEO4J_READ_USER/PASSWORD` pour les lectures,
avec le repli existant `NEO4J_USER/PASSWORD`. Les vrais droits Neo4j et la gestion
des secrets restent nécessaires : le namespace et les callbacks ne sont pas une
isolation multi-tenant imposée par la base.

## Lecture bornée pour la route de Student 4

```python
graph = connect_canonical_graph(authorize_read=server_read_policy)
try:
    result = graph.read_incident_graph(
        persisted_incident.incident_id, correlation_id,
        trace_id=trace_id, max_nodes=100, max_edges=200,
    )
finally:
    graph.close()
```

Le résultat réutilise `knowledge_graph.view_contracts.IncidentGraphResult`,
avec `result.nodes`, `result.edges`, `result.truncated`. Limites maximales :
500 nœuds, 1 000 arêtes. Seuls les `Alert`, `IP` et `Host` de cet incident sont
projetés ; partager une IP ou un host ne fait pas apparaître les alertes d'un
autre incident. Les requêtes Cypher sont fixes et paramétrées, avec timeout de
1 à 60 secondes issu de la configuration existante.

Student 4 conserve la responsabilité de l'existence de l'incident, des droits
HTTP, du traitement des erreurs, de l'appel hors de la boucle async si nécessaire,
et de la route proposée `GET /api/v1/incidents/{id}/graph`. Un incident autorisé
sans topologie ingérée retourne une vue vide ; il ne faut pas remplacer son ID
par `demo-inc-ssh`. L'appel HTTP et le frontend ne sont pas encore raccordés par
ce changement. Aucune migration ni suppression des graphes existants n'est faite.

Le `GraphStore` RAG existant conserve ses sources/fixtures : ce nouvel adaptateur
n'y substitue pas automatiquement la topologie réelle. Le retour de journaux
réels comme Evidence et leur provenance demandera un contrat de source explicite ;
aucune provenance MITRE ou approbation de source n'est fabriquée pour ces logs.

## Idempotence et validations

L'ingestion verrouille le marqueur du namespace pendant une transaction atomique
et utilise `MERGE`. Répéter la même ingestion ne crée pas de doublons, y compris
avec deux appels concurrents. Une réaffectation d'événement/alerte, une mutation
d'événement, un retrait d'événement, une date de création changée ou une mise à
jour antérieure au snapshot déjà stocké est rejetée. Une erreur annule l'écriture.
Le reçu compte des alertes upsertées, pas des créations, et n'accorde aucune
approbation de source.

```powershell
# Services Neo4j démarrés ; autorise uniquement les namespaces synthétiques de tests.
$env:CYBERSOC_INCIDENT_GRAPH_INTEGRATION = '1'
python -m pytest -c pytest-student3.ini tests/test_canonical_incidents.py -q -p no:cacheprovider
```

Les tests réels couvrent les IDs effectivement générés par `SqlStore.add_alert`
dans SQLite temporaire, l'idempotence, les écritures concurrentes, l'isolation
d'incident, les limites et les rejets atomiques. Chaque test utilise un namespace
aléatoire `student3_soc_test_<uuid>` et nettoie seulement ce namespace après avoir
vérifié son format. Aucun incident réel ni volume Docker n'est supprimé.
