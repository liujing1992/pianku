# 片库（去广告版）

原项目 `com.wbg.video`（片库 0.1.28）。经群主授权开源并移除广告。

## 这个仓库做什么

- 保存原版 APK（`base.apk`）
- 用 `patch.py` 自动移除广告（SDK 初始化、展示调用、Manifest 组件声明）
- GitHub Actions 每次 push 自动构建并发布去广告版到 Releases

## 去广告范围

| 项 | 处理 |
|---|---|
| 开屏/横幅广告（首页、详情、源广场） | 展示方法清空 |
| 搜索信息流广告 | 加载方法清空 |
| 激励视频（看广告免广告一天） | 入口 + 奖励回调清空 |
| 广告 SDK 初始化（OSETSDK） | 移除 |

广告 SDK 的代码和 so 保留在包里但永不启动——最稳的改法，不会破坏依赖关系。
（Manifest 组件声明保留：SDK 不初始化就不会启动，删组件反而会破坏 XML 结构导致回编译失败。）

## 本地构建

```bash
# 需要 Java + apktool + uber-apk-signer
java -jar apktool.jar d base.apk -f -o decoded
python patch.py decoded
java -jar apktool.jar b decoded -o unsigned.apk
java -jar uber-apk-signer.jar --apks unsigned.apk --out signed
```

## 自动构建

Push 到 `main` 分支后，GitHub Actions 自动构建并把 APK 发布到 Releases。

## 免责声明

本仓库仅做去广告和个人使用研究，原项目版权归原作者所有。请勿用于商业用途。
