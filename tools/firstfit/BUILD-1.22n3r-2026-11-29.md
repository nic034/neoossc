# Compilation NeoOSSC 1.22n3r pour OSSC Classic 1.8

La compilation de `a77fdf3c40c75a97721c0609a9dff94078f57ddf` échoue au contrôle TimeQuest avec −20,680 ns en setup. Le correctif isolé [neoossc-1.22n3r-crt-timing.patch](neoossc-1.22n3r-crt-timing.patch) remplace les calculs en série du niveau et du gamma par une ROM de 4096 valeurs et répartit le filtre RGB sur plusieurs cycles. Il décale les métadonnées vidéo et les coefficients du masque de cinq cycles, reprend l’arithmétique P4 et passe Quartus de l’optimisation de surface à l’optimisation de vitesse avec l’effort standard. Les contraintes SDC de référence s’appliquent.

| Contrôle | Résultat |
|---|---|
| Quartus Prime Lite | 24.1std.0, build 1077, EP4CE15E22C8 |
| Ressources | 15 124/15 408 éléments logiques, 962/963 LAB, 55/56 M9K |
| TimeQuest | Setup +0,162 ns, hold +0,101 ns |
| Image de laboratoire | 390 292 octets, bitstream FPGA de 304 245 octets et programme RISC‑V de 62 100 octets |
| Vérification d’image | Conteneur et CRC valides, démarrage du CPU émulé jusqu’au menu Neo Geo |
| Simulation vidéo externe | 131 072 pixels avec filtre horizontal, 8 192 avec modes de couleur et 1 024 avec masque variable |

SHA-256 de l’image compilée

```text
2be05879977020193811af6fb762d9bc1435d61f9a8e709a69083876f49b64bd
```

Pour reproduire la compilation sous Linux ou WSL, partir d’une worktree de la révision ci-dessus avec les sous-modules récursifs. Dans le répertoire de cette worktree, lancer le banc avec Quartus 24.1, la chaîne RISC‑V et Picolibc installés. Remplacer les deux chemins par les emplacements locaux.

```sh
python3 tools/build_custom_firmware.py --sources . --suffix n3r \
  --patch /chemin/vers/neoossc-1.22n3r-crt-timing.patch \
  --quartus-root /chemin/vers/quartus-24.1std --verify-boot
```

La compilation confirme le contenu du BIN. Les essais de capture, de sortie HDMI et de migration depuis `1.12-aud` sur Bitfunx PCB 1.8 restent à faire, y compris le redémarrage après coupure, les profils et la récupération. Le BIN reste réservé au banc.
