# REA Videoref 4K — publication du lot 021

Le lot 021 du banc Videoref 4K CE/Pro 1.9.6 reproduit les produits de trois DSP et les niveaux de 52 sorties routées. Les traces et journaux consignent 135 liaisons contrôlées avec Mistral et 122 tests réussis.

Les dix fichiers du commit local `04267cb2ea64198c47d736a06ffa856414d1bd5b` sont reproduits à l’octet près. [Le guide du lot](README_LOT021.md) décrit les vérifications, les limites et les commandes de rejeu. `SHA256SUMS_LOT021` couvre les sources, les résultats et le guide du lot.

## Reprise du banc

Appliquer ce delta à la racine du checkpoint `REA_VIDEOREF` déjà porté au lot 020. Le [checkpoint Git du lot 010](../checkpoint-lot010/DEPOT.md) fournit le contexte de reprise. Les lots intermédiaires et les données de référence sont nécessaires à l’exécution complète.

- [Archive du lot 020](https://chatgpt.com/library?file_id=libfile_98c276c6350481919fcb7812ba8f33ea&account_id=personal)
- [Archive du lot 021 et bundle Git](https://chatgpt.com/library?file_id=libfile_43add25805f08191b8e6af8039b67362&account_id=personal). SHA-256 `82450271388e1b7c58c6fe4b5566b320b4f987d0aaddad212944b38b0ae29d16`.

Le banc reçoit encore les niveaux des cinq M10K sous forme de stimuli. Le démarrage du firmware, le rendu vidéo complet et la validation sur matériel restent à réaliser.
