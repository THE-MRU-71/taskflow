# Revenir en arrière et restaurer Taskflow

Quatre situations, de la plus courante à la plus grave. Les commandes
`pct` se tapent **sur l'hôte Proxmox** (shell du nœud) ; les autres
**dans la LXC Taskflow** (`pct enter <CTID>`, ou `ssh root@<IP-de-la-LXC>`).
Remplace `<CTID>` par le numéro du conteneur Taskflow.

## 1. Avant une mise à jour : un instantané (30 secondes)

Sur l'hôte Proxmox :

```bash
pct snapshot <CTID> avant-v2-6
```

`pct snapshot` fige l'état complet du conteneur (code, base, `.env`) sous
le nom donné. Si la mise à jour tourne mal :

```bash
pct rollback <CTID> avant-v2-6     # remet le conteneur tel qu'il était
pct start <CTID>                   # le rollback laisse le conteneur arrêté
```

Une fois la nouvelle version validée, supprime l'instantané (il grossit
avec le temps) :

```bash
pct delsnapshot <CTID> avant-v2-6
pct listsnapshot <CTID>            # vérifier ce qui reste
```

L'application ne peut pas faire cet instantané elle-même : elle n'a (et ne
doit avoir) aucun accès à l'hôte.

## 2. Une mise à jour lancée depuis la page échoue

Depuis la 2.6, c'est automatique. Si `install.sh` échoue, ou si
l'application ne répond pas correctement après le redémarrage (`/healthz`
lit la base et vérifie le planificateur), le script de mise à jour
réinstalle la version d'avant, à condition que son archive soit encore dans
`/opt/taskflow/updates/` (les 3 plus récentes y sont gardées). La page
« Mettre à jour » affiche alors « retour automatique à la version X
réussi », et le journal détaille ce qui a échoué.

Si le retour échoue aussi, la page le dit : passer au point 1 (instantané)
ou au point 3.

## 3. Revenir à la base d'avant une mise à jour

Chaque installation copie la base avant d'y toucher, dans
`/opt/taskflow/data/taskflow.db.avant-AAAAMMJJ-HHMMSS` (les plus récentes
sont gardées). Pour en remettre une :

```bash
systemctl stop taskflow
cd /opt/taskflow/data
ls -1t taskflow.db.avant-*                 # la plus récente en premier
cp taskflow.db taskflow.db.casse           # on garde l'état actuel, au cas où
cp taskflow.db.avant-20261020-101500 taskflow.db
rm -f taskflow.db-wal taskflow.db-shm      # journaux SQLite de l'ancienne base
chown taskflow:taskflow taskflow.db
systemctl start taskflow
curl -s http://127.0.0.1:8000/healthz      # doit répondre "status":"ok"
```

- `systemctl stop` arrête le service pour que rien n'écrive pendant la copie.
- `ls -1t` liste une sauvegarde par ligne, de la plus récente à la plus ancienne.
- Les fichiers `-wal` / `-shm` appartiennent à la base remplacée : les
  laisser mélangerait deux bases.
- Tout ce qui a été saisi depuis cette copie est perdu.

## 4. Restauration complète depuis PBS (à tester une fois, à froid)

À faire **une fois maintenant**, sur un conteneur de test, pour savoir que ça
marche et combien de temps ça prend. Note la durée ici : ________

1. **Restaurer sous un autre numéro**, sans démarrer : dans l'interface
   Proxmox, stockage PBS > Sauvegardes > la plus récente de Taskflow >
   *Restaurer*, nouveau CT ID (ex. <CTID-TEST>), case « Démarrer après
   restauration » **décochée**.

2. **Isoler le conteneur de test**, sur l'hôte :

   ```bash
   pct set <CTID-TEST> -onboot 0
   pct set <CTID-TEST> -net0 name=eth0,bridge=vmbr0,ip=dhcp,link_down=1
   pct mount <CTID-TEST>
   nano /var/lib/lxc/<CTID-TEST>/rootfs/opt/taskflow/.env    # SMTP_HOST= (vide)
   pct unmount <CTID-TEST>
   pct start <CTID-TEST>
   ```

   - `link_down=1` débranche la carte réseau virtuelle : pas de conflit
     d'IP avec la vraie instance.
   - `SMTP_HOST` vide : le conteneur de test n'enverra aucun rappel réel
     (les mails vont dans les logs).

3. **Rejouer les suppressions**, puis vérifier, dans le conteneur :

   ```bash
   pct enter <CTID-TEST>
   systemctl stop taskflow
   cd /opt/taskflow
   runuser -u taskflow -- .venv/bin/python reapply_deletions.py          # montre
   runuser -u taskflow -- .venv/bin/python reapply_deletions.py --faire  # applique
   systemctl start taskflow
   curl -s http://127.0.0.1:8000/healthz
   sqlite3 data/taskflow.db "select count(*) from users; select count(*) from tasks;"
   ```

   Sur un vrai sinistre, `reapply_deletions.py --faire` se lance **avant**
   de remettre le service en ligne (voir la page confidentialité : une
   suppression demandée ne doit jamais revenir).

4. **Nettoyer** le test, sur l'hôte : `pct stop <CTID-TEST> && pct destroy <CTID-TEST>`.

Sur un vrai sinistre, mêmes étapes avec le numéro d'origine, réseau
branché, `SMTP_HOST` remis, et `TRUSTED_PROXIES` vérifié dans `.env`.
