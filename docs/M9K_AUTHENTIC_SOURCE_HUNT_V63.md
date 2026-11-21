# Recherche CPU M9K 16 KiB — état vérifié au 2026-11-21

## Sources examinées
1. `marqs85/ossc` ref **v1.12** (GitHub connector): `README.md` blob `54483219207474a1bc91655df9c6525f6fa7e35f`, `software/sys_controller/Makefile` blob `1a919fe175c89981e61bf16a5458c4ab22652ded`. Le README indique `make generate_hex` puis `software/sys_controller/mem_init/sys_onchip_memory2_0.hex`, l'initialisation du sous-module `ip/pulpino_qsys` et `scripts/qsys.patch`. La récupération directe de ce HEX à `v1.12` a retourné **404** : ce n'est pas un fichier source récupéré.
2. `nic034/neoossc` `research/ep4ce15_m9k/solve_missing.py` blob `6c82c27962dc5b515c833bee82b18de3eb0c143b` : solveur existant, pas de nécessité de réécrire.
3. `validation/m9k_v19/calibration/report.json` blob `adef0889dccd1356ef4d238b12b0d586c170ce36` : calibration annoncée de 56 banques x 2048 x 4 bits, 458752 bits, `missing_bits=0` dans la **cartographie physique**. Cela ne veut PAS dire que les 16 KiB CPU sont décodés.
4. `validation/m9k_v19/candidate_results.json` blob `906d7751c8b7dde2988b90e0360d46206c0957ac` : correspondances partielles existantes; plusieurs candidats et traces, ne pas les confondre avec preuve de programme complet.
5. Documentation interne historique : `0x10000`, `0x16000`, `0x18000` ont chacun un bloc de 8192 octets déjà décodé, mais le firmware entier reste non qualifié. La trace partielle antérieure atteint `PC=0x14966` (1 958 instructions) puis s'arrête en zone inconnue.

## Inventaire M9K déjà établi
Blocs attribués :
- `0x10000..0x11fff` : banques 20,21,26,27,32,44,46,51.
- `0x16000..0x17fff` : 2,16,22,38,42,45,48,54.
- `0x18000..0x19fff` : 6,24,25,28,30,35,40,49.

Banques non attribuées : 0,1,3,4,5,7,8,9,10,11,12,13,14,15,17,18,19,23,29,31,33,34,36,37,39,41,43,47,50,52,53,55.

Les 32 banques libres ne correspondent **pas nécessairement** aux deux blocs CPU. Ne pas déduire les 16 KiB par simple ordre numérique.

## Pistes à poursuivre, dans cet ordre
1. Rejouer `solve_missing.py` sur les vrais artefacts épinglés `validation/m9k_v19` et `validation/jic_v18` avec journal des SHA et inventaire des 32 banques libres.
2. Reconstituer la chaîne de build **v1.12** sans confondre la sortie compilée avec le binaire stock `1.12-aud`. Identifier version de toolchain, linker, Picolibc et paramètres de génération HEX ; produire un **oracle de structure**, non un remplacement d'octets authentiques.
3. Rechercher un **oracle indépendant** de la mémoire CPU stock : fichier HEX publié avec provenance, artefact officiel, ou extraction indépendante contrôlée du même firmware. Comparer SHA-256 et positions de bits connus avant toute affectation.
4. Confronter les contraintes de l'ELF/map/objdump authentiques et les pistes physiques du PCB EP4CE15. Une similarité d'instructions ou un unique PC n'est pas une preuve d'identité binaire.
5. En cas d'oracle incomplet, conserver toutes les ambiguïtés, ne produire aucun remplissage ou image flashable.

## Résultat de ce lot
Recherche internet et GitHub réalisée; **aucun nouveau bloc CPU authentifié récupéré**, aucune image reconstituée. Les sources confirment un chemin de génération officiel, mais le HEX généré n'a pas été trouvé dans le tag v1.12. Les banques libres restent à attribuer par preuve indépendante.

## Qualification
Native synthetic: aucun nouveau test exécuté dans ce lot.
RTL Verilator: NON EXÉCUTÉ.
Matériel Bitfunx 1.8: NON QUALIFIÉ.
**NOT_QUALIFIED / FW112_BOOTED=false / flash_permission=false**.
