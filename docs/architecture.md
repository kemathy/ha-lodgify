# Architecture

[← Retour au sommaire](../README.md)

Document destiné aux développeurs. Il décrit l'organisation du code, le flux de
données et les décisions de conception — y compris celles qui pourraient
surprendre.

> Conception et rédaction : **Claude** (Anthropic), modèle `claude-opus-5`,
> session Cowork. Les « décisions de conception » plus bas sont donc des choix
> explicites, pas des accidents d'implémentation : elles sont documentées pour
> pouvoir être remises en cause en connaissance de cause.

---

## Carte des modules

```text
custom_components/lodgify/
├── __init__.py        Mise en place / retrait de l'entrée, enregistrement des services
├── api.py             Client HTTP Lodgify (aiohttp), erreurs typées, pagination
├── models.py          Normalisation des réponses JSON → Booking / Cleaning
├── scheduling.py      Moteur de planification (CleaningRules, plan_slot, build_cleanings)
├── stay.py            Cycle de séjour : phases, préchauffage, consignes
├── coordinator.py     DataUpdateCoordinator : polling, agrégation, diff → évènements
├── stay_manager.py    Coordinateur local à la minute : phases, chauffage, codes
├── entity.py          Classes de base (appareil global / appareil logement)
├── calendar.py        calendar.*  — réservations par logement, ménages global
├── sensor.py          sensor.*    — 4 capteurs globaux + 6 par logement
├── binary_sensor.py   binary_sensor.* — occupé, ménage aujourd'hui, préparation
├── todo.py            todo.*      — liste de ménages, état persisté localement
├── config_flow.py     Flux de configuration + options (menu à 4 entrées)
├── diagnostics.py     Export de diagnostic anonymisé
├── manifest.json      Métadonnées de l'intégration
├── services.yaml      Description des services pour l'interface
├── strings.json       Chaînes source
└── translations/      fr.json, en.json
```

### Dépendances entre modules

```mermaid
graph TD
    init["__init__.py"] --> coord[coordinator.py]
    init --> platforms["calendar / sensor /<br/>binary_sensor / todo"]
    coord --> api[api.py]
    coord --> models[models.py]
    coord --> sched[scheduling.py]
    sched --> models
    init --> stayc[stay_manager.py]
    stayc --> coord
    stayc --> stay[stay.py]
    stay --> models
    platforms --> entity[entity.py]
    platforms --> coord
    entity --> coord
    cf[config_flow.py] --> api
    cf --> sched
    diag[diagnostics.py] --> coord
```

Deux règles tenues volontairement :

- **`models.py`, `scheduling.py` et `stay.py` n'importent rien de Home
  Assistant.** Ce sont du Python pur, testables en isolation, sans instance HA.
  C'est là que vit toute la logique métier — donc la partie qu'il faut pouvoir
  tester vite.
- **Les plateformes ne parlent jamais à l'API.** Elles lisent uniquement
  `coordinator.data`. Une seule source de vérité, un seul cycle de
  rafraîchissement.

---

## Flux de données

```mermaid
sequenceDiagram
    participant HA as Home Assistant
    participant C as LodgifyCoordinator
    participant A as LodgifyClient
    participant L as API Lodgify
    participant S as scheduling.py
    participant E as Entités

    HA->>C: async_config_entry_first_refresh()
    C->>A: async_get_properties()
    A->>L: GET /v2/properties
    L-->>A: logements
    C->>A: async_get_bookings("Current")
    C->>A: async_get_bookings("Upcoming")
    A->>L: GET /v2/reservations/bookings
    L-->>A: réservations
    loop aujourd'hui + days_back
        C->>A: async_get_bookings("DepartureDate", jour)
    end
    C->>C: normalize_* + filtrage horizon
    C->>S: build_cleanings(bookings, properties, rules_for)
    S-->>C: liste de Cleaning
    C->>C: diff avec l'instantané précédent
    C-->>HA: fire lodgify_booking_* / lodgify_cleaning_*
    C-->>E: LodgifyData (properties, bookings, cleanings)
```

### Coût par rafraîchissement

| Appel | Nombre |
|---|---|
| `/v2/properties` | 1 (+1 par tranche de 50 logements) |
| `/v2/reservations/bookings?stayFilter=Current` | 1 (+1 par tranche de 50) |
| `…&stayFilter=Upcoming` | idem |
| `…&stayFilter=DepartureDate&stayFilterDate=…` | 1 pour aujourd'hui + 1 par jour d'historique |

Configuration par défaut (15 min, 2 jours d'historique) ≈ **6 requêtes toutes
les 15 minutes**, soit une vingtaine par heure.

---

## Structure de données

```python
@dataclass
class LodgifyData:
    properties: dict[str, dict]   # id logement → {id, name, check_in, check_out, …}
    bookings: list[Booking]       # normalisées, filtrées sur l'horizon
    cleanings: list[Cleaning]     # calculées, triées par début
    last_success: datetime | None
```

`Booking` et `Cleaning` sont des dataclasses `slots=True` avec une méthode
`as_dict()` — c'est cette forme sérialisable qui alimente les attributs
d'entité, les réponses de service et les évènements. Un seul endroit à modifier
pour ajouter un champ visible partout.

---

## Normalisation des réponses Lodgify

`models.py` ne fait jamais confiance à la forme du JSON. Trois fonctions le
gèrent :

- `pick(data, *names)` — cherche plusieurs orthographes d'une clé, insensible à
  la casse. `pick(raw, "property_id", "propertyId", "house_id")` ;
- `parse_date` — accepte `2026-08-14`, `2026-08-14T00:00:00`, avec ou sans `Z` ;
- `parse_time` — accepte `16:00`, `16:00:00`, ou un horodatage complet.

**Pourquoi** : selon l'endpoint, la version et le compte, Lodgify renvoie tantôt
`snake_case`, tantôt `camelCase`, et certains champs sont absents. Une
normalisation stricte casserait chez un utilisateur sur deux. Voir
[L'API Lodgify](lodgify-api.md#mapping-des-champs).

Une réservation sans identifiant est ignorée ; une réservation sans date de
départ est ignorée à l'étape suivante (le coordinateur), puisqu'elle ne peut
produire ni ménage ni évènement exploitable.

---

## Le moteur de planification

Isolé dans `scheduling.py`, sans dépendance à Home Assistant.

```python
CleaningRules          # les réglages résolus, avec héritage global → logement
plan_slot(...) -> Slot # un départ → un créneau (jour, début, fin, raison, tight)
build_cleanings(...)   # la liste complète, à partir des réservations
```

`CleaningRules.from_options(options, base)` construit les règles depuis un dict
d'options en héritant d'un jeu de base. C'est ce qui rend les surcharges par
logement triviales : les règles globales servent de `base`, la surcharge ne
porte que les clés modifiées.

L'algorithme complet est documenté côté utilisateur dans
[Planification](scheduling.md) — la même description vaut pour le code, les
noms de variables suivent le vocabulaire du document.

---

## Génération des évènements

Le coordinateur conserve deux instantanés : `_previous` (dict `id → Booking`) et
`_previous_cleanings` (ensemble d'`uid`). À chaque rafraîchissement, il compare
et émet les évènements correspondants.

Le tout premier rafraîchissement **n'émet rien** (`_first_run`) : sans cela,
chaque redémarrage de Home Assistant déclencherait une notification par
réservation existante.

Une réservation disparue n'émet `lodgify_booking_cancelled` que si son départ
était encore à venir — sinon elle sort simplement de l'horizon, ce qui n'est pas
une annulation.

---

## Entités

Deux classes de base dans `entity.py` :

| Classe | Appareil | Identifiant unique |
|---|---|---|
| `LodgifyBaseEntity` | Lodgify (le compte) | `<entry_id>_<clé>` |
| `LodgifyPropertyEntity` | Un logement, `via_device` du compte | `<entry_id>_<property_id>_<clé>` |

Les entités par logement sont créées **au moment du setup**, à partir de
`coordinator.data.properties`. Ajouter un logement dans Lodgify demande donc un
rechargement de l'intégration. C'est un compromis assumé : la découverte
dynamique d'entités ajouterait un registre à maintenir pour un évènement qui se
produit quelques fois par an.

### La liste de tâches

`todo.py` est la seule entité avec un état propre : les `uid` cochés, dans un
`Store` Home Assistant (`.storage/lodgify.<entry_id>.todo`). À chaque
sauvegarde, les `uid` qui ne correspondent plus à aucun ménage sont purgés — la
mémoire ne grossit pas indéfiniment.

L'entité s'enregistre sur le coordinateur (`coordinator.todo_entity`) pour que
le service `lodgify.mark_cleaning` puisse l'atteindre sans passer par le
registre d'entités.

---

## Deux coordinateurs, deux rythmes

`LodgifyCoordinator` interroge l'API toutes les 15 minutes.
`LodgifyStayCoordinator` recalcule les phases de séjour **toutes les minutes**,
sans aucun appel réseau, à partir des données déjà en mémoire.

Pourquoi les séparer : une phase change à une heure précise (le préchauffage
démarre à 07 h 00, pas « quelque part dans le prochain quart d'heure »). Aligner
le cycle sur le polling ajouterait jusqu'à 15 minutes de retard sur un
changement de consigne, pour aucun gain.

Les entités du cycle héritent de `LodgifyStayListenerMixin`, qui les abonne au
second coordinateur en plus du premier.

## Décisions de conception

**Le chauffage n'est jamais coupé.** La phase `vacant` applique une consigne
hors-gel, pas un arrêt, et la transition se fait après le ménage — pas au départ
du client. Remonter un logement froid et humide coûte davantage que le maintien,
et faire travailler quelqu'un à 12 °C n'est pas une économie.

**Codes d'accès : mémoriser, pas générer.** L'intégration ne sait pas quelle
serrure tu as. Elle fournit l'évènement, le stockage et la restitution ; la
génération appartient à l'intégration de la serrure. Le code est stocké dans un
attribut **non enregistré**, donc absent de l'historique et du logbook.

**Lecture seule.** L'API Lodgify permet de créer et modifier des réservations.
L'intégration ne le fait pas. Un bug de planification ne doit jamais pouvoir
toucher des réservations réelles ; et « prévenir le ménage » n'a besoin
d'aucune écriture.

**Ménages déduits, pas synchronisés.** Le module Tâches de Lodgify n'a pas
d'API publique. Plutôt que de dépendre d'un endpoint non documenté susceptible
de disparaître, l'intégration reconstruit l'information depuis les
réservations — qui, elles, sont une API stable et documentée.

**Un seul calendrier de ménages.** Un calendrier par logement multiplierait les
entités sans servir le cas d'usage principal : l'équipe de ménage veut *sa*
liste, pas une liste par logement. Le filtrage par logement reste possible via
`property_id` dans les services.

**Pas de webhooks.** Lodgify propose des webhooks (`/webhooks/v1/subscribe`),
mais ils exigent une URL publique joignable — ce que la plupart des
installations Home Assistant n'ont pas. Le polling à 15 minutes est suffisant
pour un usage « prévenir le ménage ». Un support optionnel des webhooks reste
une évolution possible.

**Aucune dépendance Python.** `aiohttp` est fourni par Home Assistant. Zéro
dépendance = zéro conflit de version, installation instantanée.

**Défensif partout.** Les réponses Lodgify varient d'un compte à l'autre. Le
code préfère un champ `null` à une exception : une intégration qui se charge
avec des données partielles est plus utile qu'une intégration qui refuse de
démarrer.

---

## Points d'extension

| Envie | Où intervenir |
|---|---|
| Nouveau capteur | `sensor.py` — hériter de `LodgifyBaseEntity` ou `LodgifyPropertyEntity` |
| Nouvelle règle de planification | `scheduling.py` : champ dans `CleaningRules`, logique dans `plan_slot`, champ dans le formulaire `_schedule_schema` de `config_flow.py`, libellés dans `translations/` |
| Nouvelle règle de cycle de séjour | `stay.py` : champ dans `StayRules`, logique dans `compute_stay`, champ dans `_stay_schema` + `STAY_DEFAULTS`, clé dans `global_stay_rules` |
| Nouveau champ de réservation | `models.py` : `normalize_booking` + `Booking.as_dict()` — il se propage automatiquement partout |
| Nouvel endpoint Lodgify | `api.py` : méthode `async_*`, puis appel dans `coordinator._async_update_data` |
| Support des webhooks | Nouvelle vue HTTP + `async_get_bookings` ciblé, en gardant le polling en filet de sécurité |

Toute modification du moteur de planification doit s'accompagner d'un test dans
`tests/test_scheduling.py` : c'est du Python pur, un test coûte trois lignes.

Voir [Développement](development.md).
