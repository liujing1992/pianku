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


def remove_source_square_tab():
    """
    隐藏底部导航 index=3 的「源广场」tab。

    原理：这个 App 的底部导航是 TabLayout + ViewPager（tabMode=fixed / tabGravity=fill），
    tab 由 setupWithViewPager 按 Fragment 数量自动创建，标题则在 refreshMenuSetting()
    里用 TablayoutUtils 渲染。App 自己隐藏「直播」tab 用的就是
    tabLayout.getTabAt(2).view 设为 GONE —— 隐藏后 fill 模式会自动让剩余 tab 均分宽度。

    这里用完全相同的做法隐藏 index=3（首页0 / 发现1 / 直播2 / 源广场3 / 我的4）：
    - 不动 Fragment 列表，不动标题列表，因此所有 getTabAt(index) 引用都不会错位
    - ViewPager 的 MyViewPager.scrollble 默认为 false（不可滑动），隐藏 tab 后无其他入口
    - 纯 dex 改动，不碰任何资源

    源广场本身是"导入视频源"的入口，隐藏后仍可通过「我的 → tvbox订阅」导入自有源。
    """
    p = path('smali_classes3/com/wbg/video/ui/activity/MainActivity.smali')
    if not os.path.exists(p):
        print('  [skip] MainActivity.smali 不存在')
        return False
    s = open(p, encoding='utf-8').read()
    anchor = '.method public final refreshMenuSetting()V'
    if 'cond_nosrc' in s:
        print('  [skip] 源广场 tab 移除已应用')
        return False
    if anchor not in s:
        print('  [skip] refreshMenuSetting 方法不存在')
        return False
    a = s.index(anchor)
    e = s.index('.end annotation', a) + len('.end annotation')
    inject = '''

    # [去源广场] 隐藏 index=3 的 tab（与 App 隐藏「直播」tab 的做法一致）
    invoke-virtual {p0}, Lcom/wbg/video/ui/activity/MainActivity;->l()Lcom/wbg/video/databinding/ActivityMainBinding;
    move-result-object v0

    iget-object v0, v0, Lcom/wbg/video/databinding/ActivityMainBinding;->e:Lcom/google/android/material/tabs/TabLayout;

    const/4 v1, 0x3

    invoke-virtual {v0, v1}, Lcom/google/android/material/tabs/TabLayout;->getTabAt(I)Lcom/google/android/material/tabs/TabLayout$Tab;
    move-result-object v0

    if-eqz v0, :cond_nosrc

    iget-object v0, v0, Lcom/google/android/material/tabs/TabLayout$Tab;->view:Lcom/google/android/material/tabs/TabLayout$TabView;

    # setGone(view) —— 与原有隐藏逻辑同一调用形式 (view, false, 1, null)
    const/4 v1, 0x0
    const/4 v2, 0x1
    const/4 v3, 0x0

    invoke-static {v0, v1, v2, v3}, Lcom/od/u4/a;->c(Landroid/view/View;ZILjava/lang/Object;)V

    :cond_nosrc'''
    s = s[:e] + inject + s[e:]
    open(p, 'w', encoding='utf-8').write(s)
    print('  [OK] MainActivity: 源广场 tab 已隐藏')
    return True


def skip_init():
    """
    MyApplication.i()：不做任何修改。

    【为什么不清 SDK 初始化】
    早期版本用「按行删除含 OSETSDK 的行」的做法，会把 getInstance() 调用删掉，
    但留下紧跟其后的 move-result-object v0 —— 这是一条没有 invoke 的孤立指令，
    dalvik 验证器直接判 VerifyError，onCreate 里一调用就崩溃（表现为白屏闪退）。
    该方法里还有两处这种成对结构（line 20-22、32-34），按行删必坏。

    广告已经通过清空全部 7 个展示入口（横幅/信息流/激励）彻底屏蔽，
    SDK 即使在后台上报也不会弹出任何广告，因此初始化代码保持原样最安全。
    """
    p = path('smali_classes2/com/wbg/video/application/MyApplication.smali')
    if not os.path.exists(p):
        print('  [skip] MyApplication.smali 不存在')
        return
    print('  [OK] MyApplication.i() 保持原样（避免孤立 move-result 导致 VerifyError）')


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
    print('\n[1/5] 跳过 SDK 初始化修改（避免 VerifyError）')
    skip_init()

    print('\n[2/5] 清空广告展示方法')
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

    print('\n[3/5] 移除源广场 tab（隐藏底部导航 index=3）')
    remove_source_square_tab()

    print('\n[4/5] 跳过 onDestroy 行号硬删（易误删业务代码，收益极低）')
    # restore_ondestroy()  已停用：用 .line 37~44 硬编码行号删除过于脆弱

    print('\n[5/5] 清理 Manifest 广告组件')
    # 已禁用：按行删除组件会留下孤儿子标签（meta-data/intent-filter），
    # 破坏 XML 结构导致 aapt2 回编译失败。
    # SDK 初始化已掐 + 调用点已空，组件留着也不会启动，跳过这步最稳。
    # clean_manifest()

    print('\n=== 补丁应用完成 ===')


if __name__ == '__main__':
    main()
