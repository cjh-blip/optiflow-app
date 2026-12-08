# -*- coding: utf-8 -*-
"""国标条文库：PDF 上传 → 按条文切分入库 → 字符覆盖检索。

设计要点（都来自评委判词）：
- 「有明确的九个常用场所国标照明要求，支持 pdf 抓取」→ 入口是 PDF，不是人工填表；
- 「随方案内嵌相应国标，有提供查阅原文的地址」→ 检索结果必须带页码，报告可以引用「GB XXXX 第 X 条」；
- 扫描件抽不出条文 → 如实报 clauses=0，不让界面假装有库。

依赖策略：优先 PyMuPDF（fitz），缺则 pypdf，都没有给一句人话。
"""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Dict, List

_CLAUSE_RE = re.compile(r"第\s*(\d+(?:\.\d+){1,2})\s*条")
_LIB_NAME = "clauses.json"


def _extract_text_pages(pdf_path: str) -> List[Dict[str, Any]]:
    pages: List[Dict[str, Any]] = []
    try:
        import fitz  # PyMuPDF
    except ImportError:
        fitz = None
    if fitz is not None:
        try:
            with fitz.open(pdf_path) as doc:
                for i, page in enumerate(doc, start=1):
                    text = page.get_text("text") or ""
                    if text.strip():
                        pages.append({"page": i, "text": text})
        except Exception as exc:  # noqa: BLE001 - 任何 PDF 错误都走人话
            return [{"page": 0, "text": "", "error": str(exc)}]
        return pages

    try:
        from pypdf import PdfReader
    except ImportError:
        return [{"page": 0, "text": "",
                 "error": "缺少 PDF 文本抽取库（PyMuPDF 或 pypdf），请先安装其一"}]
    try:
        reader = PdfReader(pdf_path)
        for i, page in enumerate(reader.pages, start=1):
            text = page.extract_text() or ""
            if text.strip():
                pages.append({"page": i, "text": text})
    except Exception as exc:  # noqa: BLE001
        return [{"page": 0, "text": "", "error": str(exc)}]
    return pages


def _split_clauses(pages: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    clauses: List[Dict[str, Any]] = []
    for pg in pages:
        if "error" in pg:
            continue
        text = pg["text"]
        matches = list(_CLAUSE_RE.finditer(text))
        if not matches:
            continue
        for i, m in enumerate(matches):
            start = m.start()
            end = matches[i + 1].start() if i + 1 < len(matches) else len(text)
            body = text[start:end].strip()
            if len(body) < 6:
                continue
            clauses.append({
                "clause_no": m.group(1),
                "quote": body[:300],
                "page": pg["page"],
            })
    return clauses


def ingest_pdf(pdf_path: str, lib_dir: str) -> Dict[str, Any]:
    """把国标 PDF 切成条文入库。返回 {ok, clauses, lib_path, note?}。"""
    src = Path(pdf_path)
    if not src.is_file():
        return {"ok": False, "error": f"PDF 不存在：{pdf_path}"}
    lib = Path(lib_dir)
    lib.mkdir(parents=True, exist_ok=True)

    pages = _extract_text_pages(pdf_path)
    err = next((p["error"] for p in pages if "error" in p), None)
    if err:
        return {"ok": True, "clauses": 0, "lib_path": str(lib),
                "note": f"未抽取到条文：{err}"}

    clauses = _split_clauses(pages)
    if not clauses:
        return {"ok": True, "clauses": 0, "lib_path": str(lib),
                "note": "未抽取到条文：PDF 可能无文本层（扫描件），请用带文字的版本或手工补录"}

    (lib / _LIB_NAME).write_text(
        json.dumps({"clauses": clauses}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return {"ok": True, "clauses": len(clauses), "lib_path": str(lib)}


def _score(query_chars: str, clause_text: str) -> float:
    if not query_chars:
        return 0.0
    hit = sum(1 for c in query_chars if c in clause_text)
    # 命中率 × 覆盖率的几何平均，避免长条文靠长度刷分
    recall = hit / len(query_chars)
    precision = hit / max(1, len(set(clause_text)))
    return (recall * precision) ** 0.5 * 100.0


def search(text: str, lib_dir: str, k: int = 5) -> List[Dict[str, Any]]:
    """关键词检索条文。返回 [{clause_no, quote, page, score}]，按分数降序。"""
    lib_file = Path(lib_dir) / _LIB_NAME
    if not lib_file.exists():
        return []
    try:
        data = json.loads(lib_file.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return []
    clauses = data.get("clauses", []) if isinstance(data, dict) else []

    query_chars = [c for c in text if not c.isspace()]
    ranked = []
    for cl in clauses:
        s = _score("".join(query_chars), cl["quote"])
        if s > 0:
            ranked.append({**cl, "score": round(s, 2)})
    ranked.sort(key=lambda x: -x["score"])
    return ranked[:k]


#: 判据候选抽取：条文 → 数值。只做「人审候选」，不自动生效——
#: 国标条文措辞不统一（「不应低于」「不宜超过」…），正则抽数必然有噪声，
#: 让用户确认后再写进判据覆盖，比静默写错强。
_CANDIDATE_RULES = (
    ("illuminance_avg", re.compile(r"照度[^\n。；]{0,24}?(\d{2,4})\s*(?:lx|勒克斯)", re.I)),
    ("uniformity_u0", re.compile(r"均匀度[^\n。；]{0,16}?(0\.\d{1,2})", re.I)),
    ("ugr", re.compile(r"UGR[^\n。；]{0,12}?(\d{1,2})", re.I)),
    ("ra", re.compile(r"(?:Ra|显色指数)[^\n。；]{0,12}?(\d{2,3})", re.I)),
    ("lpd_target", re.compile(r"(\d+(?:\.\d+)?)\s*W/m²", re.I)),
)


def extract_values(lib_dir: str) -> List[Dict[str, Any]]:
    """从条文库逐条抽数值候选。返回 [{clause_no, page, quote, values}]。

    入库没做过（无 clauses.json）或库坏了 → 空表，调用方如实说「先导入」。
    """
    lib_file = Path(lib_dir) / _LIB_NAME
    if not lib_file.exists():
        return []
    try:
        data = json.loads(lib_file.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return []
    clauses = data.get("clauses", []) if isinstance(data, dict) else []
    cands: List[Dict[str, Any]] = []
    for cl in clauses:
        body = str(cl.get("quote") or "")
        found: Dict[str, float] = {}
        for metric, pat in _CANDIDATE_RULES:
            m = pat.search(body)
            if not m:
                continue
            try:
                found[metric] = float(m.group(1))
            except ValueError:
                continue
        if found:
            cands.append({
                "clause_no": cl.get("clause_no"),
                "page": cl.get("page"),
                "quote": body[:120],
                "values": found,
            })
    return cands
