"""The shared type shapes written as Pydantic v2 types.

Each entry of `SHAPES` maps a shape identifier from `shapes.md` to the Python type that
expresses it, or to an `Inexpressible` record that says why Pydantic cannot express it.
Models are written the way an author would write them, with Pydantic's defaults unless
the shape is about a setting.
"""

from __future__ import annotations

import datetime
import uuid
from dataclasses import dataclass
from decimal import Decimal
from enum import IntEnum, StrEnum
from typing import Annotated, Any, Literal

from pydantic import (
    AfterValidator,
    AnyUrl,
    BaseModel,
    ConfigDict,
    EmailStr,
    Field,
)
from pydantic.alias_generators import to_camel


@dataclass(frozen=True)
class Inexpressible:
    """A shape the library cannot express, with the reason."""

    reason: str


# --- objects and fields -------------------------------------------------------------


class Camel(BaseModel):
    """Python names in snake_case, JSON names in camelCase, as the other libraries write them."""

    model_config = ConfigDict(alias_generator=to_camel, validate_by_name=True)


class Person(BaseModel):
    name: str
    age: int


class OptionalFieldNoNull(BaseModel):
    """`nickname` may be left out; when present it is a string."""

    name: str
    nickname: str = Field(default="")


class NullableField(Camel):
    name: str
    middle_name: str | None


class OptionalNullableField(Camel):
    name: str
    middle_name: str | None = None


class Address(BaseModel):
    street: str
    city: str


class Customer(BaseModel):
    name: str
    address: Address


class CustomerMaybeAddress(BaseModel):
    name: str
    address: Address | None


class Closed(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str


class Open(BaseModel):
    model_config = ConfigDict(extra="allow")
    name: str


class Envelope(BaseModel):
    kind: str
    payload: Any


# --- enums and literals ---------------------------------------------------------------


class Colour(StrEnum):
    RED = "red"
    GREEN = "green"
    BLUE = "blue"


class Priority(IntEnum):
    LOW = 1
    MEDIUM = 2
    HIGH = 3


# --- arrays ---------------------------------------------------------------------------


class Item(BaseModel):
    sku: str
    quantity: int


# --- maps -----------------------------------------------------------------------------

LowerKey = Annotated[str, Field(pattern=r"^[a-z]+$")]

# --- unions ---------------------------------------------------------------------------


class Cat(BaseModel):
    kind: Literal["cat"]
    lives: int


class Dog(BaseModel):
    kind: Literal["dog"]
    good: bool


Pet = Annotated[Cat | Dog, Field(discriminator="kind")]


class Created(BaseModel):
    type: Literal["created"]
    id: str


class Deleted(BaseModel):
    type: Literal["deleted"]
    id: str
    reason: str


class EventRecord(BaseModel):
    at: datetime.datetime
    event: Annotated[Created | Deleted, Field(discriminator="type")]


class ByEmail(BaseModel):
    email: str


class ByPhone(BaseModel):
    phone: str


# --- recursion ------------------------------------------------------------------------


class TreeNode(BaseModel):
    value: int
    children: list[TreeNode]


class ListNode(BaseModel):
    value: int
    next: ListNode | None


# --- numbers --------------------------------------------------------------------------


class Money(BaseModel):
    amount: Annotated[Decimal, Field(max_digits=12, decimal_places=2)]
    currency: Annotated[str, Field(pattern=r"^[A-Z]{3}$")]


class Steps(BaseModel):
    step: Annotated[int, Field(multiple_of=5)]
    price: Annotated[float, Field(multiple_of=0.01)]


# --- defaults and metadata ------------------------------------------------------------


class Settings(BaseModel):
    retries: int = 3
    mode: Literal["fast", "safe"] = "fast"
    tags: list[str] = Field(default_factory=list)


class Documented(BaseModel):
    """A product offered for sale."""

    model_config = ConfigDict(title="Product")
    name: str = Field(title="Name", description="The name shown to customers.")
    price: float = Field(title="Price", description="The price in the shop's currency.")


class WithDeprecated(Camel):
    name: str
    legacy_code: str | None = Field(default=None, deprecated=True)


class WithReadOnly(BaseModel):
    # Pydantic has no read-only marker for a field; the keyword is added explicitly.
    id: str = Field(json_schema_extra={"readOnly": True})
    name: str


# --- generics and composition ---------------------------------------------------------


class Page[T](Camel):
    items: list[T]
    total: int
    next_cursor: str | None


class User(BaseModel):
    id: str
    name: str


class Order(BaseModel):
    id: str
    amount: float


class Dashboard(BaseModel):
    users: Page[User]
    orders: Page[Order]


class Base(BaseModel):
    id: str
    created: datetime.datetime


class Derived(Base):
    name: str


class Named(BaseModel):
    name: str


class Aged(BaseModel):
    age: int


class NamedAndAged(Named, Aged):
    """The intersection of `Named` and `Aged`, written as multiple inheritance."""


def _even(value: int) -> int:
    if value % 2:
        msg = "must be even"
        raise ValueError(msg)
    return value


SHAPES: dict[str, object] = {
    "string": str,
    "integer": int,
    "number": float,
    "boolean": bool,
    "null": None,
    "object-required-fields": Person,
    "optional-field": OptionalFieldNoNull,
    "nullable-field": NullableField,
    "optional-nullable-field": OptionalNullableField,
    "nested-object": Customer,
    "nullable-nested-object": CustomerMaybeAddress,
    "extra-forbidden": Closed,
    "extra-allowed": Open,
    "unknown-value": Envelope,
    "string-enum": Colour,
    "integer-enum": Priority,
    "string-literal": Literal["v1"],
    "literal-union-mixed": Literal["auto", 0],
    "array-of-strings": list[str],
    "array-of-objects": list[Item],
    "tuple": tuple[str, int],
    "tuple-with-rest": Inexpressible(
        "Pydantic does not implement unpacking in tuple types (PEP 646): it reads "
        "tuple[str, *tuple[int, ...]] as tuple[str, tuple[int, ...]], a pair whose second "
        "item is an array, and validates accordingly. No other Python type expresses a "
        "fixed head followed by a variadic tail of another type."
    ),
    "array-length": Annotated[list[str], Field(min_length=1, max_length=10)],
    "array-unique": set[str],
    "string-map": dict[str, int],
    "map-of-objects": dict[str, Item],
    "map-key-pattern": dict[LowerKey, int],
    "discriminated-union": Pet,
    "discriminated-union-field": EventRecord,
    "primitive-union": str | int,
    "untagged-object-union": ByEmail | ByPhone,
    "recursive-tree": TreeNode,
    "recursive-linked-list": ListNode,
    "date": datetime.date,
    "time": datetime.time,
    "date-time": datetime.datetime,
    "duration": datetime.timedelta,
    "email": EmailStr,
    "uri": AnyUrl,
    "uuid": uuid.UUID,
    "bytes": bytes,
    "decimal": Decimal,
    "money": Money,
    "numeric-bounds-inclusive": Annotated[int, Field(ge=0, le=100)],
    "numeric-bounds-exclusive": Annotated[float, Field(gt=0, lt=1)],
    "multiple-of": Steps,
    "constrained-integer": Annotated[int, Field(ge=1, le=2147483647)],
    "string-length": Annotated[str, Field(min_length=1, max_length=64)],
    "string-pattern": Annotated[str, Field(pattern=r"^[a-z][a-z0-9-]*$")],
    "string-pattern-unicode": Annotated[str, Field(pattern=r"^\p{L}+$")],
    "defaults": Settings,
    "descriptions-titles": Documented,
    "deprecated-field": WithDeprecated,
    "read-only-field": WithReadOnly,
    "generic-page": Page[Item],
    "generic-two-instances": Dashboard,
    "inheritance": Derived,
    "intersection": NamedAndAged,
    "refinement": Annotated[int, AfterValidator(_even)],
}
