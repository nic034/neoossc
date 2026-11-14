# Lot 3 — recherche de bugs et optimisation mesurée

## Correctifs dans le contrôleur 1.12

Trois erreurs ont été reproduites à partir des instructions du contrôleur,
compilées sur hôte avec AddressSanitizer et UndefinedBehaviorSanitizer :

1. `pcnt_field/(totlines>>!progressive)` divise par zéro quand le nombre de
   lignes est nul, et aussi pour une ligne en entrelacé. La validité du mode
   était contrôlée seulement après cette division. Le diviseur est désormais
   calculé une fois ; s'il vaut zéro, clkcnt vaut zéro.
2. La boucle des dix colonnes lisait `sl_cust_c_str[6..9]` alors que le profil
   n'en contient que six. Les quatre colonnes sans réglage sauvegardé sont
   maintenant ignorées. Le format de profil reste inchangé.
3. L'empaquetage d'une intensité >=8 dans la huitième colonne effectuait un
   décalage signé indéfini de 28 bits. La conversion en uint32_t précède le
   décalage, en modes personnalisé et standard.

Le reproducer compile les véritables fragments de code avec des types hôte
minimaux. Le débordement de tableau peut être lu comme des champs voisins
avec la disposition réelle du profil ; son symptôme matériel n'est pas
supposé identique à la détection ASan du reproducer réduit.

Après correctif, 6150 cas de division et 1024 configurations de colonnes
concordent avec un oracle indépendant. Les trois cas fautifs ne déclenchent
plus les sanitizers. LeakSanitizer est désactivé dans cet environnement ;
ASan et UBSan restent actifs.

## Optimisation gamma

L'interpolation équivalente `16*a + (b-a)*fraction` remplace
`a*(16-fraction) + b*fraction`. Les tables actuelles sont monotones : b-a
est non négatif. Le format fixe et l'arrondi +8 puis /16 sont conservés.
Le calcul utilise un produit variable au lieu de deux.

| Mesure Yosys proc/opt/techmap/opt | Avant | Après |
|---|---:|---:|
| Cellules génériques totales | 3876 | 3342 |
| Bascules DFF/SDFF | 56 | 56 |
| Objets mémoire non mappés, compris dans le total | 12 | 12 |

Le total générique baisse de 13,777 %. C'est une comparaison structurelle
avec la même chaîne Yosys 0.71, sans ABC, placement Cyclone IV ni mesure de
fréquence. Elle ne signifie pas 13,8 % de LE FPGA économisés, ni un gain de
vitesse de cette valeur. Les JSON et logs avant/après sont fournis.

## Régressions exécutées

- Bloc pixel : 70401 échantillons RGB, 64 réglages et frontières/reset.
- Contrôleur/menu : 20480 états dans chaque build GCC instrumenté et optimisé.
- Source 1.12 bypass : 126848 cycles identiques à la référence normalisée.
- Couleur/FIR intégré : 131072 pixels, 3584 débuts de zone/ligne ; latence
  RGB externe testée de huit cycles conservée.
- Format du profil, userdata et updater : empreintes officielles conservées.

Aucune compilation complète du firmware cible, mesure de timing Quartus ou
validation matérielle n'est fournie. Aucun commit ni push effectué.
