# -*- coding: utf-8 -*-
"""国标条文库：国标 PDF 入库、切条、按场所/指标检索。

为什么不用向量库：条文检索的查询就是「场所 + 指标」几个词，关键词打分的命中理由可解释，
也不会给离线包塞进几十 MB 的嵌入模型。检索不到就返回空列表，由调用方给「库里没有」人话。

为什么抽文本要双路：真实国标 PDF（Word 导出）带 ToUnicode，pypdf 抽得干净；但扫描件、
fitz 生成的样例会缺 ToUnicode，pypdf 抽出来是 \x00 与私用区乱码。检测到乱码后立刻退回
fitz（PyMuPDF 已在打包环境里，不新增依赖）。两路都抽不出文本时，如实报「没抽出条文」。
"""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Dict, List

LIB_FILE = "clauses.json"
QUOTE_MAX = 800

# 条款号形态：3.1.1 / 3.1 / 第 3.1.1 条；标题与正文同行的也收
_CLAUSE_RE = re.compile(r"^\s*(?:第\s*)?(\d+(?:\.\d+){1,3})\s*条?[\s、.．]+(.+)$")
_GARBLED_RATIO = 0.05


def _text_pypdf(path: Path) -> List[str]:
    from pypdf import PdfReader

    return [(page.extract_text() or "") for page in PdfReader(str(path)).pages]


def _text_fitz(path: Path) -> List[str]:
    import fitz

    doc = fitz.open(str(path))
    try:
        return [page.get_text() for page in doc]
    finally:
        doc.close()


def _looks_garbled(pages: List[str]) -> bool:
    """无 ToUnicode 的 CJK 字体会被抽成 \x00 / 私用区 / 替换符；按比例判，不靠猜测。"""
    text = "".join(pages)
    if not text.strip():
        return True
    bad = sum(1 for ch in text
              if ch == "\x00" or ch == "\ufffd" or 0xE000 <= ord(ch) <= 0xF8FF)
    return bad / max(len(text), 1) > _GARBLED_RATIO


def _pages_text(path: Path) -> List[str]:
    pages = _text_pypdf(path)
    if _looks_garbled(pages):
        pages = _text_fitz(path)
    return pages


def _split_clauses(pages: List[str]) -> List[Dict[str, Any]]:
    """按「X.X.X 标题」切条；后续行并入当前条，空行不截断。"""
    clauses: List[Dict[str, Any]] = []
    current: Dict[str, Any] | None = None
    for page_no, text in enumerate(pages, start=1):
        for raw in text.splitlines():
            line = raw.strip()
            if not line:
                continue
            m = _CLAUSE_RE.match(line)
            if m:
                if current:
                    clauses.append(current)
                current = {
                    "clause_no": m.group(1),
                    "quote": m.group(2).strip(),
                    "page": page_no,
                }
                continue
            if current:
                current["quote"] = (current["quote"] + " " + line).strip()
    if current:
        clauses.append(current)
    for c in clauses:
        if len(c["quote"]) > QUOTE_MAX:
            c["quote"] = c["quote"][:QUOTE_MAX]
    return clauses


def _lib_path(lib_dir: str) -> Path:
    return Path(lib_dir) / LIB_FILE


def _load(lib_dir: str) -> List[Dict[str, Any]]:
    path = _lib_path(lib_dir)
    if not path.exists():
        return []
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (ValueError, OSError):
        return []
    return data if isinstance(data, list) else []


def ingest_pdf(pdf_path: str, lib_dir: str) -> Dict[str, Any]:
    """国标 PDF → 条文 JSON（同一条款号 + 页码去重，重复入库不膨胀）。"""
    src = Path(pdf_path)
    if not src.exists():
        return {"ok": False, "error": f"国标 PDF 不存在：{src}", "clauses": 0}
    try:
        pages = _pages_text(src)
    except Exception as e:  # noqa: BLE001 - 壳层给人话
        return {"ok": False, "error": f"读不了这份 PDF：{str(e)[-200:]}", "clauses": 0}
    fresh = _split_clauses(pages)
    if not fresh:
        return {"ok": False,
                "error": "没抽出条文（可能是扫描件；先 OCR，或换文本版 PDF）",
                "clauses": 0}
    out_dir = Path(lib_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    merged = {(c["clause_no"], c["page"]): c for c in _load(lib_dir)}
    for c in fresh:
        merged[(c["clause_no"], c["page"])] = c
    rows = sorted(merged.values(), key=lambda c: (c["clause_no"], c["page"]))
    _lib_path(lib_dir).write_text(
        json.dumps(rows, ensure_ascii=False, indent=2), encoding="utf-8")
    return {"ok": True, "clauses": len(fresh), "total": len(rows),
            "lib": str(_lib_path(lib_dir))}


def _tokens(text: str) -> List[str]:
    return re.findall(r"[\u4e00-\u9fff]{2,}|[A-Za-z]{2,}|\d+(?:\.\d+)?", text)


def search(text: str, lib_dir: str, k: int = 5) -> List[Dict[str, Any]]:
    """关键词检索：查询词命中比例打分；一个词都不命中就返回空列表。"""
    words = _tokens(text or "")
    if not words:
        return []
    rows = _load(lib_dir)
    scored = []
    for c in rows:
        quote = str(c.get("quote") or "")
        hit = sum(1 for w in words if w in quote)
        if hit:
            scored.append({**c, "score": round(hit / len(words), 3)})
    scored.sort(key=lambda c: (-c["score"], c["clause_no"], c["page"]))
    return scored[:max(int(k), 1)]
