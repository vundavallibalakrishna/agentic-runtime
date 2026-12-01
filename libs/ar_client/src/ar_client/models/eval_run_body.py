from __future__ import annotations

from collections.abc import Mapping
from typing import Any, TypeVar, BinaryIO, TextIO, TYPE_CHECKING, Generator

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

from ..types import UNSET, Unset
from typing import cast
from uuid import UUID


T = TypeVar("T", bound="EvalRunBody")


@_attrs_define
class EvalRunBody:
    """
    Attributes:
        agent_version_ref (str | Unset):  Default: 'published'.
        model_alias_override (None | str | Unset):
        baseline_eval_run_id (None | Unset | UUID):
        tags (list[str] | None | Unset):
        agent_id (None | Unset | UUID):
        case_ids (list[UUID] | None | Unset):
    """

    agent_version_ref: str | Unset = "published"
    model_alias_override: None | str | Unset = UNSET
    baseline_eval_run_id: None | Unset | UUID = UNSET
    tags: list[str] | None | Unset = UNSET
    agent_id: None | Unset | UUID = UNSET
    case_ids: list[UUID] | None | Unset = UNSET

    def to_dict(self) -> dict[str, Any]:
        agent_version_ref = self.agent_version_ref

        model_alias_override: None | str | Unset
        if isinstance(self.model_alias_override, Unset):
            model_alias_override = UNSET
        else:
            model_alias_override = self.model_alias_override

        baseline_eval_run_id: None | str | Unset
        if isinstance(self.baseline_eval_run_id, Unset):
            baseline_eval_run_id = UNSET
        elif isinstance(self.baseline_eval_run_id, UUID):
            baseline_eval_run_id = str(self.baseline_eval_run_id)
        else:
            baseline_eval_run_id = self.baseline_eval_run_id

        tags: list[str] | None | Unset
        if isinstance(self.tags, Unset):
            tags = UNSET
        elif isinstance(self.tags, list):
            tags = self.tags

        else:
            tags = self.tags

        agent_id: None | str | Unset
        if isinstance(self.agent_id, Unset):
            agent_id = UNSET
        elif isinstance(self.agent_id, UUID):
            agent_id = str(self.agent_id)
        else:
            agent_id = self.agent_id

        case_ids: list[str] | None | Unset
        if isinstance(self.case_ids, Unset):
            case_ids = UNSET
        elif isinstance(self.case_ids, list):
            case_ids = []
            for case_ids_type_0_item_data in self.case_ids:
                case_ids_type_0_item = str(case_ids_type_0_item_data)
                case_ids.append(case_ids_type_0_item)

        else:
            case_ids = self.case_ids

        field_dict: dict[str, Any] = {}

        field_dict.update({})
        if agent_version_ref is not UNSET:
            field_dict["agentVersionRef"] = agent_version_ref
        if model_alias_override is not UNSET:
            field_dict["modelAliasOverride"] = model_alias_override
        if baseline_eval_run_id is not UNSET:
            field_dict["baselineEvalRunId"] = baseline_eval_run_id
        if tags is not UNSET:
            field_dict["tags"] = tags
        if agent_id is not UNSET:
            field_dict["agentId"] = agent_id
        if case_ids is not UNSET:
            field_dict["caseIds"] = case_ids

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        d = dict(src_dict)
        agent_version_ref = d.pop("agentVersionRef", UNSET)

        def _parse_model_alias_override(data: object) -> None | str | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(None | str | Unset, data)

        model_alias_override = _parse_model_alias_override(d.pop("modelAliasOverride", UNSET))

        def _parse_baseline_eval_run_id(data: object) -> None | Unset | UUID:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            try:
                if not isinstance(data, str):
                    raise TypeError()
                baseline_eval_run_id_type_0 = UUID(data)

                return baseline_eval_run_id_type_0
            except TypeError, ValueError, AttributeError, KeyError:
                pass
            return cast(None | Unset | UUID, data)

        baseline_eval_run_id = _parse_baseline_eval_run_id(d.pop("baselineEvalRunId", UNSET))

        def _parse_tags(data: object) -> list[str] | None | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            try:
                if not isinstance(data, list):
                    raise TypeError()
                tags_type_0 = cast(list[str], data)

                return tags_type_0
            except TypeError, ValueError, AttributeError, KeyError:
                pass
            return cast(list[str] | None | Unset, data)

        tags = _parse_tags(d.pop("tags", UNSET))

        def _parse_agent_id(data: object) -> None | Unset | UUID:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            try:
                if not isinstance(data, str):
                    raise TypeError()
                agent_id_type_0 = UUID(data)

                return agent_id_type_0
            except TypeError, ValueError, AttributeError, KeyError:
                pass
            return cast(None | Unset | UUID, data)

        agent_id = _parse_agent_id(d.pop("agentId", UNSET))

        def _parse_case_ids(data: object) -> list[UUID] | None | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            try:
                if not isinstance(data, list):
                    raise TypeError()
                case_ids_type_0 = []
                _case_ids_type_0 = data
                for case_ids_type_0_item_data in _case_ids_type_0:
                    case_ids_type_0_item = UUID(case_ids_type_0_item_data)

                    case_ids_type_0.append(case_ids_type_0_item)

                return case_ids_type_0
            except TypeError, ValueError, AttributeError, KeyError:
                pass
            return cast(list[UUID] | None | Unset, data)

        case_ids = _parse_case_ids(d.pop("caseIds", UNSET))

        eval_run_body = cls(
            agent_version_ref=agent_version_ref,
            model_alias_override=model_alias_override,
            baseline_eval_run_id=baseline_eval_run_id,
            tags=tags,
            agent_id=agent_id,
            case_ids=case_ids,
        )

        return eval_run_body
