from __future__ import annotations

import copy
import json
from datetime import datetime
from enum import Enum
from typing import Any, get_args, get_origin, get_type_hints


class _FieldInfo:
    def __init__(self, default: Any = None, default_factory: Any = None, **_: Any) -> None:
        self.default = default
        self.default_factory = default_factory


def Field(default: Any = None, default_factory: Any = None, **kwargs: Any) -> _FieldInfo:
    return _FieldInfo(default=default, default_factory=default_factory, **kwargs)


def _to_jsonable(value: Any) -> Any:
    if isinstance(value, BaseModel):
        return value.model_dump(mode="json")
    if isinstance(value, Enum):
        return value.value
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, list):
        return [_to_jsonable(v) for v in value]
    if isinstance(value, dict):
        return {k: _to_jsonable(v) for k, v in value.items()}
    return value


def _coerce(annotation: Any, value: Any) -> Any:
    if value is None or annotation is Any:
        return value

    origin = get_origin(annotation)
    args = get_args(annotation)

    if origin is list and args:
        return [_coerce(args[0], v) for v in value]
    if origin is dict and len(args) == 2:
        return {k: _coerce(args[1], v) for k, v in value.items()}
    if args and type(None) in args:  # Optional / Union[..., None]
        non_none = [a for a in args if a is not type(None)]
        if non_none:
            return _coerce(non_none[0], value)

    try:
        if isinstance(annotation, type) and issubclass(annotation, BaseModel) and isinstance(value, dict):
            return annotation(**value)
        if isinstance(annotation, type) and issubclass(annotation, Enum) and not isinstance(value, annotation):
            return annotation(value)
    except TypeError:
        return value
    return value


class BaseModel:
    def __init__(self, **data: Any) -> None:
        annotations = get_type_hints(self.__class__)
        for field, annotation in annotations.items():
            if field in data:
                value = data[field]
            else:
                default = getattr(self.__class__, field, None)
                if isinstance(default, _FieldInfo):
                    if default.default_factory is not None:
                        value = default.default_factory()
                    else:
                        value = copy.deepcopy(default.default)
                else:
                    value = copy.deepcopy(default)
            setattr(self, field, _coerce(annotation, value))

    def model_dump(self, mode: str | None = None) -> dict[str, Any]:
        out = {k: _to_jsonable(v) if mode == "json" else v for k, v in self.__dict__.items()}
        if mode == "json":
            return out
        return copy.deepcopy(out)

    def model_dump_json(self) -> str:
        return json.dumps(self.model_dump(mode="json"), ensure_ascii=False)

    def model_copy(self, deep: bool = False):
        return copy.deepcopy(self) if deep else copy.copy(self)

    @classmethod
    def model_validate(cls, data: Any):
        if isinstance(data, cls):
            return data
        if isinstance(data, dict):
            return cls(**data)
        raise TypeError(f"Cannot validate {type(data)} into {cls.__name__}")
