# Dépannage

[← Retour au sommaire](../README.md)

## Activer les logs détaillés

Dans `configuration.yaml` :

```yaml
logger:
  default: warning
  logs:
    custom_components.lodgify: debug
```

Puis **Paramètres → Système → Journaux**. Redémarrage nécessaire, ou depuis
**Outils de développement → Actions** :

```yaml
action: logger.set_level
data:
  custom_components.lodgify: debug
```

## Récupérer un diagnostic

**Paramètres → Appareils et services → Lodgify → menu ⋮ → Télécharger les
diagnostics.**

Le fichier est **anonymisé** : clé API, noms, e-mails et téléphones sont
remplacés. Il contient les options, la liste des logements et un échantillon de
réservations et de ménages. C'est le fichier à joindre à une issue.

---

## Problèmes courants

### « Clé API refusée » à la configuration

| Cause | Vérification |
|---|---|
| Clé erronée ou révoquée | Régénère-la dans Lodgify → Paramètres → API publique |
| Offre sans API publique | Le menu « API publique » est-il visible dans Lodgify ? |
| Espace ou saut de ligne collé | Recolle la clé sans espace autour |

Test hors Home Assistant :

```bash
python3 tools/test_lodgify_api.py TA_CLE_API
```

Un `401` ou `403` confirme un problème de clé ou d'abonnement.

### L'intégration demande une nouvelle authentification

La clé a été révoquée ou a expiré côté Lodgify. Une notification apparaît :
clique dessus et saisis la nouvelle clé — les options et l'historique sont
conservés.

### Aucun logement, aucune entité

1. Le script de test renvoie-t-il des logements ?
2. Si oui mais rien dans Home Assistant : logs en `debug`, cherche
   `Réponse Lodgify inattendue` — la forme de la réponse diffère et il faut
   l'ajouter dans `_extract_items` (`api.py`).

### Des champs sont vides (nom du client, nombre de personnes)

Tous les comptes Lodgify ne renvoient pas les mêmes champs. Lance le script de
test : il affiche les **clés réellement présentes** dans tes réservations.
Compare avec le [mapping des champs](lodgify-api.md#mapping-des-champs) et
ouvre une issue avec la liste des clés (sans la clé API ni les données
personnelles).

### Un logement ajouté dans Lodgify n'apparaît pas

Les entités par logement sont créées au chargement.
**Lodgify → menu ⋮ → Recharger.**

### Le ménage d'hier n'apparaît pas

- Option **Historique conservé** à `0` → passe-la à `1` ou `2`.
- Le filtre `DepartureDate` peut échouer sur certains comptes ; l'erreur est
  journalisée en `debug` et ignorée. Cherche `Départs du … indisponibles`.

### Un ménage tombe au mauvais moment

Regarde le champ `schedule_reason` — il explique le placement :

```yaml
action: lodgify.get_cleanings
data:
  start_date: "{{ now().date() }}"
  end_date: "{{ (now() + timedelta(days=7)).date() }}"
response_variable: menages
```

| Raison affichée | Explication |
|---|---|
| `jour du départ` | Cas normal |
| `enchaînement le jour même` | Une arrivée le jour du départ |
| `planifié la veille de l'arrivée` | Option *Report si arrivée lointaine* |
| `… (reporté au jour travaillé suivant)` | Jour chômé |
| `… (avancé au jour travaillé précédent)` | Jour chômé, report impossible avant l'arrivée |
| `… (aucun jour travaillé disponible)` | Contrainte impossible : le jour du départ est conservé |

Détails : [Planification](scheduling.md).

### Un ménage est marqué `tight`

La durée configurée ne rentre pas entre le départ (+ délai) et la limite haute
(fermeture de la plage, ou check-in − marge). Trois leviers : réduire la durée,
réduire la marge, ou élargir la plage de travail — globalement ou pour ce seul
logement.

### Erreurs 429 dans les logs

Trop de requêtes. Augmente l'**intervalle de rafraîchissement** et réduis
l'**historique conservé** (chaque jour = une requête de plus par cycle). Le
client réessaie automatiquement jusqu'à trois fois en respectant `Retry-After`.

### Les évènements ne se déclenchent pas

- **Aucun évènement au premier rafraîchissement** après un démarrage ou un
  rechargement — c'est volontaire.
- Vérifie dans **Outils de développement → Évènements**, en écoutant
  `lodgify_cleaning_new`, puis force `lodgify.refresh` après avoir modifié une
  réservation dans Lodgify.

### Une tâche cochée revient décochée

Le `uid` d'un ménage dépend du logement, de la **date de départ** et de la
réservation. Si la date de départ change dans Lodgify, l'ancien ménage
disparaît et un nouveau apparaît — non coché. C'est le comportement attendu :
le ménage a changé.

### Les identifiants d'entité ne correspondent pas à la documentation

Ils dérivent du nom de l'appareil, donc du nom du logement dans Lodgify.
Vérifie les tiens dans **Outils de développement → États** en filtrant sur
`lodgify`.

---

## Ouvrir une issue utile

Avec ces éléments, un diagnostic prend quelques minutes :

1. Version de Home Assistant et version de l'intégration (`manifest.json`).
2. Le fichier de diagnostic anonymisé.
3. L'extrait de log pertinent en `debug`.
4. Ce que tu attendais et ce que tu as obtenu.
5. Pour un problème de planification : le résultat de `lodgify.get_cleanings`
   pour la période concernée, avec `schedule_reason`.

**Ne joins jamais ta clé API**, ni de nom ou coordonnée de voyageur.

→ <https://github.com/kemathy/ha-lodgify/issues>
