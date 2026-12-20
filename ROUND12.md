# 双栖 MORI 第十二轮验收

2026-12-20 ｜ Android 0.3.1-r12-test（12） ｜ 软件联调版

**结论**　主应用可以开始界面走查和定向真机测试。小米实测、完整语音、16 人独立生活与长期模拟仍是待验项。自动化通过数不代表这些能力都已上线。

## 两个已推送窗口

- 1d5b551 提供独立预览和 16 位居民的 98 个公开经历节点。主应用构建时只取公开资料。保留首页、探索、日记、小家、我的五个底栏入口。探索只设居民手册、关系、时光。居民资料编辑目前按账号保存在本机，未同步给模型。原探索页面退出导航。
- 2b83a0d 提供可滑动的日记本、天气日历、贴纸、信纸编辑和只读岛民日记。保留新版流程，生理本另可查饮食记录。个人日记和岛民视角分开。
- 小家保留地图、门牌、场景气泡、对白和原有足迹。新增相遇对照在「全岛足迹」下方的「相遇的地方」。居民的人生书链接打开探索中的对应档案。未新增独立底栏。
- 模拟器上冷启动后，按泡泡水湾定位牙牙，打开档案编辑，切换关系视角，核对牙牙和橘跳 09:00 的对话，再由足迹回放到晴芽原野。时光页切换周期，7 天上限为 224 场。横滑手账架可进生理日历。

## 五份交接包与补做项

| 范围 | 本轮检查结果 | 仍需验证或改进 |
| --- | --- | --- |
| Health | 接入 Android Health Connect，按小米来源筛选，支持当天及近七日手动读取。模拟器完成 8 类权限授权，空库未伪造读数。合成步数、睡眠、心率、血氧、静息心率、运动、距离和活动热量验证去重、报告与撤销。 | 未接实体手环。授权不意味着小米运动健康已写入全部指标。需按实际手机、地区、版本逐项对账，未验证后台同步。 |
| LifeIsland | 合入人生书、记忆与小岛相关服务及测试。新版手册读取公开节点。 | 生平生成有模板重复，未验真实长篇质量。完整 16 人原稿未打包，新版独立记忆与聊天仍需接线。 |
| Hotspots | 合入热榜及抓取，首页可查看。一次独立联网抽查八个来源，微博返回 12 条，其余七个没有可用结果。 | 需记录来源最新时间、失败和重试，不能据一次结果判定长期可用。 |
| Encounter、SpeechBubbles | 合入相遇和场景气泡，模拟器验证足迹回看。 | 现有双搭子按北京时间每天排 9 场。关系对照基于可见事件，时光只计算上限。16 人每天最多 32 场及 7、30、365 天独立推演尚未验收。 |
| 补做语音 | 接入录音、草稿确认、系统朗读及播放控制。合成普通话经 Vosk 实际转写，尾句有误。更正后确认发送，DeepSeek 回复和日记均返回 live。修正同一消息包含告别时丢失正文的问题。 | 未在手机上验证麦克风、权限中断、扬声器和双音色。 |
| 补做餐照和教练 | 接入相册与拍照、候选菜名、份量校正、估算确认、饮食记录、饮水及任务。8 张公开样图调用本地分类，8 次返回候选，另测一次营养估算。 | 未做准确率或称重验证，不以估算代替实测。相机实拍、复杂菜品、跨日目标提醒待测。 |

## 复核记录

- services/api 下运行 python -m pytest -q，147 项通过。services/companion 下同命令，56 项通过。两套各有一项警告。
- android 下运行 gradlew.bat --offline :app:assembleDebug :app:testDebugUnitTest。构建完成，四个测试套件合计 33 项通过。三端共 236 项。另行执行 node android/islandPreview/check.js 校验公开资料及预览。
- APK 通过 apksigner verify，v2 签名有效。安装到测试模拟器后确认 versionCode 12。以上未覆盖正式发版或实体设备兼容性。
- 语音联调原句为“你好，今天我去操场跑步了。我累了，拜拜。”，转写尾句为“国内了白白”。测试先人工纠正，再确认。图片样本来自 [Food-101](https://huggingface.co/datasets/ethz/food101)，分类结果为英文候选。

## 开发机复现

使用 Python 3.12 安装 services/api/requirements.txt、services/companion/requirements.txt 和 services/companion/requirements-voice.txt，另装 onnxruntime、pillow 和 numpy。设置以下环境变量后运行 python services/start_round11.py，沿用旧脚本名。两个服务的 /healthz 应均返回 200。

- MORI_VOSK_MODEL_PATH 指向解压后的 [Vosk 普通话小模型](https://alphacephei.com/vosk/models/vosk-model-small-cn-0.22.zip) 目录。
- MORI_FOOD_MODEL_PATH 指向放有 [Swin Food101 ONNX](https://huggingface.co/onnx-community/swin-finetuned-food101-ONNX) 的 onnx/model_quantized.onnx、config.json 和 preprocessor_config.json 的同一目录，文件平铺。
- DEEPSEEK_API_KEY 仅在本机服务环境配置。禁止将原稿、真实记录、数据库和密钥加入补丁。默认端口和本机转发详见 README。旧服务占用端口时可另设 MORI_PORT、MORI_MODEL_PORT 并同步调整转发。

## 下一轮验收留档

| 设备与版本 | 小米源实测 | 麦克风和播放 | 实拍餐照 | 16 人日记同源核验 |
| --- | --- | --- | --- | --- |
|  |  |  |  |  |
