"""Schemas and values of a small order domain, shared by the tests of the CEL prototype."""

from __future__ import annotations

from expressions.common.diagnostics import Json


def obj(properties: dict[str, Json], required: list[str] | None = None) -> dict[str, Json]:
    """A closed object schema; every property is required unless `required` says otherwise."""
    names: list[Json] = list(properties) if required is None else list(required)
    return {
        "type": "object",
        "properties": properties,
        "required": names,
        "additionalProperties": False,
    }


STR: Json = {"type": "string"}
INT: Json = {"type": "integer"}
NUM: Json = {"type": "number"}
BOOL: Json = {"type": "boolean"}

ITEM = obj({"sku": STR, "quantity": INT, "priceCents": INT, "backordered": BOOL})

SCHEMAS: dict[str, Json] = {
    "input": obj(
        {
            "id": STR,
            "status": {"type": "string", "enum": ["open", "pending", "shipped", "closed"]},
            "totalCents": INT,
            "weight": NUM,
            "vip": BOOL,
            "items": {"type": "array", "items": ITEM},
            "tags": {"type": "array", "items": STR},
            "note": STR,
            "closedAt": {"type": ["string", "null"]},
            "createdAt": STR,
            "code": STR,
            "customer": obj(
                {
                    "name": STR,
                    "email": STR,
                    "address": obj({"city": STR, "postcode": STR}, ["city"]),
                },
                ["name", "email"],
            ),
            "payment": {
                "oneOf": [
                    obj({"method": {"type": "string", "const": "card"}, "last4": STR}),
                    obj({"method": {"type": "string", "const": "bank"}, "iban": STR}),
                    obj(
                        {
                            "method": {"type": "string", "const": "voucher"},
                            "last4": STR,
                            "code": STR,
                        },
                        ["method", "code"],
                    ),
                ]
            },
            "attributes": {"type": "object", "additionalProperties": STR},
            "anything": {"description": "A value without a type."},
        },
        [
            "id",
            "status",
            "totalCents",
            "weight",
            "vip",
            "items",
            "tags",
            "closedAt",
            "createdAt",
            "code",
            "customer",
            "payment",
            "attributes",
            "anything",
        ],
    ),
    "state": obj({"rates": {"type": "object", "additionalProperties": NUM}, "limit": INT}),
    "steps": obj(
        {
            "checkout": obj(
                {
                    "output": obj(
                        {
                            "status": {"type": "string", "enum": ["active", "overdue"]},
                            "lateFee": NUM,
                        }
                    )
                }
            ),
            "check-stock": obj({"output": obj({"available": BOOL})}),
        }
    ),
    "trigger": obj({"previousFireTime": {"type": ["string", "null"]}, "firedAt": STR}),
}

VALUES: dict[str, Json] = {
    "input": {
        "id": "O-17",
        "status": "open",
        "totalCents": 12500,
        "weight": 2.5,
        "vip": True,
        "items": [
            {"sku": "A-1", "quantity": 2, "priceCents": 1250, "backordered": False},
            {"sku": "B-2", "quantity": 1, "priceCents": 400, "backordered": True},
        ],
        "tags": ["urgent", "billing"],
        "note": "Leave at the door.",
        "closedAt": None,
        "createdAt": "2026-03-01T09:30:00Z",
        "code": "42",
        "customer": {"name": "Ann", "email": "ann@example.org", "address": {"city": "Leeds"}},
        "payment": {"method": "card", "last4": "4242"},
        "attributes": {"colour": "red"},
        "anything": [1, "two"],
    },
    "state": {"rates": {"EUR": 1.08, "GBP": 0.86}, "limit": 3},
    "steps": {
        "checkout": {"output": {"status": "active", "lateFee": 0.92}},
        "check-stock": {"output": {"available": True}},
    },
    "trigger": {"previousFireTime": "2026-02-28T06:00:00Z", "firedAt": "2026-03-01T06:00:00Z"},
}
