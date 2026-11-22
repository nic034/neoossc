"""Read-only checks of the OSSC Classic v1.22 SD installation path."""

from functools import lru_cache
from hashlib import sha256
from pathlib import Path
import re
import runpy

from fast_session import firmware_model

PCB_OPTIONS = {
    "unknown": "Carte inconnue",
    "classic-1.8": "OSSC Classic PCB 1.8.x",
    "other": "Autre révision",
}


@lru_cache(maxsize=1)
def container_inspector():
    source = Path(__file__).resolve().parents[2] / "tools/check_update_image.py"
    return runpy.run_path(str(source))["inspect_image"]


def inspect_installation(path, pcb="unknown", installed=None):
    model = firmware_model()
    result = {"status": "blocked", "filename": Path(path).name, "pcb": pcb,
              "installed": installed, "written_to_device": False}
    version = re.fullmatch(r"[vV]?(\d{1,3})\.(\d{1,3})(?:[- ]?[A-Za-z][A-Za-z0-9-]*)?", (installed or "").strip())
    installed_version = tuple(map(int, version.groups())) if version else None
    try:
        with Path(path).open("rb") as source:
            blob = source.read(model["MAX_FW_BYTES"] + 1)
        if blob.startswith(model["FW122_SIM_MAGIC"]):
            result["message"] = "BIN de simulation CPU. Mise à jour SD impossible avec ce fichier."
            return result
        if blob.startswith(b"JIC\0"):
            result["message"] = "Image JIC pour programmateur. La mise à jour SD attend un BIN OSSC."
            return result
        info = container_inspector()(blob, source_firmware="1.12" if installed_version == (1, 12) else None)
        result["image"] = {**info, "sha256": sha256(blob).hexdigest()}
    except (ValueError, OSError) as exc:
        result["message"] = str(exc)
        return result

    if Path(path).suffix.lower() != ".bin":
        result["message"] = "Le programme de mise à jour SD recherche les fichiers .bin."
        return result
    payload = blob[512:]
    if info["target_slot"] != "primary":
        result.update(status="unqualified", message="Image secondaire OSS2. La qualification actuelle couvre l’image primaire OSSC.")
        return result
    if not 0 < len(payload) <= model["FW122_APP_LIMIT"]:
        result["message"] = "La charge utile doit tenir dans le slot primaire de 512 Kio."
        return result
    if pcb not in {"classic-1.8", "unknown"}:
        result["message"] = "NeoOSSC cible exclusivement les cartes OSSC Classic PCB 1.8.x."
        return result
    if info["image_version"] == "1.12" and result["image"]["sha256"] == model["FW112_SHA256"]:
        result.update(status="unqualified", reference_verified=True,
                      message="Référence officielle 1.12-aud reconnue. Le rapport couvre le conteneur "
                              "et les limites de flash ; le banc CPU 1.22 ne démarre pas ce firmware.")
        return result
    if info["image_version"] not in {"1.20", "1.21", "1.22"}:
        result.update(status="unqualified", message="Ce contrôle couvre les conteneurs Classic v1.20 à v1.22.")
        return result
    if len(payload) % 4:
        result["message"] = "L’image de série 1.20–1.22 doit être alignée sur quatre octets."
        return result

    flash = payload.translate(model["_REVERSE_BYTE_BITS"])
    if flash[0x20:0x24] != b"\x56\xef\xef\xef" or len(set(payload[:model["FW122_APP_OFFSET"]])) < 3:
        result["message"] = "Empreinte FPGA OSSC absente dans l’image de mise à jour."
        return result
    app = flash[model["FW122_APP_OFFSET"]:]
    try:
        result["reset_target"] = model["ossc122_reset_target"](app)
    except model["FirmwareError"] as exc:
        result["message"] = str(exc)
        return result

    result["reference_verified"] = result["image"]["sha256"] == model["FW122_BIN_SHA256"]
    if installed_version == (1, 12):
        result.update(status="unqualified", message="Contrôles du fichier réussis pour l’updater 1.12. "
                      "Il utilise une image microSD brute au bloc 0. La migration 1.12 → 1.22 sur cet OSSC "
                      "et la récupération sans JTAG restent à qualifier sur la carte.")
        return result
    if not result["reference_verified"]:
        result.update(status="unqualified", message="CRC, format et démarrage CPU plausibles. "
                      "Cette image FPGA personnalisée reste à qualifier sur une carte réelle.")
        return result
    if pcb != "classic-1.8" or not version:
        result.update(status="unqualified", message="Firmware officiel authentifié. "
                      "Renseigner la révision PCB et la version installée pour vérifier la voie SD.")
        return result
    if installed_version not in {(1, 20), (1, 21), (1, 22)}:
        result.update(status="unqualified", message="La procédure par dossier fw est vérifiée ici "
                      "avec une version installée 1.20 à 1.22. Consulter la procédure correspondant à la carte.")
        return result

    result["image"]["update_media"] = "fat32_or_exfat_fw_directory"
    result.update(status="compatible", message="Image officielle 1.22-aud compatible avec la procédure SD "
                  "de la carte déclarée. Placer le BIN dans le dossier fw d’une carte FAT32 ou exFAT.")
    return result
