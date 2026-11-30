# Entités

[← Retour au sommaire](../README.md)

L'intégration crée **deux niveaux d'appareils** :

- un appareil **Lodgify** (le compte) qui porte les entités globales ;
- un appareil **par logement**, rattaché au premier.

Les identifiants d'entité sont dérivés du nom de l'appareil. Les exemples
ci-dessous supposent un logement nommé « Gîte du Lac » →
`sensor.gite_du_lac_prochain_depart`. Vérifie les tiens dans **Outils de
développement → États**.

---

## Entités globales

### `calendar.lodgify_menages` — Ménages

Tous les ménages, tous logements confondus.

| | |
|---|---|
| Résumé | `Ménage – <logement>` (+ « (enchaînement) » le cas échéant) |
| Début / fin | Le créneau calculé, avec fuseau horaire |
| Lieu | Nom du logement |
| Description | Priorité, voyageur sortant, nombre de personnes, arrivée suivante, raison de planification, alerte créneau serré |
| `uid` | Identifiant stable du ménage |

Utilisable dans une carte `calendar`, et comme déclencheur via le trigger
`calendar` de Home Assistant (`start` / `end`, avec décalage).

### `todo.lodgify_menages_a_faire` — Ménages à faire

Liste de tâches alimentée automatiquement. Les tâches ne peuvent être ni créées
ni supprimées à la main : elles suivent les réservations. En revanche, elles se
**cochent** — l'état est stocké dans Home Assistant, pas renvoyé à Lodgify.

| | |
|---|---|
| État | Nombre de tâches non cochées |
| Titre d'une tâche | `<logement> – JJ/MM` (+ « (enchaînement) ») |
| Échéance | Le début du créneau |
| Description | Enchaînement, voyageurs, nombre de personnes, créneau horaire, raison de planification, priorité |

**Attributs**

| Attribut | Description |
|---|---|
| `pending_today` | Ménages du jour non encore cochés |
| `done_count` | Nombre de ménages cochés mémorisés |

Les ménages disparus (réservation annulée, décalée) sont automatiquement purgés
de la mémoire des tâches cochées.

![Liste des ménages à faire](../assets/screenshot-todo.png)

### `sensor.lodgify_menages_aujourd_hui` — Ménages aujourd'hui

| | |
|---|---|
| État | Nombre de ménages planifiés aujourd'hui |
| Unité | `ménages` |

**Attributs** : `cleanings` (liste complète, voir
[champs d'un ménage](scheduling.md#champs-produits)), `properties` (noms des
logements), `turnovers` (nombre d'enchaînements).

### `sensor.lodgify_menages_demain` — Ménages demain

Identique, pour le lendemain.

### `sensor.lodgify_prochain_menage` — Prochain ménage

| | |
|---|---|
| État | Horodatage du début du prochain ménage non terminé |
| Classe | `timestamp` |

**Attributs** : tous les champs du ménage concerné.

### `sensor.lodgify_reservations_a_venir` — Réservations à venir

| | |
|---|---|
| État | Nombre de réservations actives se terminant aujourd'hui ou plus tard |
| Unité | `réservations` |

**Attributs** : `bookings` (50 premières), `last_update` (dernier
rafraîchissement réussi).

### `sensor.lodgify_derniere_synchronisation` — Dernière synchronisation

| | |
|---|---|
| État | Horodatage de la dernière synchronisation réussie avec Lodgify |
| Classe | `timestamp` |

### `binary_sensor.lodgify_connexion_api` — Connexion API

| | |
|---|---|
| État | `on` si la dernière synchronisation a réussi, `off` sinon |
| Classe | `connectivity` |

Reste **disponible** quand l'API ne répond pas : c'est justement son rôle de le
signaler à une automatisation.

**Attributs** : `last_success`, `last_attempt`, `last_failure`,
`consecutive_failures`, `last_error`.

Après **4 échecs consécutifs**, une alerte « Lodgify injoignable » apparaît
aussi dans **Paramètres → Réparations** ; elle disparaît seule à la
synchronisation réussie suivante.

### `sensor.lodgify_linge_a_notifier` — Linge à notifier

Créé seulement si le linge est activé. Voir [Linge et blanchisserie](laundry.md).

| | |
|---|---|
| État | Lots dont le préavis est atteint et pas encore notifiés |
| Unité | `lots` |

**Attributs** : `runs`, `next_departure`, `next_notify_by`, `notified_count`.

---

## Entités par logement

![Calendrier natif avec les quatre calendriers Lodgify](../assets/screenshot-calendrier-mois.png)

### `calendar.<logement>_reservations` — Réservations

| | |
|---|---|
| Résumé | Nom du voyageur (ou `Réservation <id>`) |
| Début / fin | Dates d'arrivée et de départ (évènement journée entière) |
| Description | Statut, nombre de personnes, source, téléphone, notes |
| Lieu | Nom du logement |

### `sensor.<logement>_prochaine_arrivee` — Prochaine arrivée

| | |
|---|---|
| État | Horodatage de la prochaine arrivée (heure de check-in si connue) |
| Classe | `timestamp` |

**Attributs** : la réservation complète (voir
[champs d'une réservation](#champs-dune-réservation)).

### `sensor.<logement>_prochain_depart` — Prochain départ

Même principe, avec l'heure de check-out.

### `sensor.<logement>_prochain_menage` — Prochain ménage

| | |
|---|---|
| État | Horodatage du prochain ménage de **ce logement** |
| Classe | `timestamp` |

**Attributs** : tous les champs du ménage.

### `sensor.<logement>_voyageur_actuel` — Voyageur actuel

| | |
|---|---|
| État | Nom du voyageur présent, ou `Personne` |

**Attributs** : la réservation en cours, si elle existe.

> ⚠️ Cette entité expose un nom de personne dans l'historique de Home
> Assistant. Si tu préfères l'éviter, désactive-la dans les paramètres de
> l'entité.

### `binary_sensor.<logement>_occupe` — Occupé

| | |
|---|---|
| État | `on` si une réservation active couvre aujourd'hui |
| Classe | `occupancy` |

Le jour du départ compte comme **libre** (la borne haute est exclue) : un séjour
du 10 au 15 rend le capteur `off` le 15.

### `binary_sensor.<logement>_menage_aujourd_hui` — Ménage aujourd'hui

| | |
|---|---|
| État | `on` si un ménage est planifié aujourd'hui pour ce logement |

**Attributs** : `cleanings` (les ménages du jour pour ce logement).

### `sensor.<logement>_cycle_de_sejour` — Cycle de séjour

| | |
|---|---|
| État | `vacant`, `preparation`, `occupe` ou `menage` |
| Classe | `enum` |
| Rafraîchi | Toutes les minutes, en local |

**Attributs** : `phase`, `since`, `until`, `preheat_hours`, `preheat_start`,
`outdoor_temperature`, `next_arrival`, `next_departure`, `booking_id`,
`next_booking_id`, `guest_name`, `next_guest_name`, `guest_count`,
`target_temperature`.

Voir [Cycle de séjour](stay-automation.md).

### `binary_sensor.<logement>_preparation` — Préparation

| | |
|---|---|
| État | `on` pendant le préchauffage précédant une arrivée |

**Attributs** : identiques au capteur de cycle de séjour. Pratique comme
condition unique dans une automatisation de chauffage.

### `sensor.<logement>_code_acces` — Code d'accès

| | |
|---|---|
| État | `aucun`, `manquant`, `programme` ou `actif` |
| Classe | `enum` |

**Attributs** : `booking_id`, `code`, `provider`, `valid_from`, `valid_until`,
`created_at`, `guest_name`, `arrival`, `departure`, `in_progress`.

> 🔒 `code` et `guest_name` sont marqués **non enregistrés** : ils n'entrent ni
> dans l'historique ni dans le logbook. L'état, lui, ne révèle que le statut.

---

## Champs d'une réservation

Exposés dans les attributs des capteurs de réservation et par le service
`lodgify.get_bookings`.

| Champ | Description |
|---|---|
| `id` | Identifiant Lodgify |
| `property_id` / `property_name` | Logement |
| `arrival` / `departure` | Dates (AAAA-MM-JJ) |
| `status` | `booked`, `tentative`, `open`, `declined`… (en minuscules) |
| `guest_name` / `guest_email` / `guest_phone` | Voyageur, si fourni |
| `guest_count` | Nombre de personnes (adultes + enfants, bébés exclus) |
| `adults` / `children` / `infants` | Détail des voyageurs, lu dans `guest_breakdown` |
| `source` | Canal (Airbnb, Booking.com, direct…) |
| `nights` | Nombre de nuits |
| `total_amount` / `currency` | Montant, si fourni |
| `notes` | Notes de la réservation |
| `rooms` | Noms des chambres / unités |

Les champs absents de la réponse Lodgify valent `null` — c'est normal, tous les
comptes ne renvoient pas les mêmes champs. Voir
[L'API Lodgify](lodgify-api.md#mapping-des-champs).

---

## Entités non créées volontairement

- **Pas de capteur de revenus / taux d'occupation.** Ce sont des indicateurs
  qu'il vaut mieux calculer côté template ou dans un tableau de bord dédié, à
  partir des attributs déjà exposés.
- **Pas d'entité par réservation.** Le nombre d'entités exploserait et elles
  apparaîtraient / disparaîtraient sans cesse. Le calendrier joue ce rôle.
- **Pas de bouton d'écriture vers Lodgify.** L'intégration est en lecture seule
  par choix : un bug de planification ne doit pas pouvoir modifier tes
  réservations réelles.
- **Pas d'entité `climate` propre.** L'intégration n'invente pas un thermostat :
  elle applique une consigne au tien, ou expose la phase pour que tu le fasses.
- **Pas de génération de code de serrure.** Elle mémorise et restitue ; la
  génération appartient à l'intégration de ta serrure.

---

## Carte Lovelace de démarrage

```yaml
type: vertical-stack
cards:
  - type: entities
    title: Ménages
    entities:
      - sensor.lodgify_menages_aujourd_hui
      - sensor.lodgify_menages_demain
      - sensor.lodgify_prochain_menage
      - sensor.lodgify_reservations_a_venir
  - type: todo-list
    entity: todo.lodgify_menages_a_faire
  - type: calendar
    initial_view: listWeek
    entities:
      - calendar.lodgify_menages
```

Une carte par logement :

```yaml
type: entities
title: Gîte du Lac
entities:
  - binary_sensor.gite_du_lac_occupe
  - sensor.gite_du_lac_voyageur_actuel
  - sensor.gite_du_lac_prochain_depart
  - sensor.gite_du_lac_prochaine_arrivee
  - sensor.gite_du_lac_prochain_menage
```
