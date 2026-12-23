#include <WiFi.h>
#include <WebServer.h>

// Wi-Fi Access Point credentials
const char* ssid = "Robot_ESP32";
const char* password = "12345678";

WebServer server(80);

// L298N Motor Driver Pins
const int ENA = 14, IN1 = 26, IN2 = 25;
const int ENB = 27, IN3 = 33, IN4 = 32;
int speedVal = 200; // PWM Speed (0 to 255)

// Mobile Web Interface HTML
const char index_html[] PROGMEM = R"rawliteral(
<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0, user-scalable=no">
  <title>4WD Robot Controller</title>
  <style>
    * { box-sizing: border-box; }
    body {
      font-family: 'Segoe UI', Roboto, Arial, sans-serif;
      text-align: center;
      background: linear-gradient(135deg, #0f172a 0%, #1e293b 100%);
      color: #f8fafc;
      margin: 0;
      padding: 20px 12px;
      min-height: 100vh;
      display: flex;
      flex-direction: column;
      align-items: center;
      justify-content: center;
    }
    h2 {
      margin: 0 0 6px 0;
      font-size: 24px;
      letter-spacing: 0.5px;
      color: #38bdf8;
    }
    .subtitle {
      font-size: 13px;
      color: #94a3b8;
      margin-bottom: 22px;
    }
    .grid {
      display: grid;
      grid-template-columns: repeat(3, 102px);
      gap: 12px;
      justify-content: center;
      margin-bottom: 24px;
    }
    button {
      height: 80px;
      font-size: 14px;
      font-weight: 700;
      border: none;
      border-radius: 18px;
      color: #ffffff;
      cursor: pointer;
      user-select: none;
      -webkit-user-select: none;
      display: flex;
      flex-direction: column;
      align-items: center;
      justify-content: center;
      gap: 4px;
      box-shadow: 0 6px 16px rgba(0, 0, 0, 0.35);
      transition: transform 0.08s ease, filter 0.12s ease;
    }
    button:active {
      transform: scale(0.94);
      filter: brightness(1.15);
    }
    .icon { font-size: 20px; line-height: 1; }
    .btn-fb { background: linear-gradient(135deg, #06b6d4, #2563eb); }
    .btn-diag { background: linear-gradient(135deg, #0ea5e9, #4f46e5); }
    .btn-lr { background: linear-gradient(135deg, #8b5cf6, #6366f1); }
    .btn-stop { background: linear-gradient(135deg, #f43f5e, #e11d48); }
    .speed-card {
      background: rgba(255, 255, 255, 0.06);
      border: 1px solid rgba(255, 255, 255, 0.1);
      border-radius: 16px;
      padding: 16px 22px;
      width: 100%;
      max-width: 330px;
    }
    .speed-label {
      font-size: 15px;
      font-weight: 600;
      margin-bottom: 12px;
      color: #e2e8f0;
    }
    .speed-label span { color: #38bdf8; font-weight: 700; }
    input[type=range] {
      width: 100%;
      accent-color: #06b6d4;
      cursor: pointer;
    }
  </style>
</head>
<body>
  <h2>4WD Robot Control</h2>
  <div class="subtitle">ESP32 Wi-Fi Remote</div>

  <div class="grid">
    <button class="btn-diag" ontouchstart="cmd('FL')" ontouchend="cmd('S')" onmousedown="cmd('FL')" onmouseup="cmd('S')">
      <span class="icon">↖</span>Fwd-Left
    </button>
    <button class="btn-fb" ontouchstart="cmd('F')" ontouchend="cmd('S')" onmousedown="cmd('F')" onmouseup="cmd('S')">
      <span class="icon">▲</span>Forward
    </button>
    <button class="btn-diag" ontouchstart="cmd('FR')" ontouchend="cmd('S')" onmousedown="cmd('FR')" onmouseup="cmd('S')">
      <span class="icon">↗</span>Fwd-Right
    </button>

    <button class="btn-lr" ontouchstart="cmd('L')" ontouchend="cmd('S')" onmousedown="cmd('L')" onmouseup="cmd('S')">
      <span class="icon">◄</span>Left
    </button>
    <button class="btn-stop" onclick="cmd('S')">
      <span class="icon">■</span>Stop
    </button>
    <button class="btn-lr" ontouchstart="cmd('R')" ontouchend="cmd('S')" onmousedown="cmd('R')" onmouseup="cmd('S')">
      <span class="icon">►</span>Right
    </button>

    <div></div>
    <button class="btn-fb" ontouchstart="cmd('B')" ontouchend="cmd('S')" onmousedown="cmd('B')" onmouseup="cmd('S')">
      <span class="icon">▼</span>Backward
    </button>
    <div></div>
  </div>

  <div class="speed-card">
    <div class="speed-label">Motor Speed: <span id="val">200</span> / 255</div>
    <input type="range" min="100" max="255" value="200" oninput="setSpeed(this.value)">
  </div>

  <script>
    function cmd(dir) { fetch('/move?dir=' + dir); }
    function setSpeed(v) {
      document.getElementById('val').innerText = v;
      fetch('/speed?val=' + v);
    }
  </script>
</body>
</html>
)rawliteral";

void moveMotors(int in1, int in2, int in3, int in4, int spdLeft, int spdRight) {
  digitalWrite(IN1, in1); digitalWrite(IN2, in2);
  digitalWrite(IN3, in3); digitalWrite(IN4, in4);
  analogWrite(ENA, spdLeft);
  analogWrite(ENB, spdRight);
}

void handleMove() {
  String dir = server.arg("dir");
  int turnSlow = speedVal * 0.35; // Inner wheel speed for smooth forward turns

  if (dir == "F") {
    moveMotors(LOW, HIGH, LOW, HIGH, speedVal, speedVal);   // Forward
  } else if (dir == "B") {
    moveMotors(HIGH, LOW, HIGH, LOW, speedVal, speedVal);   // Backward
  } else if (dir == "FL") {
    moveMotors(LOW, HIGH, LOW, HIGH, turnSlow, speedVal);   // Forward-Left
  } else if (dir == "FR") {
    moveMotors(LOW, HIGH, LOW, HIGH, speedVal, turnSlow);   // Forward-Right
  } else if (dir == "L") {
    moveMotors(HIGH, LOW, LOW, HIGH, speedVal, speedVal);   // Spin Left
  } else if (dir == "R") {
    moveMotors(LOW, HIGH, HIGH, LOW, speedVal, speedVal);   // Spin Right
  } else {
    moveMotors(LOW, LOW, LOW, LOW, 0, 0);                   // Stop
  }
  server.send(200, "text/plain", "OK");
}

void handleSpeed() {
  if (server.hasArg("val")) speedVal = server.arg("val").toInt();
  server.send(200, "text/plain", "OK");
}

void setup() {
  Serial.begin(115200);
  pinMode(ENA, OUTPUT); pinMode(IN1, OUTPUT); pinMode(IN2, OUTPUT);
  pinMode(ENB, OUTPUT); pinMode(IN3, OUTPUT); pinMode(IN4, OUTPUT);
  moveMotors(LOW, LOW, LOW, LOW, 0, 0);

  WiFi.mode(WIFI_AP);
  WiFi.softAP(ssid, password);
  Serial.print("Robot IP Address: ");
  Serial.println(WiFi.softAPIP()); // Prints 192.168.4.1

  server.on("/", []() { server.send(200, "text/html", index_html); });
  server.on("/move", handleMove);
  server.on("/speed", handleSpeed);
  server.begin();
}

void loop() {
  server.handleClient();
}