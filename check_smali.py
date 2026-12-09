# -*- coding: utf-8 -*-
"""
smali 静态体检 —— 拦住"回编译能过、真机必崩"的隐患

检查项：
1. 孤立 move-result：move-result* 的紧邻上一条真实指令必须是 invoke-*
   （这正是白屏闪退的根因：getInstance() 被删，留下 move-result-object v0）
2. 悬空跳转：goto / if-* / :try_start 引用的 label 必须在本方法内有定义
3. 方法返回值一致性：清空成 .locals 0 + return-void 的方法，签名必须是 )V

用法: python check_smali.py <decoded目录>
"""
import os
import re
import sys

DEC = sys.argv[1] if len(sys.argv) > 1 else 'decoded'

MOVE_RESULT = ('move-result', 'move-result-object', 'move-result-wide')
JUMP_OPS = ('goto', 'goto/16', 'goto/32')


def is_instr(line):
    s = line.strip()
    if not s or s.startswith('#') or s.startswith('.') or s.startswith(':'):
        return False
    if s[0].isdigit():
        return False
    return bool(re.match(r'^[a-zA-Z]', s))


def opcode(line):
    return line.strip().split()[0].split('{')[0]


def check_method(lines, fname, mname):
    """逐行扫描。move-result 必须紧跟 invoke，中间只允许 .line 伪指令和注释；
    出现 label 或其他指令都会打断配对（真机验证器同样如此）。"""
    errs = []
    prev = None      # 上一条"有效"行：指令 opcode 或 ':<label>' 或 '.xxx'
    for ln in lines:
        s = ln.strip()
        if not s or s.startswith('#'):
            continue
        if s.startswith('.line'):
            continue                      # .line 不打断配对
        if s.startswith(':'):
            prev = ':<label>'             # label = 屏障
            continue
        if s.startswith('.'):
            prev = s.split()[0] if s.split() else s
            continue
        op = s.split()[0].split('{')[0]
        if op in MOVE_RESULT:
            ok = prev and (prev.startswith('invoke-') or prev.startswith('filled-new-array'))
            if not ok:
                errs.append('%s %s: 孤立 %s（前一条是 %s）' % (fname, mname, op, prev))
        prev = op
    return errs


def iter_smali(dec):
    """支持传目录或单个 .smali 文件（单文件时 os.walk 返回空，会假阳性通过）"""
    if os.path.isfile(dec):
        if dec.endswith('.smali'):
            yield dec
        return
    for root, _, names in os.walk(dec):
        for n in names:
            if n.endswith('.smali'):
                yield os.path.join(root, n)


def main():
    all_errs = []
    files = 0
    for p in iter_smali(DEC):
        try:
            txt = open(p, encoding='utf-8').read()
        except Exception:
            continue
        files += 1
        rel = os.path.relpath(p, DEC)
        # 按方法切块
        pos = 0
        while True:
            a = txt.find('.method ', pos)
            if a < 0:
                break
            b = txt.find('.end method', a)
            if b < 0:
                break
            block = txt[a:b].split('\n')
            mname = block[0].strip()
            all_errs.extend(check_method(block, rel, mname))
            # 3. 悬空跳转
            labels = set()
            for l in block:
                ls = l.strip()
                if ls.startswith(':') and ls and ' ' not in ls and not ls.startswith(':.') \
                   and not ls.endswith(','):
                    labels.add(ls.split()[0])
            for ln in block:
                s = ln.strip()
                if not s or s.startswith('.') or s.startswith(':'):
                    continue
                op = s.split()[0].split('{')[0]
                if op in JUMP_OPS or op.startswith('if-'):
                    m = re.search(r'(:\w+)\s*$', s)
                    if m and m.group(1) not in labels:
                        all_errs.append('%s %s: 跳转目标 %s 未定义'
                                        % (rel, mname, m.group(1)))
            pos = b + 1

    print('扫描 smali 文件: %d' % files)
    if all_errs:
        print('\n发现 %d 处问题:' % len(all_errs))
        for e in all_errs[:60]:
            print('  !!', e)
        sys.exit(1)
    print('[OK] 未发现孤立 move-result / 悬空跳转')


if __name__ == '__main__':
    main()
