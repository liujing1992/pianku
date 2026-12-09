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
    if '# [去广告]' in s[a:b]:
        print('  [skip] 已清空:', header.strip()[:50])
        return False
    new = header + '\n    .locals 0\n    # [去广告] %s 已禁用\n    return-void\n.end method' % label
    open(p, 'w', encoding='utf-8').write(s[:a] + new + s[b:])
    print('  [OK]', os.path.basename(p), header.strip()[:50])
    return True


def remove_source_square_tab():
    """
    彻底关闭「源广场」功能：强制 App 内置开关 wbg.video.menu.bottom.square 读取为 false。

    【为什么上一版注入无效】
    上一版在 refreshMenuSetting() 开头自己写了一段 getTabAt(3) -> setGone。
    但这个方法紧接着就有原生逻辑读取同一个开关（默认 true），走 else 分支 setVisible，
    把刚隐藏的 tab 又显示回来了。自己写隐藏是白做，必须顺着原生开关走。

    【原生开关的两个消费者（互斥设计）】
      1. MainActivity.refreshMenuSetting(): getTabAt(3) 显隐底部 tab
      2. MyFragment.refreshMenuSetting():   显隐「我的」页 rlSourceSquare 入口
    底部 tab 显示时「我的」页入口隐藏，反之亦然。
    必须两处都强制 false，才能做到「底部 tab 没有 + 我的页入口也没有」。

    【为什么不改 SP 默认值】
    SharedPreferences 里存的是用户设置，装过原版的用户已有 true，改默认值无效。
    直接覆盖 getBoolean 的返回值，任何存量设置都绕不过去。

    【为什么不用删 Fragment 的做法】
    删掉 SourceSquareFragment 会让「我的」从 index 4 前移到 3，
    而 refreshMenuSetting 里存在 getTabAt(2)/(3)/(4) 的固定索引引用，
    错位后会把「我的」tab 误隐藏。保留 Fragment、只关开关，索引完全不动，零风险。

    【安全性】
    只插入一条 const/4 v0, 0x0，不改 .locals、不删指令、不新增方法引用，
    因此不可能产生 VerifyError 或 NoSuchMethodError。
    原生 if-nez 语义：v0 != 0 才跳到「显示」分支，置 0 即恒走「隐藏」分支。
    """
    key_lit = 'const-string v0, "wbg.video.menu.bottom.square"'
    method_sig = '.method public final refreshMenuSetting()V'
    targets = [
        'smali_classes3/com/wbg/video/ui/activity/MainActivity.smali',
        'smali_classes3/com/wbg/video/ui/fragment/MyFragment.smali',
    ]
    done = 0
    already = 0
    for rel in targets:
        p = path(rel)
        name = os.path.basename(rel)
        if not os.path.exists(p):
            print('  [skip] %s 不存在' % name)
            continue
        s = open(p, encoding='utf-8').read()
        if 'SQUARE_OFF' in s:
            print('  [skip] %s 已处理' % name)
            already += 1
            continue
        if method_sig not in s:
            print('  [skip] %s 无 refreshMenuSetting' % name)
            continue
        a = s.index(method_sig)
        e = s.index('.end method', a)
        m = s[a:e]
        if key_lit not in m:
            print('  [skip] %s 方法内没有 square 开关' % name)
            continue
        i = m.index(key_lit)
        j = m.index('move-result', i)
        line_end = m.index('\n', j)
        inject = ('\n\n    # [去源广场] SQUARE_OFF 强制读取为关闭，原生逻辑恒走隐藏分支'
                  '\n    const/4 v0, 0x0')
        m = m[:line_end] + inject + m[line_end:]
        open(p, 'w', encoding='utf-8').write(s[:a] + m + s[e:])
        print('  [OK] %s: 源广场开关强制关闭' % name)
        done += 1
    if done == 0 and already == 0:
        print('  [warn] 未能定位 square 开关')
    return (done + already) > 0


def hide_square_setting_row():
    """
    隐藏设置页里的「源广场」开关整行。

    布局 res/layout/activity_menu_setting.xml 里，源广场那一行是：
        <RelativeLayout>            <- 整行容器，**没有 id**
            <ImageView id=iv_square>
            <TextView text="源广场">
            <SwitcherX id=sw_menu_square>
    容器没有 id，所以只能从开关自己往上取 parent。

    为什么必须隐藏：
    底部 tab 和「我的」页入口都被关掉后，这个开关仍可拨动，但它写了 SP 只会触发
    refreshMenuSetting，而那里已被强制 false —— 变成一个「怎么拨都没反应」的死开关，
    比留着更让人困惑。

    注入点：initView() 里 swMenuSquare 的 setChecked$default 之后。
    .locals 6，v0~v3 可覆盖 —— 紧接着的代码会重新 invoke f() 覆盖 v0/v1，安全。
    """
    p = path('smali_classes3/com/wbg/video/ui/activity/setting/MenuSettingActivity.smali')
    name = 'MenuSettingActivity.smali'
    if not os.path.exists(p):
        print('  [skip] %s 不存在' % name)
        return False
    s = open(p, encoding='utf-8').read()
    if 'SQUARE_ROW_OFF' in s:
        print('  [skip] %s 已处理' % name)
        return False
    anchor = 'const-string v1, "swMenuSquare"'
    if anchor not in s:
        print('  [skip] %s 没有 swMenuSquare' % name)
        return False
    i = s.index(anchor)
    call = 'setChecked$default'
    j = s.index(call, i)
    if j - i > 2000:
        print('  [skip] %s 找不到对应的 setChecked 调用' % name)
        return False
    line_end = s.index('\n', j)
    inject = '''
    # [去源广场] SQUARE_ROW_OFF 隐藏设置页整行（外层 RelativeLayout 无 id，用 parent 取）
    invoke-virtual {v0}, Landroid/view/View;->getParent()Landroid/view/ViewParent;

    move-result-object v0

    check-cast v0, Landroid/view/View;

    const/4 v1, 0x0
    const/4 v2, 0x1
    const/4 v3, 0x0

    invoke-static {v0, v1, v2, v3}, Lcom/od/u4/a;->c(Landroid/view/View;ZILjava/lang/Object;)V'''
    s = s[:line_end] + inject + s[line_end:]
    open(p, 'w', encoding='utf-8').write(s)
    print('  [OK] %s: 源广场设置行已隐藏' % name)
    return True


def fix_default_source_guide():
    """
    修正首次启动的「导入默认源」引导（源广场删除后必须处理）。

    【问题一：文案失效】
    p() 弹的 XPopup 文案是「...也可以手动去源广场导入 ... 请到【源广场】或者
    【我的->tvbox订阅】进行管理」。源广场 tab 已删，这句指向不存在的地方。

    【问题二：点击可能 NPE】
    确认按钮回调 MainActivity$importDefaultTvbox$1.invoke() 会调
    SourceSquareFragment.l(gitee_url)，内部走 PermissionUtils 权限回调 ->
    loadTvBox$1 -> 最终 SourceSquareFragment.p(url, callback) 刷新源广场 UI。
    但 tab 隐藏后该 Fragment 的 view 未必创建，刷新 UI 时访问 binding 会 NPE。

    处理：
      1) 文案改为只指向「我的 → tvbox订阅」（那里本来就有同样的管理能力）
      2) 确认回调清空 —— 点确认只关闭弹窗，由用户按文案自行导入，杜绝闪退
    """
    changed = False

    # ---- 1. 清空确认回调 ----
    cb = 'smali_classes3/com/wbg/video/ui/activity/MainActivity$importDefaultTvbox$1.smali'
    if os.path.exists(path(cb)):
        changed |= clear_method(cb, '.method public final invoke()V', '导入默认源回调')
    else:
        print('  [skip] importDefaultTvbox$1 不存在')

    # ---- 2. 改引导文案 ----
    p = path('smali_classes3/com/wbg/video/ui/activity/MainActivity.smali')
    name = 'MainActivity.smali'
    s = open(p, encoding='utf-8').read()
    if 'GUIDE_TEXT_OFF' in s:
        print('  [skip] %s 引导文案已处理' % name)
    else:
        a = s.index('.method public final p()V')
        e = s.index('.end method', a)
        m = s[a:e]
        text = ('本APP需要导入【视频源】才能播放。如需导入或删除源，'
                '请到【我的 → tvbox订阅】进行管理。')
        esc = ''.join(c if ord(c) < 128 else '\\u%04x' % ord(c) for c in text)
        new_m = re.sub(r'const-string v2, "[^"]*"',
                       lambda _m: 'const-string v2, "%s"' % esc, m, count=1)
        if new_m == m:
            print('  [warn] %s 引导文案未替换' % name)
        else:
            new_m = new_m.replace('\n    .locals 3',
                                  '\n    .locals 3\n    # GUIDE_TEXT_OFF', 1)
            s = s[:a] + new_m + s[e:]
            open(p, 'w', encoding='utf-8').write(s)
            print('  [OK] %s: 引导文案已改为指向「我的 → tvbox订阅」' % name)
            changed = True
    return changed


def block_source_square_activity():
    """
    「我的」页 onClick 里还有一条跳转 SourceSquareActivity 的分支。

    这条分支的判断用的是另一个 view 引用（binding->T，LinearLayout），
    和隐藏掉的 rl_source_square 卡片（RelativeLayout）不是同一个控件，
    所以只隐藏卡片堵不住它。

    处理：把该分支末尾的 startActivity 换成 nop。
    nop 与 invoke 都是一条指令，不改变跳转结构、不改变寄存器，
    也不会留下悬空标签 —— 属于最安全的禁用方式。
    """
    p = path('smali_classes3/com/wbg/video/ui/fragment/MyFragment.smali')
    name = 'MyFragment.smali'
    if not os.path.exists(p):
        print('  [skip] %s 不存在' % name)
        return False
    s = open(p, encoding='utf-8').read()
    if 'SQUARE_ACT_OFF' in s:
        print('  [skip] %s 源广场 Activity 入口已禁用' % name)
        return False
    anchor = 'const-class v3, Lcom/wbg/video/ui/activity/setting/SourceSquareActivity;'
    if anchor not in s:
        print('  [skip] %s 没有 SourceSquareActivity 跳转' % name)
        return False
    i = s.index(anchor)
    j = s.index('startActivity(Landroid/content/Intent;)V', i)
    if j - i > 1500:
        print('  [warn] %s startActivity 距离过远，未处理' % name)
        return False
    line_start = s.rindex('\n', 0, j) + 1
    line_end = s.index('\n', j)
    s = (s[:line_start]
         + '    # SQUARE_ACT_OFF 源广场 Activity 入口已禁用\n    nop'
         + s[line_end:])
    open(p, 'w', encoding='utf-8').write(s)
    print('  [OK] %s: SourceSquareActivity 跳转已禁用' % name)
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
    print('\n[1/8] 跳过 SDK 初始化修改（避免 VerifyError）')
    skip_init()

    print('\n[2/8] 清空广告展示方法')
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

    print('\n[3/8] 关闭源广场功能（强制 square 开关为 false，底部 tab + 我的页入口双隐藏）')
    remove_source_square_tab()

    print('\n[4/8] 隐藏设置页里的源广场开关行（避免留下死开关）')
    hide_square_setting_row()

    print('\n[5/8] 禁用「我的」页跳转 SourceSquareActivity 的分支（卡片之外的第二入口）')
    block_source_square_activity()

    print('\n[6/8] 修正首次启动的「导入默认源」引导（文案指向 tvbox订阅 + 回调防崩）')
    fix_default_source_guide()

    print('\n[7/8] 跳过 onDestroy 行号硬删（易误删业务代码，收益极低）')
    # restore_ondestroy()  已停用：用 .line 37~44 硬编码行号删除过于脆弱

    print('\n[8/8] 清理 Manifest 广告组件')
    # 已禁用：按行删除组件会留下孤儿子标签（meta-data/intent-filter），
    # 破坏 XML 结构导致 aapt2 回编译失败。
    # SDK 初始化已掐 + 调用点已空，组件留着也不会启动，跳过这步最稳。
    # clean_manifest()

    print('\n=== 补丁应用完成 ===')


if __name__ == '__main__':
    main()
