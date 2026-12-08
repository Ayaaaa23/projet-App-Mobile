from enum import Enum


class AdLanguage(str, Enum):
    FR = "fr"
    EN = "en"
    AR = "ar"
    DZ = "dz"


class AdStatus(str, Enum):
    DRAFT = "draft"
    GENERATING = "generating"
    READY = "ready"
    FAILED = "failed"
