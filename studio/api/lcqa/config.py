from typing import Literal

from pydantic import BaseModel, Field, model_validator

ROLES = ["parse", "search", "audit", "writer", "exam", "judge", "review"]


class Plan(BaseModel):
    title: str = Field(min_length=1, max_length=160)
    area: str = Field(min_length=1, max_length=200)
    instructions: str = ""
    mode: Literal["target", "fixed", "continuous"] = "target"
    target: int = Field(default=10, ge=1, le=100000)
    stop: Literal["collect", "write", "judge", "done"] = "done"
    source: Literal["web", "local", "demo"] = "web"
    docs: list[str] = []
    lang: str = "中文"
    kind: Literal["auto", "short", "choice"] = "auto"
    minimum: int = Field(16000, ge=1, le=10000000)
    priority: int = Field(2, ge=1, le=3)
    concurrency: int = Field(3, ge=1, le=32)
    retries: int = Field(3, ge=0, le=10)
    max_packs: int | None = Field(None, ge=1)
    max_calls: int | None = Field(None, ge=1)
    budget: float | None = Field(None, gt=0, allow_inf_nan=False)
    minutes: float | None = Field(None, gt=0, allow_inf_nan=False)
    prefer: str = ""
    allow: str = ""
    deny: str = ""
    since: str = ""
    until: str = ""
    filetype: str = "不限"
    rules: dict[str, Literal["must", "prefer", "ignore"]] = {}

    @model_validator(mode="after")
    def validate_inputs(self):
        if self.source == "local" and not self.docs:
            raise ValueError("请选择本地材料")
        if self.since and self.until and self.since > self.until:
            raise ValueError("结束日期早于开始日期")
        return self


class Provider(BaseModel):
    id: str = Field(min_length=1)
    name: str = Field(min_length=1)
    url: str
    enabled: bool = True
    key: str = ""
    limit: int = Field(4, ge=1, le=64)
    protocol: Literal["chat", "responses"] = "chat"


class Model(BaseModel):
    id: str
    provider: str
    name: str = Field(min_length=1)
    window: int = Field(128000, ge=2048, le=10000000)
    reserve: int = Field(4096, ge=256)
    encoding: Literal["cl100k_base", "o200k_base"] = "cl100k_base"
    input: float | None = Field(None, ge=0)
    output: float | None = Field(None, ge=0)
    reasoning: bool = False
    tools: bool = True
    vision: bool = False


class Binding(BaseModel):
    model: str = ""
    backup: str = ""
    effort: str = ""


class Settings(BaseModel):
    providers: list[Provider] = []
    models: list[Model] = []
    bindings: dict[str, Binding] = {}
    search_url: str = "https://api.search.brave.com/res/v1/web/search"
    search_key: str = ""
    search_kind: Literal["brave", "searxng"] = "brave"

    @model_validator(mode="after")
    def check_links(self):
        providers = {p.id for p in self.providers}
        models = {m.id for m in self.models}
        if len(providers) != len(self.providers) or len(models) != len(self.models):
            raise ValueError("服务商或模型 ID 重复")
        if any(m.provider not in providers for m in self.models):
            raise ValueError("存在未关联服务商的模型")
        for role, b in self.bindings.items():
            if role not in ROLES or any(
                k and k not in models for k in (b.model, b.backup)
            ):
                raise ValueError("需要重新绑定模型")
            if role == "exam" and b.backup:
                raise ValueError("独立评测不允许备用模型")
        return self


DEFAULT_RULES = {
    "license": "must",
    "complete": "must",
    "unique": "must",
    "length": "must",
    "cold": "prefer",
    "reasoning": "prefer",
    "detail": "prefer",
}
POINTS = {"collect": 1, "write": 2, "judge": 3, "done": 4}
ACTIVE = ["collect", "write", "judge", "review", "ablate"]
TERMINAL = ["done", "borderline", "rejected", "disputed", "failed", "revoked"]


class Pause(Exception):
    pass


class Reject(Exception):
    pass


class Empty(Exception):
    pass


class Delay(Exception):
    pass
