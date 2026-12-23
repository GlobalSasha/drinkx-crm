"""Тип файла для значка и фильтра: сначала MIME, затем расширение."""
from __future__ import annotations

FOLDER_MIME = "application/vnd.google-apps.folder"
FOLDER = "folder"

_BY_MIME = {
    FOLDER_MIME: FOLDER,
    "application/vnd.google-apps.document": "gdoc",
    "application/vnd.google-apps.spreadsheet": "gsheet",
    "application/vnd.google-apps.presentation": "gslides",
    "application/pdf": "pdf",
    "application/msword": "word",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document": "word",
    "application/vnd.ms-excel": "excel",
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet": "excel",
    "application/vnd.ms-powerpoint": "powerpoint",
    "application/vnd.openxmlformats-officedocument.presentationml.presentation": "powerpoint",
}
_BY_EXTENSION = {
    "doc": "word", "docx": "word",
    "xls": "excel", "xlsx": "excel",
    "ppt": "powerpoint", "pptx": "powerpoint",
    "pdf": "pdf",
    "png": "image", "jpg": "image", "jpeg": "image", "heic": "image", "webp": "image",
}

# Пункты фильтра «Все типы»: группа → входящие в неё типы.
GROUPS: dict[str, tuple[str, ...]] = {
    "documents": ("word", "gdoc"),
    "tables": ("excel", "excel_macro", "gsheet"),
    "presentations": ("powerpoint", "gslides"),
    "pdf": ("pdf",),
    "images": ("image",),
    "other": ("other",),
}


def kind_of(mime: str | None, name: str) -> str:
    mime = (mime or "").lower()
    extension = name.rsplit(".", 1)[-1].lower() if "." in name else ""
    # XLSM отличаем от XLSX: файл с макросами менеджер должен видеть сразу.
    if extension == "xlsm" or mime.startswith("application/vnd.ms-excel.sheet.macroenabled"):
        return "excel_macro"
    if mime in _BY_MIME:
        return _BY_MIME[mime]
    if mime.startswith("image/"):
        return "image"
    return _BY_EXTENSION.get(extension, "other")
