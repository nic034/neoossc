# Banc OSSC virtuel — NeoOSSC Windows (prototype 0)

Objectif : pouvoir tester les changements NeoOSSC hors du matériel physique, avec
un **panneau OSSC interactif**, des menus, des scénarios Neo Geo RGBS, un aperçu
RGB/CRT et des diagnostics de registres. Ce banc est développé **en parallèle**
du portage VIDEOREF et du backport OSSC officiel `v1.12` destiné au PCB 1.8.

## Prototype immédiatement utilisable

`tools/neoossc_virtual_bench.pyw` est un script Python unique, compatible
Windows et lançable par double-clic (Python/Tkinter standard : aucune extension
externe ni matériel). Sous Linux, une session graphique Tk est nécessaire.

```sh
python tools/neoossc_virtual_bench.pyw --selftest
python tools/neoossc_virtual_bench.pyw
```

Le prototype affiche :

- une façade 16×2 **reconstituée**, boutons Menu/Up/Down/OK/Back et une entrée
  `Neo Geo (RAM)` ; les autres pages du firmware ne sont pas encore portées ;
- des valeurs gamma, niveaux, FIR horizontal 0–3, remise à zéro et un registre
  synthétique préservant ses 26 bits faibles ; activation conditionnelle RGBS,
  progressif, synchro verrouillée, Lumacode désactivé ;
- des mires 320×224 synthétiques et un aperçu 640×448 agrandi par voisin proche ;
  calculs entiers des courbes et du filtrage issus de la **transcription du RTL**
  du stage 6, mais pas une exécution du FPGA ;
- des modes d'affichage CRT supplémentaires **illustratifs**, séparés de la
  fonctionnalité couleur/FIR effectivement présente dans le patch 1.12 ;
- des scénarios AES NTSC/PAL/instable/perte de synchro et diagnostic des champs
  de configuration ; les fréquences affichées sont **des paramètres de scénario**,
  pas des mesures ni un modèle électrique de l'ADC TVP7002/du jitter AES.

## Frontières de fidélité (bloquantes pour une qualification)

| Module | Prototype 0 | Pour émulation binaire réellement fidèle |
|---|---|---|
| Interface | façade 16×2 et page Neo Geo RAM modélisées | porter le contrôleur réel des menus et événements, saisie télécommande/boutons |
| CPU | aucun code machine exécuté | interpréter ou émuler les instructions RV32 (exact ISA et mémoire de v1.12), charger ELF/binaire cible |
| Registres | empaquetage Neo Geo simulé | bus Avalon/MMIO, mapping des périphériques, traces de lectures/écritures |
| FPGA | modèle Python couleur/FIR, sans timing | co-simulation Verilator du RTL réel et de la mémoire de ligne, CDC/reset |
| Entrée AES | séquences de fréquence prédéfinies | générateur RGBS avec H/V sync, impulsions, dérive, jitter, acquisition TVP/PLL |
| Sortie vidéo | framebuffer numérique sans HDMI | tap pixel/DE/HS/VS, comparaison d'oracle, TMDS seulement si nécessaire |
| Profils | valeurs temporaires, aucun format réel écrit | charger/sauver les profils au format v1.12, CRC et scénarios de migration |
| Firmware update | interdit | banc isolé de vérification des conteneurs, aucune écriture flash physique |

Il ne faut **pas** présenter le prototype 0 comme « émulateur OSSC v1.12 » au sens
binaire, « HDMI identique », « acquisition AES wide tolerance validée » ou « sans
risque de flash ». C'est un **simulateur fonctionnel hôte**. Les masques sont
un aperçu artistique, pas un transfert d'un algorithme VIDEOREF identifié.

## Feuille de route proposée

1. **P0 — modèle fonctionnel et interface** (prototype présent) : tests en
   mode headless, scénarios de synchronisation, commandes de façade, aperçu
   mires. Ajouter fixtures de pixels attendus et comparaison avec le RTL compilé.
2. **P1 — contrôleur exact de menus** : porter automatiquement les tables et
   callbacks `menu.c`/`av_controller.c` de la base 1.12, comparer les transitions
   depuis les mêmes états et l'ordre `SC_CONFIG_CHANGE`.
3. **P2 — vidéo RTL** : relier le modèle de synchronisation au `scanconverter.v`
   réel via Verilator; tester `DE`, horloges, latence, masques, scanlines,
   changement de profil, passage NTSC/PAL, fréquences Neo Geo hors tolérance
   standard et tolérance élargie si le mécanisme est effectivement porté.
4. **P3 — firmware binaire** : moteur RV32/Ibex ou émulateur adapté, ROM/RAM,
   interruptions/timers, flash synthétique, SPI/I²C, LCD, touches/IR, MMIO et
   bus ; définir un oracle de traces pour distinguer fonctions réellement
   exécutées et réimplémentations.
5. **P4 — banc de non-régression** : comparer la base officielle 1.12 et
   NeoOSSC modifié, réinjecter les scénarios, produire résultats reproductibles,
   images avant/après, exceptions, traces et couverture.
6. **P5 — validation hors banc** : compilation Quartus, timing/ressources,
   démarrage réel, tests AES RGBS et sauvegarde/récupération. Ce dernier niveau
   **ne peut pas être remplacé par une simulation**, surtout sans JTAG.

## Critères de test et principe de sécurité

- `--selftest` doit passer en environnement sans écran et sans matériels.
- Le banc doit rester utilisable même en l'absence de Quartus, Verilator,
  firmware extrait et de tout périphérique ; les fonctions avancées seront
  désactivées explicitement quand leurs dépendances manquent.
- Tout rapport doit étiqueter **model-only / RTL-co-sim / binary-executed /
  hardware-tested** séparément, sans progression automatique entre ces niveaux.
- Le premier port binaire et son affichage doivent faire l'objet d'une
  qualification de fidélité par traces. Ne jamais flasher pour tester le banc.

L'état logiciel du stage 6 ne change pas : aucun algorithme VIDEOREF identifié
n'est intégré et aucune image NeoOSSC n'est actuellement flashable.
