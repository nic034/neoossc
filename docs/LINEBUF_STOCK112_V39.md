# v0.39 — linebuffer OSSC 1.12 : source officielle + simulation contrôlée

Date : 18 novembre 2026. Cible : OSSC Classic PCB 1.8 / stock 1.12-aud.
**État : NOT_QUALIFIED / FW112_BOOTED=false / flash_permission=false.**

## Provenance du nouveau lot

Le module **`reference112/rtl/linebuf.v`** est une copie identique du
`rtl/linebuf.v` officiel du commit
[marqs85/ossc@429b0f720178f98e96b7ab63ff79934ed6026536](https://github.com/marqs85/ossc/tree/429b0f720178f98e96b7ab63ff79934ed6026536),
Git blob `4190b1f7fc745bceaff9beed42c15ef59a0ea0fd`.
La régression `test_vendor_fidelity.py` vérifie désormais **8 fichiers**
officiels par calcul de SHA de blob Git directement sur leurs octets.
La source originale inclut l'IP Intel `altsyncram` et ses paramètres
`numwords=4096`, `width=24`, `address_reg_b=CLOCK1`,
`outdata_reg_b=CLOCK1`.

## Nouveau banc Icarus (non exécuté)

1. `tests/video_integrated_rtl/altsyncram_linebuf_behavior.sv` :
   **modèle comportemental de laboratoire** limité au mode précis du
   RAM Intel original, 4096 mots × 24 bits, deux ports/horloges. Refuse
   les configurations de paramètres autres que celles du stock 1.12.
2. `tests/video_integrated_rtl/tb_stock112_linebuf.sv` :
   instancie le **véritable wrapper Verilog stock** `linebuf.v` et contrôle
   la mémorisation de deux pixels, la double latence de lecture,
   le maintien sous clock-enable désactivé, la reprise et la protection
   d'écriture quand `wren=0`.
3. `.github/workflows/host-validation.yml` :
   ajoute ce test au job Icarus existant, en complément du
   `tvp7002_frontend` exact stock 1.12.
4. `tests/video_integrated_rtl/test_vendor_fidelity.py` :
   garantit que la source compilée et la référence officielle ne
   redeviennent pas le wrapper NeoOSSC d'une autre révision.

Commande reproductible, **uniquement dans un clone équipé d'Icarus** :

```sh
iverilog -g2012 -s tb_stock112_linebuf -o /tmp/ossc112_linebuf.vvp \
  tests/video_integrated_rtl/tb_stock112_linebuf.sv \
  tests/video_integrated_rtl/altsyncram_linebuf_behavior.sv \
  reference112/rtl/linebuf.v
vvp /tmp/ossc112_linebuf.vvp
```

### Ne pas confondre les niveaux de qualification

- Le test du wrapper réel avec un modèle comportemental **n'est pas**
  une exécution du modèle `altera_mf` fourni par Intel et ne couvre ni
  les collisions inter-horloges ni la fermeture temporelle Cyclone IV.
- Le test RTL intégré `neoossc_rtl_video_link.sv` conserve pour le moment
  `USE_LINEBUF=0` dans son exécution standard : il **ne passe pas encore**
  ses pixels par ce bloc. Le paramètre `USE_LINEBUF=1` est préparé mais
  n'est pas qualifié ; aucun résultat RGB passant par ce chemin n'est déclaré.
- Pas de simulation du séparateur analogique de synchro RGBS/TVP7002,
  ni de PLL réelle, ni de sorties HDMI TMDS IT6613.
- La suite Icarus n'a **pas été réellement exécutée dans cette session** ;
  les runners GitHub Actions précédents ne démarrent pas
  (`runner_id=0`, `steps=[]`). Aucun `PASS` n'est revendiqué.

## Suite des tâches

P1. Exécuter ce banc sous Icarus, puis utiliser le **vrai modèle Intel
`altera_mf`** pour qualifier le comportement dual-clock.

P2. Compiler le `scanconverter` original en `USE_LINEBUF=1` avec
`linebuf_top.v`, `linebuf.v` et la RAM test, puis mesurer le
`DE` et la latence RGB, et retirer l'usage de `ext_sync_mode` pour
le test principal une fois la chaîne réellement vérifiée.

P3. Obtenir l'image RAM CPU stock 1.12 indépendante pour certifier les
16 Kio manquants et reprendre la trace au-delà de `PC=0x14966`.

Toujours **aucune autorisation de flashage**.
