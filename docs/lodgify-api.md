# L'API Lodgify

[← Retour au sommaire](../README.md)

Ce que l'intégration utilise, ce qu'elle n'utilise pas, et pourquoi.

Documentation officielle : <https://docs.lodgify.com>

> ✅ Les endpoints décrits ici ont été **exercés avec succès contre un vrai
> compte Lodgify** le 15 août 2026. Le mapping des champs plus bas reste
> volontairement tolérant : rien ne garantit que tous les comptes renvoient
> exactement les mêmes clés.

---

## Authentification

Toutes les requêtes portent l'en-tête :

```http
X-ApiKey: <ta clé>
accept: application/json
```

La clé se génère dans Lodgify → **Paramètres → API publique**. Elle est liée au
compte, pas à un utilisateur : elle donne accès en lecture **et en écriture**.

Base : `https://api.lodgify.com`

---

## Endpoints utilisés

### `GET /v2/properties`

Liste des logements.

| Paramètre | Valeur envoyée |
|---|---|
| `includeCount` | `true` |
| `includeInOut` | `true` |
| `page` | 1, 2, … |
| `size` | `50` |

Sert aussi de **test de validité de la clé** dans le flux de configuration.

### `GET /v2/reservations/bookings`

Liste des réservations.

| Paramètre | Valeur envoyée |
|---|---|
| `page` / `size` | pagination, 50 par page |
| `includeCount` | `true` |
| `includeTransactions` | `false` — inutile ici, alourdit la réponse |
| `includeExternal` | `true` — indispensable pour voir Airbnb / Booking.com |
| `includeQuoteDetails` | `false` |
| `stayFilter` | `Current`, `Upcoming` ou `DepartureDate` |
| `stayFilterDate` | date, avec `stayFilter=DepartureDate` |
| `trash` | `false` |

L'intégration appelle `Current` puis `Upcoming`, et déduplique par identifiant.
Elle appelle ensuite `DepartureDate` pour **le jour même** puis pour chaque jour
passé (paramètre **Historique conservé**). Le jour même est indispensable :
selon les comptes, une réservation qui part aujourd'hui n'est renvoyée ni par
`Current` (le séjour est terminé) ni par `Upcoming` (il a commencé) — et le
ménage du jour serait alors invisible.

Si le filtre `DepartureDate` échoue sur un compte, l'erreur est journalisée en
`debug` et ignorée : les données à venir restent correctes.

### `GET /v2/reservations/bookings/{id}`

Détail d'une réservation. Exposé par le client (`async_get_booking`) mais **pas
appelé** par le cycle de rafraîchissement — la liste suffit. Disponible pour une
future fonctionnalité.

---

## Endpoints volontairement non utilisés

| Endpoint | Pourquoi |
|---|---|
| `POST /v1/reservation/booking` | Création de réservation — l'intégration est en lecture seule |
| `PUT /v2/reservations/bookings/{id}` | Modification — idem |
| `GET /v2/availability/...` | Les réservations suffisent à déduire l'occupation |
| `GET /v2/rates/calendar` | Tarifs — hors sujet pour le ménage |
| `/v2/...` messagerie | Conversations voyageurs — piste d'évolution, pas un besoin actuel |
| `POST /webhooks/v1/subscribe` | Exige une URL publique joignable ; voir [Architecture](architecture.md#décisions-de-conception) |

---

## Ce que l'API **n'expose pas**

**Le module « Tâches » de Lodgify.** C'est le point le plus important de cette
page. L'interface Lodgify propose une gestion de tâches et de ménage ; l'API
publique ne l'expose pas. Aucun endpoint documenté ne permet de lire, créer ou
cocher ces tâches.

Conséquence : l'intégration **reconstruit** les ménages à partir des départs de
réservations. En pratique, l'information produite est plus riche que ce qu'une
liste de tâches donnerait (enchaînement, nombre de personnes, deadline réelle,
priorité), et elle ne dépend que d'endpoints stables et documentés.

Si Lodgify publie un jour une API de tâches, le point d'entrée naturel serait
une méthode dans `api.py` et une fusion dans `coordinator._async_update_data`,
sans toucher aux entités.

---

## Limites de débit

Lodgify applique des limites mais ne les documente pas précisément dans sa
documentation publique. Le client applique donc une stratégie prudente :

- **429** → attente de `Retry-After` (plafonnée à 30 s), puis nouvelle tentative,
  3 essais au maximum ;
- **5xx** → backoff linéaire (2 s, 4 s), 3 essais ;
- **401 / 403** → `LodgifyAuthError`, remontée en `ConfigEntryAuthFailed` pour
  déclencher la ré-authentification dans l'interface ;
- timeout de 30 s par requête.

Avec les réglages par défaut, l'intégration reste sous 25 requêtes par heure.

---

## Mapping des champs

Les réponses Lodgify mélangent les conventions de nommage selon l'endpoint et la
version. `models.py` accepte plusieurs orthographes pour chaque champ.

### Logement → `properties`

| Champ interne | Clés acceptées |
|---|---|
| `id` | `id`, `Id`, `property_id` |
| `name` | `name`, `Name` |
| `check_in` | `check_in_hour`, `checkInHour`, `check_in`, `in_out_max_date` |
| `check_out` | `check_out_hour`, `checkOutHour`, `check_out` |
| `currency` | `currency_code`, `currencyCode` |

### Réservation → `Booking`

| Champ interne | Clés acceptées |
|---|---|
| `id` | `id`, `Id`, `booking_id`, `bookingId` |
| `property_id` | `property_id`, `propertyId`, `house_id` |
| `property_name` | `property_name`, `propertyName` |
| `arrival` | `arrival`, `date_arrival`, `arrivalDate`, `from` |
| `departure` | `departure`, `date_departure`, `departureDate`, `to` |
| `status` | `status`, `Status` — ramené en minuscules |
| `guest_name` | `guest.name`, `guest.full_name`, `Guest.Name`, `guest_name` |
| `guest_email` / `guest_phone` | `guest.email`, `guest.phone`, `guest.phone_number` |
| `guest_count` | somme de `rooms[].people` (ou `adults` + `children`), sinon `people`, `guests`, `total_people` |
| `source` | `source_text`, `sourceText`, `source` |
| `total_amount` | `total_amount`, `totalAmount`, `amount_gross`, `total` |
| `notes` | `notes`, `Notes`, `message` |
| `check_in_time` | `check_in`, `checkIn`, `arrival_time` |
| `check_out_time` | `check_out`, `checkOut`, `departure_time` |

La réponse brute complète est conservée dans `Booking.raw` — pratique en
développement, exclue des attributs d'entité.

### Statuts

Ramenés en minuscules. Considérés comme **actifs** : `booked`, `tentative`.
Un ménage n'est généré que pour `booked`, sauf si l'option *Inclure les
réservations provisoires* est activée.

`declined`, `cancelled`, `canceled` déclenchent `lodgify_booking_cancelled`.

### Pagination

Les réponses paginées sont reconnues sous plusieurs formes : `items`, `Items`,
`data`, `results`, ou une liste JSON directe. La lecture s'arrête dès qu'une
page contient moins de 50 éléments, avec un plafond de 40 pages (2 000
réservations) pour éviter toute boucle infinie.

---

## Diagnostiquer un écart

Le script [`tools/test_lodgify_api.py`](../tools/test_lodgify_api.py) affiche
les clés JSON réellement renvoyées par ton compte :

```bash
python3 tools/test_lodgify_api.py TA_CLE_API
```

Si un champ attendu n'apparaît pas dans la sortie, c'est que ton compte le
nomme autrement — ajoute l'orthographe dans `models.py` et ouvre une pull
request. **Retire toujours la clé API avant de partager la sortie.**

---

## Sources

- [Lodgify — Getting started](https://docs.lodgify.com/docs/getting-started-1)
- [Lodgify — Authorization](https://docs.lodgify.com/docs/authorization)
- [Lodgify — List of bookings](https://docs.lodgify.com/reference/getallasync)
- [Spécifications OpenAPI Lodgify](https://apis.io/providers/lodgify/)
