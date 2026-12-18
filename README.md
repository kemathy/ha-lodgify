<!-- markdownlint-disable MD033 MD041 -->
<p align="center">
  <img src="assets/banner.png" alt="Lodgify pour Home Assistant" width="820">
</p>

<p align="center">
  <a href="https://hacs.xyz"><img src="https://img.shields.io/badge/HACS-Custom-41BDF5.svg" alt="HACS"></a>
  <a href="https://github.com/kemathy/ha-lodgify/releases"><img src="https://img.shields.io/github/v/release/kemathy/ha-lodgify?display_name=tag" alt="Version"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/licence-MIT-blue.svg" alt="Licence MIT"></a>
</p>

Intégration personnalisée qui récupère les **réservations Lodgify** et en déduit
automatiquement les **ménages à faire**, avec un moteur de planification
paramétrable — pour piloter tes automatisations Home Assistant : messages au
personnel de ménage, rappels, tableaux de bord.

```text
Lodgify (API v2)  ──▶  réservations  ──▶  moteur de planification  ──▶  calendrier + liste de tâches
                                            (délais, plage horaire,        capteurs + évènements
                                             jours chômés, marges)          ──▶  tes automatisations
```

<p align="center">
  <img src="assets/screenshot-dashboard.png" alt="Tableau de bord des ménages dans Home Assistant" width="880">
  <br><em>Un tableau de bord monté en cinq minutes à partir des entités créées par l'intégration.</em>
</p>

> **Note importante** — l'API publique Lodgify n'expose **pas** le module
> « Tâches » interne de Lodgify. Elle expose les logements, les réservations,
> les disponibilités, les tarifs et la messagerie. Cette intégration reconstruit
> donc les ménages à partir des **départs** de réservations. Voir
> [docs/lodgify-api.md](docs/lodgify-api.md).

---

## Sommaire de la documentation

### Pour les utilisateurs

| Document | Contenu |
|---|---|
| [Installation](docs/installation.md) | Prérequis, clé API, HACS ou copie manuelle |
| [Configuration](docs/configuration.md) | Toutes les options, globales et par logement |
| [Planification des ménages](docs/scheduling.md) | Comment le créneau est calculé, avec exemples |
| [Entités](docs/entities.md) | Référence complète des entités et de leurs attributs |
| [Services & évènements](docs/services.md) | `lodgify.get_cleanings`, évènements du bus… |
| [Cycle de séjour](docs/stay-automation.md) | Chauffage avant l'arrivée, codes d'accès |
| [Chauffage Netatmo](docs/netatmo.md) | Planning selon la saison et la présence de voyageurs |
| [Linge et blanchisserie](docs/laundry.md) | Lots de linge, préavis, messages, filet de sécurité |
| [Recettes d'automatisation](docs/automations.md) | 12 exemples prêts à coller |
| [Dépannage](docs/troubleshooting.md) | Erreurs courantes, logs, diagnostic |
| [Feuille de route](docs/roadmap.md) | Ce qui arrive ensuite, à commencer par WhatsApp |

### Pour les développeurs

| Document | Contenu |
|---|---|
| [Architecture](docs/architecture.md) | Modules, flux de données, décisions de conception |
| [L'API Lodgify](docs/lodgify-api.md) | Endpoints utilisés, mapping des champs, limites |
| [Développement](docs/development.md) | Environnement, tests, style, release |
| [Contribuer](CONTRIBUTING.md) | Process de contribution |
| [Changelog](CHANGELOG.md) | Historique des versions |

---

## Aperçu

### Ce que tu obtiens

**Entités globales** — un calendrier de tous les ménages, une liste de tâches
cochable, et des capteurs de synthèse (ménages aujourd'hui / demain, prochain
ménage, réservations à venir).

**Par logement** — un calendrier de réservations, la prochaine arrivée, le
prochain départ, le prochain ménage, le voyageur actuel, et deux capteurs
binaires (occupé, ménage aujourd'hui).

<table>
  <tr>
    <td width="50%"><img src="assets/screenshot-todo.png" alt="Liste des ménages à faire"></td>
    <td width="50%"><img src="assets/screenshot-calendrier.png" alt="Calendrier des ménages et des réservations"></td>
  </tr>
  <tr>
    <td align="center"><em>Chaque ménage porte son contexte : voyageurs, créneau, priorité, enchaînement.</em></td>
    <td align="center"><em>Ménages et réservations dans le calendrier natif de Home Assistant.</em></td>
  </tr>
</table>

**Cycle de séjour** — chaque logement expose sa phase (`vacant`,
`preparation`, `occupe`, `menage`), un capteur « préparation » pour lancer le
chauffage avant l'arrivée, et un emplacement pour le code d'accès de la
réservation en cours.

**Services** — `lodgify.get_cleanings` et `lodgify.get_bookings` renvoient des
données structurées à injecter dans un message ; `lodgify.mark_cleaning` coche
un ménage ; `lodgify.set_access_code` mémorise un code de serrure ;
`lodgify.refresh` force une mise à jour.

**Évènements** — `lodgify_booking_new`, `lodgify_booking_changed`,
`lodgify_booking_cancelled`, `lodgify_cleaning_new`, `lodgify_cleaning_removed`.

### Le moteur de planification en une phrase

Chaque départ produit un ménage, placé selon : *délai après le check-out →
durée → marge avant le check-in suivant*, contraint par une **plage horaire de
travail** et des **jours travaillés**, avec un **report optionnel à la veille de
l'arrivée** quand le logement reste vide longtemps — le tout réglable
globalement **et logement par logement**.

Détails et exemples : [docs/scheduling.md](docs/scheduling.md).

### Chauffer avant l'arrivée, sans y penser

Le **préchauffage** démarre N heures avant le check-in — durée fixe, ou calculée
à partir de la température extérieure : plus il fait froid, plus on s'y prend
tôt. Le chauffage n'est jamais coupé, il retombe sur une consigne hors-gel, et
**après le ménage**, pas au départ du client.

Deux modes au choix : capteurs + blueprint (tu gardes la main sur tes
thermostats), ou pilotage direct depuis l'intégration. Un **code d'accès** peut
être attaché à chaque réservation, quelle que soit ta serrure.

Tout est optionnel et réglable logement par logement :
[docs/stay-automation.md](docs/stay-automation.md).

<p align="center">
  <img src="assets/screenshot-sejour.png" alt="Réglages du cycle de séjour" width="700">
  <br><em>Préchauffage, consignes par phase et code d'accès — tout dans l'interface.</em>
</p>

<p align="center">
  <img src="assets/screenshot-planification.png" alt="Écran de réglage de la planification" width="700">
  <br><em>Tous les réglages sont dans l'interface, globalement ou logement par logement.</em>
</p>

---

## Installation rapide

1. Récupère ta clé API : Lodgify → **Paramètres → API publique**.
2. Vérifie-la (facultatif mais recommandé) :

   ```bash
   pip install requests
   python3 tools/test_lodgify_api.py TA_CLE_API
   ```

3. HACS → **Dépôts personnalisés** → `https://github.com/kemathy/ha-lodgify`,
   catégorie **Integration** → installer → redémarrer Home Assistant.
4. **Paramètres → Appareils et services → Ajouter une intégration → Lodgify**.

Procédure complète : [docs/installation.md](docs/installation.md).

---

## Exemple : le planning du lendemain envoyé chaque soir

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
        {%- if m.turnover %} ⚠️ ARRIVÉE LE JOUR MÊME ({{ m.guest_count_in }} pers.){% endif %}
        {% endfor %}
```

11 autres recettes : [docs/automations.md](docs/automations.md).

---

## Feuille de route

**✅ Fait dans la version en cours** : cycle de séjour, préchauffage adaptatif
et codes d'accès génériques.

**🚧 Prochain chantier : l'envoi WhatsApp au personnel de ménage.** L'intégration
sait déjà *quoi* envoyer et *quand* ; il manque le canal que l'équipe utilise
vraiment. Objectif : le planning du lendemain, les alertes d'enchaînement et les
annulations directement en WhatsApp — et, dans l'autre sens, une réponse
« fait » qui coche la tâche dans Home Assistant.

Les pistes techniques, les contraintes de l'API WhatsApp (fenêtre de 24 h,
modèles pré-approuvés) et les décisions à trancher sont détaillées dans
[docs/roadmap.md](docs/roadmap.md).

## Compatibilité

| | |
|---|---|
| Home Assistant | 2024.6 ou plus récent (testé jusqu'à 2026.2) |
| Lodgify | Abonnement incluant l'**API publique** |
| Dépendances Python | aucune (utilise `aiohttp` fourni par Home Assistant) |
| Classe IoT | `cloud_polling` (15 min par défaut) |

## À propos

Cette intégration — code, tests, documentation et visuels — a été **développée
par Claude** (Anthropic), modèle `claude-opus-5`, au cours d'une session Cowork,
à partir du besoin exprimé par [@kemathy](https://github.com/kemathy) :
transformer les réservations Lodgify en messages automatiques au personnel de
ménage.

Comment elle a été validée :

- La suite de **28 tests** s'exécute contre une instance Home Assistant réelle
  (2026.2), et les captures d'écran de ce dépôt proviennent d'une instance
  réellement démarrée — pas de montage. Deux bugs ont d'ailleurs été trouvés
  ainsi (voir le [changelog](CHANGELOG.md)).
- ✅ **Testée le 15 août 2026 avec une vraie clé API Lodgify, sur un compte
  réel : l'intégration fonctionne.** Logements, réservations et ménages sont
  correctement récupérés et planifiés.
- Le code reste volontairement tolérant sur les noms de champs (plusieurs
  orthographes acceptées), car les comptes Lodgify ne renvoient pas tous
  exactement la même chose. Si un champ remonte vide chez toi,
  [`tools/test_lodgify_api.py`](tools/test_lodgify_api.py) montre ce que **ton**
  compte renvoie réellement — [ouvre une issue](https://github.com/kemathy/ha-lodgify/issues)
  avec sa sortie, l'ajustement est en général d'une ligne.

## Licence

[MIT](LICENSE).

Ce projet n'est ni affilié ni approuvé par Lodgify.
