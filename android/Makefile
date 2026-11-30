# make runs recipes with cmd on Windows, which can't run ./gradlew.
GRADLE := $(if $(filter Windows_NT,$(OS)),gradlew.bat,./gradlew) --quiet

# Downloads Gradle and the build plugins.
.PHONY: setup
setup:
	@$(GRADLE) help

.PHONY: check
check:
	@$(GRADLE) lintDebug

# Includes the model check against ../backend/openapi.json.
.PHONY: test
test:
	@$(GRADLE) testDebugUnitTest

.PHONY: install
install:
	@$(GRADLE) installDebug

.PHONY: uninstall
uninstall:
	@$(GRADLE) uninstallDebug

# Signed when the release* properties are set (see build.gradle.kts);
# CI does this when a merge into main changes android/.
.PHONY: release
release:
	@$(GRADLE) assembleRelease bundleRelease
	@echo "==> build/outputs/apk/release/tarameteo-release.apk"
	@echo "==> build/outputs/bundle/release/tarameteo-release.aab"

.PHONY: coverage
coverage: test

.DEFAULT_GOAL := test
