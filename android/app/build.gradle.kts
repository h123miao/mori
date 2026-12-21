plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.android")
    id("org.jetbrains.kotlin.plugin.compose")
}

android {
    namespace = "com.mori.app"
    compileSdk = 36

    defaultConfig {
        applicationId = "com.mori.app"
        minSdk = 26
        targetSdk = 35
        versionCode = 14
        versionName = "0.3.3-r12-final-test"
        val trial = providers.gradleProperty("welcomeTrial").orNull == "true"
        if (trial) applicationIdSuffix = ".welcome"
        manifestPlaceholders["moriLabel"] = if (trial) "MORI · 初见" else "MORI"
        testInstrumentationRunner = "androidx.test.runner.AndroidJUnitRunner"
        vectorDrawables { useSupportLibrary = true }
    }

    buildTypes {
        release {
            isMinifyEnabled = false
            proguardFiles(getDefaultProguardFile("proguard-android-optimize.txt"), "proguard-rules.pro")
        }
    }

    buildFeatures { compose = true; buildConfig = true }

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
    kotlinOptions { jvmTarget = "17" }

    packaging {
        resources { excludes += "/META-INF/{AL2.0,LGPL2.1}" }
    }
}

dependencies {
    implementation(platform("androidx.compose:compose-bom:2024.09.03"))
    implementation("androidx.activity:activity-compose:1.9.3")
    implementation("androidx.lifecycle:lifecycle-runtime-compose:2.8.6")
    implementation("androidx.health.connect:connect-client:1.1.0")
    implementation("androidx.compose.ui:ui")
    implementation("androidx.compose.ui:ui-tooling-preview")
    implementation("androidx.compose.material3:material3")
    implementation("androidx.compose.material:material-icons-extended")
    debugImplementation("androidx.compose.ui:ui-tooling")

    testImplementation("junit:junit:4.13.2")
    testImplementation("org.jetbrains.kotlinx:kotlinx-coroutines-core:1.8.1")
    // Android 单测里 org.json 只是桩实现，需要真实实现才能验证持久化与解析
    testImplementation("org.json:json:20240303")
}

// JVM 单测里 HttpURLConnection 对 PATCH 有限制，用反射兜底需要打开 java.net 包；
// Android 真机 OkHttp 原生支持 PATCH，无需此参数。
tasks.withType<Test>().configureEach {
    jvmArgs("--add-opens", "java.base/java.net=ALL-UNNAMED")
}

// Reuse only the reviewed public cast, without packaging preview JavaScript or private notes.
val residentAssets = layout.buildDirectory.dir("generated/moriResidents")
val exportResidents = tasks.register<Copy>("exportResidents") {
    from(rootProject.file("islandPreview/src/main/assets/cast.js"))
    into(residentAssets)
    rename { "resident_profiles.json" }
    filter { line: String -> line.removePrefix("const cast=").removeSuffix(";") }
}
android.sourceSets.getByName("main").assets.srcDir(residentAssets)
tasks.named("preBuild").configure { dependsOn(exportResidents) }
