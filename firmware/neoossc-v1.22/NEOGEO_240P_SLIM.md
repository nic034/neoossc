# NeoOSSC n3r — recentrage Neo Geo 240p et 480p RGBS

Objectif : libérer des ressources pour des effets CRT inspirés du RetroTINK-4K, sans prétendre porter son firmware ni obtenir une sortie 4K. Base : 91399aee13136a1e2620fed0ce71e5c2b7637751. L'essai antérieur utilisait 980 LAB sur 963 ; la réduction réelle de surface doit être mesurée sous Quartus 24.1.

## Fonctions retirées
- Décodeur Lumacode : agrégation, division de sampling, décodage de palette et RAM dédiée retirés du RTL ; registre conservé à zéro et interface Qsys conservée.
- Testeur de latence : instance et sélection overlay supprimées/constantes au top-level ; registre de résultat à zéro. Suppression des deux contraintes SDC visant exclusivement les instances supprimées.
- Scaler progressif uniquement : entrée FID constante, interlace entrée/sortie forcé à zéro au top-level. Le Fitter peut éliminer les branches interlacées. La détection physique de l'interlace reste active pour rejeter les signaux incompatibles.
- Entrées AV1 SCART RGBS et AV3 RGBS uniquement, télécommande/UART/profils/démarrage filtrés. Détection progressive 240p (250–270 lignes, H 14–17 kHz) et 480p (515–535 lignes, H 29–33 kHz). Sélection limitée à GROUP_240P et aux modes 480 lignes actives de GROUP_480P, sans repli entre familles. Les autres résolutions, Lumacode, YPbPr et testeur de latence sont retirés.

## Conservé
Audio HDMI, OSD/LCD/IR, démarrage et mire interne progressive, masques CRT, A/B, scanlines, gamma, niveaux, adoucissement, profils AES/CD et MVS, cadrage 304/320, multiplicateurs 240p, modes 480p passthrough/Line2x/Line3x historique, échantillonnage DTV/VESA et option pixel box, mise à jour et format des profils. Le registre de mesure RGB ADC reste présent. Les tables de timing et structures historiques sont conservées pour éviter de modifier les offsets de profils. Les menus de timing avancé gardent des entrées historiques ; elles ne rendent pas les autres modes admissibles. Les sources auxiliaires historiques peuvent rester dans le dépôt. La référence ng03 épinglée est intacte.

## Validation obligatoire
Compilation CPU/Quartus complète, rapports de ressources par hiérarchie, TimeQuest non négatif, validation de démarrage, profils, audio, OSD, AV1/AV3, 224/240/480 actifs, 480p DTV/VESA et changements 240p↔480p, et rejet de signaux entrelacés. Tests de simulation d'équivalence du chemin RGB à Lumacode désactivé et des profils progressifs à faire. Le présent changement est contrôlé par ancres de transformation, pas compilé sous Quartus. Aucun BIN produit, aucun flash autorisé.

## Feuille de route
Cible indicative <= 85 % LAB (818 maximum sur 963) avec marge timing, puis mesurer aussi M9K et multiplicateurs. Réutiliser les circuits existants : masques phosphore RGB, slot/dot, profil PVM/TV arcade, courbes gamma via petites LUT, scanlines à intensité dépendante du signal, normalisation d'énergie approximative sans framebuffer, adoucissement horizontal et éventuellement léger décalage RGB. Ajouter une fonction par étape et mesurer son coût. 4K60, BFI à cadence indépendante, frame buffer et shaders complexes hors périmètre de ce matériel. Aucun gain chiffré promis avant Fitter.

Le maintien du 480p réutilise le scaler progressif commun sans restaurer de bloc RTL supprimé. Les modes PSP 480x272 et 640x512 sont exclus. Compatibilité 480p et occupation réelle à valider sous Quartus et sur matériel.

P1 : Reverse LPF numérique supprimé ; filtre analogique Video LPF conservé. Le champ historique est réservé et forcé à zéro. Trois cycles de transit préservés. Voir [plan d'optimisation](OPTIMIZATION_ROADMAP.md).
