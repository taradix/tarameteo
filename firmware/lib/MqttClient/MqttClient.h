#ifndef MQTT_CLIENT_H
#define MQTT_CLIENT_H

#include <Arduino.h>
#include <WiFiClientSecure.h>
#include <PubSubClient.h>
#include "FactoryIdentity.h"
#include "StationSettings.h"
#include "WeatherData.h"

// Prefixes every topic, so other apps' devices can share the broker (mosquitto/docker-entrypoint.sh).
#ifndef MQTT_TOPIC_PREFIX
#define MQTT_TOPIC_PREFIX "tarameteo/"
#endif

class MqttClient {
public:
    static const int MAX_RETRIES = 3;
    // Every packet in or out, a manifest of FirmwareManifest::MAX_MESSAGE_BYTES and its
    // tarameteo/firmware/<board> topic, and the JSON of a reading.
    static const int BUFFER_SIZE = 1024;
    static const int DNS_RETRIES = 3;
    static const int DNS_RETRY_DELAY_MS = 2000;

    // Connects to the settings' MQTT server with the identity's certificates.
    MqttClient(FactoryIdentity& identity, StationSettings& settings);

    bool begin();
    bool connect();
    bool isConnected();
    bool publishWeatherData(const WeatherData& data);
    // Subscribes to topic for its retained message, which the broker sends right after
    // subscribing. Copies it into buffer, NUL-terminated, and returns its length, or 0
    // when none came within timeoutMs or it doesn't fit.
    size_t readRetained(const char* topic, char* buffer, size_t size, unsigned long timeoutMs);
    void disconnect();
    const char* getLastError() const { return _lastError; }

private:
    FactoryIdentity& _identity;
    StationSettings& _settings;
    char _lastError[128];
    char _topic[96];
    char _clientId[32];
    char _lwTopic[96];

    WiFiClientSecure _wifiClientSecure;
    PubSubClient _mqttClient;

    void setError(const char* error);
};

#endif // MQTT_CLIENT_H
