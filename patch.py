# -*- coding: utf-8 -*-
"""
片库去广告补丁 —— 在 apktool 反编译后的 decoded 目录上执行
用法: python patch.py <decoded目录>

原则：只改 App 自己的广告调用点 + SDK 初始化 + Manifest 组件声明。
不动广告 SDK 内部代码，最稳。
"""
import os, re, sys

DEC = sys.argv[1] if len(sys.argv) > 1 else 'decoded'


def path(*parts):
    return os.path.join(DEC, *parts)


def clear_method(file, header, label):
    """把指定方法体清空成 return-void（保留方法签名）"""
    p = path(file) if isinstance(file, str) else path(*file)
    if not os.path.exists(p):
        print('  [skip] 文件不存在:', p)
        return False
    s = open(p, encoding='utf-8').read()
    marker = '.method '
    if header not in s:
        print('  [skip] 方法不存在:', header)
        return False
    a = s.index(header)
    b = s.index('.end method', a) + len('.end method')
    new = header + '\n    .locals 0\n    # [去广告] %s 已禁用\n    return-void\n.end method' % label
    open(p, 'w', encoding='utf-8').write(s[:a] + new + s[b:])
    print('  [OK]', os.path.basename(p), header.strip()[:50])
    return True


def clear_init():
    """MyApplication.i(): 保留进程名设置，删掉 OSETSDK 初始化"""
    p = path('smali_classes2/com/wbg/video/application/MyApplication.smali')
    s = open(p, encoding='utf-8').read()
    a = s.index('.method public final i()V')
    b = s.index('.end method', a)
    m = s[a:b]
    lines = m.split('\n')
    out = []
    skip = False
    for ln in lines:
        if 'Lcom/kc/openset/OSETSDK' in ln or 'Lcom/jiagu/sdk/OSETSDKProtected' in ln:
            skip = True
            continue
        if skip:
            if ln.strip().startswith('.line') or 'const-string' in ln or 'new-instance' in ln \
               or 'invoke-direct' in ln or 'invoke-virtual' in ln or 'move-result-object' in ln:
                continue
            skip = False
        out.append(ln)
    newm = '\n'.join(out)
    # 在 return 前插注释
    newm = newm.replace('    return-void', '    # [去广告] OSETSDK 初始化已移除\n    return-void')
    open(p, 'w', encoding='utf-8').write(s[:a] + newm + s[b:])
    print('  [OK] MyApplication.i() SDK 初始化已移除')


def restore_ondestroy():
    """MainActivity.onDestroy(): 只删广告缓存清理，保留业务逻辑"""
    p = path('smali_classes3/com/wbg/video/ui/activity/MainActivity.smali')
    s = open(p, encoding='utf-8').read()
    a = s.index('.method public onDestroy()V')
    b = s.index('.end method', a)
    m = s[a:b]
    # 删掉从 .line 37 到 .line 44 之间的广告残留
    if 'BaseRewardVideoCache' in m:
        i = m.index('    .line 37')
        j = m.index('    .line 44')
        m = m[:i] + m[j:]
    open(p, 'w', encoding='utf-8').write(s[:a] + m + s[b:])
    print('  [OK] MainActivity.onDestroy() 广告清理已移除')


def clean_manifest():
    """删除 Manifest 里纯广告 SDK 的组件声明"""
    p = path('AndroidManifest.xml')
    lines = open(p, encoding='utf-8').read().split('\n')
    ad_pkgs = [
        'com.bytedance.sdk.openadsdk', 'com.bytedance.pangle',
        'com.bytedance.android.openliveplugin', 'com.alimm.tanx',
        'com.baidu.mobads', 'com.sigmob.windad', 'com.kwad.sdk',
        'com.kc.openset.sdk', 'com.kc.openset.activity', 'com.kc.openset.util',
        'com.kc.openset.webview', 'com.kc.openset.news',
        'com.kc.openset.TestContent', 'com.qq.e.comm',
    ]
    out = []
    removed = 0
    skipping = None  # 正在跳过的组件标签名
    for ln in lines:
        # 正在跳过某个组件的子标签直到结束标签
        if skipping:
            if '</%s>' % skipping in ln:
                skipping = None
            continue  # 删掉子标签（meta-data / intent-filter 等）
        m = re.search(r'<(activity|service|provider|receiver)\b', ln)
        if m and any(pkg in ln for pkg in ad_pkgs):
            tag = m.group(1)
            removed += 1
            # 自闭合标签直接删；否则进入跳过模式连子标签一起删
            if '/>' not in ln:
                skipping = tag
            continue
        out.append(ln)
    open(p, 'w', encoding='utf-8').write('\n'.join(out))
    print('  [OK] Manifest 删除 %d 个广告组件声明' % removed)


def main():
    print('=== 片库去广告补丁 ===')
    print('目录:', DEC)
    print('\n[1/4] 掐掉广告 SDK 初始化')
    clear_init()

    print('\n[2/4] 清空广告展示方法')
    targets = [
        (('smali_classes3/com/wbg/video/ui/fragment/HomeFragment.smali',
          '.method public final N()V'), '横幅广告'),
        (('smali_classes3/com/wbg/video/ui/activity/video/VideoDetailNewActivity.smali',
          '.method public final W0()V'), '横幅广告'),
        (('smali_classes3/com/wbg/video/ui/fragment/SourceSquareFragment.smali',
          '.method public final o()V'), '横幅广告'),
        (('smali_classes3/com/wbg/video/ui/activity/search/SearchVideoActivity.smali',
          '.method public final L()V'), '信息流广告'),
        (('smali_classes3/com/wbg/video/ui/fragment/MyFragment.smali',
          '.method public final C()V'), '激励视频'),
        (('smali_classes3/com/wbg/video/ui/activity/MainActivity.smali',
          '.method public final q()V'), '激励视频预加载'),
        (('smali_classes3/com/wbg/video/ui/fragment/MyFragment$showRewardVideo$1.smali',
          '.method public onReward(Ljava/lang/String;I)V'), '激励视频奖励'),
    ]
    for (f, header), label in targets:
        clear_method(f, header, label)

    print('\n[3/4] 修复 onDestroy 误删风险')
    restore_ondestroy()

    print('\n[4/4] 清理 Manifest 广告组件')
    # 已禁用：按行删除组件会留下孤儿子标签（meta-data/intent-filter），
    # 破坏 XML 结构导致 aapt2 回编译失败。
    # SDK 初始化已掐 + 调用点已空，组件留着也不会启动，跳过这步最稳。
    # clean_manifest()

    print('\n=== 补丁应用完成 ===')


if __name__ == '__main__':
    main()
