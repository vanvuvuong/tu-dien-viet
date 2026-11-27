plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.android")
}
val publicAssets = layout.buildDirectory.dir("generated/fdroidAssets")
val licenseAssets = layout.buildDirectory.dir("generated/licenseAssets")
val generateFdroidDictionary by tasks.registering(Exec::class) {
    inputs.file(rootProject.file("data/open/entries.jsonl"))
    inputs.file(rootProject.file("tools/importer/import_ocr.py"))
    outputs.dir(publicAssets)
    commandLine("python3", rootProject.file("tools/importer/import_ocr.py"), rootProject.file("data/open/entries.jsonl"),
        "--output", publicAssets.get().file("dictionary.sqlite").asFile,
        "--name", "Từ vựng mở: tra cứu và công nghệ", "--dataset-id", "open-vocabulary-v1", "--license", "CC0-1.0")
}
val generateLicenseAssets by tasks.registering(Copy::class) {
    from(rootProject.file("LICENSE")) { rename { "license.txt" } }
    from(rootProject.file("NOTICE")) { rename { "notice.txt" } }
    from(rootProject.file("LICENSES/Apache-2.0.txt")) { rename { "apache-license.txt" } }
    from(rootProject.file("LICENSES/CC0-1.0.txt")) { rename { "cc0-license.txt" } }
    into(licenseAssets)
}
android {
    namespace = "vn.offline.tudien"
    compileSdk = 36
    defaultConfig {
        applicationId = "vn.offline.tudien"
        minSdk = 23
        targetSdk = 36
        versionCode = 6
        versionName = "0.3.0"
        testInstrumentationRunner = "android.test.InstrumentationTestRunner"
    }
    flavorDimensions += "data"
    productFlavors {
        create("local") { dimension = "data" }
        create("admin") {
            dimension = "data"
            applicationIdSuffix = ".admin"
            testInstrumentationRunner = "vn.offline.tudien.AdminStoreInstrumentation"
        }
        create("fdroid") {
            dimension = "data"
            applicationId = providers.gradleProperty("fdroidApplicationId").orElse("vn.offline.tudien").get()
        }
    }
    sourceSets {
        getByName("main").assets.setSrcDirs(listOf("src/common/assets", licenseAssets))
        getByName("local").assets.srcDir("src/main/assets")
        getByName("admin").assets.srcDir(if (file("src/main/assets/dictionary.sqlite").exists()) "src/main/assets" else publicAssets)
        getByName("fdroid").assets.srcDir(publicAssets)
    }
    dependenciesInfo { includeInApk = false; includeInBundle = false }
    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
    signingConfigs.getByName("debug") { storeFile = rootProject.file(".tooling/debug.keystore") }
    buildTypes { release { isMinifyEnabled = false } }
}
tasks.named("preBuild") { dependsOn(generateFdroidDictionary, generateLicenseAssets) }
kotlin { compilerOptions { jvmTarget.set(org.jetbrains.kotlin.gradle.dsl.JvmTarget.JVM_17) } }
dependencies { testImplementation("junit:junit:4.13.2") }
