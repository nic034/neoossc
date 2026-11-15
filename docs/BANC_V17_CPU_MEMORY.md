# Banc v0.17.0 — mémoire CPU et startup officiel

Lot local du 15 novembre 2026, sur la base GitHub
`8d40148f6319cb490114c55f3f6446e4a9ced48f`. Aucun commit/push effectué.

## Résultat

54 autotests passent. Une sonde compilée avec le startup officiel v1.12 rejoint
un `alt_main` synthétique en passant par le reset matériel et écrit
`STARTUP FIXTURE` sur le LCD via le CPU invité. Deux relectures sont identiques.
L'application officielle complète n'a pas démarré ; sa reconstruction avec audio
reste bloquée par la taille mémoire.

## Audit des sources

Référence : `marqs85/ossc@429b0f720178f98e96b7ab63ff79934ed6026536`.
Les hashes des sources et commits des sous-modules figurent dans
`validation/riscv_p1/source_audit.json`.

- `public.mk` utilise RV32EMC/ilp32e ; le `system.h` Nios est historique.
- `link.common.ld` fixe RAM `0x10000..0x1a3ff`, pile minimale 1200 octets,
  sommet de pile `0x1a400`.
- `crt0.boot_E.S` place le saut de reset à l'offset 0x80, initialise x1..x15,
  la pile et le BSS, puis appelle `alt_main`.
- Le RTL zero-riscy épinglé calcule le reset avec `EXC_OFF_RST=0x80`.
- Le Makefile génère le binaire par objcopy avec `--change-addresses -0x10000`,
  puis appelle `bin2hex 4`. Chaque adresse HEX est un **index de mot**, et les
  quatre octets de données sont renversés. Un import Intel HEX standard donnerait
  des adresses et octets incorrects.
- `sys_onchip_memory2_0.hex` n'est pas suivi dans ce tag. Le binaire d'application
  n'est donc pas récupérable simplement en téléchargeant ce chemin source.
- `rv-reprogram.tcl` charge la RAM via JTAG ; il a été lu, jamais exécuté.

## Reconstruction complète : blocage mesuré

GCC Debian 12.2.0, binutils 2.40, Picolibc 1.8. Paquets téléchargés avec contrôle
taille/SHA256 ; références exactes dans `toolchain_packages.json`.
Le script `tools/rebuild_ossc112_cpu.py` vérifie le commit et l'absence de
modifications suivies, puis reconstruit avec audio et les options de compilation
applicatives d'origine. Les chemins Picolibc sont relocalisés sans modifier les
sources. L'archive BSP RISC-V précompilée du tag est conservée et son SHA enregistré.

Résultat reproductible : **BLOCKED**, dépassement RAM **556 octets**.
Les essais `-Oz`, puis `-msave-restore`, puis désactivation d'inlining ciblée et
`-mshorten-memrefs` restent respectivement à +556, +196 et +164 octets.
Aucune de ces variantes ne constitue une image utilisable. La Picolibc choisie
par cette toolchain provient du multilib RV32EM sans C ; sa reconstruction pour
RV32EMC est la prochaine piste mesurable. La version exacte de la toolchain ayant
produit la release n'est pas établie.

Commande de reproduction après préparation des sources et paquets :

```bash
python tools/rebuild_ossc112_cpu.py --upstream /chemin/ossc-v1.12 --toolchain /chemin/toolchain --output /chemin/rapport
```

Le code de sortie 2 et `status=BLOCKED` sont attendus pour cet environnement.
Les logs `reference_build/` font foi ; la RAM, la pile et l'audio sont préservés.

## Sonde compilée : périmètre strict

Le fichier `tests/riscv_startup/alt_main_fixture.S` est un programme synthétique
de test. Il remplace seulement l'application après le startup, et n'appelle pas
le véritable `alt_main` du HAL ni le `main` de l'OSSC.
Le startup et le linker officiels sont utilisés sans modification ; le lien
fixe explicitement l'entrée ELF à 0x10080 pour ce test.

| Point vérifié | Valeur de cette sonde |
|---|---|
| Reset | 0x10080 |
| reset_handler | 0x10090 |
| alt_main synthétique | 0x100da |
| Fin de sonde | 0x10110 |
| Instructions jusqu'à la fin | 154 |
| Pile initialisée | 0x1a400 |
| BSS vérifié | 0x10134..0x10143, zéro |
| LCD invité | STARTUP FIXTURE |
| Relectures | 2 identiques |

`build_riscv_startup_probe.py` reconstruit ELF/binaire/HEX avec le GCC croisé et
le convertisseur C officiel compilé sur l'hôte. `run_tests.py` confronte le HEX
au binaire d'origine, vérifie le chemin d'exécution, la pile, le BSS et le LCD.
Les adresses attendues correspondent à cette source et cette toolchain épinglée.

```bash
python tools/build_riscv_startup_probe.py --upstream /chemin/ossc-v1.12 --toolchain /chemin/toolchain
python tests/riscv_startup/run_tests.py
python tools/neoossc_riscv_bench.pyw --self-test
```

## Import dans le monofichier

Le bouton de sélection accepte maintenant un fichier `.hex` accompagné du
manifeste `<nom>.hex.json`. La sonde incluse est un exemple complet.
L'importeur vérifie checksum des lignes, largeur/adressage, EOF, taille RAM,
reset, ISA/ABI, commit et SHA256 de la mémoire décodée. Une erreur conserve
l'ancien état CPU ; les fichiers sont revalidés lors d'une remise sous tension.
La provenance du manifeste est une **déclaration**, jamais une authentification.
Les niveaux acceptés sont `SYNTHETIC` et `REBUILT_UNVERIFIED` ; une déclaration
`EXTRACTED` est refusée tant que sa preuve ne peut pas être contrôlée.

Le fichier `.bin` du convertisseur contient ici des instructions de sonde,
**ce n'est pas une image d'update FPGA à flasher**. Pour l'essai, sélectionner
`startup.hex`, pas `startup.bin`.

## Limites et suite

Les tests locaux passent ; les jobs Linux/Windows proposés ne sont pas exécutés
à distance. Le chemin graphique HEX est implémenté mais non vérifié visuellement
dans cet environnement sans affichage. Le double-clic Windows reste non qualifié.
Pas de mesure de cycles matériels, d'oracle ISA exhaustif, de boot complet,
d'extraction RBF, de nouvelle simulation RTL vidéo ou d'essai sur Bitfunx.

La prochaine étape reste la reconstruction complète dans la mémoire réelle,
puis les blocages ISA/MMIO du programme obtenu. Statut `NOT_QUALIFIED`,
`flash_permission=false` ; aucun accès matériel/JTAG/flash.
