"""Shared file decoding for UI and ingestion; never silently replace characters."""


def decode_text(raw):
    for encoding in ("utf-8-sig", "gb18030"):
        try:
            return raw.decode(encoding)
        except UnicodeError:
            pass
    raise ValueError("文本编码无法识别，请保存为UTF-8。")
