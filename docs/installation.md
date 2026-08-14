# Installation

[← Retour au sommaire](../README.md)

## 1. Prérequis

| | |
|---|---|
| Home Assistant | **2024.6** ou plus récent |
| Lodgify | Un abonnement donnant accès à l'**API publique** |
| HACS | Recommandé, mais l'installation manuelle fonctionne aussi |

L'intégration n'installe aucune dépendance Python : elle utilise `aiohttp`,
déjà fourni par Home Assistant.

## 2. Obtenir la clé API Lodgify

1. Connecte-toi à [app.lodgify.com](https://app.lodgify.com).
2. **Paramètres** (Settings) → **API publique** (Public API).
3. Génère une clé et copie-la.

> Si le menu « API publique » n'apparaît pas, ton offre Lodgify ne l'inclut
> pas — contacte leur support. Sans API publique, cette intégration ne peut pas
> fonctionner.

La clé est un secret : elle donne accès en lecture **et en écriture** à ton
compte Lodgify. Ne la publie jamais dans une issue GitHub, une capture d'écran
ou un fichier YAML versionné.

## 3. Vérifier la clé avant d'installer (recommandé)

Le dépôt fournit un script autonome qui n'a besoin ni de Home Assistant ni de
l'intégration :

```bash
pip install requests
python3 tools/test_lodgify_api.py TA_CLE_API
```

Il affiche :

- la liste de tes logements avec leurs identifiants ;
- tes prochaines réservations ;
- **les noms de champs JSON réellement renvoyés par ton compte** ;
- un test du filtre `DepartureDate` (utilisé pour retrouver le ménage d'hier).

Garde cette sortie sous la main : si un champ remonte vide dans Home Assistant
(nom du client, nombre de personnes…), c'est elle qui permet de diagnostiquer.
Pense à **retirer la clé API** de la sortie avant de la partager.

## 4a. Installation via HACS (recommandé)

1. HACS → **Intégrations** → menu ⋮ (en haut à droite) → **Dépôts
   personnalisés**.
2. Dépôt : `https://github.com/kemathy/ha-lodgify` — Catégorie : **Integration**
   → **Ajouter**.
3. Cherche **Lodgify** dans la liste, ouvre-la, **Télécharger**.
4. **Redémarre Home Assistant**.

Les mises à jour apparaîtront ensuite directement dans HACS.

## 4b. Installation manuelle

1. Télécharge l'archive du dépôt.
2. Copie le dossier `custom_components/lodgify` dans le dossier
   `custom_components` de ta configuration Home Assistant :

   ```text
   config/
   └── custom_components/
       └── lodgify/
           ├── __init__.py
           ├── manifest.json
           └── …
   ```

3. **Redémarre Home Assistant.**

## 5. Ajouter l'intégration

1. **Paramètres → Appareils et services → Ajouter une intégration**.
2. Cherche **Lodgify**.
3. Colle la clé API → **Valider**.

L'intégration teste immédiatement la clé en appelant `/v2/properties`. En cas
d'erreur :

| Message | Cause |
|---|---|
| *Clé API refusée* | Clé invalide, révoquée, ou offre Lodgify sans API publique |
| *Impossible de joindre l'API Lodgify* | Réseau, DNS, ou panne côté Lodgify |

Après validation, un appareil **Lodgify** est créé, plus un appareil par
logement, et les entités apparaissent dans la minute.

![Page de l'intégration Lodgify](../assets/screenshot-integration.png)

## 6. Et ensuite

- Régler la planification des ménages → [Configuration](configuration.md)
- Comprendre le calcul des créneaux → [Planification](scheduling.md)
- Écrire ta première automatisation → [Recettes](automations.md)

## Mise à jour

Via HACS : bouton **Mettre à jour**, puis redémarrage de Home Assistant.

En manuel : remplace le dossier `custom_components/lodgify` et redémarre.
Les options de configuration sont conservées.

## Désinstallation

1. **Paramètres → Appareils et services → Lodgify** → menu ⋮ → **Supprimer**.
2. Supprime l'intégration dans HACS (ou le dossier `custom_components/lodgify`).
3. Redémarre Home Assistant.

L'état « ménage fait » stocké localement est effacé avec l'entrée de
configuration.
