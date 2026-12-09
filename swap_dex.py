# -*- coding: utf-8 -*-
"""
只替换 dex，不动资源 —— 用于 AndResGuard 混淆包的二次打包
用法: python swap_dex.py <原包base.apk> <apktool回编译产物compiled.apk> <输出unsigned.apk>

原理：原包的 res/ 是混淆短名，apktool 重编译会把资源全部重命名且 arsc 重排，
      极易导致运行时资源 ID 错乱闪退。所以最终包以【原包】为基底，
      只把编译好的 classesN.dex 换进去。
"""
import sys
import zipfile

base_path, compiled_path, out_path = sys.argv[1], sys.argv[2], sys.argv[3]

zc = zipfile.ZipFile(compiled_path)
new_dex = {n: zc.read(n) for n in zc.namelist()
           if n.startswith('classes') and n.endswith('.dex')}
zc.close()
print('新编译 dex:', sorted(new_dex), [len(v) for _, v in sorted(new_dex.items())])

zb = zipfile.ZipFile(base_path)
old_dex = [i.filename for i in zb.infolist()
           if i.filename.startswith('classes') and i.filename.endswith('.dex')]
print('原包 dex:', sorted(old_dex))

missing = set(old_dex) - set(new_dex)
if missing:
    print('!! 编译产物缺少 dex:', missing)
    sys.exit(1)
extra = set(new_dex) - set(old_dex)
if extra:
    print('!! 编译产物多出 dex（原包没有，丢弃）:', extra)
    new_dex = {k: v for k, v in new_dex.items() if k in old_dex}

zo = zipfile.ZipFile(out_path, 'w')
replaced = 0
for i in zb.infolist():
    data = new_dex[i.filename] if i.filename in new_dex else zb.read(i.filename)
    if i.filename in new_dex:
        replaced += 1
    zi = zipfile.ZipInfo(i.filename, date_time=i.date_time)
    zi.compress_type = i.compress_type          # 保留原压缩方式（so 必须是 STORED）
    zi.external_attr = i.external_attr
    zi.create_system = i.create_system
    zo.writestr(zi, data)
zo.close()
zb.close()

# 校验
zo = zipfile.ZipFile(out_path)
cnt = sum(1 for n in zo.namelist() if n.startswith('classes') and n.endswith('.dex'))
print('替换 dex 数:', replaced, ' 输出内 dex 数:', cnt)
print('[OK] 已生成', out_path)
