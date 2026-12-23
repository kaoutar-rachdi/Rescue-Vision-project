# RescueVision — Mission Control

Application FastAPI légère pour Raspberry Pi 64-bit : flux MJPEG faible latence, inférence ONNX CPU, télémétrie WebSocket et interface hors-ligne.

## Arborescence

```text
robot/
├── app.py
├── detector.py
├── best.onnx
├── requirements.txt
├── README.md
├── templates/
│   └── index.html
├── static/
└── captures/
```

## Installation sur Raspberry Pi OS 64-bit

```bash
sudo apt update
sudo apt install -y python3-pip python3-venv libgl1 libglx-mesa0
cd ~/robot
python3 -m venv .venv
source .venv/bin/bin/activate
python -m pip install --upgrade pip
pip install -r requirements.txt
```

> Le chemin d'environnement est `source .venv/bin/activate` (corriger automatiquement si votre terminal indique `/bin/bin/activate`).

## Lancement

Caméra USB par défaut :

```bash
CAMERA_BACKEND=usb CAMERA_INDEX=0 FRAME_WIDTH=1280 FRAME_HEIGHT=720 \
  uvicorn app:app --host 0.0.0.0 --port 8000
```

Puis ouvrir `http://adresse-ip-du-pi:8000` depuis le PC, une tablette ou un smartphone du réseau.

## Pi Camera (libcamera/Picamera2)

Installez d'abord le paquet système Picamera2, disponible généralement avec :

```bash
sudo apt install -y python3-picamera2
```

Si l'environnement virtuel est créé avec `--system-site-packages`, lancez :

```bash
python3 -m venv --system-site-packages .venv
source .venv/bin/activate
CAMERA_BACKEND=picamera2 uvicorn app:app --host 0.0.0.0 --port 8000
```

## Variables utiles

```text
MODEL_PATH=./best.onnx
MODEL_INPUT_SIZE=640
CAMERA_INDEX=0
CAMERA_BACKEND=usb             # usb ou picamera2
FRAME_WIDTH=1280
FRAME_HEIGHT=720
JPEG_QUALITY=82
CONFIDENCE_THRESHOLD=0.25
NMS_THRESHOLD=0.45
```

Les captures JPEG sont enregistrées dans `captures/` et accessibles depuis `/captures/<nom>.jpg`.

## Notes importantes

- Le modèle doit avoir exactement 5 classes dans cet ordre : `person, animal, gas_cylinder, mobile_device, document`.
- Le format YOLOv8/YOLOv11 exporté doit être compatible avec la forme `[1, 8400, 9]` ou `[1, 9, 8400]`. Certains exports peuvent nécessiter l'ajout des sorties objectness/classement selon leur format.
- Pour un démarrage permanent, créez un service systemd ou lancez avec `nohup uvicorn app:app --host 0.0.0.0 --port 8000 &`.
