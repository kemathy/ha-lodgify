# Services & évènements

[← Retour au sommaire](../README.md)

## Services

Les services sont enregistrés au chargement de la première entrée Lodgify et
agissent sur **toutes** les entrées configurées.

---

### `lodgify.get_cleanings`

Renvoie les ménages planifiés sur une période. C'est le service à utiliser pour
composer un message au personnel de ménage.

| Paramètre | Type | Défaut | Description |
|---|---|---|---|
| `start_date` | date | aujourd'hui | Premier jour inclus |
| `end_date` | date | `start_date` + 7 j | Dernier jour inclus |
| `property_id` | texte | — | Limiter à un logement |

> Le filtrage porte sur le **jour de planification** du ménage (`date`), pas sur
> le jour du départ.

**Appel**

```yaml
action: lodgify.get_cleanings
data:
  start_date: "{{ (now() + timedelta(days=1)).date() }}"
  end_date: "{{ (now() + timedelta(days=1)).date() }}"
response_variable: menages
```

**Réponse**

```yaml
count: 2
cleanings:
  - uid: clean-10-2026-08-20-1
    property_id: "10"
    property_name: Gîte du Lac
    date: "2026-08-20"
    departure_date: "2026-08-20"
    start: "2026-08-20T10:00:00+02:00"
    end: "2026-08-20T13:00:00+02:00"
    duration_minutes: 180
    deadline: "2026-08-20T15:00:00+02:00"
    turnover: true
    tight: false
    priority: urgent
    schedule_reason: enchaînement le jour même
    departing_guest: Dupont
    arriving_guest: Martin
    guest_count_out: 4
    guest_count_in: 2
    next_arrival: "2026-08-20"
    nights_free: 0
    notes: null
    summary: Ménage – Gîte du Lac (enchaînement)
```

Les ménages sont triés par heure de début. Description de chaque champ :
[Planification](scheduling.md#champs-produits).

---

### `lodgify.get_bookings`

Renvoie les réservations qui **chevauchent** la période demandée.

| Paramètre | Type | Défaut | Description |
|---|---|---|---|
| `start_date` | date | aujourd'hui | Début de la période |
| `end_date` | date | `start_date` + 7 j | Fin de la période |
| `property_id` | texte | — | Limiter à un logement |

```yaml
action: lodgify.get_bookings
data:
  start_date: "{{ now().date() }}"
  end_date: "{{ (now() + timedelta(days=30)).date() }}"
response_variable: resas
```

Réponse : `{ count, bookings: [...] }`, triée par date d'arrivée. Champs décrits
dans [Entités](entities.md#champs-dune-réservation).

---

### `lodgify.mark_cleaning`

Coche ou décoche un ménage dans `todo.lodgify_menages_a_faire`.

| Paramètre | Type | Requis | Description |
|---|---|---|---|
| `uid` | texte | oui | Champ `uid` renvoyé par `get_cleanings` |
| `done` | booléen | non (défaut `true`) | Cocher ou décocher |

```yaml
action: lodgify.mark_cleaning
data:
  uid: clean-10-2026-08-20-1
  done: true
```

Pratique pour laisser l'équipe valider depuis un bouton NFC, un raccourci
mobile ou une réponse à une notification actionnable.

---

### `lodgify.set_access_code`

Associe un code d'accès à une réservation. Le code est stocké **localement**
dans Home Assistant, jamais renvoyé à Lodgify.

| Paramètre | Type | Requis | Description |
|---|---|---|---|
| `booking_id` | texte | oui | Identifiant Lodgify de la réservation |
| `code` | texte | oui | Le code de la serrure ou de la boîte à clés |
| `valid_from` | datetime | non | Début de validité |
| `valid_until` | datetime | non | Fin de validité |
| `provider` | texte | non | `igloohome`, `nuki`, `ttlock`… |

```yaml
action: lodgify.set_access_code
data:
  booking_id: "1041"
  code: "482913"
  provider: igloohome
  valid_from: "2026-08-20 16:00:00"
  valid_until: "2026-08-27 10:00:00"
```

Le capteur `sensor.<logement>_code_acces` reflète aussitôt le changement.

### `lodgify.clear_access_code`

Retire le code d'une réservation, et réarme l'évènement
`lodgify_access_code_needed` pour celle-ci.

```yaml
action: lodgify.clear_access_code
data:
  booking_id: "1041"
```

### `lodgify.get_laundry` et `lodgify.mark_laundry_notified`

Lots de blanchisserie et registre des envois : voir
[Linge et blanchisserie](laundry.md#service-lodgifyget_laundry).

---

### `lodgify.refresh`

Force une récupération immédiate des données, sans attendre l'intervalle.

```yaml
action: lodgify.refresh
```

À utiliser avec parcimonie : chaque appel consomme plusieurs requêtes API.
Typiquement utile après avoir modifié une réservation dans Lodgify et voulu
voir l'effet tout de suite.

---

## Évènements

Émis sur le bus Home Assistant à chaque rafraîchissement, en comparant avec
l'état précédent. **Aucun évènement n'est émis au premier chargement** — sinon
chaque redémarrage déclencherait une avalanche de notifications.

| Évènement | Déclenché quand |
|---|---|
| `lodgify_booking_new` | Une réservation apparaît |
| `lodgify_booking_changed` | Dates ou statut modifiés |
| `lodgify_booking_cancelled` | Statut passé à refusé/annulé, ou réservation disparue alors qu'elle était à venir |
| `lodgify_cleaning_new` | Un ménage apparaît au planning |
| `lodgify_cleaning_removed` | Un ménage disparaît |
| `lodgify_stay_phase_changed` | Un logement change de phase de séjour |
| `lodgify_access_code_needed` | Une arrivée approche sans code enregistré |
| `lodgify_laundry_changed` | Un lot de linge déjà notifié change ou est annulé ([détails](laundry.md#évènement-lodgify_laundry_changed)) |

### Données transmises

`lodgify_booking_*` transporte tous les
[champs de la réservation](entities.md#champs-dune-réservation). Pour
`lodgify_booking_changed`, un sous-objet `previous` contient les anciennes
valeurs :

```yaml
event_type: lodgify_booking_changed
data:
  id: "42"
  property_name: Gîte du Lac
  arrival: "2026-09-04"
  departure: "2026-09-11"
  status: booked
  previous:
    arrival: "2026-09-03"
    departure: "2026-09-10"
    status: booked
```

`lodgify_cleaning_new` transporte tous les
[champs du ménage](scheduling.md#champs-produits).
`lodgify_cleaning_removed` ne transporte que `{ uid }`.

`lodgify_stay_phase_changed` transporte l'état complet du cycle de séjour, plus
`previous_phase` :

```yaml
event_type: lodgify_stay_phase_changed
data:
  property_id: "10"
  property_name: Gîte du Lac
  phase: preparation
  previous_phase: vacant
  since: "2026-08-20T07:00:00+02:00"
  until: "2026-08-20T16:00:00+02:00"
  preheat_hours: 9
  outdoor_temperature: 5
  target_temperature: 20
  next_guest_name: Martin
```

`lodgify_access_code_needed` transporte `booking_id`, `property_id`,
`property_name`, `arrival`, `departure`, `guest_name` et la réservation
complète sous `booking`. Il n'est déclenché **qu'une fois par réservation** —
sauf si son code est supprimé avec `lodgify.clear_access_code`.

Voir [Cycle de séjour](stay-automation.md).

### Quand un ménage est-il « nouveau » ?

L'identité d'un ménage est son `uid`, construit à partir du logement, de la
**date de départ** et de la réservation. Conséquence utile : décaler l'horaire
d'un ménage (en changeant les réglages, par exemple) ne le fait pas passer pour
un nouveau. En revanche, décaler la date de départ produit bien un
`lodgify_cleaning_removed` suivi d'un `lodgify_cleaning_new`.

### Piège classique

Un rechargement de l'intégration réinitialise l'état de comparaison : le
rafraîchissement suivant ne déclenchera donc pas d'évènements pour l'existant.
C'est voulu — mais si tu comptes sur `lodgify_cleaning_new` pour tenir un
registre externe, prévois une resynchronisation via `lodgify.get_cleanings`.

---

## Recettes

12 exemples d'automatisations complètes : [Recettes](automations.md).
