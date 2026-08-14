# Recettes d'automatisation

[← Retour au sommaire](../README.md)

Douze automatisations prêtes à coller dans **Paramètres → Automatisations →
Créer → Modifier en YAML**.

Remplace les services de notification (`notify.mobile_app_…`) par les tiens.
Toutes ces recettes utilisent la syntaxe moderne `triggers` / `conditions` /
`actions`.

**Sommaire**

| | Recette | Déclencheur |
|---|---|---|
| 1 | [Planning du lendemain](#1-planning-du-lendemain) | Heure fixe |
| 2 | [Rappel du matin](#2-rappel-du-matin) | Heure fixe |
| 3 | [Alerte enchaînement](#3-alerte-enchaînement) | Évènement |
| 4 | [Nouvelle réservation](#4-nouvelle-réservation) | Évènement |
| 5 | [Annulation](#5-annulation) | Évènement |
| 6 | [Relance si ménage non validé](#6-relance-si-ménage-non-validé) | Heure fixe |
| 7 | [Départ imminent](#7-départ-imminent) | Calendrier |
| 8 | [Router vers la bonne personne](#8-router-vers-la-bonne-personne) | Heure fixe |
| 9 | [Notification actionnable](#9-notification-actionnable) | Évènement + action |
| 10 | [Récap hebdomadaire](#10-récap-hebdomadaire) | Heure fixe |
| 11 | [Chauffage selon l'occupation](#11-chauffage-selon-loccupation) | État |
| 12 | [Alerte créneau intenable](#12-alerte-créneau-intenable) | Évènement |

---

## 1. Planning du lendemain

Chaque soir à 18 h, la liste des ménages du lendemain.

```yaml
alias: Ménage – planning de demain
triggers:
  - trigger: time
    at: "18:00:00"
actions:
  - action: lodgify.get_cleanings
    data:
      start_date: "{{ (now() + timedelta(days=1)).date() }}"
      end_date: "{{ (now() + timedelta(days=1)).date() }}"
    response_variable: menages
  - condition: template
    value_template: "{{ menages.count > 0 }}"
  - action: notify.mobile_app_telephone_menage
    data:
      title: "Ménages de demain ({{ menages.count }})"
      message: >-
        {% for m in menages.cleanings %}
        • {{ m.property_name }} — {{ m.start[11:16] }} → {{ m.end[11:16] }}
        ({{ m.guest_count_out or '?' }} pers. au départ)
        {%- if m.turnover %}
          ⚠️ ARRIVÉE LE JOUR MÊME à {{ m.deadline[11:16] }} — {{ m.guest_count_in }} pers.
        {%- elif m.next_arrival %}
          prochaine arrivée le {{ m.next_arrival[8:10] }}/{{ m.next_arrival[5:7] }}
        {%- else %}
          pas d'arrivée prévue ensuite
        {%- endif %}
        {% endfor %}
mode: single
```

> `m.start[11:16]` extrait `HH:MM` d'un horodatage ISO — plus court et plus sûr
> que de repasser par `as_timestamp`.

---

## 2. Rappel du matin

Même chose à 7 h 30 pour la journée en cours, avec la priorité en tête.

```yaml
alias: Ménage – planning du jour
triggers:
  - trigger: time
    at: "07:30:00"
actions:
  - action: lodgify.get_cleanings
    data:
      start_date: "{{ now().date() }}"
      end_date: "{{ now().date() }}"
    response_variable: menages
  - condition: template
    value_template: "{{ menages.count > 0 }}"
  - action: notify.mobile_app_telephone_menage
    data:
      title: "Aujourd'hui : {{ menages.count }} ménage(s)"
      message: >-
        {% for m in menages.cleanings | sort(attribute='start') %}
        {{ '🔴' if m.priority == 'urgent' else '🟠' if m.priority == 'haute' else '🟢' }}
        {{ m.start[11:16] }} {{ m.property_name }}
        {% endfor %}
```

---

## 3. Alerte enchaînement

Dès qu'un enchaînement le jour même apparaît au planning — y compris pour une
réservation de dernière minute.

```yaml
alias: Ménage – alerte enchaînement
triggers:
  - trigger: event
    event_type: lodgify_cleaning_new
conditions:
  - condition: template
    value_template: "{{ trigger.event.data.turnover }}"
actions:
  - action: notify.menage_whatsapp
    data:
      message: >-
        ⚠️ Enchaînement le {{ trigger.event.data.date[8:10] }}/{{ trigger.event.data.date[5:7] }}
        à {{ trigger.event.data.property_name }} :
        départ {{ trigger.event.data.start[11:16] }},
        arrivée {{ trigger.event.data.deadline[11:16] }}
        ({{ trigger.event.data.guest_count_in }} pers.).
```

---

## 4. Nouvelle réservation

```yaml
alias: Lodgify – nouvelle réservation
triggers:
  - trigger: event
    event_type: lodgify_booking_new
actions:
  - action: notify.famille
    data:
      title: "Nouvelle résa — {{ trigger.event.data.property_name }}"
      message: >-
        {{ trigger.event.data.guest_name or 'Voyageur' }}
        du {{ trigger.event.data.arrival }} au {{ trigger.event.data.departure }}
        ({{ trigger.event.data.nights }} nuits,
        {{ trigger.event.data.guest_count or '?' }} pers.,
        {{ trigger.event.data.source or 'source inconnue' }})
        {%- if trigger.event.data.total_amount %}
        — {{ trigger.event.data.total_amount }} {{ trigger.event.data.currency }}
        {%- endif %}
```

---

## 5. Annulation

Le ménage prévu saute : autant que l'équipe le sache tout de suite.

```yaml
alias: Lodgify – annulation
triggers:
  - trigger: event
    event_type: lodgify_booking_cancelled
actions:
  - action: notify.menage_telegram
    data:
      message: >-
        ❌ Annulation {{ trigger.event.data.property_name }}
        ({{ trigger.event.data.arrival }} → {{ trigger.event.data.departure }}).
        Le ménage prévu est annulé.
```

---

## 6. Relance si ménage non validé

```yaml
alias: Ménage – relance de fin de journée
triggers:
  - trigger: time
    at: "17:00:00"
variables:
  restants: "{{ state_attr('todo.lodgify_menages_a_faire','pending_today') | int(0) }}"
conditions:
  - condition: template
    value_template: "{{ restants > 0 }}"
actions:
  - action: notify.menage_sms
    data:
      message: "Il reste {{ restants }} ménage(s) non validé(s) aujourd'hui."
```

---

## 7. Départ imminent

Le déclencheur `calendar` de Home Assistant permet de partir du calendrier des
réservations plutôt que d'un capteur.

```yaml
alias: Ménage – départ dans 1 h
triggers:
  - trigger: calendar
    entity_id: calendar.gite_du_lac_reservations
    event: end
    offset: "-01:00:00"
actions:
  - action: notify.menage_telegram
    data:
      message: >-
        Départ du Gîte du Lac dans une heure
        ({{ trigger.calendar_event.summary }}).
```

Variante à partir du calendrier des ménages, 30 minutes avant le créneau :

```yaml
triggers:
  - trigger: calendar
    entity_id: calendar.lodgify_menages
    event: start
    offset: "-00:30:00"
```

---

## 8. Router vers la bonne personne

Deux intervenants, chacun sur ses logements.

```yaml
alias: Ménage – routage par logement
triggers:
  - trigger: time
    at: "18:00:00"
variables:
  equipe:
    "10": notify.mobile_app_sophie
    "11": notify.mobile_app_karim
actions:
  - action: lodgify.get_cleanings
    data:
      start_date: "{{ (now() + timedelta(days=1)).date() }}"
      end_date: "{{ (now() + timedelta(days=1)).date() }}"
    response_variable: menages
  - repeat:
      for_each: "{{ menages.cleanings }}"
      sequence:
        - condition: template
          value_template: "{{ repeat.item.property_id in equipe }}"
        - action: "{{ equipe[repeat.item.property_id] }}"
          data:
            title: "Ménage demain — {{ repeat.item.property_name }}"
            message: >-
              {{ repeat.item.start[11:16] }} → {{ repeat.item.end[11:16] }},
              priorité {{ repeat.item.priority }}.
```

---

## 9. Notification actionnable

Le ménage est envoyé avec un bouton « Fait » qui coche la tâche.

```yaml
alias: Ménage – notification actionnable
triggers:
  - trigger: calendar
    entity_id: calendar.lodgify_menages
    event: start
actions:
  - action: notify.mobile_app_telephone_menage
    data:
      title: "{{ trigger.calendar_event.summary }}"
      message: "C'est l'heure. Appuie sur « Fait » une fois terminé."
      data:
        actions:
          - action: "MENAGE_FAIT_{{ trigger.calendar_event.uid }}"
            title: Fait
```

Et l'automatisation qui écoute la réponse :

```yaml
alias: Ménage – réponse « Fait »
triggers:
  - trigger: event
    event_type: mobile_app_notification_action
conditions:
  - condition: template
    value_template: "{{ trigger.event.data.action.startswith('MENAGE_FAIT_') }}"
actions:
  - action: lodgify.mark_cleaning
    data:
      uid: "{{ trigger.event.data.action | replace('MENAGE_FAIT_','') }}"
      done: true
```

---

## 10. Récap hebdomadaire

Dimanche soir, la semaine à venir en une notification.

```yaml
alias: Ménage – récap hebdomadaire
triggers:
  - trigger: time
    at: "19:00:00"
conditions:
  - condition: time
    weekday: [sun]
actions:
  - action: lodgify.get_cleanings
    data:
      start_date: "{{ (now() + timedelta(days=1)).date() }}"
      end_date: "{{ (now() + timedelta(days=7)).date() }}"
    response_variable: menages
  - action: notify.menage_telegram
    data:
      title: "Semaine à venir : {{ menages.count }} ménage(s)"
      message: >-
        {% for jour, items in menages.cleanings | groupby('date') %}
        {{ jour[8:10] }}/{{ jour[5:7] }} — {{ items | map(attribute='property_name') | join(', ') }}
        {% endfor %}
        {% set urgents = menages.cleanings | selectattr('priority','eq','urgent') | list %}
        {% if urgents %}⚠️ {{ urgents | count }} enchaînement(s){% endif %}
```

---

## 11. Chauffage selon l'occupation

```yaml
alias: Gîte – chauffage hors occupation
triggers:
  - trigger: state
    entity_id: binary_sensor.gite_du_lac_occupe
actions:
  - choose:
      - conditions: "{{ trigger.to_state.state == 'on' }}"
        sequence:
          - action: climate.set_temperature
            target: { entity_id: climate.gite_du_lac }
            data: { temperature: 20 }
      - conditions: "{{ trigger.to_state.state == 'off' }}"
        sequence:
          - action: climate.set_temperature
            target: { entity_id: climate.gite_du_lac }
            data: { temperature: 14 }
```

Variante utile : remonter le chauffage la veille d'une arrivée, en s'appuyant
sur `sensor.gite_du_lac_prochaine_arrivee`.

---

## 12. Alerte créneau intenable

Le champ `tight` signale que la durée de ménage configurée ne rentre pas dans
la fenêtre disponible. À traiter comme une alerte d'exploitation.

```yaml
alias: Ménage – créneau intenable
triggers:
  - trigger: event
    event_type: lodgify_cleaning_new
conditions:
  - condition: template
    value_template: "{{ trigger.event.data.tight }}"
actions:
  - action: notify.famille
    data:
      title: "⚠️ Créneau trop court"
      message: >-
        {{ trigger.event.data.property_name }} le {{ trigger.event.data.date }} :
        seulement {{ trigger.event.data.duration_minutes }} min disponibles
        ({{ trigger.event.data.start[11:16] }} → {{ trigger.event.data.end[11:16] }}).
        {{ trigger.event.data.schedule_reason }}.
```

---

## Modèles utiles

**Le prochain ménage, en texte lisible**

```jinja
{% set c = state_attr('sensor.lodgify_prochain_menage','property_name') %}
{% set t = states('sensor.lodgify_prochain_menage') %}
{{ c }} — {{ as_timestamp(t) | timestamp_custom('%A %d/%m à %H:%M') }}
```

**Nombre d'enchaînements cette semaine** (capteur template)

```yaml
template:
  - sensor:
      - name: Enchaînements aujourd'hui
        state: "{{ state_attr('sensor.lodgify_menages_aujourd_hui','turnovers') | int(0) }}"
```

**Logements libres maintenant**

```jinja
{{ states.binary_sensor
   | selectattr('attributes.device_class','defined')
   | selectattr('attributes.device_class','eq','occupancy')
   | selectattr('state','eq','off')
   | map(attribute='name') | list | join(', ') }}
```
