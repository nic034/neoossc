# NeoOSSC v0.27 — audit des écritures CPU MRVE32 / RV32E

## Anomalie reproductible dans la v0.26

Le comparateur originel inspectait PC, registres x1..x15 et compteur
`instret` après chaque instruction, mais **aucune écriture RAM/MMIO**.
Un moteur externe de test qui écrivait secrètement en RAM pouvait ainsi
arriver au point d'arrêt attendu et être déclaré équivalent à la référence.
Le test `neoossc_v26_false_positive_probe.py` a démontré ce faux positif.

## Correctif

Réutilisation de l'API publique `mrve32.Emulator.map_device` et du protocole
`read(offset,width)`, `write(offset,width,value)` : aucune réécriture du
moteur Rust. Chaque écriture **acceptée** des périphériques RAM, MMIO et
EPCQ est enregistrée (adresse, nombre d'octets, valeur normalisée, ordre).
La référence Python est instrumentée de façon équivalente.

La comparaison se fait **après chaque instruction** et s'arrête sur la
première divergence avant de déclarer un checkpoint identique. Les tentatives
d'écriture flash restent bloquées par le bus existant et ne sont pas
comptabilisées comme des écritures réussies.

## Preuves externes et licences

- OSSC officiel : https://github.com/marqs85/ossc, commit
  `429b0f720178f98e96b7ab63ff79934ed6026536`.
- Moteur externe réutilisé : https://github.com/vladimirmitnovitskiy/MRVE32,
  version PyPI `mrve32==0.1.1`, licence Apache-2.0.
- API de bus contrôlée dans le fichier amont `python/mrve32/_native.pyi`
  et la documentation https://pypi.org/project/mrve32/0.1.1/.

## Tests et limites

`python -m unittest discover -s tests/mrve32_bus_audit -v`

Le test prouve la **comparaison des écritures** sur substitut contrôlé :
il ne valide pas encore la roue binaire Rust sur Windows. Les lectures de
données sans modification d'état sont contrôlées indirectement par les
registres, pas encore par un audit complet de toutes les transactions.
La couverture mémoire du firmware stock demeure 24 Kio sur 40 Kio.
Le saut `0x100FA -> 0x14966` vise probablement le `main()` stock, situé
dans une région M9K non reconstruite.

Aucune validation de boot complet, de chronométrie réelle des horloges,
du traitement FPGA/ADC/HDMI ni de flashage n'est revendiquée.
Statut strict : `NOT_QUALIFIED`, `flash_permission=false`.
