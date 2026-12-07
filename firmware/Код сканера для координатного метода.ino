
#include <WiFi.h>
#include <NimBLEDevice.h>
#include <PubSubClient.h>
#include <ArduinoJson.h>
#include <algorithm>

// ============================================================
// НАСТРОЙКИ
// ============================================================

const char* ssid = "Artem";
const char* password = "11111111";

const char* mqtt_broker = "192.168.43.184";
const int mqtt_port = 1883;
const char* mqtt_client_id = "esp32_3";
const char* mqtt_topic = "ips/scanners/scanner-3/detections";

// Все устройства с именем, начинающимся на tag
const char* TARGET_PREFIX = "tag";

const int HISTORY_SIZE = 5;
const int WINDOW_MS = 500;

#define MAX_DEVICES 50

// ============================================================
// СТРУКТУРЫ ДАННЫХ
// ============================================================

struct DeviceData {
    char mac[18];
    char name[32];
    int rssiHistory[HISTORY_SIZE];
    int historyCount;
    unsigned long lastSeen;
};

DeviceData devices[MAX_DEVICES];
int deviceCount = 0;

portMUX_TYPE deviceMutex = portMUX_INITIALIZER_UNLOCKED;

// ============================================================
// ГЛОБАЛЬНЫЕ ПЕРЕМЕННЫЕ
// ============================================================

WiFiClient espClient;
PubSubClient client(espClient);

unsigned long lastWindowTime = 0;
unsigned long lastMqttCheck = 0;

bool mqttConnected = false;

// ============================================================
// ПРОВЕРКА ИМЕНИ
// ============================================================

bool isTarget(const char* name) {
    if (name == nullptr || strlen(name) == 0) {
        return false;
    }

    return strncmp(name, TARGET_PREFIX, strlen(TARGET_PREFIX)) == 0;
}

// ============================================================
// МЕДИАНА RSSI
// ============================================================

int getMedianRssi(DeviceData& dev) {
    if (dev.historyCount == 0) return 0;

    int sorted[HISTORY_SIZE];

    for (int i = 0; i < dev.historyCount; i++) {
        sorted[i] = dev.rssiHistory[i];
    }

    std::sort(sorted, sorted + dev.historyCount);

    int mid = dev.historyCount / 2;

    if (dev.historyCount % 2 == 1) {
        return sorted[mid];
    }

    return (sorted[mid - 1] + sorted[mid]) / 2;
}

// ============================================================
// ПОИСК ИЛИ СОЗДАНИЕ УСТРОЙСТВА
// ============================================================

DeviceData* getOrCreateDevice(const char* mac, const char* name) {

    for (int i = 0; i < deviceCount; i++) {
        if (strcmp(devices[i].mac, mac) == 0) {
            return &devices[i];
        }
    }

    if (deviceCount >= MAX_DEVICES) {
        return nullptr;
    }

    DeviceData* dev = &devices[deviceCount++];

    strncpy(dev->mac, mac, sizeof(dev->mac) - 1);
    dev->mac[sizeof(dev->mac) - 1] = '\0';

    strncpy(dev->name, name, sizeof(dev->name) - 1);
    dev->name[sizeof(dev->name) - 1] = '\0';

    dev->historyCount = 0;
    dev->lastSeen = millis();

    return dev;
}

// ============================================================
// BLE СКАНИРОВАНИЕ
// ============================================================

class MyAdvertisedDeviceCallbacks :
    public NimBLEAdvertisedDeviceCallbacks {

    void onResult(NimBLEAdvertisedDevice* advertisedDevice) {

        std::string macStr =
            advertisedDevice->getAddress().toString();

        std::string nameStr =
            advertisedDevice->getName();

        int rssi = advertisedDevice->getRSSI();

        // Берём только устройства tag*
        if (!isTarget(nameStr.c_str())) {
            return;
        }

        portENTER_CRITICAL(&deviceMutex);

        DeviceData* dev = getOrCreateDevice(
            macStr.c_str(),
            nameStr.c_str()
        );

        if (dev != nullptr) {

            if (dev->historyCount < HISTORY_SIZE) {

                dev->rssiHistory[dev->historyCount++] = rssi;

            } else {

                for (int i = 0; i < HISTORY_SIZE - 1; i++) {
                    dev->rssiHistory[i] =
                        dev->rssiHistory[i + 1];
                }

                dev->rssiHistory[HISTORY_SIZE - 1] = rssi;
            }

            dev->lastSeen = millis();
        }

        portEXIT_CRITICAL(&deviceMutex);
    }
};

// ============================================================
// MQTT
// ============================================================

void connectMQTT() {

    Serial.print("Подключение к MQTT...");

    if (client.connect(mqtt_client_id)) {

        Serial.println("Успешно!");
        mqttConnected = true;

    } else {

        Serial.print("Ошибка: ");
        Serial.println(client.state());

        mqttConnected = false;
    }
}

void publishDevice(DeviceData& dev, int medianRssi) {

    if (!mqttConnected) return;

    StaticJsonDocument<256> doc;

    doc["schema_version"] = 1;

    doc["tag_id"] = dev.name;
    doc["timestamp"] = millis() / 1000.0;

    JsonObject measurements =
        doc.createNestedObject("measurements");

    measurements["rssi"] = medianRssi;

    String payload;
    serializeJson(doc, payload);

    if (client.publish(
        mqtt_topic,
        payload.c_str(),
        true
    )) {

        Serial.printf(
            "[MQTT] %s | RSSI: %d\n",
            dev.name,
            medianRssi
        );

    } else {

        Serial.println("[MQTT] Ошибка отправки");
    }
}

// ============================================================
// SETUP
// ============================================================

void setup() {

    Serial.begin(115200);

    Serial.println("\n--- ESP32 BLE TAG SCANNER ---");

    WiFi.begin(ssid, password);

    Serial.print("Подключение к Wi-Fi");

    while (WiFi.status() != WL_CONNECTED) {
        delay(500);
        Serial.print(".");
    }

    Serial.println("\nWi-Fi подключен!");

    client.setServer(mqtt_broker, mqtt_port);
    client.setKeepAlive(60);

    // BLE
    Serial.println("Инициализация BLE...");

    NimBLEDevice::init("");

    NimBLEScan* pBLEScan = NimBLEDevice::getScan();

    pBLEScan->setAdvertisedDeviceCallbacks(
        new MyAdvertisedDeviceCallbacks(),
        true
    );

    pBLEScan->setActiveScan(true);

    pBLEScan->setInterval(200);
    pBLEScan->setWindow(200);

    // Непрерывное сканирование
    pBLEScan->start(0, nullptr, true);

    Serial.println("BLE сканирование запущено");
    Serial.println("Фильтр: имя начинается с tag");

    lastWindowTime = millis();
    lastMqttCheck = millis();
}

// ============================================================
// LOOP
// ============================================================

void loop() {

    unsigned long now = millis();

    // MQTT
    if (now - lastMqttCheck >= 5000) {

        lastMqttCheck = now;

        if (!client.connected()) {

            mqttConnected = false;
            connectMQTT();
        }
    }

    client.loop();

    // Обработка накопленных RSSI
    if (now - lastWindowTime >= WINDOW_MS) {

        lastWindowTime = now;

        DeviceData localDevices[MAX_DEVICES];
        int localCount = 0;

        portENTER_CRITICAL(&deviceMutex);

        for (int i = 0; i < deviceCount; i++) {
            localDevices[i] = devices[i];

            // Начинаем новую историю измерений
            devices[i].historyCount = 0;
        }

        localCount = deviceCount;

        portEXIT_CRITICAL(&deviceMutex);

        Serial.println("\n--- ОБНАРУЖЕННЫЕ TAG ---");

        for (int i = 0; i < localCount; i++) {

            DeviceData& dev = localDevices[i];

            if (dev.historyCount == 0) continue;

            int median = getMedianRssi(dev);

            Serial.printf(
                "%s | MAC: %s | RSSI: %d\n",
                dev.name,
                dev.mac,
                median
            );

            publishDevice(dev, median);
        }

        Serial.printf(
            "Всего обнаружено устройств: %d\n",
            localCount
        );

        Serial.printf(
            "Свободная память: %d байт\n",
            ESP.getFreeHeap()
        );
    }

    yield();
}
