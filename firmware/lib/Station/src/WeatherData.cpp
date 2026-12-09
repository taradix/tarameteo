#include "WeatherData.h"

#include <ArduinoJson.h>

#include "Firmware.h"

bool encodeWeatherData(const WeatherData &data, int retryCount, char *buffer, size_t size) {
  // Keys and strings are stored as pointers, so one slot per member below.
  StaticJsonDocument<JSON_OBJECT_SIZE(13)> doc;

  // The backend parses this payload; keep backend/tests/unit/test_readings.py in sync.
  doc["timestamp"] = data.timestamp;
  doc["temperature"] = data.temperature;
  doc["humidity"] = data.humidity;
  doc["pressure"] = data.pressure;
  doc["latitude"] = data.location.latitude;
  doc["longitude"] = data.location.longitude;

  if (data.label[0] != '\0') {
    doc["label"] = data.label;
  }

  if (data.altitude != 0) {
    doc["altitude"] = data.altitude;
  }

  if (data.rssi != 0) {
    doc["rssi"] = data.rssi;
  }

  if (retryCount > 0) {
    doc["retry_count"] = retryCount;
  }

  // Which updates worked: the backend stores them with the reading.
  doc["board"] = FIRMWARE_BOARD;
  doc["firmware"] = FIRMWARE_VERSION;
  if (data.firmwareFailed[0] != '\0') {
    doc["firmware_failed"] = data.firmwareFailed;
  }

  // A member beyond the 13 would be dropped silently otherwise.
  if (doc.overflowed()) {
    return false;
  }
  size_t len = serializeJson(doc, buffer, size);
  if (len == 0 || len >= size) {
    return false;
  }

  return true;
}
