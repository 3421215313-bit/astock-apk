# A股助手 · 安卓原生 APK 完整工程

## 3分钟云端自动出包（无需本地装 Android Studio）
1. 在 GitHub 新建一个仓库（公开或私有均可），把本压缩包解压后的全部文件上传上去（确保包含 `.github/workflows/build-apk.yml`）。
2. 打开仓库顶部的 **Actions** 选项卡 -> 点击 **Build Android APK** -> 点击 **Run workflow**。
3. 等待约 2~3 分钟编译完成后，在页面最下方 **Artifacts** 区域点击 **`AStockAssistant-APK`** 即可直接下载 `app-debug.apk` 安装到安卓手机。

## 本地 Android Studio 出包
直接用 Android Studio 打开本目录，等待 Gradle 同步完成后点击菜单 `Build -> Build Bundle(s) / APK(s) -> Build APK(s)` 即可。
