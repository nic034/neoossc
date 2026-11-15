# Banc v10 — validation exécutée et contrôles ajoutés

Le 15 novembre 2026, le banc a été vérifié pour la cible déclarée **Bitfunx
OSSC PCB 1.8 / firmware installé 1.12**. Le rapport machine est conservé dans
`validation/bench_v10_acceptance.json`.

## Éléments manquants mis en place

Le générateur de simulation conserve maintenant `rtl_timing.csv`, un relevé
à chaque cycle de HS, VS, DE, datavalid et vtotal, y compris pendant le blanking.
Le test précédent ne conservait que les pixels actifs et pouvait donc manquer
une corruption dans les intervalles sans image.

`v10_validate_timing_trace()` vérifie les valeurs HS/VS/DE/datavalid par rapport
au numéro de cycle du stimulus, sans utiliser les coordonnées de sortie du DUT.
Il refuse aussi une trace manquante, trop grande, tronquée, dupliquée ou
présentant des cycles absents. La première trame de stabilisation est exclue.
Une simulation d'une seule trame est marquée `NOT_CHECKED_STARTUP_ONLY`.

Le contrat testé est explicitement borné : Htotal 384, Hsync 28, backporch 28,
320×224 actifs, Vsync configurée à 3, backporch 1, sync séparée, observation
décalée de cinq registres. L'impulsion VS régénérée est de deux lignes :
le RTL officiel commence son compteur vertical à 1 pour compenser sa détection
retardée d'une ligne (commentaire de `tvp7002_frontend.v`, étape 1).
Les périodes verticales testées sont 264 ou 312 lignes suivant le scénario.

## Résultats réellement obtenus

| Contrôle | Résultat |
|---|---|
| Sept suites hôte | PASS |
| Trois suites GUI sous Linux/Tk et Xvfb | PASS |
| Image publique officielle 1.12-aud | CRC et SHA-256 PASS ; CPU non exécuté |
| Frontend RTL officiel sous Verilator, trois scénarios | Compilation/exécution PASS |
| RGB | 645120 échantillons concordants ; trois corruptions rejetées |
| HS/VS/DE/datavalid après stabilisation | 645120 cycles contrôlés ; 18 altérations rejetées |
| Source RTL officielle | Empreinte Git vérifiée avant exécution |

Les trois suites graphiques vérifient la perte de signal, le rendu hôte,
l'absence de configuration invitée, les écritures SC_CONFIG d'un programme
synthétique, l'OSD invité, le rejet des sources RTL absentes et des paramètres
incompatibles, ainsi que la terminaison du worker sans blocage de l'interface.
Ce sont des tests graphiques Linux, pas une validation Windows native.

## Limites qui restent bloquantes

Ce nouveau contrôle des signaux numériques ne qualifie pas toutes les formes
de synchronisation AES réelle, les horloges/CDC, l'ADC analogique ni le lock.
Le compteur de mesure `vtotal` conserve ses valeurs 263/311 en fin d'essai et
un transitoire initial ; il n'est pas validé par cet oracle.
Le champ global `timing_oracle_passed` reste donc faux ; le sous-contrôle est
identifié séparément par `digital_waveform_oracle`.

L'image programme **RISC-V** du firmware 1.12 n'est pas encore extraite et ne
démarre pas. Le moteur Nios II reste synthétique. Le scanconverter, les mémoires
de ligne et le HDMI complet ne sont pas co-simulés. Aucun dump de la carte
Bitfunx ni mesure matérielle/récupération n'est disponible dans ce banc.

**Verdict global : NOT_QUALIFIED, flash_permission=false.**
Il manque ces preuves pour certifier l'équivalence du banc à la carte réelle ;
les succès locaux ne remplacent pas ces étapes.

## Reproduction

```sh
python tests/nios2_virtual/run_all.py --gui
python tests/nios2_virtual/test_official112_image.py /chemin/ossc_1.12-aud.bin
python -m pip install verilator==5.48.0
python tests/nios2_virtual/test_rtl_execution.py
```

L'option `--gui` exige un affichage Tk ; la CI Linux utilise Xvfb. Les traces
CSV/VCD sont régénérées par le test RTL et conservées comme artefacts en CI.
Le dépôt suit les rapports légers, les journaux, les stimuli et leurs empreintes.
