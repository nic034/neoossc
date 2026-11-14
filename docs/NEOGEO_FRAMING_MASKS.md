# Lot 004 — cadrage et masques CRT, sources ng02

Ce lot réimplémente une partie des changements locaux perdus. Il ajoute du
code de contrôle et des motifs originaux pour le moteur OSSC existant ; aucune
routine ou table de traitement RetroTINK récupérée n'est activée.

## Utilisation dans le firmware

`Neo Geo frame >` est ajouté à la racine, avec quatre lignes compatibles LCD :

| Commande | Résultat |
|---|---|
| 320 full | Masque horizontal à zéro |
| 304 center | Masque de huit pixels source de chaque côté |
| Border color | Couleur de bordure existante |
| Border level | Niveau de bordure existant, 0–15 |

Les deux actions de largeur exigent une acquisition progressive active sur
AV1 RGBS ou AV3 RGBS et un mode optimisé 320 colonnes de groupe 240p/288p.
Sinon elles affichent `RGBS sync needed` ou `Use 320 optim.` sans mutation.
La largeur totale de sortie, les porches, la phase et les fréquences restent
ceux du mode sélectionné. Le cadrage 304 réduit la zone visible et la centre,
sans étirer les pixels pour remplir le cadre.

Le masque modifie le mode actif dans la table de timings ; il n'est pas lié à
un jeu, ni automatiquement recopié dans les autres multiplicateurs. Le retour
au 320 intégral est explicite. Les valeurs empruntent la sauvegarde ordinaire
des modes dans les profils. Le test hôte valide la modification en mémoire,
pas une écriture/relecture physique de la flash.

Dans `Post-proc. >`, le sélecteur de shadow mask gagne trois motifs :

| Identifiant | Nom | Période en pixels de sortie |
|---|---|---|
| 10 | NG RGB grille | 3 × 1 |
| 11 | NG slot mask | 3 × 4 |
| 12 | NG shadow mask | 6 × 4 |

Les identifiants 0–9, dont le masque personnalisé à 9, sont conservés. Les
motifs n'amplifient aucun canal. À intensité maximale, un canal sélectionné
reste à gain 1 et les canaux assombris sont à gain 0,5. Le dosage utilise le
chargeur OSSC existant à seize positions ; sa position zéro peut encore
atténuer légèrement. Pour supprimer le masque, sélectionner `Off`.
Les nouveaux profils utilisant les IDs 10–12 ne doivent pas être considérés
compatibles avec un ancien firmware qui ne connaît que les IDs 0–9.

La navigation conserve sa profondeur actuelle et refuse désormais une entrée
qui dépasserait son tableau de trois niveaux. La refonte complète de l'accueil
et les profils de faisceau restent à réaliser.

## Banc de recherche de bugs

```sh
VERILATOR='python3 -m verilator' python3 tools/run_bug_bench.py
```

Le nouveau test compile la fonction de cadrage, les callbacks et le tableau du
menu réels, le moteur de modes réel, les constantes des masques et la boucle
réelle de chargement. Les appels d'affichage sont remplacés par des fixtures,
le code MMIO du contrôleur complet n'est pas exécuté. L'en-tête `system.h`
vide ne sert qu'au moteur de modes, qui n'utilise pas de MMIO dans ce banc.

Il contrôle 512 configurations de cadrage (préservation des autres octets et
idempotence), dix cas du moteur de modes (2× à 6×, 240p/288p), les gardes RGBS
et d'index, et 624 mots de masque à travers les seize intensités. ASan/UBSan
sont bloquants ; une seconde compilation utilise `-Os`. Deux avertissements
anciens du moteur de modes, comparaison signée et troncature du nom, sont
désactivés dans ce banc hôte. Cela ne remplace pas un lien RISC-V complet.

## Banc d'aperçu

```sh
python3 -m pip install Pillow verilator==5.48.0
VERILATOR='python3 -m verilator' python3 tools/run_preview_bench.py
```

Le script exporte les motifs depuis les constantes C compilées, puis fait
calculer 245 760 pixels par le véritable scanconverter RTL avec les modèles
LPM du banc. Chaque pixel rendu est comparé à l'oracle arithmétique existant.
La mire présente un dégradé, un damier et des aplats RGB, à intensité maximale.
Le PNG et son périmètre JSON sont créés dans `validation/`.

![Comparaison des masques](../validation/mask_preview.png)

C'est un aperçu de pixels stabilisés : le mot de masque est fourni de
l'extérieur à chaque position et laissé se propager avant lecture. Il ne teste
pas la latence des adresses/mémoire des masques sur une image en flux. Le banc
vidéo séparé conserve ses vérifications en flux ; ni l'un ni l'autre n'inclut
l'acquisition analogique, le tampon de lignes complet ou le transmetteur HDMI.
Le cadrage et le rendu de l'OSD ne sont pas représentés dans ce PNG.

## Reste à faire

Mise à jour lot 005 : gamma, niveaux numériques, adoucissement horizontal et
nouvel accueil sont désormais raccordés ; voir [NEOGEO_COLOR_UI.md](NEOGEO_COLOR_UI.md).
La liste ci-dessous décrit l'état à la fin du lot 004.

Gamma et niveaux par petites LUT, adoucissement horizontal, profils de
faisceau vertical, accueil réorganisé et aperçu de raster complet restent à
implémenter/qualifier. Les observations Wide Tolerance et la condition de
récupération sans JTAG sont suivies dans
[OSSC18_VALIDATION.md](OSSC18_VALIDATION.md). Aucun binaire flashable n'est
publié dans ce lot ; ni démarrage ni retour automatique ne sont démontrés.
