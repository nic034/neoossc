# NeoOSSC v0.31 — audit chronologique Avalon

Source: v0.27, commit `2be7c990`. Le banc monofichier conserve le moteur MRVE32 optionnel et le bus OSSC existant.

- Les écritures acceptées restent comparées à chaque instruction (audit v0.27).
- Les lectures de données MMIO et XIP réussies sont enregistrées en `('R', adresse, largeur, valeur)`.
- Toutes les écritures acceptées sont enregistrées en `('W', adresse, largeur, valeur)`.
- Le comparateur vérifie la séquence **ordonnée** lectures/écritures à chaque instruction, avant PC et registres.
- Les fetchs d'instruction et lectures RAM ne sont pas traités comme des lectures périphériques : le protocole `mrve32.map_device` ne distingue pas les fetchs, donc cette limitation évite les faux positifs. Les écritures RAM restent auditées.
- Les accès rejetés ne sont pas comptés comme réussis. Les divergences bloquent le checkpoint.

## Limites

Tests synthétiques à exécuter: `python -m unittest discover -s tests/mrve32_ordered_audit -v`. Le moteur natif MRVE32 Windows, le firmware complet 1.12 et le pipeline FPGA/ADC/HDMI ne sont pas qualifiés. Mémoire M9K reconstituée 24/40 KiB. `NOT_QUALIFIED`, `flash_permission=false`.
