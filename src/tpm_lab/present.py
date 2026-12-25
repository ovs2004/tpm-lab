"""Как показать байты документа на странице и как добивать блок.

Картинка определяется по сигнатуре. Текст читается как UTF-8, затем
как Windows-1251, если в байтах есть кириллица этой кодировки. Остальное
остаётся файлом без текстового просмотра. Добивка PKCS#7 нужна режимам
CBC и ECB: TPM принимает их только целыми блоками.
"""

from __future__ import annotations

import base64


def pad(data: bytes, block: int) -> bytes:
    if block <= 0 or block > 255:
        raise ValueError("bad block size")
    count = block - (len(data) % block)
    if count == 0:
        count = block
    return data + bytes([count]) * count


def unpad(data: bytes, block: int) -> bytes:
    if block <= 0 or not data or (len(data) % block) != 0:
        raise ValueError("padded block is broken")
    count = data[-1]
    if count == 0 or count > block or data[-count:] != bytes([count]) * count:
        raise ValueError("padded block is broken")
    return data[:-count]


def _controls(text: str) -> int:
    return sum(1 for ch in text if ord(ch) < 32 and ch not in "\t\n\r")


def _mostly_text(text: str) -> bool:
    if not text or "\x00" in text:
        return False
    return _controls(text) <= max(1, len(text) // 50)


def image_mime(data: bytes) -> str | None:
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if data.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if data.startswith((b"GIF87a", b"GIF89a")):
        return "image/gif"
    if data.startswith(b"RIFF") and data[8:12] == b"WEBP":
        return "image/webp"
    return None


def _as_cp1251(data: bytes) -> str | None:
    if not data or b"\x00" in data:
        return None
    high = sum(1 for byte in data if byte >= 0xC0)
    if high < 4:
        return None
    try:
        text = data.decode("cp1251")
    except UnicodeDecodeError:
        return None
    letters = sum(1 for ch in text if "\u0400" <= ch <= "\u04ff")
    if letters < 4 or not _mostly_text(text):
        return None
    return text


def classify(data: bytes) -> dict:
    """media: image, text или binary. text есть только у текстового файла."""

    mime = image_mime(data)
    if mime is not None:
        return {"media": "image", "mime": mime, "text": None, "encoding": None}
    if data.startswith(b"\xef\xbb\xbf"):
        try:
            text = data.decode("utf-8-sig")
        except UnicodeDecodeError:
            text = None
        if text is not None and _mostly_text(text):
            return {"media": "text", "mime": "text/plain", "text": text, "encoding": "utf-8"}
    else:
        try:
            text = data.decode("utf-8")
        except UnicodeDecodeError:
            text = None
        if text is not None and _mostly_text(text):
            return {"media": "text", "mime": "text/plain", "text": text, "encoding": "utf-8"}
    cp1251 = _as_cp1251(data)
    if cp1251 is not None:
        return {
            "media": "text",
            "mime": "text/plain",
            "text": cp1251,
            "encoding": "windows-1251",
        }
    return {"media": "binary", "mime": "application/octet-stream", "text": None, "encoding": None}


def present_document(data: bytes, filename: str) -> dict:
    kind = classify(data)
    payload = {
        "document_b64": base64.b64encode(data).decode("ascii"),
        "filename": filename or "document.bin",
        "media": kind["media"],
        "mime": kind["mime"],
        "size": len(data),
    }
    if kind["text"] is not None:
        payload["document"] = kind["text"]
        payload["encoding"] = kind["encoding"]
    return payload
