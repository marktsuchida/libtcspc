# This file is part of libtcspc
# Copyright 2019-2026 Board of Regents of the University of Wisconsin System
# SPDX-License-Identifier: MIT

from __future__ import annotations

from abc import ABC
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Generic, TypeVar

from libtcspc._cpp_utils import (
    _CppIdentifier,
    _CppTypeName,
    _identifier_from_string,
)

T = TypeVar("T")


@dataclass(frozen=True)
class Param(Generic[T]):
    """Typed placeholder for a run-time parameter of a processing graph.

    Processing nodes, input streams, bucket sources, and acquisition
    readers accept `Param` instances in place of concrete values at
    graph-build time. At that point a `Param` only declares a named,
    typed slot to be filled in later; codegen substitutes a reference
    to a generated parameter struct. At execution time
    `ExecutionContext` binds each name to a concrete value supplied by
    the caller, falling back to ``default_value`` when the caller did
    not provide one.

    The generic parameter ``T`` is the Python-side type of the value
    (for example, ``int`` or ``str``). The C++ type used in the
    generated source is determined separately by the processor that
    declares the parameter.

    Parameters
    ----------
    name : str
        Name used to bind the parameter at run time. Must be unique
        within a graph.
    default_value : T or None
        Value used when no argument is supplied at execution time.
        ``None`` (the default) makes the parameter required.

    See Also
    --------
    :py:obj:`ExecutionContext`
        Binds `Param` placeholders to concrete values at run time.
    """

    name: str
    default_value: T | None = None

    def __post_init__(self) -> None:
        if not self.name:
            raise ValueError("Param name must not be empty")

    def _cpp_identifier(self) -> _CppIdentifier:
        return _identifier_from_string(self.name)

    def __add__(self, other: Param | ParamArith | int | str) -> ParamArith:
        return ParamArith("+", self, other)

    def __radd__(self, other: int | str) -> ParamArith:
        return ParamArith("+", other, self)

    def __sub__(self, other: Param | ParamArith | int) -> ParamArith:
        return ParamArith("-", self, other)

    def __rsub__(self, other: int) -> ParamArith:
        return ParamArith("-", other, self)

    def __mul__(self, other: Param | ParamArith | int) -> ParamArith:
        return ParamArith("*", self, other)

    def __rmul__(self, other: int) -> ParamArith:
        return ParamArith("*", other, self)

    def __floordiv__(self, other: Param | ParamArith | int) -> ParamArith:
        return ParamArith("//", self, other)

    def __rfloordiv__(self, other: int) -> ParamArith:
        return ParamArith("//", other, self)


@dataclass(frozen=True)
class ParamArith(Generic[T]):
    """Arithmetic expression over `Param` placeholders.

    Instances are produced by arithmetic operators on `Param` and
    ``ParamArith`` objects; you do not construct them directly.  The
    constituent `Param` objects are resolved individually at execution
    time and the expression is emitted as inline C++ arithmetic by the
    code generator.

    The generic parameter ``T`` is for static type checking only and
    is erased at runtime, following the same convention as `Param`.
    """

    _op: str
    _lhs: Param | ParamArith | int | str
    _rhs: Param | ParamArith | int | str

    def _parameters(self) -> list[Param]:
        """Return constituent Param objects, deduplicated by name."""
        seen: set[str] = set()
        result: list[Param] = []
        for p in _iter_leaf_params(self._lhs):
            if p.name not in seen:
                seen.add(p.name)
                result.append(p)
        for p in _iter_leaf_params(self._rhs):
            if p.name not in seen:
                seen.add(p.name)
                result.append(p)
        return result

    def _cpp_expression(
        self, leaf_fn: Callable[[Param | int | str], str]
    ) -> str:
        """Recursively build a C++ expression string."""

        def to_expr(x: Param | ParamArith | int | str) -> str:
            if isinstance(x, ParamArith):
                return x._cpp_expression(leaf_fn)
            return leaf_fn(x)

        cpp_op = {"+": "+", "-": "-", "*": "*", "//": "/"}[self._op]
        return f"({to_expr(self._lhs)} {cpp_op} {to_expr(self._rhs)})"

    def __add__(self, other: Param | ParamArith | int | str) -> ParamArith:
        return ParamArith("+", self, other)

    def __radd__(self, other: int | str) -> ParamArith:
        return ParamArith("+", other, self)

    def __sub__(self, other: Param | ParamArith | int) -> ParamArith:
        return ParamArith("-", self, other)

    def __rsub__(self, other: int) -> ParamArith:
        return ParamArith("-", other, self)

    def __mul__(self, other: Param | ParamArith | int) -> ParamArith:
        return ParamArith("*", self, other)

    def __rmul__(self, other: int) -> ParamArith:
        return ParamArith("*", other, self)

    def __floordiv__(self, other: Param | ParamArith | int) -> ParamArith:
        return ParamArith("//", self, other)

    def __rfloordiv__(self, other: int) -> ParamArith:
        return ParamArith("//", other, self)


def _iter_leaf_params(value: object) -> Iterable[Param]:
    """Yield the Param(s) contained in a value (Param, ParamArith, or other)."""
    if isinstance(value, Param):
        yield value
    elif isinstance(value, ParamArith):
        yield from value._parameters()


class _Parameterized(ABC):  # noqa: B024
    """
    Interface for any object that depends on parameters settable at run time.

    These are objects that constitute a ``Graph``, namely processing nodes
    (``Node``) or their auxiliary objects.

    The parameters are left unbound at compile time; values need to be supplied
    when creating an execution context from a compiled graph.
    """

    def _parameters(self) -> Sequence[tuple[Param, _CppTypeName]]:
        """
        Return the names, C++ types, and default values of the parameters of
        this object and any sub-objects.

        Returns
        -------
        Sequence[tuple[Param, _CppTypeName]]
            Parameters (name and optional default value) and their C++ types.
        """
        return ()

    def _param_encoders(self) -> Mapping[str, Callable[[Any], Any]]:
        """
        Return functions that transform user-supplied parameter values before
        they are bound to the generated ``Params`` struct.

        The returned mapping is keyed by `Param` name (globally unique within a
        graph). At execution time, a parameter present in the map has its value
        passed through the function before being set on the struct field;
        parameters absent from the map are bound unchanged.

        Returns
        -------
        Mapping[str, Callable[[Any], Any]]
            Map of `Param` name to value-encoding function. Default: empty (no
            encoders).
        """
        return {}
