#include <string.h>
#include <string>
#include <unity.h>

#include "../../lib/Station/include/WeatherData.h"

// Include implementation files for linking
#include "../../lib/Station/src/WeatherData.cpp"

// MqttClient::BUFFER_SIZE, which the native build can't include: PubSubClient has no host build.
static const size_t BUFFER_SIZE = 1024;

// Values a float holds exactly, so the JSON is predictable.
static WeatherData reading(const char *label = "", const char *firmwareFailed = "") {
  return {20.5f, 1013.25f, 50.0f, 0.0f, 0, 1767225600, {46.5f, -71.25f}, label, firmwareFailed};
}

void setUp(void) {}

void tearDown(void) {}

void test_encode_writes_the_reading_and_firmware() {
  char out[BUFFER_SIZE];

  TEST_ASSERT_TRUE(encodeWeatherData(reading(), 0, out, sizeof(out)));
  // What backend/tests/unit/test_readings.py parses; the native build is "native" "dev".
  TEST_ASSERT_EQUAL_STRING("{\"timestamp\":1767225600,\"temperature\":20.5,\"humidity\":50,\"pressure\":1013.25,"
                           "\"latitude\":46.5,\"longitude\":-71.25,\"board\":\"native\",\"firmware\":\"dev\"}",
                           out);
}

void test_encode_adds_optional_fields_when_set() {
  WeatherData data = reading("Abri", "1.3.0");
  data.altitude = 150.5f;
  data.rssi = -60;
  char out[BUFFER_SIZE];

  TEST_ASSERT_TRUE(encodeWeatherData(data, 2, out, sizeof(out)));
  TEST_ASSERT_NOT_NULL(strstr(out, "\"label\":\"Abri\""));
  TEST_ASSERT_NOT_NULL(strstr(out, "\"altitude\":150.5"));
  TEST_ASSERT_NOT_NULL(strstr(out, "\"rssi\":-60"));
  TEST_ASSERT_NOT_NULL(strstr(out, "\"retry_count\":2"));
  TEST_ASSERT_NOT_NULL(strstr(out, "\"firmware_failed\":\"1.3.0\""));
}

void test_encode_fits_the_longest_reading() {
  // A 32-byte label of 2-byte characters and a 64-byte failed version, every field set.
  std::string label;
  for (int i = 0; i < 16; i++) {
    label += "é";
  }
  std::string failed(64, 'v');
  WeatherData data = reading(label.c_str(), failed.c_str());
  data.altitude = -1234.5678f;
  data.rssi = -100;
  data.temperature = -12.345678f;
  char out[BUFFER_SIZE];

  TEST_ASSERT_TRUE(encodeWeatherData(data, 3, out, sizeof(out)));
  TEST_ASSERT_NOT_NULL(strstr(out, failed.c_str()));
}

void test_encode_refuses_a_buffer_too_small() {
  char out[64];

  TEST_ASSERT_FALSE(encodeWeatherData(reading(), 0, out, sizeof(out)));
}

int main(int argc, char **argv) {
  UNITY_BEGIN();
  RUN_TEST(test_encode_writes_the_reading_and_firmware);
  RUN_TEST(test_encode_adds_optional_fields_when_set);
  RUN_TEST(test_encode_fits_the_longest_reading);
  RUN_TEST(test_encode_refuses_a_buffer_too_small);
  return UNITY_END();
}
