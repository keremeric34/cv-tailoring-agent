"""Gemini API çağrısı. Başka bir sağlayıcıya geçmek için yalnızca bu dosya değişir."""
import json
import logging
import re
import time
from dataclasses import dataclass
from typing import Callable, TypeVar

import httpx2
from google import genai
# SDK bu sınıfları henüz herkese açık bir modülden sunmuyor (google-genai 3.12)
from google.genai._interactions_errors import APIConnectionError, APIError, APIStatusError
from pydantic import BaseModel, ValidationError

from . import config

log = logging.getLogger(__name__)
T = TypeVar("T", bound=BaseModel)

MAX_ATTEMPTS = 6
MAX_WAIT = 70.0
CONNECT_ATTEMPTS = 3
BUSY = {429, 500, 502, 503, 504}


class LLMError(Exception):
    """Kullanıcıya gösterilebilecek Türkçe hata."""


@dataclass
class Usage:
    input_tokens: int = 0
    output_tokens: int = 0  # düşünme token'ları dahil
    calls: int = 0
    waited: float = 0.0     # kota veya yoğunluk yüzünden beklenen saniye


def _transport() -> httpx2.BaseTransport:
    """Yalnızca IPv4 kullanır: bazı ağlarda Google'a IPv6 bağlantısı kopuyor ya da takılıyor."""
    return httpx2.HTTPTransport(local_address="0.0.0.0")


class LLM:
    """Her çalıştırma için bir tane oluşturulur; kullanımı toplar."""

    def __init__(self, on_wait: Callable[[str], None] = lambda _: None) -> None:
        if not config.API_KEY:
            raise LLMError("API anahtarı bulunamadı. .env dosyasına GEMINI_API_KEY yaz.")
        self.usage = Usage()
        self.on_wait = on_wait
        # Tekrar denemeyi aşağıda kendimiz yapıyoruz: ücretsiz katmanda beklenecek süreyi sunucu söyler
        self._client = genai.Client(
            api_key=config.API_KEY,
            http_options={
                "timeout": 300_000,
                "retry_options": {"attempts": 1},
                "httpx_client": httpx2.Client(transport=_transport(), timeout=httpx2.Timeout(300, connect=15)),
            },
        )

    def ask(self, system: str, user: str, schema: type[T], thinking: str | None = None) -> T:
        """Şemaya uygun yanıt ister. Yanıt şemaya uymazsa bir kez daha dener."""
        for _ in range(2):
            r = self._create(system, user, schema, thinking or config.THINKING)
            self.usage.calls += 1
            if r.usage:
                self.usage.input_tokens += r.usage.total_input_tokens or 0
                self.usage.output_tokens += (r.usage.total_output_tokens or 0) + (r.usage.total_thought_tokens or 0)
            if r.status == "incomplete":
                raise LLMError("Yanıt çok uzun oldu. Daha kısa bir CV veya ilan dene.")
            if r.status == "completed":
                try:
                    return schema.model_validate_json(r.output_text or "")
                except ValidationError:
                    pass
            log.warning("Kullanılamayan yanıt (durum: %s), tekrar deneniyor", r.status)
        raise LLMError("Model geçerli bir yanıt üretemedi. Tekrar dene.")

    def _create(self, system: str, user: str, schema: type[BaseModel], thinking: str):
        for attempt in range(1, MAX_ATTEMPTS + 1):
            try:
                return self._client.interactions.create(
                    model=config.MODEL,
                    system_instruction=system,
                    input=user,
                    response_format={"type": "text", "mime_type": "application/json",
                                     "schema": schema.model_json_schema()},
                    generation_config={"thinking_level": thinking,
                                       "max_output_tokens": config.MAX_TOKENS},
                    store=False,  # konuşma sunucuda saklanmasın
                )
            except APIStatusError as e:
                body = json.dumps(e.body) if isinstance(e.body, (dict, list)) else str(e.body or e.message)
                if e.status_code == 429 and re.search(r"per[ _]?day", body, re.I):
                    raise LLMError("Günlük ücretsiz kota doldu. Yarın tekrar dene.") from e
                if e.status_code in (401, 403) or "API key" in body or "API_KEY" in body:
                    raise LLMError("API anahtarı geçersiz ya da yetkisiz. .env dosyasını kontrol et.") from e
                if e.status_code not in BUSY:
                    raise LLMError(f"Gemini API hatası ({e.status_code}): {e.message[:300]}") from e
                if attempt == MAX_ATTEMPTS:
                    raise LLMError("Gemini şu an yoğun ya da kota sınırında. Birkaç dakika sonra tekrar dene.") from e
                self._wait(_retry_delay(body) or 2.0 ** attempt)
            except APIConnectionError as e:
                if attempt >= CONNECT_ATTEMPTS:
                    raise LLMError("Gemini API'sine ulaşılamadı. İnternet bağlantını kontrol et.") from e
                time.sleep(1)
            except APIError as e:
                raise LLMError(f"Gemini beklenmeyen bir yanıt verdi: {e.message[:300]}") from e

    def _wait(self, seconds: float) -> None:
        seconds = min(seconds + 1, MAX_WAIT)
        self.on_wait(f"Ücretsiz kota veya yoğunluk nedeniyle {seconds:.0f} sn bekleniyor")
        time.sleep(seconds)
        self.usage.waited += seconds


def _retry_delay(body: str) -> float | None:
    m = re.search(r'retryDelay\W+([\d.]+)s|retry in ([\d.]+)s', body)
    return float(m[1] or m[2]) if m else None
