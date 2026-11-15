# Sondes et cartographie M9K EP4CE15

Outils de recherche, sans accès JTAG ou flash. La distribution courante du banc
reste un monofichier Python ; Quartus et NumPy servent à la calibration séparée.

La calibration actuelle mesure 56 mémoires single-port 4×2048 sur EP4CE15E22C8.
Elle est vérifiée contre 16 contenus aléatoires indépendants de l'apprentissage,
sans preuve matérielle. Voir `docs/BANC_V19_M9K_CHECKPOINT.md`.

## Reproduction

Python 3, NumPy et Quartus II Web 13.0.1 SP1 avec support Cyclone IV E sont requis.
La version exécutée pour les preuves est celle du serveur Altera ; les outils
propriétaires et leurs installeurs ne sont pas redistribués ici.

```bash
python research/ep4ce15_m9k/probe.py /chemin/projet --quartus-bin /chemin/quartus/bin --fit
python research/ep4ce15_m9k/probe.py /chemin/projet --quartus-bin /chemin/quartus/bin --pattern ones
```

Exécuter ensuite, **séquentiellement sur le même projet**, les motifs
`plane:0` à `plane:18`, puis `random:19000` à `random:19015` avec le même script
et sans `--fit`. Cela réutilise le placement via `quartus_cdb --update_mif` et
`quartus_asm`. Ne pas lancer plusieurs variantes simultanément sur le même projet.

```bash
python research/ep4ce15_m9k/learn.py /chemin/projet --output /chemin/carte
python research/ep4ce15_m9k/test_learn.py
```

`learn.py` refuse une carte incomplète, ambiguë ou insuffisamment vérifiée.
Le décodeur vérifie les dimensions et SHA256 avant lecture des banques physiques :

```bash
python research/ep4ce15_m9k/decode.py --mapping validation/m9k_v19/calibration --region validation/jic_v18/extracted/partial_configuration_crc_region.bin --startup-binary validation/riscv_p1/startup_fixture/startup.bin --output /chemin/banques
```

La recherche de nibbles contigus dans `decode.py` est une première hypothèse
réfutée sur ce JIC (`matches=[]`). Les tableaux de plans de bits et les candidats
suivants documentent la reconstruction partielle réelle ; cette absence de
match nibble ne signifie pas que le décodage physique est invalide.
