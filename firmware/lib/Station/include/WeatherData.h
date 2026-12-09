#ifndef WEATHER_DATA_H
#define WEATHER_DATA_H

#include <stddef.h>
#include "StationSettings.h"

struct WeatherData {
    float temperature;
    float pressure;
    float humidity;
    float altitude;
    int rssi;
    unsigned long timestamp;
    Location location;
    const char* label;  // Empty when the owner gave none
    const char* firmwareFailed;  // The last version that failed to install, empty when none did
};

// The JSON of a reading, which the backend parses (backend/tarameteo/readings.py), into
// buffer, NUL-terminated; false when it doesn't fit. retryCount is how many attempts
// preceded this one.
bool encodeWeatherData(const WeatherData& data, int retryCount, char* buffer, size_t size);

#endif // WEATHER_DATA_H
