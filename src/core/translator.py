"""翻译引擎抽象与多引擎实现。

支持的引擎:
- google: Google 翻译非官方 API（免费、无需 key，中国大陆需要代理）
- mymemory: MyMemory 免费 API（每天有额度，可直连）
- libre: LibreTranslate 公共实例（可选自建）
"""
from __future__ import annotations

import abc
import logging
import re
import urllib.parse
import requests

log = logging.getLogger(__name__)

_SESSION = requests.Session()
_SESSION.headers.update({"User-Agent": "Mozilla/5.0 GlobalTranslator/1.0"})
# 显式不读取系统/环境代理配置。如需走代理，调用 set_proxy。
_SESSION.trust_env = False

_PROXY: str = ""


def set_proxy(proxy: str) -> None:
    """全局设置代理。空字符串表示直连。"""
    global _PROXY
    _PROXY = proxy or ""
    if _PROXY:
        _SESSION.proxies = {"http": _PROXY, "https": _PROXY}
    else:
        _SESSION.proxies = {}


class TranslationError(Exception):
    """翻译失败。"""


class TranslationResult:
    __slots__ = ("text", "src_lang", "engine", "alternatives")

    def __init__(self, text: str, src_lang: str, engine: str, alternatives=None):
        self.text = text
        self.src_lang = src_lang or ""
        self.engine = engine
        self.alternatives = alternatives or []

    def __repr__(self) -> str:
        return f"<TranslationResult engine={self.engine!r} src={self.src_lang!r} text={self.text!r}>"


class BaseEngine(abc.ABC):
    name: str = "base"

    @abc.abstractmethod
    def translate(self, text: str, source: str, target: str) -> TranslationResult:
        ...

    @staticmethod
    def _detect_lang_by_unicode(text: str) -> str:
        """粗略基于 Unicode 区间判定语言。用于自动模式下的默认值。"""
        for ch in text:
            o = ord(ch)
            if 0x4E00 <= o <= 0x9FFF:
                return "zh"
            if 0x3040 <= o <= 0x30FF:
                return "ja"
            if 0xAC00 <= o <= 0xD7A3:
                return "ko"
            if 0x0400 <= o <= 0x04FF:
                return "ru"
            if 0x0600 <= o <= 0x06FF:
                return "ar"
        return "en"


class GoogleEngine(BaseEngine):
    """Google 翻译非官方 endpoint，免费、无需 key。

    默认端点需要直连 Google；在中国大陆需在设置中配置代理，或自行反代后修改 ENDPOINT。
    """
    name = "google"
    ENDPOINT = "https://translate.googleapis.com/translate_a/single"

    def translate(self, text: str, source: str, target: str) -> TranslationResult:
        if not text.strip():
            return TranslationResult("", "", self.name)
        sl = "auto" if source in ("", "auto") else source
        params = {
            "client": "gtx",
            "sl": sl,
            "tl": target,
            "dt": "t",
            "dt": "bd",
            "q": text,
        }
        try:
            r = _SESSION.get(self.ENDPOINT, params=params, timeout=8)
            r.raise_for_status()
            data = r.json()
        except Exception as e:
            raise TranslationError(f"Google 请求失败: {e}") from e

        try:
            chunks = [seg[0] for seg in data[0] if seg and seg[0]]
            translated = "".join(chunks)
            detected = data[2] if len(data) > 2 and data[2] else ""
            alts: list = []
            if len(data) > 5 and data[5]:
                for entry in data[5]:
                    if entry and len(entry) > 2 and entry[2]:
                        alts.append(entry[2][0])
        except Exception as e:
            raise TranslationError(f"Google 响应解析失败: {e}") from e

        if not translated:
            raise TranslationError("Google 返回空结果")
        return TranslationResult(translated, detected, self.name, alts[:5])


class MyMemoryEngine(BaseEngine):
    """MyMemory 免费 API，无需 key（有每日匿名额度）。

    单次查询限制 500 字符，超长文本自动分段翻译后拼接。
    """
    name = "mymemory"
    ENDPOINT = "https://api.mymemory.translated.net/get"
    MAX_QUERY_LEN = 480  # MyMemory 限制 500，留 20 字符余量

    def translate(self, text: str, source: str, target: str) -> TranslationResult:
        if not text.strip():
            return TranslationResult("", "", self.name)
        sl = source if source and source != "auto" else self._detect_lang_by_unicode(text)

        # 长文本分段翻译
        if len(text) > self.MAX_QUERY_LEN:
            return self._translate_long_text(text, sl, target)

        params = {"q": text, "langpair": "{0}|{1}".format(sl, target)}
        try:
            r = _SESSION.get(self.ENDPOINT, params=params, timeout=8)
            r.raise_for_status()
            data = r.json()
        except Exception as e:
            raise TranslationError(f"MyMemory 请求失败: {e}") from e
        if data.get("responseStatus") != 200:
            raise TranslationError(f"MyMemory 失败: {data.get('responseDetails', '未知错误')}")
        translated = data.get("responseData", {}).get("translatedText", "")
        if not translated:
            raise TranslationError("MyMemory 返回空结果")
        matches = data.get("matches") or []
        alts = [m.get("translation") for m in matches[:3] if m.get("translation") and m.get("translation") != translated]
        return TranslationResult(translated, sl, self.name, alts)

    def _translate_long_text(self, text: str, source: str, target: str) -> TranslationResult:
        """长文本分段翻译：按句子边界分割，每段不超过 MAX_QUERY_LEN。

        单段翻译失败时保留原文，不中断整体流程。
        """
        import re
        # 按句子分隔符分割，保留分隔符
        sentences = re.split(r'(?<=[.!?。！？；;\n])\s*', text)

        # 合并短句，使每段尽量接近 MAX_QUERY_LEN
        chunks: list = []
        current = ""
        for sent in sentences:
            if not sent:
                continue
            # 单句已超长，硬切
            if len(sent) > self.MAX_QUERY_LEN:
                if current:
                    chunks.append(current)
                    current = ""
                for i in range(0, len(sent), self.MAX_QUERY_LEN):
                    chunks.append(sent[i:i + self.MAX_QUERY_LEN])
                continue
            if len(current) + len(sent) + 1 > self.MAX_QUERY_LEN:
                if current:
                    chunks.append(current)
                current = sent
            else:
                current = (current + " " + sent).strip() if current else sent
        if current:
            chunks.append(current)

        log.info("MyMemory long text: %d chars → %d chunks", len(text), len(chunks))

        translated_parts: list = []
        for i, chunk in enumerate(chunks):
            params = {"q": chunk, "langpair": "{0}|{1}".format(source, target)}
            try:
                r = _SESSION.get(self.ENDPOINT, params=params, timeout=10)
                r.raise_for_status()
                data = r.json()
                if data.get("responseStatus") != 200:
                    log.warning("MyMemory chunk %d/%d failed: %s",
                                i + 1, len(chunks), data.get('responseDetails'))
                    translated_parts.append(chunk)  # 失败用原文
                else:
                    translated = data.get("responseData", {}).get("translatedText", "")
                    if not translated:
                        translated = chunk
                    translated_parts.append(translated)
            except Exception as e:
                log.warning("MyMemory chunk %d/%d request failed: %s",
                            i + 1, len(chunks), e)
                translated_parts.append(chunk)

        return TranslationResult(" ".join(translated_parts), source, self.name)


class LibreEngine(BaseEngine):
    """LibreTranslate 公共实例。可改 endpoint 到自建实例。"""
    name = "libre"

    def __init__(self, endpoint: str = "https://libretranslate.com", api_key: str = ""):
        self.endpoint = endpoint.rstrip("/")
        self.api_key = api_key

    def translate(self, text: str, source: str, target: str) -> TranslationResult:
        if not text.strip():
            return TranslationResult("", "", self.name)
        payload = {
            "q": text,
            "source": source or "auto",
            "target": target,
            "format": "text",
        }
        if self.api_key:
            payload["api_key"] = self.api_key
        try:
            r = _SESSION.post("{0}/translate".format(self.endpoint), json=payload, timeout=8)
            r.raise_for_status()
            data = r.json()
        except Exception as e:
            raise TranslationError(f"Libre 请求失败: {e}") from e
        translated = data.get("translatedText", "")
        if not translated:
            raise TranslationError("Libre 返回空结果")
        return TranslationResult(translated, source, self.name)


ENGINES = {
    "google": GoogleEngine(),
    "mymemory": MyMemoryEngine(),
}


def get_engine(name: str, libre_endpoint: str = "", libre_api_key: str = "") -> BaseEngine:
    if name == "libre":
        return LibreEngine(libre_endpoint or "https://libretranslate.com", libre_api_key)
    if name not in ENGINES:
        raise TranslationError(f"未知引擎: {name}")
    return ENGINES[name]


def _is_same_language(src_code: str, dst_code: str) -> bool:
    """判断两个语言代码是否视为同一语言（例如 zh 与 zh-CN 视为同语言）。"""
    s = (src_code or "").lower().split("-")[0]
    d = (dst_code or "").lower().split("-")[0]
    return bool(s) and s == d


# 粘连英文检测：连续 10+ 个字母（无空格、无标点）视为粘连
_CONCAT_EN_RE = re.compile(r'[A-Za-z]{10,}')
_WORDNINJA = None


def _split_concatenated_english(text: str) -> str:
    """分割粘连的英文单词。

    RapidOCR 识别英文时经常把多个单词粘连在一起
    （如 'Foreignstudentsplayhardbeforetheygotocollege'），
    MyMemory 无法识别粘连单词，直接返回原文。

    用 wordninja 基于词频切分，让翻译引擎能正确处理。
    """
    global _WORDNINJA
    if _WORDNINJA is None:
        try:
            import wordninja
            _WORDNINJA = wordninja
        except ImportError:
            log.warning("wordninja not installed, concatenated English won't be split")
            _WORDNINJA = False
            return text
    if _WORDNINJA is False:
        return text

    def replace_match(m):
        word = m.group(0)
        parts = _WORDNINJA.split(word)
        if len(parts) > 1:
            return ' '.join(parts)
        return word

    return _CONCAT_EN_RE.sub(replace_match, text)


def translate(text: str, source: str, target: str, engine: str = "mymemory",
              libre_endpoint: str = "", libre_api_key: str = "") -> TranslationResult:
    # 预处理：分割粘连英文（OCR 识别英文时常见）
    if source in ("en", "auto", "") and any('a' <= c.lower() <= 'z' for c in text):
        text = _split_concatenated_english(text)

    # 检测文本真实语言；若与目标语言相同，跳过翻译避免出现"原文=译文"
    detected = BaseEngine._detect_lang_by_unicode(text)
    if detected and _is_same_language(detected, target):
        log.info("skip translation: detected=%s target=%s (same language)", detected, target)
        return TranslationResult(text, detected, "skip")
    eng = get_engine(engine, libre_endpoint, libre_api_key)
    return eng.translate(text, source, target)


LANG_LABELS = {
    "auto": "自动检测",
    "zh": "中文",
    "en": "英文",
    "ja": "日文",
    "ko": "韩文",
    "fr": "法文",
    "de": "德文",
    "es": "西班牙文",
    "ru": "俄文",
    "ar": "阿拉伯文",
    "it": "意大利文",
    "pt": "葡萄牙文",
}

