from __future__ import annotations

import asyncio
import inspect
import json
import re
from dataclasses import dataclass
from datetime import datetime
from enum import Enum
from typing import Any, get_type_hints
from urllib.parse import parse_qs, urlparse


class HTTPException(Exception):
    def __init__(self, status_code: int, detail: str):
        super().__init__(detail)
        self.status_code = status_code
        self.detail = detail


@dataclass
class _Route:
    method: str
    path: str
    regex: re.Pattern[str]
    params: list[str]
    handler: Any


class FastAPI:
    def __init__(self, title: str = "", version: str = "") -> None:
        self.title = title
        self.version = version
        self.routes: list[_Route] = []
        self.startup_handlers: list[Any] = []

    def add_middleware(self, *_: Any, **__: Any) -> None:
        return

    def mount(self, *_: Any, **__: Any) -> None:
        return

    def on_event(self, event_type: str):
        def decorator(fn):
            if event_type == "startup":
                self.startup_handlers.append(fn)
            return fn

        return decorator

    def get(self, path: str, **_: Any):
        def decorator(fn):
            self._register("GET", path, fn)
            return fn

        return decorator

    def post(self, path: str, **_: Any):
        def decorator(fn):
            self._register("POST", path, fn)
            return fn

        return decorator

    def put(self, path: str, **_: Any):
        def decorator(fn):
            self._register("PUT", path, fn)
            return fn

        return decorator

    def _register(self, method: str, path: str, fn: Any) -> None:
        params: list[str] = []

        def repl(match: re.Match[str]) -> str:
            params.append(match.group(1))
            return rf"(?P<{match.group(1)}>[^/]+)"

        expr = "^" + re.sub(r"\{([^}]+)\}", repl, path) + "$"
        self.routes.append(_Route(method=method, path=path, regex=re.compile(expr), params=params, handler=fn))

    async def run_startup(self) -> None:
        for fn in self.startup_handlers:
            out = fn()
            if inspect.isawaitable(out):
                await out

    async def handle_http(self, method: str, raw_path: str, body: bytes) -> tuple[int, dict[str, str], bytes]:
        parsed = urlparse(raw_path)
        path = parsed.path
        query = parse_qs(parsed.query)

        for route in self.routes:
            if route.method != method:
                continue
            match = route.regex.match(path)
            if not match:
                continue
            try:
                kwargs = self._build_kwargs(route.handler, match.groupdict(), query, body)
                result = route.handler(**kwargs)
                if inspect.isawaitable(result):
                    result = await result
                payload = self._serialize(result)
                data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
                return 200, {"content-type": "application/json; charset=utf-8"}, data
            except HTTPException as exc:
                data = json.dumps({"detail": exc.detail}, ensure_ascii=False).encode("utf-8")
                return exc.status_code, {"content-type": "application/json; charset=utf-8"}, data
            except Exception as exc:  # pragma: no cover
                data = json.dumps({"detail": str(exc)}, ensure_ascii=False).encode("utf-8")
                return 500, {"content-type": "application/json; charset=utf-8"}, data

        data = json.dumps({"detail": "Not Found"}).encode("utf-8")
        return 404, {"content-type": "application/json; charset=utf-8"}, data

    def _build_kwargs(self, fn: Any, path_params: dict[str, str], query: dict[str, list[str]], body: bytes) -> dict[str, Any]:
        sig = inspect.signature(fn)
        type_hints = get_type_hints(fn)
        kwargs: dict[str, Any] = {}
        body_obj: dict[str, Any] = {}
        if body:
            body_obj = json.loads(body.decode("utf-8"))

        for name, param in sig.parameters.items():
            ann = type_hints.get(name, param.annotation)
            if name in path_params:
                val = path_params[name]
                if ann is int:
                    kwargs[name] = int(val)
                else:
                    kwargs[name] = val
                continue
            if name in query:
                raw = query[name][0]
                if ann is int:
                    kwargs[name] = int(raw)
                else:
                    kwargs[name] = raw
                continue
            if body:
                ann = type_hints.get(name, param.annotation)
                if ann is inspect._empty or ann is dict:
                    kwargs[name] = body_obj
                else:
                    kwargs[name] = ann(**body_obj)
            elif param.default is not inspect._empty:
                kwargs[name] = param.default
        return kwargs

    def _serialize(self, value: Any) -> Any:
        if value is None:
            return None
        if isinstance(value, (str, int, float, bool)):
            return value
        if isinstance(value, Enum):
            return value.value
        if isinstance(value, datetime):
            return value.isoformat()
        if hasattr(value, "model_dump"):
            return self._serialize(value.model_dump(mode="json"))
        if isinstance(value, list):
            return [self._serialize(v) for v in value]
        if isinstance(value, dict):
            return {k: self._serialize(v) for k, v in value.items()}
        if hasattr(value, "__dict__"):
            return self._serialize(value.__dict__)
        return str(value)
