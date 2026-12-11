from http import HTTPStatus
from typing import Any, cast
from urllib.parse import quote

import httpx

from ...client import AuthenticatedClient, Client
from ...types import Response, UNSET
from ... import errors

from ...models.http_validation_error import HTTPValidationError
from ...models.suggest_agent_setup_api_v1_agents_suggest_setup_post_response_suggest_agent_setup_api_v1_agents_suggest_setup_post import (
    SuggestAgentSetupApiV1AgentsSuggestSetupPostResponseSuggestAgentSetupApiV1AgentsSuggestSetupPost,
)
from ...models.suggest_body import SuggestBody
from typing import cast


def _get_kwargs(
    *,
    body: SuggestBody,
) -> dict[str, Any]:
    headers: dict[str, Any] = {}

    _kwargs: dict[str, Any] = {
        "method": "post",
        "url": "/api/v1/agents:suggest-setup",
    }

    _kwargs["json"] = body.to_dict()

    headers["Content-Type"] = "application/json"

    _kwargs["headers"] = headers
    return _kwargs


def _parse_response(
    *, client: AuthenticatedClient | Client, response: httpx.Response
) -> (
    HTTPValidationError
    | SuggestAgentSetupApiV1AgentsSuggestSetupPostResponseSuggestAgentSetupApiV1AgentsSuggestSetupPost
    | None
):
    if response.status_code == 200:
        response_200 = SuggestAgentSetupApiV1AgentsSuggestSetupPostResponseSuggestAgentSetupApiV1AgentsSuggestSetupPost.from_dict(
            response.json()
        )

        return response_200

    if response.status_code == 422:
        response_422 = HTTPValidationError.from_dict(response.json())

        return response_422

    if client.raise_on_unexpected_status:
        raise errors.UnexpectedStatus(response.status_code, response.content)
    else:
        return None


def _build_response(
    *, client: AuthenticatedClient | Client, response: httpx.Response
) -> Response[
    HTTPValidationError
    | SuggestAgentSetupApiV1AgentsSuggestSetupPostResponseSuggestAgentSetupApiV1AgentsSuggestSetupPost
]:
    return Response(
        status_code=HTTPStatus(response.status_code),
        content=response.content,
        headers=response.headers,
        parsed=_parse_response(client=client, response=response),
    )


def sync_detailed(
    *,
    client: AuthenticatedClient | Client,
    body: SuggestBody,
) -> Response[
    HTTPValidationError
    | SuggestAgentSetupApiV1AgentsSuggestSetupPostResponseSuggestAgentSetupApiV1AgentsSuggestSetupPost
]:
    """Suggest Agent Setup

     The tools, connectors, skills and knowledge bases the instructions call for.

    Each comes with a reason; nothing is applied. One call to the workspace's reasoning
    model, counted toward its usage.

    Args:
        body (SuggestBody):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[HTTPValidationError | SuggestAgentSetupApiV1AgentsSuggestSetupPostResponseSuggestAgentSetupApiV1AgentsSuggestSetupPost]
    """

    kwargs = _get_kwargs(
        body=body,
    )

    response = client.get_httpx_client().request(
        **kwargs,
    )

    return _build_response(client=client, response=response)


def sync(
    *,
    client: AuthenticatedClient | Client,
    body: SuggestBody,
) -> (
    HTTPValidationError
    | SuggestAgentSetupApiV1AgentsSuggestSetupPostResponseSuggestAgentSetupApiV1AgentsSuggestSetupPost
    | None
):
    """Suggest Agent Setup

     The tools, connectors, skills and knowledge bases the instructions call for.

    Each comes with a reason; nothing is applied. One call to the workspace's reasoning
    model, counted toward its usage.

    Args:
        body (SuggestBody):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        HTTPValidationError | SuggestAgentSetupApiV1AgentsSuggestSetupPostResponseSuggestAgentSetupApiV1AgentsSuggestSetupPost
    """

    return sync_detailed(
        client=client,
        body=body,
    ).parsed


async def asyncio_detailed(
    *,
    client: AuthenticatedClient | Client,
    body: SuggestBody,
) -> Response[
    HTTPValidationError
    | SuggestAgentSetupApiV1AgentsSuggestSetupPostResponseSuggestAgentSetupApiV1AgentsSuggestSetupPost
]:
    """Suggest Agent Setup

     The tools, connectors, skills and knowledge bases the instructions call for.

    Each comes with a reason; nothing is applied. One call to the workspace's reasoning
    model, counted toward its usage.

    Args:
        body (SuggestBody):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[HTTPValidationError | SuggestAgentSetupApiV1AgentsSuggestSetupPostResponseSuggestAgentSetupApiV1AgentsSuggestSetupPost]
    """

    kwargs = _get_kwargs(
        body=body,
    )

    response = await client.get_async_httpx_client().request(**kwargs)

    return _build_response(client=client, response=response)


async def asyncio(
    *,
    client: AuthenticatedClient | Client,
    body: SuggestBody,
) -> (
    HTTPValidationError
    | SuggestAgentSetupApiV1AgentsSuggestSetupPostResponseSuggestAgentSetupApiV1AgentsSuggestSetupPost
    | None
):
    """Suggest Agent Setup

     The tools, connectors, skills and knowledge bases the instructions call for.

    Each comes with a reason; nothing is applied. One call to the workspace's reasoning
    model, counted toward its usage.

    Args:
        body (SuggestBody):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        HTTPValidationError | SuggestAgentSetupApiV1AgentsSuggestSetupPostResponseSuggestAgentSetupApiV1AgentsSuggestSetupPost
    """

    return (
        await asyncio_detailed(
            client=client,
            body=body,
        )
    ).parsed
