# NeoOSSC v0.51 — audit de reprise (2026-11-20)

## Base vérifiée
- Branche main : a37c66fe98eda12dcdd151f4e254fb98bc7a437b (v0.50).
- Relecture des sources existantes : tests/video_integrated_rtl/capture_input_setup.h, test_capture_input_setup.cpp, dual_clock_waveform.h, coordinate_oracle.h.
- Le test v0.50 vérifie le refus du premier front retardé et conserve 7 phases. Il affiche encore le marqueur `NEOOSSC_V49_CAPTURE_INPUT_SETUP_SYNTHETIC_ONLY` : ne pas interpréter ce nom historique comme un résultat v0.50 exécuté.
- La source officielle marqs85/ossc v1-series contient ossc.sdc avec des domaines d'horloge TVP, postmux et sortie distincts. Les contraintes SDC ne prouvent pas à elles seules la simulation RTL.

## Tentatives et limites
- Tentative de clonage HTTPS du dépôt sur l'hôte d'exécution : échec DNS (`Could not resolve host: github.com`).
- Lecture des quatre fichiers C++ par le connecteur GitHub : OK.
- Aucun g++ du code v0.50 exécuté lors de cette reprise ; aucun Verilator lancé ; aucune mesure RTL ou qualification matérielle.
- Pas de preuve nouvelle d'attribution d'un runner GitHub Actions. L'issue #2 reste le blocage à instruire.

## Prochain lot exécutable
1. Sur un runner réellement attribué, relever `runner.os`, `command -v g++`, `command -v verilator`, `verilator --version` et la provenance exacte du commit.
2. Compiler et exécuter `test_capture_input_setup.cpp` avec `-std=c++17 -O2 -Wall -Wextra -Werror`; archiver sortie, code retour, empreintes Git des sources.
3. Exécuter le banc RTL `python tests/video_integrated_rtl/run_tests.py --linebuf --dual-clock --phase-sweep` uniquement si Verilator est disponible; conserver le log de compilation et les 7 résultats séparés.
4. Contrôler les événements de capture sur CAP et les événements de sortie sur OUT, y compris les phases et la RAM linebuffer, sans assimiler le modèle numérique à la RAM Intel réelle.
5. Pour les régions CPU M9K 0x12000 et 0x14000, exiger une source firmware authentique indépendante et une correspondance byte-for-byte avant toute intégration. Ne jamais synthétiser les octets manquants.

## Classification des preuves
| Niveau | Statut |
|---|---|
| Relecture statique de code | EFFECTUÉE |
| Test natif synthétique v0.50 | NON EXÉCUTÉ |
| Simulation RTL Verilator | NON EXÉCUTÉE |
| Firmware officiel 1.12 démarré intégralement | NON |
| Matériel Bitfunx 1.8 qualifié | NON |

**NOT_QUALIFIED — FW112_BOOTED=false — flash_permission=false.**
