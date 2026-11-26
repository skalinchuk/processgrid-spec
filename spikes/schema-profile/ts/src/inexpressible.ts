/** A shape that a library cannot express, with the reason. */
export interface Inexpressible {
  readonly inexpressible: string;
}

export function inexpressible(reason: string): Inexpressible {
  return { inexpressible: reason };
}

export function isInexpressible(value: unknown): value is Inexpressible {
  return typeof value === "object" && value !== null && "inexpressible" in value;
}
