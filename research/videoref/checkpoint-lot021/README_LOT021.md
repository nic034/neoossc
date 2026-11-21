# Videoref 4K 1.9.6 — lot 021

Extraire les sources et résultats de ce lot à la racine de `REA_VIDEOREF`
après le lot 020. Le banc calcule les produits des trois blocs DSP
desservis par le rejeu précédent et restitue les niveaux aux
destinations routées de leurs sorties.

| Variante | DSP | Voies calculées | Registres d'entrée | Sorties `RESULT` suivies |
| --- | --- | --- | --- | --- |
| CE | `DSP.066.017` | A | Contournés | 7–19 |
| CE | `DSP.066.019` | A | Contournés | 7–19 |
| Pro | `DSP.054.016` | A et B | Capture sur `CLKIN.0` | 7–19 et 44–56 |

Les trois blocs sélectionnent `M18X19` et contournent le registre de
sortie. Les quatre voies observées reçoivent chacune un opérande
utile de 8 bits et un de 12 bits. Le banc les place dans les ports
18 et 19 bits à partir des cartes de la calibration Quartus CE et Pro.
Dans chaque banque, le masque `DATA_INV` inverse exactement les
entrées sans route. La convention documentée par Mistral donne un
niveau brut haut à ces entrées, ce qui complète les opérandes à
zéro. Le produit est évalué sans signe, conformément aux sélecteurs
relus dans le RBF. Les 52 sorties routées correspondent aux bits
7 à 19 de chaque produit, avec une inversion à la destination
dans le modèle de routage Mistral.

Le rejeu reprend les 27 entrées du banc 2 calculées au lot 020
et ajoute 53 liaisons d'entrée. Les 32 entrées provenant des cinq
M10K reçoivent des valeurs synthétiques dans les démonstrations.
Les autres entrées externes proviennent de LAB et MLAB.
Sur Pro, `next_dsp_enable` et `next_dsp_aclr` donnent les niveaux
effectifs de validation et de remise à zéro. Le routage de
`CLKIN.0` est présent dans le firmware. Les ports de contrôle
`ENABLE.0` et `ACLR.2` restent des frontières du banc. Les stimuli
sont considérés stables avant le front indiqué. Le rejeu peut
commencer en cours de fonctionnement. L'état initial du banc
est donc indéterminé tant qu'un stimulus ne le fixe pas.

## Vérifications

- La sonde Mistral recompilée a relu les masques et les sélecteurs
  des RBF stock. Les exports natifs ont reproduit les deux
  décompilations `.bt` et les 135 liaisons comparées, dont 80 entrées,
  52 sorties et 3 horloges.
- Les deux images de calibration Quartus ont reproduit leurs cartes
  archivées. Les bits de produit des traces sont vérifiés avec un
  calcul indépendant par décalages et additions.
- Le test qui modifie uniquement le bit 2 du banc `DATAIN.2` fait
  passer le produit de 0 à 1 020 pour un opérande de 255. Le bit 7
  de sortie change immédiatement sur CE et au front suivant sur
  Pro. Les autres essais vérifient le maintien entre les fronts,
  la validation désactivée, le reset asynchrone et la propagation
  des entrées indéterminées.

La lecture des cinq mémoires M10K, les ALM derrière les sorties
`RESULT`, le démarrage et le rendu vidéo complet restent à émuler
ou à vérifier sur matériel.

## Reproduction

Réutiliser Mistral et la sonde compilée selon le lot 012, avec
la version de `mistral_frontier_probe.cc` fournie au lot 020.
Depuis la racine du checkpoint, exécuter les commandes suivantes.

```sh
python3 src/audit_video_dsp_lot021.py "$mistral_build/mistral-cv" \
  "$mistral_build/frontier-probe" /tmp/video_dsp_lot021.json
cmp /tmp/video_dsp_lot021.json results/video_dsp_lot021.json
python3 src/run_video_dsp_lot021.py results ce --demo
python3 src/run_video_dsp_lot021.py results pro --demo
python3 -m unittest discover -s tests -v
```

L'option `--stimuli` prend une liste JSON d'objets `inputs`.
`next_dsp_source_levels` désigne les niveaux au départ des routes
ajoutées. La sortie brute `RESULT` et les niveaux aux destinations
apparaissent séparément dans la trace.

L'archive inclut `videoref-lot021.bundle`, un historique Git local qui
contient le delta du lot 020 puis le commit du lot 021. Le bundle
se consulte avec `git clone videoref-lot021.bundle`.

- [Mistral, paramètres des DSP Cyclone V](https://prjmistral.readthedocs.io/en/latest/cyclonev_details.html#dsp)
- [Altera, registres d'entrée et modes des DSP Cyclone V](https://cdrdv2-public.intel.com/666995/cv_5v2-683375-666995.pdf)
