#include <WiFi.h>
#include <NimBLEDevice.h>
#include <PubSubClient.h>
#include <ArduinoJson.h>
#include <algorithm>

// ============================================================
// НАСТРОЙКИ
// ============================================================
const char* ssid = "Artem"; //имя сети
const char* password = "11111111"; //пароль wifi

const char* mqtt_broker = "192.168.43.184";
const int mqtt_port = 1883;
const char* mqtt_client_id = "esp32_4";
const char* mqtt_topic = "ips/scanners/scanner-1/detections";

const char* TARGETS[] = {"POCO X7 Pro", "Meeee"};
const int TARGETS_COUNT = 2;
const int RSSI_NEAR_ENTER = -55;
const int RSSI_NEAR_EXIT  = -70;
const int NEAR_MIN_PACKETS = 3;
const int HISTORY_SIZE = 5;
const int WINDOW_MS = 5000;

// ============================================================
// СТРУКТУРЫ ДАННЫХ
// ============================================================
struct DeviceData {
    char mac[18];
    char name[32];
    int rssiHistory[HISTORY_SIZE];
    int historyCount;
    int packetsInWindow;
    bool isNear;
    unsigned long lastSeen;
};

#define MAX_DEVICES 15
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
// ВСПОМОГАТЕЛЬНЫЕ ФУНКЦИИ
// ============================================================

bool isTarget(const char* name, const char* mac) {
    for (int i = 0; i < TARGETS_COUNT; i++) {
        if (strcmp(name, TARGETS[i]) == 0 || strcmp(mac, TARGETS[i]) == 0) {
            return true;
        }
    }
    return false;
}

int getMedianRssi(DeviceData& dev) {
    if (dev.historyCount == 0) return 0;
    int sorted[HISTORY_SIZE];
    for (int i = 0; i < dev.historyCount; i++) sorted[i] = dev.rssiHistory[i];
    std::sort(sorted, sorted + dev.historyCount);
    
    int mid = dev.historyCount / 2;
    if (dev.historyCount % 2 == 1) {
        return sorted[mid];
    } else {
        return (sorted[mid - 1] + sorted[mid]) / 2;
    }
}

DeviceData* getOrCreateDevice(const char* mac, const char* name) {
    for (int i = 0; i < deviceCount; i++) {
        if (strcmp(devices[i].mac, mac) == 0) return &devices[i];
    }
    if (deviceCount < MAX_DEVICES) {
        DeviceData* dev = &devices[deviceCount++];
        strncpy(dev->mac, mac, sizeof(dev->mac) - 1);
        dev->mac[sizeof(dev->mac) - 1] = '\0';
        dev->name[0] = '\0';
        dev->historyCount = 0;
        dev->packetsInWindow = 0;
        dev->isNear = false;
        dev->lastSeen = millis();
        return dev;
    }
    return nullptr;
}

// ============================================================
// BLE СКАНИРОВАНИЕ
// ============================================================
class MyAdvertisedDeviceCallbacks : public NimBLEAdvertisedDeviceCallbacks {
    void onResult(NimBLEAdvertisedDevice* advertisedDevice) {
        std::string macStr = advertisedDevice->getAddress().toString();
        std::string nameStr = advertisedDevice->getName();
        int rssi = advertisedDevice->getRSSI();

        if (!isTarget(nameStr.c_str(), macStr.c_str())) return;

        portENTER_CRITICAL(&deviceMutex);
        DeviceData* dev = getOrCreateDevice(macStr.c_str(), nameStr.c_str());
        if (dev != nullptr) {
            if (nameStr.length() > 0 && strlen(dev->name) == 0) {
                strncpy(dev->name, nameStr.c_str(), sizeof(dev->name) - 1);
                dev->name[sizeof(dev->name) - 1] = '\0';
            }
            
            if (dev->historyCount < HISTORY_SIZE) {
                dev->rssiHistory[dev->historyCount++] = rssi;
            } else {
                for (int i = 0; i < HISTORY_SIZE - 1; i++) {
                    dev->rssiHistory[i] = dev->rssiHistory[i + 1];
                }
                dev->rssiHistory[HISTORY_SIZE - 1] = rssi;
            }
            
            dev->packetsInWindow++;
            dev->lastSeen = millis();
        }
        portEXIT_CRITICAL(&deviceMutex);
    }
};

// ============================================================
// MQTT ФУНКЦИИ
// ============================================================
void connectMQTT() {
    Serial.print("Подключение к MQTT...");
    if (client.connect(mqtt_client_id)) {
        Serial.println("Успешно!");
        mqttConnected = true;
    } else {
        Serial.print("Ошибка, код: ");
        Serial.println(client.state());
        mqttConnected = false;
    }
}

void publishNearDevice(DeviceData& dev, int medianRssi) {
    if (!mqttConnected) return;

    StaticJsonDocument<256> doc;
    doc["schema_version"] = 1;
    const char* tagId = (strlen(dev.name) > 0) ? dev.name : dev.mac;
    doc["tag_id"] = tagId;
    doc["timestamp"] = millis() / 1000.0;
    
    JsonObject measurements = doc.createNestedObject("measurements");
    measurements["rssi"] = medianRssi;

    String payload;
    serializeJson(doc, payload);
    
    if (client.publish(mqtt_topic, payload.c_str(), true)) {
        Serial.printf("  [MQTT] Отправлено: %s (RSSI: %d)\n", tagId, medianRssi);
    } else {
        Serial.println("  [MQTT] Ошибка отправки!");
    }
}

// ============================================================
// SETUP & LOOP
// ============================================================
void setup() {
    Serial.begin(115200);
    Serial.println("\n--- Запуск ESP32 BLE Scanner (Near Mode) ---");

    WiFi.begin(ssid, password);
    Serial.print("Подключение к Wi-Fi");
    while (WiFi.status() != WL_CONNECTED) {
        delay(500);
        Serial.print(".");
    }
    Serial.println("\nWi-Fi подключен! IP: " + WiFi.localIP().toString());

    client.setServer(mqtt_broker, mqtt_port);
    client.setKeepAlive(60); // Увеличиваем keepalive до 60 секунд

    Serial.println("Инициализация BLE...");
    NimBLEDevice::init("");
    NimBLEScan* pBLEScan = NimBLEDevice::getScan();
    pBLEScan->setAdvertisedDeviceCallbacks(new MyAdvertisedDeviceCallbacks(), true);
    pBLEScan->setActiveScan(true);
    pBLEScan->setInterval(200);  // Увеличиваем интервал (меньше нагрузка)
    pBLEScan->setWindow(150);    // Уменьшаем окно
    pBLEScan->start(0, nullptr, true);
    
    Serial.println("Сканирование запущено. Ожидание устройств:");
    for (int i = 0; i < TARGETS_COUNT; i++) {
        Serial.print("  - ");
        Serial.println(TARGETS[i]);
    }

    lastWindowTime = millis();
    lastMqttCheck = millis();
}

void loop() {
    // Поддержание MQTT соединения (без блокирующего цикла!)
    unsigned long now = millis();
    if (now - lastMqttCheck > 5000) { // Проверяем каждые 5 секунд
        lastMqttCheck = now;
        if (!client.connected()) {
            mqttConnected = false;
            connectMQTT();
        }
    }
    client.loop(); // Обрабатываем MQTT сообщения

    // Обработка окна данных
    if (now - lastWindowTime >= WINDOW_MS) {
        lastWindowTime = now;
        Serial.println("\n--- Обработка окна ---");

        // Копируем данные из критической секции
        DeviceData localDevices[MAX_DEVICES];
        int localCount = 0;
        
        portENTER_CRITICAL(&deviceMutex);
        for (int i = 0; i < deviceCount; i++) {
            localDevices[i] = devices[i];
        }
        localCount = deviceCount;
        portEXIT_CRITICAL(&deviceMutex);

        // Обрабатываем вне критической секции
        for (int i = 0; i < localCount; i++) {
            DeviceData& dev = localDevices[i];
            
            if (now - dev.lastSeen > 30000) continue; // Пропускаем устаревшие

            if (dev.packetsInWindow >= NEAR_MIN_PACKETS) {
                int median = getMedianRssi(dev);
                int threshold = dev.isNear ? RSSI_NEAR_EXIT : RSSI_NEAR_ENTER;
                
                if (median >= threshold) {
                    if (!dev.isNear) {
                        Serial.printf("  [+] УСТРОЙСТВО РЯДОМ: %s (Медиана RSSI: %d)\n", 
                                    strlen(dev.name)>0 ? dev.name : dev.mac, median);
                        dev.isNear = true;
                    }
                    publishNearDevice(dev, median);
                } else {
                    if (dev.isNear) {
                        Serial.printf("  [-] УСТРОЙСТВО УШЛО: %s (Медиана RSSI: %d)\n", 
                                    strlen(dev.name)>0 ? dev.name : dev.mac, median);
                        dev.isNear = false;
                    }
                }
            }
            
            // Сброс счетчика пакетов
            portENTER_CRITICAL(&deviceMutex);
            devices[i].packetsInWindow = 0;
            portEXIT_CRITICAL(&deviceMutex);
        }
        
        Serial.printf("Свободной кучи (Heap): %d байт\n", ESP.getFreeHeap());
    }
    
    yield(); // Даём Wi-Fi стеку обработать данные
}