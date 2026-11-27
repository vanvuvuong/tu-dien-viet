#!/usr/bin/env python3
"""Install the Android build tools locally (Linux x86-64, Python 3.11+)."""
import hashlib
import os
from pathlib import Path
import subprocess
import tarfile

ROOT = Path(__file__).resolve().parents[1]
TOOLS = ROOT / ".tooling"
CACHE = ROOT / ".cache"
GRADLE_VERSION = "8.13"
GRADLE_SHA = "20f1b1176237254a6fc204d8434196fa11a4cfb387567519c61556e8710aed78"
JDK_URL = "https://github.com/adoptium/temurin17-binaries/releases/download/jdk-17.0.21.1%2B2/OpenJDK17U-jdk_x64_linux_hotspot_17.0.21.1_2.tar.gz"
JDK_SHA = "0b0ac5eab6db6abaec68c9913bcddb31321e5da411c45073d520d9c125e6f7b4"
SDK_URL = "https://dl.google.com/android/repository/commandlinetools-linux-13114758_latest.zip"


def download(url, name, sha=None):
    target = CACHE / name
    if not target.exists():
        print(f"Downloading {name}…", flush=True)
        subprocess.run(["curl", "--fail", "--location", "--retry", "3", "--silent",
                        "--show-error", url, "--output", str(target) + ".part"], check=True)
        Path(str(target) + ".part").replace(target)
    if sha:
        with target.open("rb") as stream:
            actual = hashlib.file_digest(stream, "sha256").hexdigest()
        if actual != sha:
            raise RuntimeError(f"Checksum mismatch: {target}")
    return target


def environment():
    env = os.environ.copy()
    env.update(JAVA_HOME=str(TOOLS / "jdk"), ANDROID_HOME=str(TOOLS / "android-sdk"),
               ANDROID_SDK_ROOT=str(TOOLS / "android-sdk"),
               ANDROID_USER_HOME=str(CACHE / "android"),
               GRADLE_USER_HOME=str(CACHE / "gradle"))
    env["PATH"] = str(TOOLS / "jdk/bin") + os.pathsep + env.get("PATH", "")
    return env


def main():
    TOOLS.mkdir(exist_ok=True)
    CACHE.mkdir(exist_ok=True)
    jdk = TOOLS / "jdk"
    if not (jdk / "bin/java").exists():
        archive = download(JDK_URL, "jdk17.tar.gz", JDK_SHA)
        unpack = TOOLS / "jdk-unpack"
        unpack.mkdir(exist_ok=True)
        with tarfile.open(archive) as bundle:
            bundle.extractall(unpack, filter="data")
        next(unpack.iterdir()).rename(jdk)
        unpack.rmdir()
    gradle = TOOLS / f"gradle-{GRADLE_VERSION}"
    if not (gradle / "bin/gradle").exists():
        archive = download(f"https://services.gradle.org/distributions/gradle-{GRADLE_VERSION}-bin.zip",
                           "gradle.zip", GRADLE_SHA)
        subprocess.run(["unzip", "-q", str(archive), "-d", str(TOOLS)], check=True)
    sdk = TOOLS / "android-sdk"
    manager = sdk / "cmdline-tools/latest/bin/sdkmanager"
    if not manager.exists():
        archive = download(SDK_URL, "android-commandline.zip")
        unpack = TOOLS / "sdk-unpack"
        subprocess.run(["unzip", "-q", str(archive), "-d", str(unpack)], check=True)
        (sdk / "cmdline-tools").mkdir(parents=True, exist_ok=True)
        (unpack / "cmdline-tools").rename(sdk / "cmdline-tools/latest")
        unpack.rmdir()
    env = environment()
    (CACHE / "android").mkdir(exist_ok=True)
    if not all((sdk / part).exists() for part in
               ["platforms/android-36/android.jar", "build-tools/35.0.0/aapt2", "platform-tools/adb"]):
        print("Installing Android SDK packages…", flush=True)
        subprocess.run([str(manager), f"--sdk_root={sdk}", "platforms;android-36",
                        "build-tools;35.0.0", "platform-tools"],
                       env=env, input="y\n" * 100, text=True, check=True)
    (ROOT / "local.properties").write_text(f"sdk.dir={sdk}\n", encoding="utf-8")
    if not (TOOLS / "debug.keystore").exists():
        subprocess.run([str(jdk / "bin/keytool"), "-genkeypair", "-keystore", str(TOOLS / "debug.keystore"),
                        "-alias", "androiddebugkey", "-keyalg", "RSA", "-keysize", "2048", "-validity", "10000",
                        "-storepass", "android", "-keypass", "android", "-dname", "CN=Android Debug,O=Android,C=US"],
                       check=True)
    if not (ROOT / "gradlew").exists():
        subprocess.run([str(gradle / "bin/gradle"), "wrapper", "--gradle-version", GRADLE_VERSION,
                        "--distribution-type", "bin", "--gradle-distribution-sha256-sum", GRADLE_SHA],
                       cwd=ROOT, env=env, check=True)
    print("Ready. Run: bash tools/build.sh", flush=True)


if __name__ == "__main__":
    main()
