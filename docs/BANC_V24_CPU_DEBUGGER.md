# Banc NeoOSSC v0.24 — trace CPU complète et points d'arrêt

Le banc monofichier stocke au maximum 16 384 enregistrements CPU afin de
couvrir la trace M9K v0.19 (1 958 instructions + une faute) sans la tronquer.

**Fonctions** : `run_until(max_steps, stop_before_pcs)` arrête le modèle
avant l'instruction du PC ciblé, sans modifier la RAM ni avancer les
périphériques ; `full_debug_report()` expose la trace complète dans
les limites de capacité ; `--trace-m9k fichier.json` crée exclusivement
un nouveau fichier pour éviter l'écrasement des journaux.

**Origine** : correctif v0.24, intégré au code `tools/neoossc_riscv_bench.pyw`.
Le test `tests/riscv_debugger_v24/run_tests.py` vérifie les PC, les
instructions et le rejet des zones RAM inconnues sur le guest de 24 Kio.

**Limites** : les 16 Kio d'instructions manquantes ne sont pas remplacés,
les sous-systèmes FPGA/ADC/HDMI ne sont pas émulés intégralement,
et aucun flashage matériel n'est autorisé.
