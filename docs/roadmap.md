# Feuille de route

[← Retour au sommaire](../README.md)

Ce document liste ce qui est envisagé pour la suite, et surtout **les décisions
à trancher avant de coder**. Rien ici n'est engagé : c'est une base de
discussion.

---

## 🚧 En préparation — envoi WhatsApp au personnel de ménage

**Le besoin.** Aujourd'hui, l'intégration produit le planning ; c'est
`notify.*` qui l'envoie. Or le personnel de ménage est joignable sur WhatsApp,
pas sur l'app Home Assistant. L'objectif est donc d'envoyer le planning du
lendemain, les alertes d'enchaînement et les annulations **directement dans une
conversation WhatsApp**, sans que l'équipe ait quoi que ce soit à installer.

### La contrainte qui structure tout : la fenêtre de 24 h

WhatsApp ne permet pas d'écrire librement à quelqu'un. Il faut distinguer :

| Situation | Ce qu'on peut envoyer | Coût |
|---|---|---|
| La personne t'a écrit il y a moins de 24 h | Texte libre (« service ») | gratuit |
| Hors de cette fenêtre | Uniquement un **modèle pré-approuvé** par Meta | facturé au message |

Depuis le 1er juillet 2025, la facturation se fait **par message** et non plus
par conversation. Un planning de ménage relève de la catégorie **utility**
(≈ 0,004 $/message aux tarifs US, variable selon le pays) — et il est **gratuit**
s'il part pendant une fenêtre de service ouverte.

Conséquence concrète pour nous : le message de 18 h « voici les ménages de
demain » part presque toujours **hors fenêtre**. Il faudra donc un **modèle
approuvé** avec des variables (logement, horaire, nombre de personnes), et non
du texte libre. C'est le point qui conditionne la conception du message, pas un
détail d'implémentation.

### Trois pistes techniques

| Piste | Principe | Pour | Contre |
|---|---|---|---|
| **A. Cloud API officielle (Meta)** | Compte WhatsApp Business + numéro dédié, appels REST vers Meta | Pérenne, aucun risque de bannissement, gratuit sous 1 000 conversations/mois selon les paliers | Vérification d'entreprise, modèles à faire approuver, numéro dédié obligatoire |
| **B. Passerelle tierce** (Green API, Whatspie, 360dialog…) | Un service s'occupe de la connexion, on appelle son API | Mise en route en quelques minutes | Abonnement mensuel, dépendance à un tiers, données voyageurs qui transitent chez lui |
| **C. Auto-hébergée** (OpenWA, whatsapp-web.js…) | Un conteneur pilote WhatsApp Web avec un numéro personnel | Gratuit, aucun tiers | **Non officiel** : risque réel de bannissement du numéro, casse à chaque mise à jour de WhatsApp |

**Recommandation à ce stade : piste A.** Envoyer des noms de voyageurs et des
adresses depuis un numéro qui peut se faire bannir du jour au lendemain n'est
pas tenable pour un usage professionnel. La piste C reste acceptable pour
maquetter.

### Ce qu'on construirait

L'envoi WhatsApp n'a **rien de spécifique à Lodgify** : ce doit être une
intégration séparée, réutilisable, plutôt qu'un bout de code enterré ici.

```text
ha-whatsapp-cloud (nouveau)          ha-lodgify (existant)
  notify.whatsapp_menage       ←──   lodgify.get_cleanings
  service d'envoi de modèle           évènements lodgify_cleaning_*
  webhook de réception  ──────────→   lodgify.mark_cleaning
```

Côté Lodgify, une seule addition serait utile : un **carnet de destinataires
par logement** (qui s'occupe de quoi), pour que l'automatisation n'ait pas à
coder en dur une table de routage.

### Le vrai gain : la boucle de retour

Le plus intéressant n'est pas d'envoyer, c'est de **recevoir**. Si l'équipe
répond « fait » dans WhatsApp, le webhook peut appeler `lodgify.mark_cleaning`
et cocher la tâche. Le ménage devient alors traçable sans que personne
n'ouvre Home Assistant — et la relance de 17 h ne part que vers ceux qui n'ont
pas répondu.

### Décisions à prendre ensemble

1. **Piste A, B ou C ?** — dépend de la volonté de créer un compte WhatsApp
   Business et d'y dédier un numéro.
2. **Un message groupé ou un message par ménage ?** Un récapitulatif du soir est
   plus économique ; un message par ménage se coche individuellement.
3. **Quelles données part-on à envoyer ?** Nom du voyageur et nombre de
   personnes sont utiles au ménage, mais ce sont des données personnelles qui
   sortent de ton système. Un message ne citant que le logement et l'horaire est
   défendable.
4. **Groupe WhatsApp ou conversations individuelles ?** Les groupes ne sont pas
   supportés par l'API officielle — ce point tranche à lui seul entre A et C.

### Étapes envisagées

1. Choisir la piste et, si A, créer le compte WhatsApp Business + numéro
2. Rédiger et faire approuver les modèles (planning du soir, alerte
   enchaînement, annulation)
3. Prototyper l'envoi avec `rest_command` dans Home Assistant — avant tout code
4. Extraire le résultat en intégration `ha-whatsapp-cloud` avec config flow
5. Ajouter le webhook de réception et le bouclage sur `lodgify.mark_cleaning`
6. Ajouter le carnet de destinataires par logement côté `ha-lodgify`

---

## ✅ Livré depuis — cycle de séjour et codes d'accès

Le **chauffage piloté par le cycle de séjour** et la **couche générique de codes
d'accès** sont implémentés : voir [Cycle de séjour](stay-automation.md).

Reste à faire sur ce sujet : une intégration **`ha-igloohome`** séparée, qui
générerait le PIN et appellerait `lodgify.set_access_code`. Le découpage est
volontaire — quelqu'un avec une Nuki ou une TTLock doit pouvoir utiliser la
même mécanique.

Ce qu'il faudra pour la construire :

- un compte développeur igloohome (OAuth 2.0 *client credentials*, base
  `https://api.igloohome.co`) ;
- l'*algoPIN* comme mode de génération : les codes sont calculés par
  algorithme, donc la serrure n'a besoin d'**aucune connexion** et un code peut
  être émis des semaines à l'avance — exactement ce que demande une location
  saisonnière ;
- un config flow (client id / secret), la liste des serrures, et une entité par
  serrure ;
- un service `igloohome.create_pin(lock, start, end)` renvoyant le code, à
  brancher sur le blueprint
  [`code_acces.yaml`](../blueprints/automation/lodgify/code_acces.yaml).

## Autres pistes, non priorisées

- **Webhooks Lodgify** — remplacer une partie du polling par
  `POST /webhooks/v1/subscribe`. Suppose une URL publique joignable ; le polling
  resterait en filet de sécurité. Voir
  [décisions de conception](architecture.md#décisions-de-conception).
- **Découverte dynamique des logements** — éviter le rechargement manuel quand
  un logement est ajouté dans Lodgify.
- **Ménages récurrents** — aération ou entretien d'un logement qui reste vide
  plusieurs semaines, aujourd'hui non couverts (seuls les départs génèrent des
  ménages).
- **Préchauffage rétroactif** — mesurer la vitesse de montée en température
  réellement observée et corriger la durée saison après saison, plutôt que de
  s'en remettre à un coefficient réglé à la main.
- **Temps de trajet entre logements** — détecter deux ménages qui se
  chevauchent alors qu'ils sont géographiquement incompatibles.
- **Messagerie Lodgify** — exposer les conversations voyageurs, déjà
  disponibles dans l'API.

---

## Sources

- [WhatsApp Business — tarification par message (2026)](https://blueticks.co/blog/whatsapp-business-pricing-change-2026-per-message)
- [WhatsApp Business API — guide tarifaire 2026](https://www.engagelab.com/blog/whatsapp-business-api-pricing)
- [Intégrations WhatsApp existantes pour Home Assistant](https://community.home-assistant.io/t/whatsapp-integrations/615456)
- [igloohome — API pour développeurs](https://www.igloohome.co/developers)
- [igloohome — qu'est-ce que l'algoPIN](https://igloocompany.stoplight.io/docs/igloohome-api/cbc75e9e68e0e-what-is-algo-pin)
