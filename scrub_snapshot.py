#!/usr/bin/env python3
"""快照瘦身：打包前对快照根做词级替换（批文件2/件4 授权，四件批文绿灯）。

用法：
    python scrub_snapshot.py --words <词表.json> --roots <根目录> [<根目录> ...]

规则（设计文档《快照瘦身词替换方案》+ 四件批文口径）：
- 词表合成替换表 = A_注释文档串 + B_字符串文案 + 增补_全短语 + 防御_0命中兑底 + D_数据值
  （28 词终稿；`_audit_` 前缀键为审计层，不消费）；
  date_split_日期分流 通道的词按行分流：原行含 Han 字符 → cjk 词，否则 → en 词
  （判语境在固定词替换之前，按人写下的那行定语言）。
- 含 CJK 的词普通子串替换；纯 ASCII/数字词词边界匹配 ((?<![\\w-])…(?![\\w-]))——
  数字巧合子串与带连字符/数字后缀的标识符绝不命中（误命中样本由自测证据覆盖）。
- 只替换不删行：逐行处理，行尾原样（CRLF 保 CRLF、LF 保 LF）。
- UTF-8 读写，起始 BOM 保 BOM；UTF-16（BOM 识别）与含 NUL 的二进制跳过并计数，不硬改。
- 跳过清单：pre_push_check.sh（门脚本 HARD/SOFT 定义串，硬性排除——批文§二.2 升格，
  洗坏自己 = 预扫门失效）、direct_url.json（另步处理）、*.dxf（记档明令）、
  *.enc、.git/、__pycache__/；不改文件名。
- 幂等：无可替则不写盘；同词再跑 0 命中。
- 输出只有计数（文件数/替换次数/跳过数），不打印原词（设计 §二.2）。
"""

import argparse
import json
import os
import re
import sys
from pathlib import Path

SKIP_NAMES = {"pre_push_check.sh", "direct_url.json"}
SKIP_SUFFIXES = {".dxf", ".enc"}
SKIP_DIRS = {".git", "__pycache__", ".hana"}  # .hana 是设计草稿区（design.md worktrees），不进快照
UTF8_BOM = b"\xef\xbb\xbf"

PLANE_KEYS = ("A_注释文档串", "B_字符串文案", "增补_全短语", "防御_0命中兑底", "D_数据值")


def is_cjk(text: str) -> bool:
    return any("\u4e00" <= ch <= "\u9fff" or "\u3400" <= ch <= "\u4dbf" for ch in text)


def ascii_rule(word: str) -> re.Pattern:
    # 词边界升级版：紧邻的字母/数字/下划线/连字符都不算独立词，
    # 数值巧合子串与带连字符的署名、带数字后缀的标识符因此不命中。
    #
    # 纯数字词再加一条：**小数点也算「同一个数的一部分」**。词表
    # `_数字词实现约束` 早就点名要求这一条（"数字词必须词边界匹配：9.1825 内 825 …
    # 绝不允许命中"），但只写 [\w-] 时 `.` 不在类里，于是 23.825 / 825.03 都被当独立词：
    # 2026-12-08 实测 .ies 光度数据里 111 处子串命中（18/26 文件），candela 值被改写。
    edge = r"[\w.\-]" if word.isdigit() else r"[\w\-]"
    return re.compile(r"(?<!" + edge + r")" + re.escape(word) + r"(?!" + edge + r")")


def load_table(path: Path) -> tuple[list, list]:
    """返回 (fixed_pairs, date_pairs)。fixed_pairs 按词长降序（长词先替，避免被短词截胡）。"""
    data = json.loads(path.read_text(encoding="utf-8-sig"))
    fixed: dict = {}
    for key in PLANE_KEYS:
        plane = data.get(key)
        if isinstance(plane, dict):
            fixed.update({k: v for k, v in plane.items() if isinstance(k, str) and isinstance(v, str)})
    dates: list = []
    date_raw = data.get("date_split_日期分流")
    if isinstance(date_raw, dict):
        for word, variants in date_raw.items():
            if isinstance(variants, dict) and "cjk" in variants and "en" in variants:
                dates.append((word, variants))
                fixed.pop(word, None)  # 分流通道优先，退出静态表
    for word in list(fixed) + [w for w, _ in dates]:
        if not isinstance(word, str) or not word or "\n" in word:
            raise ValueError("词表含非法键（非字符串 / 空 / 含换行）")
    if not fixed and not dates:
        raise ValueError("词表合成后为空")
    fixed_pairs = sorted(fixed.items(), key=lambda kv: len(kv[0]), reverse=True)
    date_pairs = sorted(dates, key=lambda kv: len(kv[0]), reverse=True)
    return fixed_pairs, date_pairs


def compile_rules(fixed_pairs, date_pairs):
    fixed_rules = []
    for word, to in fixed_pairs:
        if is_cjk(word):
            fixed_rules.append(("plain", word, to))
        else:
            fixed_rules.append(("regex", ascii_rule(word), to))
    date_rules = [(ascii_rule(word), variants) for word, variants in date_pairs]
    return fixed_rules, date_rules


def apply_rules(body: str, fixed_rules, date_rules) -> tuple[str, int]:
    cjk_line = is_cjk(body)  # 日期分流的语境判定先于一切替换：按原行定语言
    n = 0
    for kind, matcher, to in fixed_rules:
        if kind == "plain":
            if matcher in body:
                n += body.count(matcher)
                body = body.replace(matcher, to)
        else:
            body, c = matcher.subn(lambda _m, t=to: t, body)
            n += c
    for rx, variants in date_rules:
        to = variants["cjk"] if cjk_line else variants["en"]
        body, c = rx.subn(lambda _m, t=to: t, body)
        n += c
    return body, n


def iter_files(root: Path):
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted(d for d in dirnames if d not in SKIP_DIRS)
        for name in sorted(filenames):
            if name in SKIP_NAMES or Path(name).suffix.lower() in SKIP_SUFFIXES:
                yield None  # 规则跳过（不改文件名，只不碰内容）
            else:
                yield Path(dirpath) / name


def scrub_root(root: Path, fixed_rules, date_rules) -> dict:
    stat = {"files": 0, "changed": 0, "replaced": 0, "utf16": 0, "binary": 0, "rule": 0}
    for path in iter_files(root):
        if path is None:
            stat["rule"] += 1
            continue
        raw = path.read_bytes()
        if raw[:2] in (b"\xff\xfe", b"\xfe\xff"):
            stat["utf16"] += 1
            continue
        if b"\x00" in raw:
            stat["binary"] += 1
            continue
        has_bom = raw.startswith(UTF8_BOM)
        try:
            text = raw.decode("utf-8-sig")
        except UnicodeDecodeError:
            stat["binary"] += 1
            continue
        stat["files"] += 1
        out_lines = []
        replaced = 0
        for line in text.splitlines(keepends=True):
            body = line.rstrip("\r\n")
            ending = line[len(body):]
            new_body, n = apply_rules(body, fixed_rules, date_rules)
            out_lines.append(new_body + ending)
            replaced += n
        if replaced == 0:
            continue  # 幂等：无可替不写盘，mtime 也不动
        stat["changed"] += 1
        stat["replaced"] += replaced
        new_raw = "".join(out_lines).encode("utf-8")
        if has_bom:
            new_raw = UTF8_BOM + new_raw
        path.write_bytes(new_raw)
    return stat


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="快照瘦身词替换（只报计数不报词）")
    ap.add_argument("--words", required=True, help="词表 JSON（work/ 存位资产）")
    ap.add_argument("--roots", required=True, nargs="+", help="一个或多个快照根目录")
    args = ap.parse_args(argv)

    words_path = Path(args.words)
    if not words_path.is_file():
        print(f"[scrub] ERROR 词表不存在：{words_path}", file=sys.stderr)
        return 2
    roots = []
    for r in args.roots:
        p = Path(r)
        if not p.is_dir():
            print(f"[scrub] ERROR 根目录不存在：{p}", file=sys.stderr)
            return 2
        rp = p.resolve()
        if rp not in roots:
            roots.append(rp)
    try:
        fixed_pairs, date_pairs = load_table(words_path)
    except (ValueError, json.JSONDecodeError, OSError) as exc:
        print(f"[scrub] ERROR 词表不可用：{exc}", file=sys.stderr)
        return 2
    fixed_rules, date_rules = compile_rules(fixed_pairs, date_pairs)

    total = {"files": 0, "changed": 0, "replaced": 0, "utf16": 0, "binary": 0, "rule": 0}
    for root in roots:
        for k, v in scrub_root(root, fixed_rules, date_rules).items():
            total[k] += v
    print(
        "[scrub] roots={r} files={files} changed={changed} replaced={replaced} "
        "skipped={sk} (utf16={u} binary={b} rule={e})".format(
            r=len(roots),
            files=total["files"],
            changed=total["changed"],
            replaced=total["replaced"],
            sk=total["utf16"] + total["binary"] + total["rule"],
            u=total["utf16"],
            b=total["binary"],
            e=total["rule"],
        )
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
