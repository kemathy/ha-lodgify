# Cycle de séjour : chauffage et accès

[← Retour au sommaire](../README.md)

L'intégration sait quand chaque logement est occupé, quand il se prépare à
recevoir et quand il est nettoyé. Ce document explique comment s'en servir pour
**chauffer au bon moment** et **gérer un code d'accès** — les deux
optionnels, les deux réglables logement par logement.

Code correspondant : [`custom_components/lodgify/stay.py`](../custom_components/lodgify/stay.py)

---

## Les quatre phases

À tout instant, chaque logement est dans une phase et une seule :

| Phase | Quand | Consigne appliquée |
|---|---|---|
| `occupe` | Entre le check-in et le check-out | Confort |
| `preparation` | N heures avant le check-in suivant | Confort |
| `menage` | Pendant le créneau de ménage calculé | Ménage |
| `vacant` | Le reste du temps | Hors-gel |

**Priorité : `occupe` > `preparation` > `menage` > `vacant`.** La préparation
passe volontairement devant le ménage : quand un départ le matin et une arrivée
le soir se chevauchent, c'est la consigne la plus chaude qui doit gagner.

```mermaid
stateDiagram-v2
    [*] --> vacant
    vacant --> preparation : N h avant le check-in
    preparation --> occupe : check-in
    occupe --> menage : check-out
    menage --> vacant : ménage terminé
    menage --> preparation : arrivée le jour même
    vacant --> [*]
```

---

## Le chauffage

### Pourquoi « la veille » ne suffit pas

Un chalet mal isolé en février met une demi-journée à monter en température ;
un studio en septembre, une heure. Un délai fixe est soit insuffisant en hiver,
soit ruineux en été. D'où deux réglages : une **durée de base** par logement, et
une **adaptation optionnelle à la température extérieure**.

### La formule

```text
heures = durée de base + max(0, température de référence − température extérieure) × heures par degré
heures = borné entre durée minimale et durée maximale
```

Elle est linéaire à dessein : on doit pouvoir la vérifier de tête.

**Exemple** — base 4 h, référence 15 °C, 0,5 h par degré, plafond 24 h :

| Température extérieure | Durée de préchauffage | Démarrage pour un check-in à 16 h |
|---|---|---|
| 18 °C | 4 h | 12 h 00 |
| 15 °C | 4 h | 12 h 00 |
| 5 °C | 9 h | 07 h 00 |
| −5 °C | 14 h | 02 h 00 |

Au-dessus de la référence, la durée n'est jamais **raccourcie** : la base sert de
plancher. Si le capteur extérieur est indisponible, on retombe sur la durée de
base — le préchauffage n'est jamais annulé par une panne de capteur.

### Le chauffage n'est jamais coupé

La phase `vacant` applique une consigne **hors-gel** (12 °C par défaut), pas un
arrêt. C'est un choix assumé : un logement humide ramené de 5 °C à 20 °C coûte
plus cher — et met plus longtemps — que le maintien à 12 °C. Si tu veux
réellement couper, écris-le dans ton automatisation ; l'intégration ne le fera
pas à ta place.

Et l'extinction n'a pas lieu **au départ** mais **après le ménage**. Faire
travailler quelqu'un dans un logement à 12 °C en janvier n'est pas une économie.

### Deux façons de piloter

**A. Capteurs + blueprint (par défaut).** L'intégration expose les phases, tu
gardes la main. Aucun risque de conflit avec tes automatisations existantes.

Importe [`blueprints/automation/lodgify/chauffage_sejour.yaml`](../blueprints/automation/lodgify/chauffage_sejour.yaml)
puis crée une automatisation par logement : capteur de cycle, thermostat, trois
consignes. Ou écris la tienne :

```yaml
alias: Gîte du Lac – chauffage
triggers:
  - trigger: state
    entity_id: sensor.gite_du_lac_cycle_de_sejour
  - trigger: homeassistant
    event: start
actions:
  - action: climate.set_temperature
    target:
      entity_id: climate.gite_du_lac
    data:
      temperature: >-
        {% set p = states('sensor.gite_du_lac_cycle_de_sejour') %}
        {% if p in ['preparation','occupe'] %}20
        {% elif p == 'menage' %}18
        {% else %}12{% endif %}
```

**B. Pilotage direct.** Dans les options, coche **« Piloter directement le
thermostat »**, choisis l'entité `climate` et les trois consignes. L'intégration
appelle `climate.set_temperature` **à chaque changement de phase** — jamais en
boucle, jamais entre deux transitions. Elle ne touche ni au mode de
fonctionnement (`hvac_mode`) ni aux presets : si ton thermostat est éteint, elle
ne le rallumera pas.

> Ne combine pas les deux sur le même logement : ils s'écriraient dessus.

---

## Le code d'accès

L'intégration **ne génère aucun code** : elle ne sait pas quelle serrure tu as.
Elle fournit le cadre — savoir *quand* un code est nécessaire, le *mémoriser*, le
*restituer* — et laisse la génération à une automatisation ou à l'intégration de
ta serrure.

### Le déroulé

```mermaid
sequenceDiagram
    participant L as ha-lodgify
    participant A as Ton automatisation
    participant S as Serrure (igloohome, Nuki…)
    participant V as Voyageur

    L->>A: lodgify_access_code_needed (J−2)
    A->>S: générer un code valable arrivée → départ
    S-->>A: 482913
    A->>L: lodgify.set_access_code
    L-->>A: sensor.<logement>_code_acces = « programme »
    A->>V: envoi du code
```

1. **J−2** (réglable) avant une arrivée sans code, l'intégration déclenche
   `lodgify_access_code_needed`.
2. Ton automatisation génère le code auprès de la serrure.
3. Elle le mémorise avec `lodgify.set_access_code`.
4. Le capteur `sensor.<logement>_code_acces` passe à `programme`, puis `actif`
   pendant le séjour.

Le blueprint [`code_acces.yaml`](../blueprints/automation/lodgify/code_acces.yaml)
enchaîne ces étapes : tu n'as qu'à fournir l'action de génération et l'action
d'envoi.

### Sécurité : ce que fait l'intégration

Un code de porte est un secret physique. Deux précautions sont intégrées :

- **le code n'entre pas dans l'historique.** L'état du capteur ne dit que le
  statut (`aucun`, `manquant`, `programme`, `actif`) ; le code lui-même est un
  attribut marqué non enregistré, invisible du recorder et du logbook ;
- **les codes sont purgés** dès que la réservation sort de l'horizon suivi.

Ce qui reste à ta charge : un code affiché sur un tableau de bord partagé reste
lisible par quiconque y a accès, et un code envoyé par notification traîne dans
l'historique du service d'envoi. Réfléchis à qui voit quoi.

### Sans serrure connectée

Le mécanisme fonctionne aussi avec une boîte à clés à code mécanique : appelle
`lodgify.set_access_code` à la main quand tu changes la combinaison, et le code
suivra la réservation dans tes messages.

### Et igloohome ?

L'API igloohome existe (OAuth 2.0, `api.igloohome.co`) et son *algoPIN* est bien
adapté : les codes sont calculés par algorithme, donc **la serrure n'a besoin
d'aucune connexion** et un code peut être émis des semaines à l'avance. Une
intégration `ha-igloohome` dédiée est la suite prévue — voir la
[feuille de route](roadmap.md). Le choix de la garder séparée est délibéré :
quelqu'un avec une Nuki ou une TTLock doit pouvoir utiliser le même mécanisme.

---

## Réglages

![Écran de réglage du cycle de séjour](../assets/screenshot-sejour.png)

Tous dans **Configurer → Cycle de séjour**, et surchargeables par logement via
**Configurer → Réglages d'un logement → Cycle de séjour**.

| Option | Défaut | Rôle |
|---|---|---|
| Durée de préchauffage | 4 h | Combien de temps avant le check-in |
| Adapter à la température extérieure | non | Active la formule adaptative |
| Capteur de température extérieure | — | Entité `sensor` de classe température |
| Température de référence | 15 °C | Au-dessus, on garde la durée de base |
| Heures par degré sous la référence | 0,5 | Pente de l'adaptation |
| Durée minimale / maximale | 1 h / 24 h | Bornes de sécurité |
| Piloter directement le thermostat | non | Active le mode B |
| Thermostat à piloter | — | Entité `climate` |
| Consigne confort | 20 °C | Préparation et occupation |
| Consigne ménage | 18 °C | Pendant le créneau de ménage |
| Consigne hors-gel | 12 °C | Logement vide |
| Demander un code N jours avant | 2 | `0` désactive l'évènement |

Le cycle est recalculé **toutes les minutes**, en local, sans appel à l'API
Lodgify : une phase change à une heure précise, pas au rythme du polling.

---

## Entités et évènements

| Entité | Contenu |
|---|---|
| `sensor.<logement>_cycle_de_sejour` | `vacant`, `preparation`, `occupe`, `menage` + tous les détails en attributs |
| `binary_sensor.<logement>_preparation` | `on` pendant le préchauffage |
| `sensor.<logement>_code_acces` | `aucun`, `manquant`, `programme`, `actif` |

| Évènement | Déclenché quand |
|---|---|
| `lodgify_stay_phase_changed` | Un logement change de phase (avec `previous_phase`) |
| `lodgify_access_code_needed` | Une arrivée approche sans code enregistré |

Détail des attributs : [Entités](entities.md). Détail des services :
[Services & évènements](services.md).

---

## Recettes

**Alerter si le logement n'atteint pas la consigne à temps**

```yaml
alias: Gîte – préchauffage insuffisant
triggers:
  - trigger: state
    entity_id: sensor.gite_du_lac_cycle_de_sejour
    to: occupe
conditions:
  - condition: numeric_state
    entity_id: sensor.gite_du_lac_temperature
    below: 18
actions:
  - action: notify.famille
    data:
      message: >-
        Arrivée au Gîte du Lac et il fait seulement
        {{ states('sensor.gite_du_lac_temperature') }} °C. Préchauffage à rallonger.
```

C'est la boucle de contrôle qui manque à toute automatisation de chauffage :
elle te dit si ton réglage est bon, saison après saison.

**Fermer les volets et couper l'eau après le ménage**

```yaml
triggers:
  - trigger: event
    event_type: lodgify_stay_phase_changed
conditions:
  - condition: template
    value_template: >-
      {{ trigger.event.data.phase == 'vacant'
         and trigger.event.data.previous_phase == 'menage' }}
actions:
  - action: cover.close_cover
    target: {entity_id: cover.gite_du_lac}
  - action: switch.turn_off
    target: {entity_id: switch.vanne_eau_gite}
```

**Rappeler le code au voyageur le jour de l'arrivée**

```yaml
triggers:
  - trigger: state
    entity_id: sensor.gite_du_lac_code_acces
    to: actif
actions:
  - action: notify.sms
    data:
      message: >-
        Bienvenue ! Le code de la boîte à clés est
        {{ state_attr('sensor.gite_du_lac_code_acces','code') }}.
```
