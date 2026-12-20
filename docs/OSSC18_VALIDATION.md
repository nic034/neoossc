# Qualification OSSC classique 1.8 — lot 003

**Mise à jour `1.22n3aes` :** les sept étapes C/RTL du banc courant passent.
Le build Quartus 24.1 Cyclone IV/RISC-V complet réussit le placement, les
contraintes temporelles, l'empaquetage et le démarrage dans le modèle Unicorn
des périphériques. Le RBF est identique à celui du précédent candidat
1.22n3r ; les changements AES sont dans le contrôleur. Le banc réduit confirme
les aperçus vidéo, la synchro simulée et les menus « AES wide sync » et
« LCD BGR », qui pilotent le registre TVP7002 3Dh et la RAM du masque
simulés. Il ne valide pas la carte physique. Voir les [mesures de build et du
banc](N3AES_BUILD_AND_SMOKE_2026-12-20.md) et l'[analyse 1.99.30](RT4K_199300_ANALYSIS.md).

Les sections « lot 003 » ci-dessous décrivent les contrôles historiques.

Le résultat visé est un firmware utilisable et récupérable sans JTAG. Ce lot
ajoute des contrôles reproductibles, mais ne livre pas de binaire à flasher.
La réussite d'un banc numérique n'est pas une validation du démarrage complet.

## Banc automatique de recherche de bugs

Prérequis : Python 3, GCC/G++, make, Verilator (version testée 5.48.0).
Depuis la racine du dépôt :

```sh
python3 -m pip install verilator==5.48.0
VERILATOR='python3 -m verilator' python3 tools/run_bug_bench.py
```

Le lanceur exécute les cinq étapes, conserve les journaux et un rapport JSON
dans `validation/bug_bench`. Toute étape en erreur donne un code de sortie
non nul. Il ne commande aucun matériel, n'écrit aucune flash et ne produit pas
d'image de mise à jour. Même si tout passe, `flash_release_allowed` reste faux.

| Étape | Ce qui est exécuté | Limite |
|---|---|---|
| Préréglages | C réel, callbacks, ASan/UBSan et compilation optimisée | Pas de CPU embarqué |
| Colonnes | Boucle réelle de construction des registres | Contrôleur complet absent |
| Vidéo | Scanconverter RTL réel et modèles des multiplicateurs | Tampon de lignes remplacé, HDMI absent |
| AES | Frontend numérique RTL réel | ADC analogique et PLL absents |
| Mise à jour | Empaqueteur C réel, inspection et corruption du conteneur | Charge utile de test inerte, aucun boot |

## Acquisition AES

La reprise a également révélé une erreur UBSan dans la boucle de colonnes :
le décalage de la force de scanline de 28 bits pouvait déborder le type signé
`int` après promotion. Les opérandes sont maintenant convertis en `uint32_t`
avant décalage. Les lanceurs C imposent `halt_on_error=1`, afin qu'une erreur
UBSan fasse échouer le banc au lieu de laisser le programme poursuivre jusqu'à
un message PASS. Le banc de colonnes couvre 1 024 configurations.

Le générateur utilise l'horloge AES nominale documentée de 24,167829 MHz,
divisée par quatre pour les pixels, et 384 pixels par ligne. Les scénarios
sont de 264 et 312 lignes. Le compteur de mesure est stimulé à 27 MHz ; un
accumulateur fractionnaire évite d'arrondir le rapport des horloges à un entier.
Les durées mesurées et la largeur HS sont vérifiées, en plus du nombre de lignes
et de l'état progressif. Le wiki indique lui-même que ses fréquences demandent
une confirmation à l'oscilloscope : ce sont des valeurs de banc, pas des mesures
de la console de Nicolas.

Sources : [fréquences AES/MVS](https://wiki.neogeodev.org/index.php/Framerate),
[structure des lignes](https://wiki.neogeodev.org/index.php/Display_timing).
La fréquence MVS de 24 MHz n'est pas utilisée à la place de celle de l'AES.

HS dure 28 pixels ; VS dure huit lignes. Les entrées sont des signaux logiques
normalisés après extraction de synchro. Deux impulsions parasites synthétiques,
placées tôt et tard dans la ligne, sont observées ; le retour au signal nominal
est vérifié. La perte prolongée et la réacquisition sont également vérifiées.
Ce stimulus ne reproduit pas la forme composite CSYNC exacte d'une AES.

Restent à qualifier sur la révision AES et son câble : niveau sous charge,
polarité, utilisation CSYNC ou vidéo composite pour S, extraction analogique,
coast, clamp et stabilité PLL. Aucune tolérance électrique n'est déduite de la
seule réussite de Verilator.

## Wide Tolerance du RetroTINK

La [note officielle](https://retrotink-llc.github.io/firmware/4k) confirme un mode
Wide Tolerance pour les sources à synchro difficile, dont Neo Geo. Les
[notes expérimentales](https://retrotink-llc.github.io/firmware/4k-experimental.html)
mentionnent aussi des ajustements de détection des trames. Elles ne donnent
pas son algorithme. L'[analyse du paquet 1.99.30](RT4K_199300_ANALYSIS.md)
n'a pas récupéré cette fonction.

Le dossier de travail NeoOSSC ajoute un **préréglage AES wide sync** sur le
registre de tolérance horizontale du TVP7002 : 96, contre 65 pour le
préréglage AES de départ. La valeur est bornée à 127 par le menu, conformément
à la [fiche TI](https://www.ti.com/lit/ds/symlink/tvp7002.pdf). Le mode est
manuel, réversible et propre à l'OSSC. Il ne reproduit pas l'algorithme RT4K
et ne qualifie pas encore la stabilité sur l'AES physique.

## Mise à jour et récupération

L'audit est fondé sur `software/sys_controller/src/firmware.c`,
`src/userdata.c`, `tools/create_fw_img.c` et `ossc.cof` à la base GitHub
`6c2ac1608ef7c212d9e69f5672f436bf62997f53`.

* Le format accepte OSSC (primaire, adresse zéro) et OSS2 (secondaire, 0x80000).
* L'empaqueteur courant produit une image primaire ; le logiciel est placé à
  0x50000. Changer seulement la clé en OSS2 ne prouve pas la relocalisation CPU.
* Le lancement secondaire vérifie une empreinte de quatre octets ; ce n'est
  pas une vérification de l'intégrité complète ni un test de démarrage.
* Les deux chemins de reconfiguration désactivent le watchdog. Aucun retour
  automatique à une image fonctionnelle n'est donc établi par ce code.
* Le commit de mise à jour efface avant de relire la carte SD ; le résultat
  `SD_Read` n'y est pas traité (TODO présent). Une interruption ou une lecture
  défaillante après effacement peut laisser l'image primaire inutilisable.

Le vérificateur en lecture seule s'utilise ainsi :

```sh
python3 tools/check_update_image.py chemin/vers/image.bin
```

Il vérifie les CRC, tailles exactes, suffixe terminé et secteurs
effacés. Par défaut il suppose 2 Mio de flash (cible EPCS16 du COF), avec les
16 derniers secteurs de 64 Kio réservés aux profils. Cette hypothèse doit être
confirmée sur la carte. Il refuse aussi le chevauchement des emplacements
primaire et secondaire. Ces restrictions sont plus strictes que l'updater
amont ; elles ne le modifient pas et ne garantissent pas l'exécution du contenu.

## Conditions avant livraison flashable

| Condition | État |
|---|---|
| Tests C et simulations des blocs numériques | Exécutables dans ce lot |
| Construction RISC-V complète et tailles ROM/RAM/BRAM | CPU lié ; fit FPGA réussi, 55/56 M9K |
| Synthèse Quartus, placement et timing OSSC 1.8 | Réussis en numérique ; validation physique à effectuer |
| ADC, PLL, tampon et HDMI sur acquisition AES | À qualifier |
| Adressage CPU et image secondaire réellement amorçable | À démontrer |
| Image de secours conservée et sélection indépendante de l'image testée | À concevoir/valider |
| Retour après échec de boot et interruption de mise à jour | À tester sur matériel de développement |

L'émulateur fonctionnel actuel exécute le CPU et modélise des bus et
périphériques, mais ne simule pas le FPGA complet ni les signaux
analogiques. Aucun fichier JIC ni binaire destiné au flash n'est livré sous
couvert de ces résultats.

## Reprise après maintenance de l'espace de travail

Les modifications locales non publiées du premier chantier 0.2.0 (nouvelle
navigation, masques, cadrage, faisceau et aperçus) ont été perdues lors du
nettoyage automatique du 14 novembre. Ce lot est reconstruit depuis le dernier
commit publié. Ces fonctions et leurs anciens journaux ne sont pas présentés
comme disponibles dans cette révision ; leur code doit être réimplémenté puis
revalidé. Les préréglages 0.1.0 et les analyses RT4K déjà publiées sont conservés.
