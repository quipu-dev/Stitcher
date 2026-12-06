import ast
import logging
from pathlib import Path
from typing import cast, Any, Optional, Union

import griffe
from griffe import AliasResolutionError

from stitcher.spec import (
    ModuleDef,
    LanguageParserProtocol,
    FunctionDef,
    ClassDef,
    Attribute,
    Argument,
    ArgumentKind,
    SourceLocation,
)


class GriffePythonParser(LanguageParserProtocol):
    def parse(self, source_code: str, file_path: str = "") -> ModuleDef:
        try:
            ast.parse(source_code)
        except SyntaxError as e:
            raise ValueError(f"Syntax error in {file_path}: {e}") from e

        module_name = file_path.replace("/", ".").replace(".py", "") or "module"
        path_obj = Path(file_path) if file_path else None
        griffe_module = griffe.visit(
            module_name, filepath=cast(Any, path_obj), code=source_code
        )
        return self._map_module(griffe_module, file_path)

    def _map_module(self, gm: griffe.Module, file_path: str) -> ModuleDef:
        functions = []
        classes = []
        attributes = []

        for member in gm.members.values():
            if member.is_alias:
                attributes.append(self._map_alias(cast(griffe.Alias, member)))
            elif member.is_function:
                functions.append(self._map_function(cast(griffe.Function, member)))
            elif member.is_class:
                classes.append(self._map_class(cast(griffe.Class, member)))
            elif member.is_attribute:
                if "property" in getattr(member, "labels", set()):
                    functions.append(
                        self._map_property(cast(griffe.Attribute, member))
                    )
                else:
                    attributes.append(
                        self._map_attribute(cast(griffe.Attribute, member))
                    )

        return ModuleDef(
            file_path=file_path,
            functions=functions,
            classes=classes,
            attributes=attributes,
        )

    def _extract_location(
        self, obj: Union[griffe.Object, griffe.Alias]
    ) -> Optional[SourceLocation]:
        try:
            if obj.lineno:
                end_lineno = getattr(obj, "end_lineno", None) or obj.lineno
                return SourceLocation(
                    lineno=obj.lineno,
                    col_offset=0,
                    end_lineno=end_lineno,
                    end_col_offset=0,
                )
        except (AliasResolutionError, KeyError):
            pass
        except Exception as e:
            logging.getLogger(__name__).warning(
                f"Unexpected error extracting location for {obj.name}: {e}"
            )
        return None

    def _map_class(self, gc: griffe.Class) -> ClassDef:
        methods = []
        attributes = []
        for member in gc.members.values():
            if member.is_alias:
                attributes.append(self._map_alias(cast(griffe.Alias, member)))
            elif member.is_function:
                methods.append(self._map_function(cast(griffe.Function, member)))
            elif member.is_attribute:
                if "property" in getattr(member, "labels", set()):
                    methods.append(
                        self._map_property(cast(griffe.Attribute, member))
                    )
                else:
                    attributes.append(
                        self._map_attribute(cast(griffe.Attribute, member))
                    )
        return ClassDef(
            name=gc.name,
            bases=[str(b) for b in gc.bases],
            decorators=[str(d.value) for d in gc.decorators],
            attributes=attributes,
            methods=methods,
            location=self._extract_location(gc),
        )

    def _map_property(self, ga: griffe.Attribute) -> FunctionDef:
        return FunctionDef(
            name=ga.name,
            args=[],
            decorators=["property"],
            is_property=True,
            location=self._extract_location(ga),
        )

    def _map_attribute(self, ga: griffe.Attribute) -> Attribute:
        return Attribute(
            name=ga.name,
            annotation=str(ga.annotation) if ga.annotation else None,
            value=str(ga.value) if ga.value else None,
            location=self._extract_location(ga),
        )

    def _map_alias(self, ga: griffe.Alias) -> Attribute:
        return Attribute(
            name=ga.name,
            alias_target=ga.target_path,
            location=self._extract_location(ga),
        )

    def _map_function(self, gf: griffe.Function) -> FunctionDef:
        overload_locations = [
            location
            for location in (
                self._extract_location(overload)
                for overload in (getattr(gf, "overloads", None) or [])
            )
            if location is not None
        ]
        return FunctionDef(
            name=gf.name,
            args=[self._map_argument(p) for p in gf.parameters],
            return_annotation=str(gf.returns) if gf.returns else None,
            is_async="async" in gf.labels,
            decorators=[str(d.value) for d in gf.decorators],
            is_static="staticmethod" in gf.labels,
            is_class="classmethod" in gf.labels,
            is_property="property" in getattr(gf, "labels", set()),
            overload_locations=overload_locations,
            location=self._extract_location(gf),
        )

    def _map_argument(self, param: griffe.Parameter) -> Argument:
        kind_map = {
            "positional-only": ArgumentKind.POSITIONAL_ONLY,
            "positional-or-keyword": ArgumentKind.POSITIONAL_OR_KEYWORD,
            "keyword-only": ArgumentKind.KEYWORD_ONLY,
            "variadic positional": ArgumentKind.VAR_POSITIONAL,
            "variadic keyword": ArgumentKind.VAR_KEYWORD,
        }
        st_kind = ArgumentKind.POSITIONAL_OR_KEYWORD
        if param.kind:
            st_kind = kind_map.get(str(param.kind.value), st_kind)
        return Argument(
            name=param.name,
            kind=st_kind,
            annotation=str(param.annotation) if param.annotation else None,
            default=str(param.default) if param.default else None,
        )
