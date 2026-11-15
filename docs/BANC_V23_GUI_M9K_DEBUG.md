# Banc GUI v0.23 — exécution M9K partielle en monofichier

15 novembre 2026. Cible déclarée : Bitfunx OSSC Classic PCB 1.8, firmware stock 1.12-aud.

## Fonctionnalités ajoutées

- **Le monofichier `tools/neoossc_riscv_bench.pyw` embarque les trois extraits CPU de 8 Kio** de `validation/m9k_v19` en Base64 avec SHA256 épinglé. Le banc peut rejouer la trace partielle sans clone complet. Ces blocs sont `EXTRACTED_PARTIAL_UNVERIFIED`, pas une image CPU complète.
- Le bouton **M9K 1.12 • 24 Kio**, ou **F6**, charge `0x10000..0x11FFF`, `0x16000..0x17FFF`, `0x18000..0x19FFF` dans un bus neuf. Les plages `0x12000..0x15FFF` et `0x1A000..0x1A3FF` restent inconnues et non exécutables.
- **POWER ON** déclenche les instructions RV32EMC à partir du reset `0x10080` ; le modèle EPCQ2 répond `RDID=0x15` à `0x20108`. Point d'arrêt reproductible ciblé : `PC=0x14966` après 1 958 instructions. Ce n'est **pas** un boot complet.
- **Pause/Reprise**, **Pas CPU**, **Reset CPU** et **Export trace** donnent accès au compteur, au PC, à la cause d'arrêt, aux registres et à la trace CPU en JSON.
- **JIC FLASH (LECTURE)** fonctionne avec le mode M9K en plus des ELF/HEX de laboratoire. La remise sous tension reconstruit le bus et revérifie l'empreinte du JIC complet ; si le fichier est modifié, le redémarrage est refusé. Le flash XIP reste en lecture seule.
- Si les trois fichiers M9K externes sont présents, leurs SHA256 sont contrôlés et ils sont utilisés. Sinon, s'ils sont tous absents, la copie embarquée est utilisée. La présence partielle ou la modification d'un fichier empêche le chargement.

## Validation à rejouer sur la révision intégrée

```sh
python tools/neoossc_riscv_bench.pyw --self-test
python tools/neoossc_riscv_bench.pyw --replay-m9k
python tests/riscv_m9k_runtime/run_tests.py
python tests/riscv_epcq/test_partial_boot.py
```

Le lot a fait passer **5 tests isolés** du nouveau runtime (données synthétiques) en local. Les contrôles intégrés au banc sont ajoutés mais ne doivent pas être présentés comme réussis tant que les jobs Linux/Windows ne se sont pas exécutés. GitHub Actions était bloqué avant toute étape au checkpoint précédent.

## Limites bloquantes

- `firmware_1_12_booted=false`, `full_fpga_hdmi=false`, `NOT_QUALIFIED`, `flash_permission=false`.
- Un `OSSC 1.12-aud.bin` est une image de mise à jour/configuration FPGA, pas un exécutable CPU brut.
- Pas de gestion complète du FPGA, ADC, HDMI, PLL, composant flash physique, cycles exacts ni menus stock authentiques.
- Aucune écriture matérielle, JTAG, microSD ou flash. Aucun flashage recommandé avant qualification sur matériel.

**Suite :** résoudre les banques M9K contenant les instructions à `0x14966`, vérifier leur désassemblage RV32E, poursuivre le vrai programme sans inventer les octets manquants et étendre les périphériques selon les séquences effectivement exécutées.