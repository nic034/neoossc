# NeoOSSC v0.52 — dual-clock unsigned overflow guard (2026-11-20)

## Correctif
Relecture de `tests/video_integrated_rtl/dual_clock_waveform.h` sur main. Le contrôle historique `stop_time > UINT64_MAX - out_period - out_high` pouvait déborder dans la sous-expression `UINT64_MAX - out_period - out_high` si `out_period + out_high` excédait la capacité de uint64_t. La soustraction était alors effectuée modulo 2^64, acceptant une géométrie impossible.

Le correctif teste d'abord `out_period > UINT64_MAX - out_high`, puis conserve le contrôle existant. Une régression C++ a été ajoutée dans `test_capture_input_setup.cpp` avec `out_period=UINT64_MAX`, `capture_cycles=1`, `out_phase=1`. Le marqueur de résultat synthétique est désormais v0.52.

## Preuves effectivement obtenues
- Lecture de quatre fichiers C++ via le connecteur GitHub, puis publication de deux commits sur main.
- Compilation et exécution **d'un reproducer natif isolé**, sous `g++ -std=c++17 -O2 -Wall -Wextra -Werror` : `old_reject=0 new_reject=1`, code retour 0. Ce reproducer ne compile PAS le fichier original du dépôt.
- Clone HTTPS : échec DNS `Could not resolve host: github.com`.
- Suite complète `test_capture_input_setup.cpp` : **NON EXÉCUTÉE**.
- Verilator / vrai RTL stock / deux PCLK et linebuffer : **NON EXÉCUTÉS**.
- Runners GitHub Actions : attribution non confirmée.
- Matériel Bitfunx 1.8 : **NON QUALIFIÉ**.

## Prochaines étapes
1. Exécuter la suite C++ native depuis un checkout exact du nouveau main et conserver les empreintes Git.
2. Obtenir un runner Actions, relever les versions des outils, puis lancer Verilator sur les 7 phases en archivant les logs de compilation et de simulation.
3. Contrôler les 16 Kio M9K CPU aux adresses 0x12000 et 0x14000 exclusivement contre des artefacts indépendants authentiques ; aucun remplissage fictif.
4. Valider les domaines CDC, RAM Intel, ADC TVP7002 et HDMI IT6613, puis le matériel réel avant toute permission de flash.

**NOT_QUALIFIED — FW112_BOOTED=false — flash_permission=false.**
