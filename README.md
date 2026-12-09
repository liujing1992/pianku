# 片库（去广告版）

原项目 `com.wbg.video`（片库 0.1.28）。经群主授权开源并移除广告。

## 下载

**最新版**：[Releases · latest](https://github.com/liujing1992/pianku/releases/latest)

`noads-latest` 这个 Release 永远指向最新构建，每次更新会原地覆盖，不用翻历史版本。

安装前请先卸载手机上已有的片库（含官方版）——重签名与原版不同，不能覆盖安装。

## 这个仓库做什么

- 保存原版 APK（`base.apk`）
- 用 `patch.py` 移除广告展示入口
- 用 `swap_dex.py` **只替换 dex**，不重编资源
- `check_smali.py` 做静态体检，拦住「编译能过、真机必崩」的隐患
- GitHub Actions 每次 push 自动构建、体检、发布

## 去广告范围

| 项 | 处理 |
|---|---|
| 横幅广告（首页、详情、源广场） | 展示方法清空 |
| 搜索信息流广告 | 加载方法清空 |
| 激励视频（看广告免广告一天） | 入口 + 奖励回调清空 |
| 广告 SDK 初始化（OSETSDK） | **保持原样，不修改** |

广告 SDK 的代码和 so 保留在包里但没有任何展示入口，所以不会弹出广告。
初始化代码刻意不改——见下面「为什么不动 SDK 初始化」。

## 两个关键决策

### 1. 为什么只换 dex、不重编资源

原包的 `res/` 是 **AndResGuard 资源混淆**产物（`res/-1.png` 这类短名，共 3247 个）。
用 apktool 重编译会把资源全部重命名，并把 `resources.arsc` 从 2.24MB 重排到 2.35MB，
资源 ID 有错乱风险。

所以最终包以**原包为骨架**，只把编译好的 5 个 `classesN.dex` 换进去。
构建后核对过：文件条目零缺失、压缩方式零变化、19 个 `.so` 全部 STORED、
`AndroidManifest.xml` 与 `resources.arsc` **字节级完全一致**。

### 2. 为什么不动 SDK 初始化

`MyApplication.i()` 里的初始化代码**一行都不改**。

早期版本按行删除含 `OSETSDK` 的代码，把 `OSETSDK.getInstance()` 删了，
却留下紧跟其后的 `move-result-object`——一条没有来源的孤立指令。
Dalvik 验证器直接判 `VerifyError`：

```
Verifier rejected class com.wbg.video.application.MyApplication:
void ...i(): [0x4] invalid use of move-result-object as branch target at 0x12
```

`onCreate → i()` 一调用就崩，表现就是白屏闪退。
这类错误 aapt2 和 smali **编译时都不报错**，只有真机才会崩。

现在 `check_smali.py` 会在构建前扫描全部 smali，检查孤立 `move-result` 和悬空跳转，
有问题直接让 CI 失败。

## 本地构建

```bash
# 需要 Java 17 + apktool + uber-apk-signer
java -jar apktool.jar d base.apk -f -o decoded
python patch.py decoded
python check_smali.py decoded          # 体检，不通过就别往下走
java -jar apktool.jar b decoded -o compiled.apk
python swap_dex.py base.apk compiled.apk unsigned.apk
java -jar uber-apk-signer.jar --apks unsigned.apk --out signed
```

## 自动构建

Push 到 `main` 后 GitHub Actions 自动执行上面全部步骤，并把产物发布到 `noads-latest`。
手动触发：Actions → 构建片库去广告版 → Run workflow。

## 免责声明

本仓库仅做去广告和个人使用研究，原项目版权归原作者所有。请勿用于商业用途。
