# Pont volatile JTAG–SPI de l’OSSC 1.8

Le projet cible l’**EP4CE15E22C8** du schéma de référence. Le bloc `sld_virtual_jtag` communique avec openFPGALoader et `altserial_flash_loader` accède aux broches de configuration série. Les autres broches utilisateur sont réservées en entrée haute impédance. Le pont est chargé en SRAM pendant l’opération.

Les fichiers Verilog et SDC proviennent du projet openFPGALoader v1.2.0. [Source du pont](https://github.com/trabucayre/openFPGALoader/tree/v1.2.0/spiOverJtag) · [Licence Apache 2.0](../moteur/licenses/openFPGALoader/LICENSE)

Pour reproduire la compilation du pont sur une machine de développement équipée de Quartus Prime Lite et du support Cyclone IV, exécutez la commande suivante depuis ce dossier.

```text
quartus_sh --flow compile ossc_bridge
```

Le résultat est `output_files/ossc_bridge.rbf`. Le paquet Windows contient déjà ce binaire sous le nom `moteur/ossc-ep4ce15e22.rbf`, avec son empreinte SHA-256. L’application contrôle l’empreinte de sa copie de travail avant d’accéder à la flash.
