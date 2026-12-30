#!/usr/bin/env python3
"""Force Firebase init into Street Legends Android build.

Diag proof 2026-12-30: device_token_err/expo_token_err "Default
FirebaseApp is not initialized" despite frontend/google-services.json
present, package matching, app.json googleServicesFile set, and
expo-notifications plugin present. The Emergent/EAS prebuild is not
applying googleServicesFile, so this adds a local config plugin that
does the three native steps itself at prebuild:
  1. copy google-services.json -> android/app/google-services.json
  2. classpath com.google.gms:google-services in android/build.gradle
  3. apply plugin com.google.gms.google-services in android/app/build.gradle
Also mirrors google-services.json to /app and /app/frontend so any
project-root convention finds it. Backend unchanged, no Deploy.
Marker: PUSH_FIREBASE_INIT_OK
"""
import json
import shutil
import sys
from pathlib import Path

PACKAGE = "com.emergent.streetempiretest.xfvyzd"
warnings = []

PLUGIN_JS = r"""// withGoogleServices: force Firebase google-services into the Android
// build. Expo's built-in googleServicesFile handling did not apply in
// the Emergent/EAS prebuild (diag 2026-12-30: "Default FirebaseApp is
// not initialized"), so do the three native steps explicitly:
// copy google-services.json, add the Gradle classpath, apply the plugin.
const fs = require('fs');
const path = require('path');

let configPlugins;
try {
  configPlugins = require('expo/config-plugins');
} catch (e) {
  configPlugins = require('@expo/config-plugins');
}
const { withDangerousMod, withProjectBuildGradle, withAppBuildGradle } =
  configPlugins;

const CLASSPATH = "classpath 'com.google.gms:google-services:4.4.2'";
const APPLY_LINE = "apply plugin: 'com.google.gms.google-services'";

function addClasspath(contents) {
  if (contents.includes('com.google.gms:google-services')) return contents;
  const buildscriptIdx = contents.indexOf('buildscript');
  const searchFrom = buildscriptIdx >= 0 ? buildscriptIdx : 0;
  const depMatch = /dependencies\s*\{/.exec(contents.slice(searchFrom));
  if (!depMatch) {
    throw new Error(
      'withGoogleServices: no buildscript dependencies block found in android/build.gradle'
    );
  }
  const insertAt = searchFrom + depMatch.index + depMatch[0].length;
  return (
    contents.slice(0, insertAt) +
    '\n        ' + CLASSPATH + ' // Google Services plugin (withGoogleServices)' +
    contents.slice(insertAt)
  );
}

function applyGoogleServicesPlugin(contents) {
  if (contents.includes('com.google.gms.google-services')) return contents;
  const pluginsMatch = /^plugins\s*\{/m.exec(contents);
  if (pluginsMatch) {
    const insertAt = pluginsMatch.index + pluginsMatch[0].length;
    return (
      contents.slice(0, insertAt) +
      "\n    id 'com.google.gms.google-services'" +
      contents.slice(insertAt)
    );
  }
  const androidApp = /apply plugin:\s*['"]com\.android\.application['"].*\n/;
  const m = androidApp.exec(contents);
  if (m) {
    const insertAt = m.index + m[0].length;
    return contents.slice(0, insertAt) + APPLY_LINE + '\n' + contents.slice(insertAt);
  }
  return contents.replace(/\s*$/, '\n') + APPLY_LINE + '\n';
}

function findGoogleServices(projectRoot, platformProjectRoot) {
  const candidates = [
    path.join(projectRoot, 'google-services.json'),
    path.join(projectRoot, 'frontend', 'google-services.json'),
    path.join(projectRoot, '..', 'google-services.json'),
    path.join(platformProjectRoot, '..', 'google-services.json'),
    path.join(platformProjectRoot, '..', '..', 'google-services.json'),
    path.join(process.cwd(), 'google-services.json'),
    path.join(process.cwd(), 'frontend', 'google-services.json'),
    '/app/frontend/google-services.json',
    '/app/google-services.json',
  ];
  for (const candidate of candidates) {
    try {
      if (fs.existsSync(candidate)) return candidate;
    } catch (e) {}
  }
  return null;
}

function withGoogleServices(config) {
  config = withProjectBuildGradle(config, (cfg) => {
    cfg.modResults.contents = addClasspath(cfg.modResults.contents);
    return cfg;
  });
  config = withAppBuildGradle(config, (cfg) => {
    cfg.modResults.contents = applyGoogleServicesPlugin(cfg.modResults.contents);
    return cfg;
  });
  config = withDangerousMod(config, [
    'android',
    async (cfg) => {
      const projectRoot = cfg.modRequest.projectRoot;
      const platformProjectRoot = cfg.modRequest.platformProjectRoot;
      const src = findGoogleServices(projectRoot, platformProjectRoot);
      if (!src) {
        throw new Error(
          'withGoogleServices: google-services.json not found near projectRoot=' +
            projectRoot +
            ' platformProjectRoot=' +
            platformProjectRoot +
            ' cwd=' +
            process.cwd()
        );
      }
      const destDir = path.join(platformProjectRoot, 'app');
      fs.mkdirSync(destDir, { recursive: true });
      fs.copyFileSync(src, path.join(destDir, 'google-services.json'));
      console.log(
        'withGoogleServices: copied ' + src + ' -> android/app/google-services.json'
      );
      return cfg;
    },
  ]);
  return config;
}

module.exports = withGoogleServices;
module.exports._transforms = { addClasspath, applyGoogleServicesPlugin, findGoogleServices };
"""


def package_of_google_services(path):
    try:
        data = json.loads(path.read_text())
        for client in data.get("client", []):
            pkg = (
                client.get("client_info", {})
                .get("android_client_info", {})
                .get("package_name")
            )
            if pkg:
                return pkg
    except Exception:
        return None
    return None


def main():
    cwd = Path.cwd()
    # Patch is run from /app; tolerate being run from /app/frontend too.
    if (cwd / "frontend" / "app.json").exists():
        app_root, frontend = cwd, cwd / "frontend"
    elif (cwd / "app.json").exists():
        frontend, app_root = cwd, cwd.parent
    elif (Path("/app/frontend/app.json")).exists():
        app_root, frontend = Path("/app"), Path("/app/frontend")
    else:
        print("PUSH_FIREBASE_INIT_WRONG_PROJECT")
        print("frontend/app.json not found from", cwd)
        return 1

    app_json_path = frontend / "app.json"
    try:
        app_json = json.loads(app_json_path.read_text())
    except Exception as e:
        print("PUSH_FIREBASE_INIT_WRONG_PROJECT")
        print("app.json unreadable:", e)
        return 1
    expo = app_json.get("expo", {})
    package = expo.get("android", {}).get("package")
    if package != PACKAGE:
        print("PUSH_FIREBASE_INIT_WRONG_PROJECT")
        print("package is", package, "expected", PACKAGE)
        return 1

    # 1. Local config plugin.
    plugin_path = frontend / "plugins" / "withGoogleServices.js"
    plugin_path.parent.mkdir(parents=True, exist_ok=True)
    if plugin_path.exists() and plugin_path.read_text(errors="ignore") == PLUGIN_JS:
        print("SKIP plugins/withGoogleServices.js already current")
    else:
        plugin_path.write_text(PLUGIN_JS)
        print("OK plugins/withGoogleServices.js written")

    # 2. Mirror google-services.json to both roots.
    sources = [frontend / "google-services.json", app_root / "google-services.json"]
    source = next((p for p in sources if p.exists()), None)
    if source is None:
        warnings.append(
            "google-services.json MISSING in both %s and %s - re-run "
            "patch-google-services-v1.py BEFORE building" % (frontend, app_root)
        )
    else:
        pkg = package_of_google_services(source)
        if pkg != PACKAGE:
            warnings.append(
                "google-services.json package is %r, expected %r" % (pkg, PACKAGE)
            )
        else:
            print("OK google-services.json package matches")
        for dest in sources:
            if dest.resolve() == source.resolve() and dest.exists():
                print("SKIP", dest, "already present")
            else:
                shutil.copyfile(source, dest)
                print("OK copied google-services.json ->", dest)

    # 3. app.json wiring (structure-based, no dupes).
    android = expo.setdefault("android", {})
    if android.get("googleServicesFile") == "./google-services.json":
        print("SKIP app.json googleServicesFile already set")
    else:
        android["googleServicesFile"] = "./google-services.json"
        print("OK app.json googleServicesFile set")

    permissions = android.setdefault("permissions", [])
    if "android.permission.POST_NOTIFICATIONS" in permissions:
        print("SKIP app.json POST_NOTIFICATIONS present")
    else:
        permissions.append("android.permission.POST_NOTIFICATIONS")
        print("OK app.json POST_NOTIFICATIONS added")

    plugins = expo.setdefault("plugins", [])
    plugin_names = [p if isinstance(p, str) else (p[0] if p else "") for p in plugins]
    if "expo-notifications" in plugin_names:
        print("SKIP app.json expo-notifications plugin present")
    else:
        plugins.append("expo-notifications")
        print("OK app.json expo-notifications plugin added")
    if "./plugins/withGoogleServices.js" in plugin_names:
        print("SKIP app.json withGoogleServices plugin present")
    else:
        plugins.append("./plugins/withGoogleServices.js")
        print("OK app.json withGoogleServices plugin added")

    app_json_path.write_text(json.dumps(app_json, indent=2) + "\n")
    json.loads(app_json_path.read_text())
    print("OK app.json valid JSON")

    for w in warnings:
        print("WARNING:", w)
    print("PUSH_FIREBASE_INIT_OK")
    return 0


if __name__ == "__main__":
    sys.exit(main())
