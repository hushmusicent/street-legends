#!/usr/bin/env python3
"""Fix Bonus native billing module build.gradle for AGP 9.

The Emergent build (Gradle 9.4.1 / AGP 9) failed in RUN_GRADLEW.
AGP 9 removed the old DSL forms this module used:
  - minSdkVersion 24        -> minSdk = 24
  - lintOptions { ... }     -> lint { ... }
This rewrites frontend/modules/bonus-billing/android/build.gradle to
the AGP 9 form (plugins block, namespace, minSdk, lint, billing-ktx
8.3.0 dependency unchanged). Nothing else is touched: Kotlin module,
BonusBundles.tsx, God Potions, backend all unchanged.

Run in the Street Legends Emergent terminal at /app:
  cd /app && curl -sL "https://raw.githubusercontent.com/hushmusicent/street-legends/main/patch-bonus-native-gradle-v2.py" -o patch-bonus-native-gradle-v2.py && python3 patch-bonus-native-gradle-v2.py
Marker: BONUS_NATIVE_GRADLE_V2_OK
"""
import os
import sys

PACKAGE = "com.emergent.streetempiretest.xfvyzd"
APP_JSON = os.path.join("frontend", "app.json")
TARGET = os.path.join(
    "frontend", "modules", "bonus-billing", "android", "build.gradle"
)

FIXED = """// Native Play Billing for Bonus bundles only. God Potions stay on
// react-native-iap, so this pins the last 8.x Billing Library (8.3.0):
// current, supported until Aug 2027, compileSdk 34+ / minSdk 23, and it
// does not force a PBL 9 upgrade underneath react-native-iap. The APIs
// used here (queryProductDetailsAsync, launchBillingFlow, consumeAsync,
// enableAutoServiceReconnection) are the same in 8.x and 9.x.
//
// AGP 9 DSL: plugins block, minSdk, lint. The pre-AGP-9 forms of
// those blocks were removed in AGP 9 and fail the build at
// configuration time.
plugins {
  id 'com.android.library'
  id 'expo-module-gradle-plugin'
}

group = 'expo.modules.bonusbilling'
version = '1.0.0'

android {
  namespace = "expo.modules.bonusbilling"
  defaultConfig {
    minSdk = 24
  }
  lint {
    abortOnError = false
  }
}

dependencies {
  implementation 'com.android.billingclient:billing-ktx:8.3.0'
}
"""


def main():
    # Identity check: wrong project writes nothing.
    try:
        with open(APP_JSON, "r", encoding="utf-8") as f:
            app_json = f.read()
    except OSError:
        app_json = ""
    if PACKAGE not in app_json:
        print("BONUS_NATIVE_GRADLE_V2_WRONG_PROJECT")
        print("frontend/app.json does not contain " + PACKAGE + "; nothing written.")
        return 1

    old = ""
    if os.path.exists(TARGET):
        with open(TARGET, "r", encoding="utf-8") as f:
            old = f.read()
    print("old lintOptions count:", old.count("lintOptions"))
    print("old minSdkVersion count:", old.count("minSdkVersion"))
    print("old billing-ktx count:", old.count("billing-ktx"))

    os.makedirs(os.path.dirname(TARGET), exist_ok=True)
    with open(TARGET, "w", encoding="utf-8") as f:
        f.write(FIXED)

    with open(TARGET, "r", encoding="utf-8") as f:
        new = f.read()
    checks = {
        "no lintOptions": "lintOptions" not in new,
        "no minSdkVersion": "minSdkVersion" not in new,
        "minSdk = 24 present": "minSdk = 24" in new,
        "lint block present": "lint {" in new,
        "billing-ktx 8.3.0 present": "com.android.billingclient:billing-ktx:8.3.0" in new,
        "expo-module-gradle-plugin present": "expo-module-gradle-plugin" in new,
        "namespace present": 'namespace = "expo.modules.bonusbilling"' in new,
    }
    for name, ok in checks.items():
        print(("OK: " if ok else "FAIL: ") + name)
    if all(checks.values()):
        print("BONUS_NATIVE_GRADLE_V2_OK")
        return 0
    print("BONUS_NATIVE_GRADLE_V2_INCOMPLETE")
    return 1


if __name__ == "__main__":
    sys.exit(main())
