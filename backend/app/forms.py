import re
from datetime import date
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, Field, ValidationInfo, field_validator, model_validator


from .i18n import t


class Choice(BaseModel):
    id: str = Field(pattern=r"^[a-z][a-z0-9_]*$", max_length=64)
    label: str = Field(max_length=120)

    @field_validator("label")
    @classmethod
    def clean_label(cls, value, info: ValidationInfo):
        if "\x00" in value or ((info.context or {}).get("publish", True) and not value.strip()):
            raise ValueError(t("errors.invalid_label"))
        return value.strip()


class FormField(Choice):
    kind: Literal["text", "long_text", "number", "date", "boolean", "select"]
    required: bool = True
    choices: list[Choice] = Field(default_factory=list, max_length=30)

    @model_validator(mode="after")
    def validate_choices(self):
        ids = {choice.id for choice in self.choices}
        if self.kind == "select" and (not ids or len(ids) != len(self.choices)):
            raise ValueError(t("errors.invalid_choices"))
        if self.kind != "select" and ids:
            raise ValueError(t("errors.choices_not_supported"))
        return self


def validate_definition(values, *, publish=True):
    fields = [FormField.model_validate(value, context={"publish": publish}) for value in values]
    if (publish and not fields) or len({field.id for field in fields}) != len(fields):
        raise ValueError(t("errors.duplicate_fields"))
    return [field.model_dump() for field in fields]


def validate_answer(field, value):
    kind = field["kind"]
    if value is None or (isinstance(value, str) and not value.strip()):
        if not field["required"]:
            return None
        raise ValueError(t("errors.answer_required"))
    if kind == "boolean":
        if type(value) is not bool:
            raise ValueError(t("errors.invalid_boolean"))
        return value
    if not isinstance(value, str) or "\x00" in value:
        raise ValueError(t("errors.invalid_answer"))
    value = value.strip()
    if kind == "select":
        if value not in {choice["id"] for choice in field["choices"]}:
            raise ValueError(t("errors.invalid_selection"))
    elif kind == "date":
        try:
            if not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
                raise ValueError
            return date.fromisoformat(value).isoformat()
        except ValueError:
            raise ValueError(t("errors.invalid_date")) from None
    elif kind == "number":
        if not re.fullmatch(r"[+-]?[0-9]{1,12}(\.[0-9]{1,6})?", value):
            raise ValueError(t("errors.invalid_number"))
        return format(Decimal(value).normalize(), "f")
    else:
        limit = 2000 if kind == "long_text" else 200
        if len(value) > limit:
            raise ValueError(t("errors.answer_too_long", limit=limit))
    return value


def validate_answers(definition, values):
    if values.keys() - {field["id"] for field in definition}:
        raise ValueError(t("errors.unknown_answers"))
    return {field["id"]: validate_answer(field, values.get(field["id"])) for field in definition}
