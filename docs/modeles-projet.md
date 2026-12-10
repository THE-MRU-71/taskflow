# Creer son propre modele de projet

[English](project-templates.md) · **Français**

A la creation d'un projet, la liste **Categorie** propose des modeles. Deux
sont fournis avec Taskflow :

| Cle | Nom | Ce qu'il donne au projet |
|---|---|---|
| `fete` | Fete | Des taches, plus la page **Budget et participants** (tarifs, groupes, paiements, depenses, export Excel) et un guide video |
| `general` | General (taches seulement) | Des taches seulement |

Un modele decide de deux choses : si le projet a la page budget, et quels
exemples s'affichent dans ses champs. Ce guide montre comment ajouter le
sien, avec un modele « Voyage de groupe » en exemple. Compter une dizaine
de minutes, trois fichiers a modifier.

---

## 1. Declarer le modele

Ouvre `app/modeles_projet.py` et ajoute une entree au dictionnaire
`MODELES`. L'ordre des entrees est l'ordre de la liste Categorie.

```python
MODELES: dict[str, dict] = {
    "fete": {
        ...
    },
    "voyage": {
        "label": "Voyage de groupe",
        "description": "Les taches d'un voyage a plusieurs, avec le budget : tarifs, participants, paiements et depenses.",
        "budget": True,
        "exemple_nom": "ex. Week-end a la montagne",
        "exemple_tache": "ex. Reserver le gite",
    },
    "general": {
        ...
    },
}
```

| Champ | Obligatoire | Role |
|---|---|---|
| `label` | oui | Nom affiche dans la liste Categorie et sur la page du projet |
| `description` | oui | Une phrase sous la liste, pour aider a choisir |
| `budget` | oui | `True` = le projet a la page Budget et participants |
| `exemple_nom` | oui | Texte d'exemple du champ « Nom du projet » |
| `exemple_tache` | oui | Texte d'exemple de l'intitule d'une tache, sur la page du projet |
| `guide` | non | Nom d'un guide video, voir [l'etape 4](#4-facultatif--un-guide-video) |
| `guide_langues` | non | Langues qui ont leur propre video, par ex. `["en"]` |
| `etapes` | non | Etapes ecrites affichees sous la video |

Regles pour la **cle** (`"voyage"` ci-dessus) :

- lettres minuscules, chiffres et `-` seulement, **20 caracteres au plus** :
  elle est enregistree sur chaque projet (colonne `projects.modele`) et sert
  dans l'adresse du guide (`/guides/<cle>`) ;
- **ne jamais renommer ni supprimer une cle deja utilisee par des projets.**
  Un projet dont la cle n'existe plus retombe sur le modele par defaut
  (`MODELE_DEFAUT`, « Fete ») : il aurait soudain une page budget qu'il n'a
  jamais eue.

Les textes sont des **cles de traduction** : ecris-les en francais **sans
accents**, comme tous les textes du code. L'etape 2 leur donne leur version
francaise affichee et leur version anglaise.

## 2. Traduire les textes

Chaque texte du modele a besoin d'une entree dans deux fichiers :

- `app/locales/en.json` : le texte anglais ;
- `app/locales/fr.json` : le texte francais tel qu'il s'affiche, avec les
  accents.

La cle est le texte exact ecrit dans `modeles_projet.py`. Ajoute les lignes
a la fin de chaque fichier, avant le `}` final (attention a la virgule de
la ligne precedente) :

```json
 "Voyage de groupe": "Group trip",
 "Les taches d'un voyage a plusieurs, avec le budget : tarifs, participants, paiements et depenses.": "The tasks of a trip with several people, with the budget: prices, participants, payments and expenses.",
 "ex. Week-end a la montagne": "e.g. Weekend in the mountains",
 "ex. Reserver le gite": "e.g. Book the cottage"
```

```json
 "Voyage de groupe": "Voyage de groupe",
 "Les taches d'un voyage a plusieurs, avec le budget : tarifs, participants, paiements et depenses.": "Les tâches d’un voyage à plusieurs, avec le budget : tarifs, participants, paiements et dépenses.",
 "ex. Week-end a la montagne": "ex. Week-end à la montagne",
 "ex. Reserver le gite": "ex. Réserver le gîte"
```

Une traduction absente ne casse jamais une page : le texte s'affiche
simplement tel qu'il est ecrit dans le code. Les tests, eux, la signalent
(etape 3).

Meme si tu n'utilises qu'une langue, remplis les deux fichiers : les tests
verifient les deux.

## 3. Lancer les tests

```bash
cd /opt/taskflow
.venv/bin/pip install httpx2 openpyxl     # une fois : outils servant aux tests seulement
.venv/bin/python test_correctifs.py
```

| Commande | Ce qu'elle fait |
|---|---|
| `pip install httpx2 openpyxl` | Installe le client HTTP de test et la lecture Excel, dont l'application elle-meme n'a pas besoin |
| `python test_correctifs.py` | Lance la suite sur une base jetable : tes donnees ne sont jamais touchees |

La suite prend une a deux minutes et se termine par un bilan du genre :

```
1612 tests passes, 0 echecs
```

Une traduction oubliee apparait ainsi, avec le texte exact a ajouter :

```
  ECHEC categories : aucun texte sans traduction anglaise ['Voyage de groupe', ...]
  ECHEC pages et mails projets : aucun texte francais absent de fr.json ['Voyage de groupe', ...]
```

## 4. Facultatif : un guide video

Le modele « Fete » a un bouton **Guide d'utilisation** qui ouvre une courte
video et les memes etapes par ecrit. Pour en donner un au tien :

1. Filme l'ecran pendant que tu utilises un projet de ce modele (sans son :
   la page indique que la video est muette). Exporte-la en **MP4 (H.264)**
   et garde une image en **JPG** pour l'affiche.
2. Place les fichiers dans `app/static/guides/`, au nom du champ `guide` :
   `voyage.mp4` et `voyage.jpg`. Pour une version anglaise, ajoute
   `voyage-en.mp4` et `voyage-en.jpg`.
3. Renseigne les champs :

```python
        "guide": "voyage",
        "guide_langues": ["en"],   # seulement si voyage-en.mp4 existe
        "etapes": [
            "Cree le projet avec la categorie « Voyage de groupe ».",
            "Ajoute un tarif par prix : Adulte, Enfant...",
        ],
```

Chaque etape est elle aussi une cle de traduction : ajoute-la a `en.json` et
`fr.json`. Une langue absente de `guide_langues` recoit la video francaise.

## 5. L'appliquer sur ton serveur

L'application lit les modeles au demarrage : relance-la apres la
modification.

```bash
systemctl restart taskflow
systemctl status taskflow     # doit afficher active (running)
```

Si le service ne demarre pas, le journal donne la ligne en cause (le plus
souvent une virgule ou un guillemet oublie) :

```bash
journalctl -u taskflow -n 30 --no-pager
```

`-n 30` affiche les 30 dernieres lignes, `--no-pager` les ecrit d'un bloc.

---

## Garder son modele a travers les mises a jour

Une mise a jour **remplace tout le dossier `app/`** : c'est ainsi que les
fichiers retires d'une version a l'autre disparaissent. Tes modifications de
`modeles_projet.py`, des fichiers de traduction et de `static/guides/` sont
remplacees avec lui. Tes projets ne risquent rien (ils sont dans la base),
mais l'entree du modele disparait, et ses projets retombent sur le modele
par defaut jusqu'a ce que tu la remettes.

Trois facons de s'en accommoder, de la plus simple a la plus durable :

1. **Le proposer a tout le monde.** Si ton modele peut servir a d'autres,
   ouvre une pull request sur
   [THE-MRU-71/taskflow](https://github.com/THE-MRU-71/taskflow) avec les
   trois fichiers modifies. Une fois publie, il fait partie de chaque mise a
   jour.
2. **Le remettre apres chaque mise a jour.** Garde tes ajouts dans un
   fichier texte hors de `/opt/taskflow` (l'entree de `MODELES`, les lignes
   des deux fichiers de traduction, et tes videos), recolle-les apres la mise
   a jour, lance les tests et relance le service. Ne recopie pas des
   fichiers entiers par-dessus la nouvelle version : les fichiers de
   traduction changent a presque chaque version, et une ancienne copie
   annulerait ces changements.
3. **Tenir son propre fork.** Fais un fork du depot, ajoute-y le modele, et
   publie tes propres releases avec `bash build.sh` et `gh release create`
   (voir « Mettre a jour » dans le [README](../README.fr.md#mettre-a-jour)).
   Indique ensuite ton fork a l'instance, dans `/opt/taskflow/.env` :

   ```
   UPDATE_REPO=ton-nom/taskflow
   ```

   puis `systemctl restart taskflow`. Le bouton **Mettre a jour** installe
   alors tes releases. Cela vaut pour l'installation manuelle ; la commande
   `update` du script Proxmox va toujours chercher le depot officiel.

---

## Ce qu'un modele peut faire, et ce qu'il ne fait pas

Un modele active ou non la page budget et fixe des textes d'exemple. Il ne
cree pas de taches a l'avance, n'ajoute pas de nouvelles sortes de pages et
ne change pas qui voit quoi : tous les projets fonctionnent de la meme facon
(membres, attribution des taches, avancement). Ce serait des changements de
l'application elle-meme, a discuter d'abord dans une issue.
