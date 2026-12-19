"""
Feature girdi ve çıktı şemalarının ortak tabanı. JSON alan adları API sözleşmesidir.

*In bilinmeyen alanı reddeder ve değişmez. *Out fazla alanı reddeder. Zaman JSON'da ISO 8601 UTC `Z` yazılır.
"""

from datetime import UTC, date, datetime

from pydantic import BaseModel, ConfigDict, SerializerFunctionWrapHandler, model_serializer

class FeatureIn(BaseModel):
    """Bilinmeyen alanı reddeden, değiştirilemez girdi tabanı."""

    model_config = ConfigDict(extra="forbid", frozen=True)


class FeatureOut(BaseModel):
    """Elle kurulan çıktı tabanı; zamanları JSON'da ISO 8601 UTC `Z` yazar."""

    model_config = ConfigDict(extra="forbid")

    @model_serializer(mode="wrap", when_used="json")
    def _serialize_times(self, handler: SerializerFunctionWrapHandler):
        data = handler(self)
        own = {f for d in type(self).__pydantic_decorators__.field_serializers.values() for f in d.info.fields}
        for name in type(self).model_fields.keys() - own:
            value = getattr(self, name)
            if name in data and isinstance(value, datetime):
                data[name] = _utc_text(value)
            elif name in data and isinstance(value, date):
                data[name] = value.isoformat()
        return data


def _utc_text(value: datetime) -> str:
    if value.tzinfo is None:
        value = value.replace(tzinfo=UTC)
    return value.astimezone(UTC).isoformat(timespec="seconds").replace("+00:00", "Z")
