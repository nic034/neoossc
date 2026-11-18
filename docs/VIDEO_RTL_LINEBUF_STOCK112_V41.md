# v0.41 — témoin de provenance RGB variable dans le linebuffer stock OSSC 1.12

**18 novembre 2026.** Cible : OSSC Classic PCB 1.8, firmware
officiel 1.12-aud, source RTL épinglée au commit
`marqs85/ossc@429b0f720178f98e96b7ab63ff79934ed6026536`.

**Statut : CODE PUBLIÉ / SIMULATION VERILATOR NON EXÉCUTÉE /
NOT_QUALIFIED / flash_permission=false.**

## Limite du test précédent et correction

Le test v0.40 `test_linebuf_connected.cpp` injectait constamment
`RGB=34/56/78`. Un buffer qui recopie toujours une seule valeur,
intervertit les lignes ou répète des pixels pouvait donc réussir
si les comptages `DE` et `wren` restaient conformes. Un test
à couleur constante n'est **pas** un test d'intégrité de l'image.

Le v0.41 ajoute `test_linebuf_gradient.cpp`, qui fait réellement
passer les pixels à motif variable par le **même** RTL stock :

```text
(x,y) sur raster 384×264
 R = (3*x + 7*y) mod 256
 G = (x + 5*y + 37) mod 256
 B = (11*x + 13*y + 101) mod 256
       ↓ tvp7002_frontend.v stock, entrée RGB parallèle
       ↓ scanconverter.v stock, ext_sync_mode=0
       ↓ linebuf_top.v stock, lb_enable=1
       ↓ linebuf.v officiel + altsyncram TEST-ONLY
       ↓ registres RGB / HS / VS / DE numériques
```

Le banc observe quatre trames de stabilisation, puis trois
trames d'essai ; il exige que :

- Le frontend RTL et le `linebuf_top` produisent des impulsions
  `DE` et `wren` effectivement observées.
- La sortie contienne **3 × 320 × 224 pixels actifs**.
- Chacun de ces pixels appartienne à l'ensemble exact de couleurs
  générées à partir des coordonnées d'entrée, avec **aucune
  couleur étrangère**.
- Au moins **1 024 valeurs RGB distinctes** apparaissent en sortie,
  pour bloquer notamment les buffers bloqués sur une seule couleur.

Ce sont des conditions **nécessaires, pas suffisantes**. Elles ne
prouvent pas les coordonnées individuelles, l'ordre des lignes
ou le délai précis de chaque pixel. L'oracle spatial reste à
construire à partir des traces HDL exécutées.

## Procédures reproductibles

```sh
python -m unittest discover -s tests/video_integrated_rtl -p test_vendor_fidelity.py -v
VERILATOR=verilator python tests/video_integrated_rtl/run_tests.py --linebuf
VERILATOR=verilator python tests/video_integrated_rtl/run_tests.py --linebuf --gradient
VERILATOR=verilator python tools/validate_video_chain_v36.py \
  --output validation/video_chain_v41/report.json
```

L'option `--gradient` est **refusée sans** `--linebuf`.
Le mode constant v0.40 reste disponible indépendamment, afin
d'isoler les régressions.

La commande globale comporte maintenant **six étapes** :

1. Frontend TVP réel (ancien banc Verilator).
2. Scanconverter réel (ancien banc Verilator).
3. Frontend → scanconverter → IT6613 parallèle (ancien mode de bypass).
4. Frontend → scanconverter → **véritable RTL linebuf**,
   stimulus RGB constant.
5. Même chaîne avec stimulus RGB variable, diversité et
   appartenance à l'ensemble RGB source.
6. Témoin numérique Avalon/Python → entrée parallèle IT6613.

Les étapes 4 et 5 doivent chacune réussir. Les tests synthétiques
`tests/video_chain_gate` simulent explicitement un échec de
l'étape 5 après succès de l'étape 4 : le résultat global reste
`FAIL`. Les fichiers testés sont contrôlés par les Git blob SHA
et `tests/video_integrated_rtl/test_vendor_fidelity.py`.

GitHub Actions doit déposer `video_chain_v41_ci.json` même si
une étape de contrôle échoue après lancement du job.

## Blocages vérifiés

Sur l'hôte de cette session, aucun exécutable `verilator` ou
`iverilog` n'est disponible. Les tentatives d'installation
de paquets via APT ne parviennent pas à télécharger les
index (timeout/réseau indisponible). Les runs GitHub Actions
observés échouent avant l'allocation d'un runner
(`runner_id=0`, `steps=[]`). Aucun banc Verilog v0.41 n'a
donc été exécuté ; les assertions sont un **contrat de test**,
pas un résultat confirmé.

Le RAM Intel `altera_mf` n'est pas émulé par son modèle éditeur ;
le modèle comportemental est seulement borné au cas 4096×24.
Aucune validation de collision entre les horloges ou de
fermeture temporelle Cyclone IV n'est disponible.
Les horloges capture/sortie du pont sont encore communes.

La reconstruction des deux blocs RAM CPU `0x12000..0x15fff`
(16 Kio) et le franchissement de `PC=0x14966` restent bloqués
par l'absence d'un oracle stock 1.12 indépendant correspondant
aux contrôles M9K physiques. Ni la réception analogique
RGBS Neo Geo AES du TVP7002 ni le transmetteur TMDS IT6613
ne sont qualifiés.

## Prochaine étape

Obtenir une **exécution** des tests stock RTL (sans confondre
code écrit et code testé), analyser la sortie avec un témoin
**spatial x/y + alignement temporel** puis étendre à des
horloges de capture et de sortie distinctes. Conserver en
parallèle la recherche des octets RAM authentiques.

**Ne rien flasher. `FW112_BOOTED=false`,
`flash_permission=false`, `NOT_QUALIFIED`.**
