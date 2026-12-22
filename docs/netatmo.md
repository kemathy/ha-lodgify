# Chauffage Netatmo

[← Retour au sommaire](../README.md)

L'intégration peut activer le bon **planning de chauffe Netatmo** selon la
saison et la présence de voyageurs. Elle parle directement à l'API Netatmo,
sans passer par l'intégration Netatmo de Home Assistant.

## Pourquoi un accès direct

- L'intégration native n'accepte qu'**un seul compte** Netatmo.
- Elle ne voit pas la gamme **Original** (Thermo Hub, Thermostat Original,
  Thermo Link) : l'API ne la renvoie qu'avec les autorisations `read_ntg` et
  `write_ntg`
  ([ticket 190986](https://github.com/home-assistant/core/issues/190986)).

L'ancien Thermostat Intelligent devrait fonctionner aussi (autorisations
`read_thermostat` / `write_thermostat`), mais n'a pas été essayé.

## Connexion

1. Sur [dev.netatmo.com](https://dev.netatmo.com/apps), crée une application et
   mets `http://localhost/` comme *redirect URI*.
2. Dans Home Assistant : **Lodgify → Configurer → Chauffage Netatmo**, saisis le
   Client ID et le secret.
3. Ouvre le lien proposé et accepte. Le navigateur finit sur une page d'erreur :
   copie son adresse complète et colle-la dans Home Assistant.
4. Choisis le logement et le domicile (question posée seulement s'il y en a
   plusieurs), puis les plannings, lus en direct dans Netatmo.

## Réglages

| Option | Clé interne | Défaut |
|---|---|---|
| Bascule automatique | `enabled` | oui |
| Hiver, logement occupé / vide | `winter_occupied` / `winter_vacant` | — |
| Été, logement occupé / vide | `summer_occupied` / `summer_vacant` | — |
| Début de l'été / de l'hiver | `summer_start` / `winter_start` | 15/05 / 01/10 |
| Heure de bascule le jour d'arrivée | `arrival_time` | heure d'arrivée du logement |
| Heure de bascule le jour du départ | `departure_time` | heure de départ du logement |

Un même planning peut servir dans plusieurs cases.

## Quand la bascule a lieu

| Situation | Planning |
|---|---|
| Jour d'arrivée, à partir de l'heure de bascule | Occupé |
| Pendant le séjour | Occupé |
| Jour de départ, **autre arrivée le même jour** | Occupé, sans interruption |
| Jour de départ, pas d'autre arrivée ce jour-là | Vide, à l'heure de départ |
| Changement de saison | Planning équivalent de la nouvelle saison |

Ces heures sont propres au chauffage : le préchauffage et les phases du
[cycle de séjour](stay-automation.md) n'interviennent pas. **Pour préchauffer,
avance l'heure de bascule du jour d'arrivée.** Un plancher chauffant demande
souvent 4 à 6 heures, donc 10 h à 12 h pour une arrivée à 16 h.

Les réservations provisoires ne comptent que si l'option « Inclure les
réservations provisoires » est active.

N'active pas en même temps le pilotage direct par consigne (`climate_control`)
sur ce thermostat : les deux se contrediraient.

## Changement à la main

Un planning choisi dans l'app Netatmo, ou avec le `select` de Home Assistant, est
respecté jusqu'au prochain changement de situation. L'intégration ne revient pas
dessus entre-temps.

## Consigne manuelle

Régler la température du `climate` crée une consigne manuelle **temporaire**,
comme dans l'app Netatmo. Sa durée vient de l'app (3 h en général) ; le `number`
« Durée de la consigne manuelle » permet d'en choisir une autre, de 30 minutes à
24 h. Un changement de durée vaut pour la prochaine consigne.

L'heure de fin est envoyée à Netatmo, qui fait lui-même le retour au planning :
Home Assistant peut être arrêté entre-temps. Pour revenir plus tôt, repasse le
thermostat en **Auto**.

| Mode | Sens |
|---|---|
| Auto | Suit le planning Netatmo |
| Chauffage | Consigne manuelle en cours, fin dans l'attribut `manual_until` |

### Plafond

Le thermostat accepte jusqu'à 30 °C. Le `number` « Plafond de la consigne
manuelle » fixe une limite plus basse, de 15 à 30 °C. **À 30 °C, sa valeur par
défaut, il n'y a pas de plafond.**

- Une consigne plus haute est ramenée au plafond à la lecture suivante, soit
  5 minutes environ. Son heure de fin ne change pas.
- La limite vaut pour **tout le monde** : thermostat, app Netatmo et Home
  Assistant.
- Les **plannings** ne sont pas plafonnés.
- Si Home Assistant est arrêté, rien n'est corrigé avant son retour.

## En cas de panne

Une bascule n'est validée qu'après relecture du planning actif. Sinon, elle est
retentée toutes les 5 minutes environ. Après 3 échecs : alerte dans
**Réparations** et évènement `lodgify_heating_plan_failed`.

```yaml
alias: Chauffage du logement – bascule en échec
triggers:
  - trigger: event
    event_type: lodgify_heating_plan_failed
actions:
  - action: notify.mobile_app_telephone
    data:
      title: "Chauffage : {{ trigger.event.data.property_name }}"
      message: "Planning non appliqué : {{ trigger.event.data.error }}"
```

Si Home Assistant est arrêté à l'heure de la bascule, elle est faite au
redémarrage. Tant qu'il est arrêté, Netatmo garde le dernier planning.

## Entités et évènements

| Entité | Rôle |
|---|---|
| `select.<logement>_planning_de_chauffe` | Planning actif, modifiable. Attributs : `season`, `occupied`, `planned_schedule`, `automatic`, `pending`, `mode` |
| `climate.<logement>_thermostat` | Température, consigne manuelle. Attribut : `manual_until` |
| `number.<logement>_duree_de_la_consigne_manuelle` | Durée des consignes manuelles, en heures |
| `number.<logement>_plafond_de_la_consigne_manuelle` | Plafond des consignes manuelles, en °C (30 = aucun) |
| `sensor.<logement>_temperature` | Température mesurée |
| `sensor.<logement>_consigne_de_chauffe` | Consigne en cours |
| `binary_sensor.<logement>_chaudiere` | Chaudière sollicitée |
| `binary_sensor.lodgify_connexion_netatmo` | Connexion à Netatmo, toujours disponible |

| Évènement | Contenu |
|---|---|
| `lodgify_heating_plan_changed` | `property_id`, `property_name`, `season`, `occupied`, `schedule`, `previous_schedule` |
| `lodgify_heating_plan_failed` | `property_id`, `property_name`, `season`, `occupied`, `error` |
| `lodgify_setpoint_capped` | `property_id`, `property_name`, `requested`, `applied` |

## Secrets

Le Client ID, le secret et les jetons sont dans `.storage`, en clair comme tous
les identifiants de Home Assistant, et absents des options et des diagnostics.
**Déconnecter Netatmo** ou supprimer l'intégration les efface.
