"""Restore the original filing corpus from a local PDF cache and the published catalogue."""
from __future__ import annotations

import argparse
import re
import tempfile
from pathlib import Path
from urllib.parse import urlsplit

import httpx

from collect_disclosures import sha256_file
from final_graph_extract import ARCHIVE_TYPES, ROOT
from prepare_documents import prepare, read_records


MAX_PDF_BYTES = 40 * 1024 * 1024
ORIGINAL_HOST = "static.cninfo.com.cn"


def download_pdf(client: httpx.Client, catalogued: dict, cache: Path) -> Path:
    url = urlsplit(catalogued["url"])
    if url.scheme not in {"https", "http"} or url.netloc != ORIGINAL_HOST:
        raise ValueError("原始公告地址不在巨潮资讯的公开档案域")
    expected = catalogued["pdf_sha256"]
    if not re.fullmatch(r"[a-f0-9]{64}", expected):
        raise ValueError("目录中的 PDF 哈希无效")
    target = cache / f"{expected}.pdf"
    if target.exists():
        raise ValueError(f"同名缓存与目录不符：{target.name}")
    with tempfile.NamedTemporaryFile(dir=cache, prefix="filing-", suffix=".part", delete=False) as stream:
        temporary = Path(stream.name)
        try:
            count = 0
            with client.stream("GET", url._replace(scheme="https", fragment="").geturl()) as response:
                response.raise_for_status()
                for block in response.iter_bytes(chunk_size=65536):
                    count += len(block)
                    if count > MAX_PDF_BYTES:
                        raise ValueError("单份报告超过解析上限")
                    stream.write(block)
            stream.close()
            if sha256_file(temporary) != expected:
                raise ValueError(f"公开链接当前返回的文件与档案版本不符：{catalogued['id']}")
            temporary.rename(target)
            return target
        finally:
            stream.close()
            temporary.unlink(missing_ok=True)


def restore(catalogue: Path, cache: Path, output: Path, *, fetch: bool) -> dict:
    cache = cache.resolve()
    output = output.resolve()
    if output.exists():
        raise FileExistsError("请选择一个新的语料输出目录")
    data = [row for row in read_records(catalogue)
            if row["complete"] and row["version_status"] in ARCHIVE_TYPES]
    if not data:
        raise ValueError("目录未列出原始财报")
    originals = {row["pdf_sha256"]: row for row in data}
    cached = {}
    for path in cache.rglob("*"):
        if path.suffix.lower() == ".pdf" and path.is_file() and path.resolve().is_relative_to(cache):
            checksum = sha256_file(path)
            if checksum in originals:
                cached.setdefault(checksum, path)
    missing = list(originals.keys() - cached.keys())
    print(f"{len(cached)} / {len(originals)} 份原始财报已核对 SHA-256", flush=True)
    if missing and not fetch:
        raise FileNotFoundError(f"缓存缺少 {len(missing)} 份报告，请指定已有缓存或使用 --fetch 读取公开档案链接")
    if missing:
        cache.mkdir(parents=True, exist_ok=True)
        with httpx.Client(timeout=30, follow_redirects=False, headers={"Referer": "https://www.cninfo.com.cn/"}) as client:
            for index, checksum in enumerate(sorted(missing), 1):
                cached[checksum] = download_pdf(client, originals[checksum], cache)
                if index % 10 == 0 or index == len(missing):
                    print(f"已恢复 {index} / {len(missing)} 份缺失报告", flush=True)
    records = [{**row, "local_file": cached[hash_value].relative_to(cache).as_posix(), "sha256": hash_value}
               for hash_value, row in originals.items()]
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output.parent, prefix=".filing-restore-") as scratch:
        stage = Path(scratch).resolve() / "verified"
        manifest = prepare(records, cache, stage, limit=len(records))
        if manifest["failures"] or manifest["documents"] != len(records):
            raise ValueError(f"解析只得到 {manifest['documents']} / {len(records)} 份完整报告")
        for row in read_records(stage / "documents.jsonl"):
            expected = originals[row["pdf_sha256"]]
            if any(row[key] != expected[key] for key in ("id", "symbol", "pages", "text_sha256", "available_at")):
                raise ValueError(f"解析结果与发布档案不符：{row['id']}。请核对项目固定的解析器版本。")
        if stage.parent.parent != output.parent:
            raise ValueError("验证结果目录与目标目录不在同一位置")
        stage.rename(output)
    return manifest


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--catalogue", type=Path, default=ROOT / "data/corpus/documents.jsonl")
    parser.add_argument("--pdf-cache", type=Path, default=ROOT / ".fingraph/filing-pdfs")
    parser.add_argument("--output", type=Path, default=ROOT / ".fingraph/corpus/restored")
    parser.add_argument("--fetch", action="store_true", help="Download missing PDFs from their pinned official URLs.")
    args = parser.parse_args()
    result = restore(args.catalogue, args.pdf_cache, args.output, fetch=args.fetch)
    print(f"恢复 {result['documents']} 份原始财报，{result['pages']} 页")
