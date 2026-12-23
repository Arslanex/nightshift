from pydantic import BaseModel, ConfigDict


class InModel(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, str_strip_whitespace=True)


class OutModel(BaseModel):
    model_config = ConfigDict(frozen=True, from_attributes=True)
