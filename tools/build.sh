#!/usr/bin/env bash
set -euo pipefail
ROOT="$(dirname "$(dirname "$(realpath "$0")")")"
export JAVA_HOME="$ROOT/.tooling/jdk"
export ANDROID_HOME="$ROOT/.tooling/android-sdk"
export ANDROID_SDK_ROOT="$ANDROID_HOME"
export ANDROID_USER_HOME="$ROOT/.cache/android"
export GRADLE_USER_HOME="$ROOT/.cache/gradle"
export PATH="$JAVA_HOME/bin:$ANDROID_HOME/platform-tools:$PATH"
if [[ ! -x "$JAVA_HOME/bin/java" || ! -f "$ROOT/gradlew" || ! -f "$ROOT/.tooling/debug.keystore" ]]; then
    python3 "$ROOT/tools/bootstrap.py"
fi
if [[ "${1:-}" == "--admin" ]]; then
    shift
    set -- :app:testAdminDebugUnitTest :app:lintAdminDebug :app:assembleAdminDebug "$@"
elif [[ "${1:-}" == "--fdroid" ]]; then
    shift
    set -- :app:testFdroidDebugUnitTest :app:lintFdroidRelease :app:assembleFdroidRelease "$@"
elif [[ "$#" -eq 0 ]]; then
    if [[ -f "$ROOT/app/src/main/assets/dictionary.sqlite" ]]; then
        set -- :app:testLocalDebugUnitTest :app:lintLocalDebug :app:assembleLocalDebug
    else
        set -- :app:testFdroidDebugUnitTest :app:lintFdroidDebug :app:assembleFdroidDebug
    fi
fi
bash "$ROOT/gradlew" --project-dir "$ROOT" "$@"
