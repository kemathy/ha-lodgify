# Linge et blanchisserie

[← Retour au sommaire](../README.md)

Quand le linge part en blanchisserie, il faut prévenir à chaque rotation :
**quand** passer récupérer le linge sale, **combien** il y en a, et **quel
linge propre** livrer pour la prochaine arrivée. L'intégration calcule tout
cela à partir des réservations ; une automatisation n'a plus qu'à envoyer le
message.

Code correspondant : [`custom_components/lodgify/linen.py`](../custom_components/lodgify/linen.py)

---

## Activer

**Paramètres → Appareils et services → Lodgify → Configurer → Linge
(blanchisserie)**. Les réglages s'appliquent à tous les logements et se
surchargent logement par logement (**Réglages d'un logement → Linge**).

| Option | Défaut | Rôle |
|---|---|---|
| Activer le suivi du linge | non | Rien n'est calculé tant que c'est désactivé |
| Jours ouvrés de la blanchisserie | lun → ven | Jours où elle peut ramasser ou livrer |
| Exclure les jours fériés français | oui | Les 11 jours fériés de métropole (calculés, aucune dépendance) |
| Préavis avant le départ | 2 jours ouvrés | Date limite pour prévenir la blanchisserie |
| Nombre de lits doubles / simples | 2 / 4 | Base de la répartition des voyageurs |
| Tapis de bain par rotation | 1 | |
| Signature des messages | — | Ajoutée en fin de mail et de SMS |

---

## Ce qui est calculé

Pour **chaque départ** d'une réservation confirmée, un **lot** :

| Champ | Description |
|---|---|
| `uid` | `linen-<logement>-<date de départ>-<réservation>` |
| `departure_date` | Jour du départ |
| `pickup_date` | Premier jour ouvré de la blanchisserie à partir du départ (départ samedi → lundi) |
| `notify_by` | Départ moins N jours ouvrés : date limite pour prévenir |
| `dirty` | Linge sale à récupérer (voyageurs sortants) |
| `clean` | Linge propre à livrer pour l'arrivée suivante, ou `null` |
| `next_arrival` / `next_booking_id` | Prochaine arrivée dans le logement |
| `turnover` | Arrivée le jour même du départ |
| `warnings` | Points d'attention (voir plus bas) |
| `fingerprint` | Empreinte du lot, pour détecter les changements |

`dirty` et `clean` détaillent : `guests`, `adults`, `children`, `infants`,
`beds_double`, `beds_single`, `sofa_bed`, `towels_large`, `towels_small`,
`bath_mats`, `assumed` et un `summary` court (`1 double, 2 simple, 4+4 serv., 1 tapis`).

### Préavis : exemple avec 2 jours ouvrés (lun → ven)

| Départ | À prévenir au plus tard | Ramassage possible |
|---|---|---|
| Vendredi | Mercredi | Vendredi |
| Samedi | Jeudi | Lundi |
| Dimanche | Jeudi | Lundi |
| Lundi | Jeudi | Lundi |
| Mercredi | Lundi | Mercredi |

Les jours fériés comptent comme le week-end : un départ le mardi 29 décembre
se prévient le jeudi 24.

### Répartition dans les lits

Les adultes vont **par deux dans les lits doubles** ; les enfants et l'adulte
resté seul vont dans les **lits simples** ; le surplus déborde vers les lits
doubles encore libres, puis vers le canapé. Une ou deux personnes occupent un
seul lit double. Les **bébés ne comptent pas** (lit parapluie).

| Voyageurs (2 doubles, 4 simples) | Lits |
|---|---|
| 2 adultes | 1 double |
| 2 adultes + 2 enfants | 1 double + 2 simples |
| 3 adultes | 1 double + 1 simple |
| 4 adultes | 2 doubles |
| 6 adultes | 2 doubles + 2 simples |
| 8 personnes | 2 doubles + 4 simples |

Serviettes : une grande et une petite par voyageur (bébés exclus).

### Nombre de voyageurs

L'intégration lit le détail `guest_breakdown` (adultes, enfants, bébés) que
renvoie Lodgify. Le champ `people` n'est utilisé qu'en dernier recours : il est
**déprécié** par Lodgify et ne compte que les adultes.

Si le nombre de voyageurs est **inconnu** (blocage propriétaire, canal qui ne
transmet pas l'information), le lot retient la **capacité maximale**,
`assumed: true`, et un avertissement est ajouté.

### Avertissements

- nombre de voyageurs inconnu (capacité maximale retenue) ;
- arrivée le jour même du départ : le linge propre doit venir du stock ;
- ramassage possible seulement le jour de l'arrivée suivante ou après.

---

## Service `lodgify.get_laundry`

| Paramètre | Défaut | Description |
|---|---|---|
| `start_date` | aujourd'hui | Filtre sur la date de **départ** |
| `end_date` | début + 14 j (+ 90 j avec `due_only`) | |
| `property_id` | — | Limiter à un logement |
| `due_only` | `false` | Seulement les lots dont `notify_by` est atteint |
| `pending_only` | `false` | Exclure les lots déjà marqués comme notifiés |

```yaml
action: lodgify.get_laundry
data:
  due_only: true
  pending_only: true
response_variable: linge
```

Réponse :

```yaml
count: 1
runs:
  - uid: linen-10-2026-12-05-1041
    departure_date: "2026-12-05"
    pickup_date: "2026-12-07"
    notify_by: "2026-12-03"
    dirty: { guests: 4, beds_double: 1, beds_single: 2, towels_large: 4, ... }
    next_arrival: "2026-12-11"
    clean: { guests: 6, beds_double: 2, beds_single: 2, ... }
    turnover: false
    warnings: []
    notified: false
    notified_at: null
    changed_since_notified: false
warnings: []
mail_subject: "Le Cap Gris Nez – linge : départ du samedi 5 décembre"
mail_text: "Bonjour, …"
mail_html: "<p>Bonjour,</p>…"
sms_text: "Le Cap Gris Nez : Départ samedi 5 décembre, ramassage dès lundi 7 décembre. …"
```

Les textes `mail_*` et `sms_text` couvrent tous les lots renvoyés. Ils sont là
pour aller vite ; rien n'empêche de composer les tiens à partir de `runs`.

## Service `lodgify.mark_laundry_notified`

| Paramètre | Requis | Description |
|---|---|---|
| `uids` | oui | Un uid ou une liste d'uid |
| `notified` | non (défaut `true`) | `false` pour annuler le marquage |

Le registre est stocké dans Home Assistant (il survit aux redémarrages) et
purgé 14 jours après le départ. Le service renvoie `{ updated, unknown }`.

## Évènement `lodgify_laundry_changed`

Déclenché **une seule fois** par changement, quand un lot **déjà notifié** :

- change (`change: updated`) : nombre de voyageurs, prochaine arrivée, date
  de ramassage… ;
- disparaît avant son départ (`change: cancelled`) : réservation annulée ou
  dates décalées (le nouveau lot, lui, redevient « à notifier »).

Données : `change`, `uid`, `property_id`, `property_name`, `run` (le lot à
jour, `null` si annulé), `previous` (le lot tel qu'il avait été notifié), et
des textes prêts à envoyer `mail_subject`, `mail_text`, `mail_html`,
`sms_text` (« CORRECTIF – … » ou « ANNULATION – … »).

## Capteur `sensor.lodgify_linge_a_notifier`

Créé quand le linge est activé. État : nombre de lots dont le préavis est
atteint et qui n'ont pas encore été notifiés. Attributs : `runs`,
`next_departure`, `next_notify_by`, `notified_count`.

---

## Recette complète, avec filet de sécurité

Principe : l'automatisation tourne chaque jour ouvré, envoie ce qui est à
envoyer, **puis** signale à un service externe (ici
[healthchecks.io](https://healthchecks.io)) qu'elle a bien tourné. Si Home
Assistant est éteint, sans internet ou en erreur, le signal n'arrive pas et le
service externe te prévient : tu traites à la main.

Côté healthchecks.io : un check avec le planning `0 9 * * 1-5`, fuseau
`Europe/Paris`, une marge d'1 h 30.

```yaml
# configuration.yaml
rest_command:
  hc_ping:
    url: "https://hc-ping.com/{{ uuid }}{{ suffix | default('') }}"
    method: post
    payload: "{{ msg | default('') }}"
  brevo_sms:
    url: https://api.brevo.com/v3/transactionalSMS/sms
    method: post
    headers:
      api-key: !secret brevo_api_key
      content-type: application/json
    payload: >
      {"sender": "CapGrisNez", "recipient": "+33600000000", "type": "transactional",
       "content": {{ message | tojson }}}
```

```yaml
# automations.yaml
- alias: Blanchisserie – avis de départ
  triggers:
    - trigger: time
      at: "09:00:00"
  conditions:
    - condition: time
      weekday: [mon, tue, wed, thu, fri]
  actions:
    - action: rest_command.hc_ping
      data: { uuid: !secret hc_blanchisserie, suffix: /start }
    - if:
        - condition: state
          entity_id: binary_sensor.lodgify_connexion_api
          state: "off"
      then:
        - action: rest_command.hc_ping
          data: { uuid: !secret hc_blanchisserie, suffix: /fail, msg: "API Lodgify injoignable" }
        - stop: API Lodgify injoignable
    - action: lodgify.get_laundry
      data: { due_only: true, pending_only: true }
      response_variable: linge
    - if:
        - condition: template
          value_template: "{{ linge.count > 0 }}"
      then:
        - action: notify.blanchisserie_mail      # intégration SMTP
          data:
            title: "{{ linge.mail_subject }}"
            message: "{{ linge.mail_text }}"
        - action: rest_command.brevo_sms
          data: { message: "{{ linge.sms_text }}" }
        - action: lodgify.mark_laundry_notified
          data:
            uids: "{{ linge.runs | map(attribute='uid') | list }}"
    - action: rest_command.hc_ping               # atteint seulement si tout est passé
      data: { uuid: !secret hc_blanchisserie, msg: "{{ linge.count }} lot(s)" }

- alias: Blanchisserie – correctif
  triggers:
    - trigger: event
      event_type: lodgify_laundry_changed
  actions:
    - action: notify.blanchisserie_mail
      data:
        title: "{{ trigger.event.data.mail_subject }}"
        message: "{{ trigger.event.data.mail_text }}"
    - action: rest_command.brevo_sms
      data: { message: "{{ trigger.event.data.sms_text }}" }
    - if: "{{ trigger.event.data.change == 'updated' }}"
      then:
        - action: lodgify.mark_laundry_notified
          data: { uids: "{{ trigger.event.data.uid }}" }
```

Pourquoi ça couvre les cas tordus :

- **réservation de dernière minute** : son lot a déjà dépassé `notify_by`, il
  reste « à notifier » et part au passage suivant ;
- **départ du samedi** : prévenu le jeudi, ramassage proposé le lundi ;
- **Home Assistant en panne** : pas de signal à 10 h 30, healthchecks t'alerte ;
- **Lodgify injoignable** : `/fail` immédiat, et une alerte apparaît dans
  **Réparations** après 4 échecs consécutifs.
