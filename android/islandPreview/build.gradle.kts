plugins {
    id("com.android.application")
}
android {
    namespace = "com.mori.preview"
    compileSdk = 36
    defaultConfig {
        applicationId = "com.mori.preview.island12"
        minSdk = 26
        targetSdk = 34
        versionCode = 1
        versionName = "12.0-ui"
    }
}
android.sourceSets.getByName("main").assets.srcDir("../app/src/main/res/drawable-nodpi")
