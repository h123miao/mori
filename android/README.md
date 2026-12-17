# MORI Android 前端源码 · 0.2.4-r9-test

- 应用标识为 `com.mori.app`，版本为 `0.2.4-r9-test`，构建号为 `6`。
- 在 Android Studio 打开包含 `settings.gradle.kts` 的目录。Windows 上使用英文路径构建。

## 环境

| 项 | 版本 |
|---|---|
| JDK | 17 |
| Gradle | 8.11.1，由 Wrapper 下载 |
| Android Gradle Plugin | 8.10.1 |
| Kotlin | 2.0.21（含 Compose 插件） |
| Android SDK | platform `android-36`、build-tools `35.0.0`、platform-tools |
| 工程 | compileSdk 36 / minSdk 26 / targetSdk 35 |
| Health Connect | AndroidX 1.1.0 |
| Compose BOM | 2024.09.03 |

无 version catalog；无第三方本地 `.aar` / `.so`；唯一本地 jar 是 `gradle/wrapper/gradle-wrapper.jar`（必须保留）。

## 构建

1. 复制 `local.properties.example` 为 `local.properties`，把 `sdk.dir` 改成你的 SDK 路径；
   **也可不建该文件**，改为设置环境变量 `ANDROID_HOME`（或 `ANDROID_SDK_ROOT`）。
2. 设置 `JAVA_HOME` 指向 JDK 17。
3. 在工程根目录执行：

   ```bat
   gradlew.bat assembleDebug
   gradlew.bat testDebugUnitTest
   ```

4. APK 输出：`app\build\outputs\apk\debug\app-debug.apk`

> `gradle/wrapper/gradle-wrapper.properties` 的 `distributionUrl` 指向腾讯云镜像（国内加速）。
> 官方下载地址为 `https\://services.gradle.org/distributions/gradle-8.11.1-bin.zip`。

## 连接业务服务 8000

- 默认地址 `http://10.0.2.2:8000`（`SessionStore.DEFAULT_API_BASE`），仅 **debug** 明文 HTTP，由
  `app/src/main/res/xml/network_security_config.xml` 限定。
- 应用内通过「我的 → 数据源 → 真实服务」设置业务服务地址。USB 调试执行
  `adb -s <设备编号> reverse tcp:8000 tcp:8000`，在 App 中输入 `http://127.0.0.1:8000`。
- 无服务时可使用 App 自带的 Demo。运行 `scripts/stub_backend.py` 可单独测试部分 8000 接口。
- 单元测试用自建 TCP 桩，不依赖外部服务；`testImplementation("org.json:json:20240303")` 是为了
  让 JVM 单测有真实的 `org.json`（Android 自带的只是桩）。

## 需要补齐的配置 / 本地依赖

- `JAVA_HOME` = JDK 17
- `ANDROID_HOME` 或 `local.properties` 的 `sdk.dir`（二选一）
- 无真实签名文件：debug 用 Gradle 默认 debug keystore；release 未配置签名，需要你自己配置。
- `scripts/ui_probe.py` 从 SDK 环境变量或 PATH 查找 ADB，也可通过 `ADB` 指定可执行文件。可用 `SHOTS` 指定截图目录，默认输出到 `android/shots/`。

## 目录要点

- `app/src/main/java/com/mori/app/MainActivity.kt` — 单 Activity 入口、导航、返回键、数据源切换
- `data/` — `ApiRepository.kt`（真实 8000）、`DemoRepository.kt`（免后端）、`SessionStore.kt`、
  `AppContainer.kt`、`DemoPersistence.kt`、`Clock.kt`
- `ui/screens/` — 聊天（含餐照预览/补份量）、记忆与穿戴、旁观、报告、问卷、会话门；
  `ui/media/VoiceRecorder.kt` — 真实录音
- `app/src/test/java/com/mori/app/DemoRepositoryTest.kt` — Demo 仓库回归测试
- `scripts/` — 模拟器回归脚本与 8000 桩服务

## 边界

「我的」提供 Health Connect 当日步数授权和手动同步。设备需有可用的 Health Connect，且数据来源应用需向其写入步数。
生理私聊通过「本轮引用已同步步数」明确选择是否使用步数。联调记录位于工作区的「双栖MORI 联调准备」。
