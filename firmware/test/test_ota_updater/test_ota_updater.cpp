#include <string>
#include <unity.h>

#include "../../lib/OtaUpdater/OtaUpdater.h"

// Include implementation files for linking
#include "../../lib/OtaUpdater/OtaUpdater.cpp"

// Bytes whose hex digits differ, so a swapped digit order shows.
static const char *SHA256 = "0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef";

Preferences prefs;

void setUp(void) { prefs.clear(); }

void tearDown(void) { prefs.end(); }

// 384 bytes of 00 01 02 repeated, whose base64 "AAEC" shows a wrong bit order.
static std::string repeat(const std::string &text, size_t times) {
  std::string out;
  for (size_t i = 0; i < times; i++) {
    out += text;
  }
  return out;
}
static const std::string SIGNATURE = repeat("AAEC", 128);

// What the backend publishes, with field overrides.
static std::string manifest(const std::string &version = "\"1.2.0\"", const std::string &sha256 = SHA256,
                            const std::string &size = "1048576", const std::string &signature = SIGNATURE,
                            const std::string &url = "https://meteo.taram.ca/api/firmware/esp32/1.2.0.bin") {
  return "{\"version\":" + version + ",\"sha256\":\"" + sha256 + "\",\"size\":" + size + ",\"url\":\"" + url +
         "\",\"signature\":\"" + signature + "\"}";
}

void test_parse_manifest() {
  std::string json = manifest();
  FirmwareManifest m;

  TEST_ASSERT_TRUE(parseManifest(json.c_str(), json.size(), m));
  TEST_ASSERT_EQUAL_STRING("1.2.0", m.version);
  TEST_ASSERT_EQUAL_STRING("https://meteo.taram.ca/api/firmware/esp32/1.2.0.bin", m.url);
  TEST_ASSERT_EQUAL_UINT32(1048576, m.size);
  const uint8_t sha256[] = {0x01, 0x23, 0x45, 0x67, 0x89, 0xab, 0xcd, 0xef};
  for (int i = 0; i < 32; i += 8) {
    TEST_ASSERT_EQUAL_UINT8_ARRAY(sha256, m.sha256 + i, 8);
  }
  const uint8_t signature[] = {0x00, 0x01, 0x02};
  for (int i = 0; i < 384; i += 3) {
    TEST_ASSERT_EQUAL_UINT8_ARRAY(signature, m.signature + i, 3);
  }
}

void test_parse_manifest_of_the_largest_message() {
  // Version and board at their longest, padded with spaces to MAX_MESSAGE_BYTES.
  std::string version(64, 'v');
  std::string url = "https://meteo.taram.ca/api/firmware/" + std::string(64, 'b') + "/" + version + ".bin";
  std::string json = manifest("\"" + version + "\"", SHA256, "1966080", SIGNATURE, url);
  json.insert(json.size() - 1, std::string(FirmwareManifest::MAX_MESSAGE_BYTES - json.size(), ' '));
  FirmwareManifest m;

  TEST_ASSERT_EQUAL(FirmwareManifest::MAX_MESSAGE_BYTES, json.size());
  TEST_ASSERT_TRUE(parseManifest(json.c_str(), json.size(), m));
  TEST_ASSERT_EQUAL_STRING(url.c_str(), m.url);
}

void test_signed_text_is_board_version_size_and_sha256() {
  std::string json = manifest();
  FirmwareManifest m;
  TEST_ASSERT_TRUE(parseManifest(json.c_str(), json.size(), m));
  char text[200];

  TEST_ASSERT_TRUE(signedText("esp32s3", m, text, sizeof(text)));
  TEST_ASSERT_EQUAL_STRING((std::string("esp32s3 1.2.0 1048576 ") + SHA256).c_str(), text);
  TEST_ASSERT_FALSE(signedText("esp32s3", m, text, 80)); // Doesn't fit
}

void test_parse_manifest_rejects_malformed() {
  const std::string bad[] = {
      "not json",
      manifest("\"\""),                                                                // empty version
      manifest("\"" + std::string(65, 'v') + "\""),                                    // version too long
      manifest("\"1.2.0\"", std::string(63, 'a')),                                     // short sha256
      manifest("\"1.2.0\"", std::string(64, 'A')),                                     // uppercase hex
      manifest("\"1.2.0\"", std::string(64, 'g')),                                     // not hex
      manifest("\"1.2.0\"", SHA256, "0"),                                              // no size
      manifest("\"1.2.0\"", SHA256, "1048576", ""),                                    // no signature
      manifest("\"1.2.0\"", SHA256, "1048576", SIGNATURE.substr(4)),                   // short signature
      manifest("\"1.2.0\"", SHA256, "1048576", SIGNATURE.substr(4) + "AA=="),          // padded
      manifest("\"1.2.0\"", SHA256, "1048576", SIGNATURE.substr(4) + "AA*C"),          // not base64
      "{\"version\":\"1.2.0\",\"sha256\":\"" + std::string(SHA256) + "\",\"size\":1}", // no url
  };
  for (const std::string &json : bad) {
    FirmwareManifest m;
    TEST_ASSERT_FALSE_MESSAGE(parseManifest(json.c_str(), json.size(), m), json.c_str());
  }
}

void test_updates_are_enabled_for_releases_with_auto_update_on() {
  TEST_ASSERT_TRUE(updatesEnabled("1.2.0", true));
  TEST_ASSERT_FALSE(updatesEnabled("1.2.0", false)); // owner turned it off
  TEST_ASSERT_FALSE(updatesEnabled("dev", true));    // local build
}

void test_should_update_to_another_version() {
  TEST_ASSERT_TRUE(shouldUpdate("1.2.0", "1.3.0", ""));
  // Older too: publishing it rolls the fleet back.
  TEST_ASSERT_TRUE(shouldUpdate("1.2.0", "1.1.0", ""));
}

void test_should_not_update() {
  TEST_ASSERT_FALSE(shouldUpdate("1.2.0", "1.2.0", ""));      // running it
  TEST_ASSERT_FALSE(shouldUpdate("1.2.0", "1.3.0", "1.3.0")); // failed here
  TEST_ASSERT_FALSE(shouldUpdate("1.2.0", "", ""));
}

void test_on_failure_sleeps_unless_pending() {
  TEST_ASSERT_EQUAL(OnFailure::Sleep, onFailure(false, 0, 300000));
  TEST_ASSERT_EQUAL(OnFailure::Sleep, onFailure(false, 900000, 300000));
}

void test_on_failure_retries_a_pending_image_until_the_deadline() {
  TEST_ASSERT_EQUAL(OnFailure::Retry, onFailure(true, 0, 300000));
  TEST_ASSERT_EQUAL(OnFailure::Retry, onFailure(true, 299999, 300000));
  TEST_ASSERT_EQUAL(OnFailure::Rollback, onFailure(true, 300000, 300000));
}

void test_begin_marks_a_rolled_back_version_bad() {
  OtaUpdater before(prefs);
  TEST_ASSERT_TRUE(before.begin("1.2.0"));
  TEST_ASSERT_TRUE(before.recordTry("1.3.0"));

  // The bootloader went back to 1.2.0.
  OtaUpdater after(prefs);
  TEST_ASSERT_TRUE(after.begin("1.2.0"));

  TEST_ASSERT_EQUAL_STRING("1.3.0", after.getBad());
  TEST_ASSERT_FALSE(prefs.isKey("tried"));
  // Still bad on later boots.
  OtaUpdater later(prefs);
  TEST_ASSERT_TRUE(later.begin("1.2.0"));
  TEST_ASSERT_EQUAL_STRING("1.3.0", later.getBad());
}

void test_begin_keeps_the_try_while_it_runs() {
  OtaUpdater before(prefs);
  TEST_ASSERT_TRUE(before.begin("1.2.0"));
  TEST_ASSERT_TRUE(before.recordTry("1.3.0"));

  // Booted into 1.3.0, pending until its first publish.
  OtaUpdater after(prefs);
  TEST_ASSERT_TRUE(after.begin("1.3.0"));

  TEST_ASSERT_EQUAL_STRING("", after.getBad());
  TEST_ASSERT_TRUE(prefs.isKey("tried"));
}

void test_begin_keeps_the_try_until_the_bad_version_is_stored() {
  OtaUpdater before(prefs);
  TEST_ASSERT_TRUE(before.begin("1.2.0"));
  TEST_ASSERT_TRUE(before.recordTry("1.3.0"));
  prefs.failWritesTo("bad");

  OtaUpdater after(prefs);
  TEST_ASSERT_TRUE(after.begin("1.2.0"));

  // Bad for this boot, and the try is left for the next boot to store it.
  TEST_ASSERT_EQUAL_STRING("1.3.0", after.getBad());
  TEST_ASSERT_TRUE(prefs.isKey("tried"));
  OtaUpdater later(prefs);
  TEST_ASSERT_TRUE(later.begin("1.2.0"));
  TEST_ASSERT_EQUAL_STRING("1.3.0", later.getBad());
}

void test_mark_bad_keeps_the_version_across_boots() {
  OtaUpdater ota(prefs);
  TEST_ASSERT_TRUE(ota.begin("1.2.0"));

  TEST_ASSERT_TRUE(ota.markBad("1.3.0"));

  TEST_ASSERT_EQUAL_STRING("1.3.0", ota.getBad());
  OtaUpdater later(prefs);
  TEST_ASSERT_TRUE(later.begin("1.2.0"));
  TEST_ASSERT_EQUAL_STRING("1.3.0", later.getBad());
}

void test_mark_bad_failure_keeps_it_bad_for_this_boot() {
  OtaUpdater ota(prefs);
  TEST_ASSERT_TRUE(ota.begin("1.2.0"));
  prefs.failWritesTo("bad");

  TEST_ASSERT_FALSE(ota.markBad("1.3.0"));
  TEST_ASSERT_EQUAL_STRING("1.3.0", ota.getBad());
}

void test_begin_on_a_new_board_has_nothing_bad() {
  OtaUpdater ota(prefs);

  TEST_ASSERT_TRUE(ota.begin("1.2.0"));
  TEST_ASSERT_EQUAL_STRING("", ota.getBad());
}

void test_record_try_failure_is_reported() {
  OtaUpdater ota(prefs);
  TEST_ASSERT_TRUE(ota.begin("1.2.0"));
  prefs.failWritesTo("tried");

  TEST_ASSERT_FALSE(ota.recordTry("1.3.0"));
  TEST_ASSERT_TRUE(strstr(ota.getLastError(), "installed version") != NULL);
}

int main(int argc, char **argv) {
  UNITY_BEGIN();
  RUN_TEST(test_parse_manifest);
  RUN_TEST(test_parse_manifest_rejects_malformed);
  RUN_TEST(test_parse_manifest_of_the_largest_message);
  RUN_TEST(test_signed_text_is_board_version_size_and_sha256);
  RUN_TEST(test_updates_are_enabled_for_releases_with_auto_update_on);
  RUN_TEST(test_should_update_to_another_version);
  RUN_TEST(test_should_not_update);
  RUN_TEST(test_on_failure_sleeps_unless_pending);
  RUN_TEST(test_on_failure_retries_a_pending_image_until_the_deadline);
  RUN_TEST(test_begin_marks_a_rolled_back_version_bad);
  RUN_TEST(test_begin_keeps_the_try_while_it_runs);
  RUN_TEST(test_begin_keeps_the_try_until_the_bad_version_is_stored);
  RUN_TEST(test_mark_bad_keeps_the_version_across_boots);
  RUN_TEST(test_mark_bad_failure_keeps_it_bad_for_this_boot);
  RUN_TEST(test_begin_on_a_new_board_has_nothing_bad);
  RUN_TEST(test_record_try_failure_is_reported);
  return UNITY_END();
}
