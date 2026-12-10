# Creating your own project template

**English** · [Français](modeles-projet.md)

When someone creates a project, the **Category** list offers templates. Two
ship with Taskflow:

| Key | Name | What it gives the project |
|---|---|---|
| `fete` | Party | Tasks, plus the **Budget and participants** page (prices, groups, payments, expenses, Excel export) and a video guide |
| `general` | General (tasks only) | Tasks only |

A template decides two things: whether the project gets the budget page, and
which example texts appear in its fields. This guide shows how to add your
own, using a "Group trip" template as the example. It takes about ten
minutes and touches three files.

---

## 1. Declare the template

Open `app/modeles_projet.py` and add an entry to the `MODELES` dictionary.
The order of the entries is the order of the Category list.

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

| Field | Required | Role |
|---|---|---|
| `label` | yes | Name shown in the Category list and on the project page |
| `description` | yes | One sentence under the list, to help people choose |
| `budget` | yes | `True` = the project gets the Budget and participants page |
| `exemple_nom` | yes | Placeholder of the "Project name" field |
| `exemple_tache` | yes | Placeholder of the task title field on the project page |
| `guide` | no | Name of a video guide, see [step 4](#4-optional-a-video-guide) |
| `guide_langues` | no | Languages that have their own video, e.g. `["en"]` |
| `etapes` | no | Written steps shown under the video |

Rules for the **key** (`"voyage"` above):

- lowercase letters, digits and `-` only, **20 characters at most**: it is
  stored on each project (`projects.modele` column) and used in the guide's
  address (`/guides/<key>`);
- **never rename or remove a key once projects use it.** A project whose key
  no longer exists falls back to the default template (`MODELE_DEFAUT`,
  "Party"), so it would suddenly get a budget page it never had.

The texts are **translation keys**: write them in French **without
accents**, like every text in the code. Step 2 gives them their displayed
French and English versions.

## 2. Translate the texts

Every text of the template needs an entry in two files:

- `app/locales/en.json`: the English text;
- `app/locales/fr.json`: the French text as displayed, with accents.

The key is the exact text written in `modeles_projet.py`. Add the lines at
the end of each file, before the closing `}` (mind the comma on the line
before):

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

A missing translation never breaks a page: the text simply shows as written
in the code. The tests, however, will point it out (step 3).

If you only ever use one language, you still need both files: the tests
check both.

## 3. Run the tests

```bash
cd /opt/taskflow
.venv/bin/pip install httpx2 openpyxl     # once: tools used only by the tests
.venv/bin/python test_correctifs.py
```

The suite runs on a throwaway database and never touches your data. It
takes a minute or two and ends with a summary such as:

```
1612 tests passes, 0 echecs
```

A forgotten translation shows up like this, with the exact text to add:

```
  ECHEC categories : aucun texte sans traduction anglaise ['Voyage de groupe', ...]
  ECHEC pages et mails projets : aucun texte francais absent de fr.json ['Voyage de groupe', ...]
```

(The suite reports in French: `ECHEC` = failed, `aucun texte sans
traduction anglaise` = no text without an English translation.)

## 4. Optional: a video guide

The "Party" template has a **User guide** button that opens a short video
and the same steps in writing. To give yours one:

1. Record the screen while you use a project of this template (no sound
   needed, the page says the video is silent). Export it as **MP4 (H.264)**
   and take one frame as a **JPG** poster.
2. Put the files in `app/static/guides/`, named after the `guide` field:
   `voyage.mp4` and `voyage.jpg`. For an English version, add
   `voyage-en.mp4` and `voyage-en.jpg`.
3. Fill in the fields:

```python
        "guide": "voyage",
        "guide_langues": ["en"],   # only if voyage-en.mp4 exists
        "etapes": [
            "Cree le projet avec la categorie « Voyage de groupe ».",
            "Ajoute un tarif par prix : Adulte, Enfant...",
        ],
```

Each step is a translation key too: add it to `en.json` and `fr.json`. A
language missing from `guide_langues` gets the French video.

## 5. Apply it on your server

The application reads templates at startup, so restart after editing:

```bash
systemctl restart taskflow
systemctl status taskflow     # should show active (running)
```

If the service doesn't start, the log gives the line at fault (usually a
missing comma or quote):

```bash
journalctl -u taskflow -n 30 --no-pager
```

---

## Keeping your template through updates

An update **replaces the whole `app/` folder** -- that's how files removed
between versions disappear. Your edits to `modeles_projet.py`, the locale
files and `static/guides/` are replaced with it. Your projects are safe
(they live in the database), but the template's entry is gone and its
projects fall back to the default template until you add it again.

Three ways to deal with it, from simplest to most durable:

1. **Propose it for everyone.** If your template can be useful to others,
   open a pull request on
   [THE-MRU-71/taskflow](https://github.com/THE-MRU-71/taskflow) with the
   three files changed. Once released, it's part of every update.
2. **Add it back after each update.** Keep your additions in a text file
   outside `/opt/taskflow` (the `MODELES` entry and the lines of both
   locale files, plus your videos), paste them back after updating, run
   the tests and restart. Don't copy whole files back over the new
   version: the locale files change with almost every release, and an old
   copy would undo those changes.
3. **Run your own fork.** Fork the repository, add the template there, and
   publish your own releases with `bash build.sh` and `gh release create`
   (see "Updating" in the [README](../README.md#updating)). Then point the
   instance at your fork in `/opt/taskflow/.env`:

   ```
   UPDATE_REPO=your-name/taskflow
   ```

   and `systemctl restart taskflow`. The **Update** button then installs
   your releases. This applies to the manual install; the Proxmox
   `update` command always fetches the official repository.

---

## What a template can and cannot do

A template switches the budget page on or off and sets example texts. It
does not create tasks in advance, add new kinds of pages, or change who can
see what: every project works the same way (members, task assignment,
progress). Those would be changes to the application itself, best
discussed in an issue first.
