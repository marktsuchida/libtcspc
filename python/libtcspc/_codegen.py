# This file is part of libtcspc
# Copyright 2019-2026 Board of Regents of the University of Wisconsin System
# SPDX-License-Identifier: MIT

from dataclasses import dataclass

from . import _cpp_utils
from ._access import AccessTag
from ._cpp_utils import (
    _CppExpression,
    _CppIdentifier,
    _CppTypeName,
    _quote_string,
)
from ._param import Param, ParamArith


@dataclass(frozen=True)
class _CodeGenerationContext:
    context_varname: _CppIdentifier
    params_varname: _CppIdentifier
    sinks_varname: _CppIdentifier

    def _param_leaf(self, p: Param) -> str:
        return f"{self.params_varname}.{p._cpp_identifier()}"

    def u64_expression(
        self, p: Param[int] | int | ParamArith[int]
    ) -> _CppExpression:
        if isinstance(p, Param):
            return _CppExpression(self._param_leaf(p))
        if isinstance(p, ParamArith):
            return _CppExpression(
                p._cpp_expression(
                    lambda x: self._param_leaf(x)
                    if isinstance(x, Param)
                    else f"tcspc::u64{{{x}uLL}}"
                )
            )
        if p < 0:
            raise ValueError("non-negative value required")
        return _CppExpression(f"tcspc::u64{{{p}uLL}}")

    def size_t_expression(
        self, p: Param[int] | int | ParamArith[int]
    ) -> _CppExpression:
        if isinstance(p, Param):
            return _CppExpression(self._param_leaf(p))
        if isinstance(p, ParamArith):
            return _CppExpression(
                p._cpp_expression(
                    lambda x: self._param_leaf(x)
                    if isinstance(x, Param)
                    else f"std::size_t{{{x}uLL}}"
                )
            )
        if p < 0:
            raise ValueError("non-negative value required")
        return _CppExpression(f"std::size_t{{{p}uLL}}")

    def string_expression(
        self, p: Param[str] | str | ParamArith[str]
    ) -> _CppExpression:
        if isinstance(p, Param):
            return _CppExpression(self._param_leaf(p))
        if isinstance(p, ParamArith):

            def _str_leaf(x: Param | int | str) -> str:
                if isinstance(x, Param):
                    return self._param_leaf(x)
                return str(
                    _cpp_utils._quote_string(
                        x if isinstance(x, str) else str(x)
                    )
                )

            return _CppExpression(p._cpp_expression(_str_leaf))
        return _cpp_utils._quote_string(p)

    def bool_expression(self, p: Param[bool] | bool) -> _CppExpression:
        if isinstance(p, Param):
            return _CppExpression(
                f"{self.params_varname}.{p._cpp_identifier()}"
            )
        return _CppExpression("true" if p else "false")

    def tracker_expression(
        self, access_type: _CppTypeName, access_tag: AccessTag
    ) -> _CppExpression:
        return _CppExpression(
            f"{self.context_varname}->tracker<{access_type}>({_quote_string(access_tag.tag)})"
        )
