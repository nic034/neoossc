# Lot v0.38 — lien vidéo réellement raccordé au RTL officiel stock 1.12

**18 novembre 2026**. Cible : OSSC Classic 1.8 / Bitfunx, firmware 1.12-aud.
**Statut : NOT_QUALIFIED / FW112_BOOTED=false / flash_permission=false.**

## Anomalie de provenance corrigée

Le répertoire racine `rtl/` du projet NeoOSSC provient d'une branche de
développement **plus récente** que 1.12 et comprend des modifications
Lumacode, shadow-mask et NeoGeoPixel. L'utiliser pour certifier le
stock 1.12 aurait été un faux positif. Le RTL **stock** ne possède ni
`lumacode_data` sur `tvp7002_frontend`, ni les ports
`x_ctr_shmask` et `lt_active` sur `scanconverter`.

Le nouveau banc compilera **uniquement** les sept modules du répertoire
`reference112/rtl/`, copiés du commit public officiel épinglé
[marqs85/ossc@429b0f720178f98e96b7ab63ff79934ed6026536](https://github.com/marqs85/ossc/tree/429b0f720178f98e96b7ab63ff79934ed6026536).

| Fichier exact (reference112/rtl) | Git blob SHA-1 original |
|---|---|
| tvp7002_frontend.v | `6e99bdb2fb0286a9f591ff9f19a3cc5d7e5a097e` |
| scanconverter.v | `fe5c8efecca27feeee67a68cdea514926e871207` |
| videogen.v | `935f789647e8bd9c1a5f736a8d3d97962fd309` |
| linebuf_top.v | `0c2ff812513744df0552cb2831ec9974bbb9de7e` |
| lpm_mult_sl.v | `7818116395114ba5b9413c9742d0719bd947c58b` |
| lpm_mult_8x5_9.v | `e27b9dc8a65fcbbef06a5b425d28beb43e05d3dc` |
| lat_tester_includes.v | `c0a4915149a0b21a28a1a67a9e302b15b88e7bab` |

Ces sept Git blob SHAs ont été comparés aux fichiers officiels par
l'API GitHub : **7/7 identiques**. Le SHA-1 Git est un identifiant de
contenu, pas une signature de provenance du matériel.

## Véritable liaison RTL numérique

`tests/video_integrated_rtl/neoossc_rtl_video_link.sv`
instancie et relie physiquement dans **une même simulation Verilator** :

```
pixels numériques TVP 8-bit + HS + VS
    → tvp7002_frontend STOCK RTL 1.12
    → scanconverter STOCK RTL 1.12
    → registre de sortie RGB / HS / VS / DE (modèle du RTL ossc.v)
    → broches PARALLÈLES d'entrée IT6613
```

Les ports des deux modules officiels ont été audités contre le montage :
**tous les ports déclarés sont mappés, aucun port supplémentaire**.
Le banc C++ `test_integrated.cpp` injecte un raster numérique
384 × 264 avec 320 × 224 pixels actifs, puis attend deux trames avant
de vérifier l'activité et les octets RGB. Le témoin réel du scanconverter
est utilisé, non une fonction pixel Python.

**Simplifications obligatoires et déclarées** :
- Le `scanconverter` utilise `ext_sync_mode=1`; le tampon
  `linebuf_top` est **remplacé par le stub de test existant**.
  Le chemin RAM double-port et sa latence réelle sont donc encore absents.
- Une horloge numérique unique est utilisée : pas de PLL TVP7002 ou
  domaines d'horloge indépendants.
- Les broches `HS/VS` sont synthétiques et **séparées** :
  le bruit/jitter/slicing de la vraie synchronisation composite Neo Geo AES
  et l'ADC analogique ne sont pas simulés.
- La dernière bascule RGB/HS/VS/DE est reproduite depuis `rtl/ossc.v` ;
  ni le pilote I²C réel IT6613 ni ses circuits TMDS/EDID/HPD ne tournent ici.
- Aucune preuve que l'image FPGA 1.12 compilée d'origine corresponde
  bit pour bit à cette simulation source ; la qualification temporelle
  sur EP4CE15 et TVP7002/IT6613 physique reste indispensable.

### Lancer et contrôler

```sh
python -m unittest discover -s tests/video_integrated_rtl -p test_vendor_fidelity.py -v
VERILATOR=verilator python tests/video_integrated_rtl/run_tests.py
VERILATOR=verilator python tools/validate_video_chain_v36.py \
  --output validation/video_chain_v38/report.json
```

Le test `test_vendor_fidelity.py` rejette toute altération d'un des
sept fichiers originaux via les Git blob SHA. L'orchestrateur numérique
v0.36 exige maintenant **quatre étapes** dont ce test RTL connecté.

**État réellement observé** : comparaison des 7 fichiers officiels
réussie ; concordance complète des ports contrôlée. Le test Verilator
combiné et les tests Python stock n'ont **pas été exécutés localement** :
aucun exécutable Verilator/iverilog n'est disponible dans l'environnement
courant. Les jobs GitHub Actions précédents échouent avant allocation de
runner (`runner_id=0`, `steps=[]`). Aucun PASS RTL exécuté n'est revendiqué.

## Étape prioritaire

1. Obtenir une exécution Verilator du test connecté et corriger tout
   désaccord entre compteurs de synchro attendus et réalité RTL stock.
2. Instancier le vrai `linebuf_top` avec simulation dual-port
   `altsyncram`, puis désactiver le bypass `ext_sync_mode` et utiliser
   les deux horloges distinctes.
3. Exécuter les essais de synchronisation AES avec traces analogiques
   indépendantes TVP7002 (slicing/PLL/CSYNC).
4. Étendre à l'IT6613 : transactions I²C officielles, EDID,
   timing d'entrée et sortie TMDS.
5. Reprendre le CPU stock au-delà de `0x14966` seulement après
   reconstruction authentifiée des 16 Kio M9K manquants.

**Ne rien flasher sur la carte à partir de ce banc.**
