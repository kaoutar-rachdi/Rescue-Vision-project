# RescueVision Mission Control

![Python](https://img.shields.io/badge/Python-3.10+-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-0.110+-009688?logo=fastapi&logoColor=white)
![ONNX Runtime](https://img.shields.io/badge/ONNX_Runtime-YOLOv8-005CED?logo=onnx&logoColor=white)
![ESP32](https://img.shields.io/badge/ESP32-SoftAP-E7352C?logo=espressif&logoColor=white)
![Raspberry Pi](https://img.shields.io/badge/Raspberry_Pi-Vision_IA-A22846?logo=raspberrypi&logoColor=white)

**RescueVision Mission Control** est une plateforme robotique mobile de reconnaissance et de détection de victimes par vision IA temps réel. Conçue pour fonctionner en totale autonomie réseau (hors-ligne), elle repose sur une architecture matérielle et logicielle strictement découplée entre le contrôle moteur temps réel (**ESP32**) et le calcul de vision embarquée (**Raspberry Pi + YOLOv8 ONNX**).

---

## Sommaire

- [Architecture Globale](#-architecture-globale)
- [Matériel Requis](#-matériel-requis)
- [Pipeline Vision IA & Télémétrie](#-pipeline-vision-ia--télémétrie)
- [Installation & Lancement](#-installation--lancement)
- [Variables d'Environnement](#-variables-denvironnement)
- [API REST & WebSocket](#-api-rest--websocket)
- [Autres Cas d'Usage](#-autres-cas-dusage)
- [Perspectives & Évolutions](#-perspectives--évolutions)

---

## Architecture Globale

Le système sépare deux sous-systèmes indépendants afin de garantir **zéro blocage** des moteurs par le calcul vidéo :

| Sous-système | Matériel | Rôle |
| :--- | :--- | :--- |
| **A. Mobilité & Actionneurs (Temps Réel)** | ESP32 + L298N + 4 moteurs CC | Génère un point d'accès **Wi-Fi SoftAP**, héberge l'interface web tactile (joystick virtuel), pilote la vitesse/direction en PWM et assure le fail-safe en cas de perte de signal. |
| **B. Vision IA & Télémétrie (Haute Performance)** | Raspberry Pi + Caméra (Picamera2 / USB) | Exécute l'inférence **YOLOv8 ONNX** en `640×640`, diffuse le flux vidéo annoté MJPEG `720p` et remonte la télémétrie via WebSocket. |

---

## Matériel Requis

- **Microcontrôleur :** 1× ESP32 (pilotage & réseau SoftAP)
- **Driver moteur :** 1× Module L298N (pont en H)
- **Motorisation :** 4× Moteurs CC à réducteur
- **Unité de calcul IA :** 1× Raspberry Pi (OS Linux embarqué)
- **Capteur optique :** Caméra Raspberry Pi (Picamera2) ou Webcam USB 720p
- **Alimentation :**
  - Batterie / accus + interrupteur + convertisseur abaisseur (Buck) pour l'étage puissance (moteurs + L298N)
  - Powerbank régulée (5V) dédiée au Raspberry Pi et à l'électronique logique

---

## Pipeline Vision IA & Télémétrie

Le backend Python (`FastAPI`) utilise un pipeline asynchrone multi-thread pour minimiser la latence :

1. **Capture :** Acquisition `1280×720` via `Picamera2` (bascule automatique vers caméra USB en cas d'indisponibilité).
2. **Tampon Thread-Safe (`LatestFrame`) :** Verrouillage minimal garantissant le traitement de la trame la plus récente sans file d'attente.
3. **Mécanisme Anti-Doublon (`raw is last_raw`) :** Chaque trame n'est inférée qu'une seule fois.
4. **Inférence ONNX (`best.onnx`) :** Export PyTorch 2.11 optimisé CPU, prétraitement `640×640`, décodage DFL et filtrage Non-Max Suppression (`0.25` confiance / `0.45` NMS).
5. **Diffusion Web :** Flux vidéo MJPEG basse latence + télémétrie JSON toutes les `500 ms` via WebSocket (FPS, CPU, RAM, température via `/sys/class/thermal`).

---
<img width="843" height="464" alt="image (1)" src="https://github.com/user-attachments/assets/6eb5a76c-560c-4b87-a4c1-0ab60976b461" />

<img width="1600" height="805" alt="image" src="https://github.com/user-attachments/assets/4942af23-0cb7-4cd9-a30b-7d0bf37ea0ce" />

<img width="863" height="1152" alt="image" src="https://github.com/user-attachments/assets/5f972ea1-d19f-463b-8c90-708ce2f335d2" />

## Installation & Lancement

### 1. Cloner le dépôt
```bash
git clone https://github.com/votre-utilisateur/rescuevision-mission-control.git
cd rescuevision-mission-control
```

### 2. Créer l'environnement virtuel et installer les dépendances
```bash
python3 -m venv .venv
source .venv/bin/activate
pip install --upgrade pip
pip install fastapi uvicorn onnxruntime opencv-python psutil jinja2
```

*(Optionnel sur Raspberry Pi)* : assurez-vous que `picamera2` est accessible dans l'environnement système si vous utilisez le backend `picamera2`.

### 3. Placer le modèle ONNX
Copiez votre modèle exporté (`best.onnx`) à la racine du projet ou renseignez son chemin dans la variable `MODEL_PATH`.

### 4. Lancer le serveur Mission Control
```bash
uvicorn app.main:app --host 0.0.0.0 --port 8000
```

Ouvrez ensuite votre navigateur à l'adresse `http://<IP_DU_RASPBERRY_PI>:8000`.

---

## Variables d'Environnement

| Variable | Valeur par défaut | Description |
| :--- | :--- | :--- |
| `MODEL_PATH` | `best.onnx` | Chemin vers le modèle YOLOv8 au format ONNX |
| `CAMERA_BACKEND` | `usb` | Backend vidéo : `usb` ou `picamera2` |
| `FRAME_SIZE` | `1280x720` | Résolution de capture vidéo (30 FPS) |
| `MODEL_INPUT_SIZE` | `640x640` | Dimensions du tenseur d'entrée du modèle |
| `JPEG_QUALITY` | `82` (flux) / `95` (capture) | Qualité d'encodage JPEG pour le streaming et l'archivage |

---

## API REST & WebSocket

| Endpoint | Protocole | Format / Paramètres | Rôle Système |
| :--- | :--- | :--- | :--- |
| `GET /video_feed` | HTTP Stream | `multipart/x-mixed-replace` | Diffusion vidéo MJPEG annotée |
| `WS /ws` | WebSocket | JSON (`500 ms`) | Télémétrie (FPS, CPU, RAM, Température, Détections) |
| `GET /api/status` | REST JSON | État complet | Diagnostic backend, modèle et seuils actifs |
| `POST /api/thresholds` | REST JSON | `{ "confidence": 0.25, "nms": 0.45 }` | Calibration dynamique du détecteur à chaud |
| `POST /api/snapshot` | REST JSON | JPEG Q95 (`/captures`) | Archivage d'une preuve visuelle horodatée |

---

## Autres Cas d'Usage

Grâce à sa modularité, cette base matérielle et logicielle peut facilement être réorientée vers :
- **Inspection industrielle et maintenance :** ronde automatisée dans des locaux techniques ou zones sensibles avec détection d'anomalies visuelles.
- **Agriculture de précision :** rover d'observation entre rangées de cultures (détection de stress hydrique, maladies ou parasites).
- **Logistique légère :** navette téléopérée ou semi-autonome avec suivi de repères visuels (QR codes, marquages).
- **Sécurité périmétrique :** patrouille mobile avec détection humaine et levée de doute vidéo à distance.

---

## Perspectives & Évolutions

- **Court terme :** Quantification **INT8** du modèle ONNX (gain FPS), intégration d'une caméra thermique, unification de l'interface ESP32 + vidéo.
- **Long terme :** Cartographie **SLAM LiDAR** autonome, relais radio **Mesh LoRa** pour zones souterraines, asservissement visuel sur cible détectée.

---

## Licence

Ce projet est distribué sous licence **MIT**. Voir le fichier `LICENSE` pour plus d'informations.
