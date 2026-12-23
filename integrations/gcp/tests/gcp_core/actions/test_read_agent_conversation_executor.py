import json
from collections.abc import Generator
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import httpx
import port_ocean.context.ocean as ocean_module
import pytest
from port_ocean.context.ocean import PortOceanContext, initialize_port_ocean_context
from port_ocean.core.models import (
    ActionRun,
    IntegrationActionInvocationPayload,
    RunStatus,
    WorkflowIntegrationActionConfig,
    WorkflowNodeRun,
    WorkflowNodeRunStatus,
)
from port_ocean.exceptions.execution_manager import InvalidActionParametersError

ACTION = "read_agent_conversation"
ENGINE = "projects/308151239094/locations/us-east1/reasoningEngines/4908008800159531008"
SESSION = "portevents20261219"


@pytest.fixture(autouse=True)
def mock_ocean_context() -> Generator[None, None, None]:
    mock_app = MagicMock()
    mock_app.config.integration.config = {"search_all_resources_per_minute_quota": 100}
    mock_app.cache_provider = AsyncMock()
    mock_app.cache_provider.get.return_value = None
    initialize_port_ocean_context(mock_app)
    yield
    ocean_module._port_ocean = PortOceanContext(None)


@pytest.fixture
def module(mock_ocean_context: None) -> Any:
    import gcp_core.actions.read_agent_conversation_executor

    return gcp_core.actions.read_agent_conversation_executor


@pytest.fixture
def port_client() -> MagicMock:
    client = MagicMock()
    client.post_run_log = AsyncMock()
    client.report_run_completed = AsyncMock()
    return client


def make_run(**execution_properties: Any) -> ActionRun:
    return ActionRun(
        id="run-123",
        status=RunStatus.IN_PROGRESS,
        action=ActionRun.Action(identifier=ACTION),
        payload=IntegrationActionInvocationPayload(
            type="INTEGRATION_ACTION",
            installationId="inst-1",
            integrationActionType=ACTION,
            integrationActionExecutionProperties=execution_properties,
        ),
    )


def event(
    author: str, text: str | None, minute: int = 0, **extra: Any
) -> dict[str, Any]:
    """An event as the listing answers it. `author` and `timestamp` are the two fields the schema
    requires; content is optional, and its text arrives split across parts."""
    body: dict[str, Any] = {
        "name": f"{ENGINE}/sessions/{SESSION}/events/79106710143280087{minute:02d}",
        "author": author,
        "invocationId": f"inv-{minute // 2}",
        "timestamp": f"2026-12-19T12:{minute:02d}:00Z",
        "actions": {},
    }
    if text is not None:
        body["content"] = {
            "role": "user" if author == "user" else "model",
            "parts": [{"text": text}],
        }
    return {**body, **extra}


CONVERSATION = [
    event("user", "what is the deploy status", 0),
    event("agent", "checking the pipeline now", 1),
    event("user", "and the rollback plan", 2),
    event("agent", "the previous revision is still live", 3),
]


async def run_executor(
    module: Any, port_client: MagicMock, run: Any, events: Any
) -> AsyncMock:
    read = (
        AsyncMock(side_effect=events)
        if isinstance(events, Exception)
        else AsyncMock(
            return_value=events if isinstance(events, tuple) else (events, True)
        )
    )
    with (
        patch.object(module, "ocean") as mock_ocean,
        patch.object(module, "read_session_events", read),
        patch(
            "gcp_core.actions.utils.cloud_platform_token.get",
            AsyncMock(return_value="tok"),
        ),
    ):
        mock_ocean.port_client = port_client
        await module.ReadAgentConversationExecutor().execute(run)
    return read


async def test_the_conversation_is_reported_as_a_person_reads_it(
    module: Any, port_client: MagicMock
) -> None:
    run = make_run(agentRuntime=ENGINE, sessionId=SESSION)

    await run_executor(module, port_client, run, CONVERSATION)

    completed = port_client.report_run_completed.await_args.kwargs
    assert completed["success"] is True
    assert completed["status_label"] == "Conversation read"
    assert "user: what is the deploy status" in completed["message"]
    assert "agent: the previous revision is still live" in completed["message"]


async def test_unset_turns_reads_the_endpoint_s_own_default(
    module: Any, port_client: MagicMock
) -> None:
    """Leaving it out must not mean the whole conversation, however long it has become."""
    run = make_run(agentRuntime=ENGINE, sessionId=SESSION)

    read = await run_executor(module, port_client, run, CONVERSATION)

    assert read.await_args is not None
    assert read.await_args.args[2] == module.DEFAULT_EVENT_COUNT


async def test_the_turns_asked_for_reach_the_listing(
    module: Any, port_client: MagicMock
) -> None:
    run = make_run(
        agentRuntime=ENGINE,
        sessionId=SESSION,
        pageSize=2,
        orderBy="timestamp desc",
        filter='timestamp>="2026-12-19T12:02:00Z"',
    )

    read = await run_executor(module, port_client, run, CONVERSATION[:2])

    assert read.await_args is not None
    assert read.await_args.args[1:5] == (
        SESSION,
        2,
        "timestamp desc",
        'timestamp>="2026-12-19T12:02:00Z"',
    )


async def test_a_conversation_that_reached_the_count_says_there_may_be_more(
    module: Any, port_client: MagicMock
) -> None:
    """Reporting a truncated transcript as though it were the whole conversation is the thing this
    action exists to avoid, so hitting the count is stated rather than hidden."""
    run = make_run(agentRuntime=ENGINE, sessionId=SESSION, pageSize=4)

    await run_executor(module, port_client, run, CONVERSATION)

    assert "the most this run asked for" in (
        port_client.report_run_completed.await_args.kwargs["message"]
    )


async def test_fewer_turns_than_asked_for_is_reported_plainly(
    module: Any, port_client: MagicMock
) -> None:
    run = make_run(agentRuntime=ENGINE, sessionId=SESSION, pageSize=50)

    await run_executor(module, port_client, run, CONVERSATION)

    message = port_client.report_run_completed.await_args.kwargs["message"]
    assert "4 turn(s)" in message
    assert "the most this run asked for" not in message


async def test_a_session_with_nothing_said_in_it_is_not_a_failure(
    module: Any, port_client: MagicMock
) -> None:
    """A session is opened before anything is said in it, and a filter can bound a window that
    nothing falls in."""
    run = make_run(agentRuntime=ENGINE, sessionId=SESSION)

    await run_executor(module, port_client, run, [])

    completed = port_client.report_run_completed.await_args.kwargs
    assert completed["success"] is True
    assert completed["status_label"] == "Nothing said"


async def test_a_turn_that_failed_still_reads_as_something(
    module: Any, port_client: MagicMock
) -> None:
    """`errorMessage` is where a turn that failed says why, and an event can carry it with no
    content at all, which would otherwise report as a blank line."""
    run = make_run(agentRuntime=ENGINE, sessionId=SESSION)
    failed = event("agent", None, 1, errorMessage="the model was not served")

    await run_executor(module, port_client, run, [CONVERSATION[0], failed])

    message = port_client.report_run_completed.await_args.kwargs["message"]
    assert "agent: [the model was not served]" in message


async def test_an_event_with_neither_text_nor_error_is_left_out_of_the_transcript(
    module: Any, port_client: MagicMock
) -> None:
    """A state-change event carries no content, and printing `agent:` with nothing after it reads
    as a turn that said nothing rather than as a turn that was not speech."""
    run = make_run(agentRuntime=ENGINE, sessionId=SESSION)
    silent = event("agent", None, 1, actions={"stateDelta": {"ticket": "PORT-1"}})

    await run_executor(module, port_client, run, [CONVERSATION[0], silent])

    message = port_client.report_run_completed.await_args.kwargs["message"]
    assert "2 turn(s)" in message
    assert "agent:" not in message


async def test_the_turns_are_published_for_a_later_step(
    module: Any, port_client: MagicMock
) -> None:
    run = WorkflowNodeRun(
        id="wf-1",
        node_uid="node-1",
        status=WorkflowNodeRunStatus.IN_PROGRESS,
        config=WorkflowIntegrationActionConfig(
            type="INTEGRATION_ACTION",
            installationId="inst-1",
            integrationProvider="gcp",
            integrationInvocationType=ACTION,
            integrationActionExecutionProperties={
                "agentRuntime": ENGINE,
                "sessionId": SESSION,
            },
        ),
    )

    await run_executor(module, port_client, run, CONVERSATION[:2])

    assert run.output == {
        "agentRuntime": ENGINE,
        "sessionId": SESSION,
        "turnCount": 2,
        "turns": [
            {
                "author": "user",
                "timestamp": "2026-12-19T12:00:00Z",
                "text": "what is the deploy status",
            },
            {
                "author": "agent",
                "timestamp": "2026-12-19T12:01:00Z",
                "text": "checking the pipeline now",
            },
        ],
    }


async def test_an_empty_conversation_still_publishes_the_session_it_read(
    module: Any, port_client: MagicMock
) -> None:
    """A later step branching on the count needs the count, including when it is zero."""
    run = WorkflowNodeRun(
        id="wf-2",
        node_uid="node-1",
        status=WorkflowNodeRunStatus.IN_PROGRESS,
        config=WorkflowIntegrationActionConfig(
            type="INTEGRATION_ACTION",
            installationId="inst-1",
            integrationProvider="gcp",
            integrationInvocationType=ACTION,
            integrationActionExecutionProperties={
                "agentRuntime": ENGINE,
                "sessionId": SESSION,
            },
        ),
    )

    await run_executor(module, port_client, run, [])

    assert run.output["turnCount"] == 0
    assert run.output["turns"] == []


async def test_a_long_conversation_is_capped_before_it_reaches_port(
    module: Any, port_client: MagicMock
) -> None:
    run = make_run(agentRuntime=ENGINE, sessionId=SESSION, pageSize=100)
    long = [event("agent", "x" * 500, i) for i in range(50)]

    await run_executor(module, port_client, run, long)

    message = port_client.report_run_completed.await_args.kwargs["message"]
    assert len(message) < module.MAX_AGENT_TEXT_CHARS + 200


@pytest.mark.parametrize(
    "properties",
    [
        pytest.param({"sessionId": SESSION}, id="no agentRuntime"),
        pytest.param({"agentRuntime": ENGINE}, id="no sessionId"),
        pytest.param(
            {"agentRuntime": "not-a-name", "sessionId": SESSION}, id="not a name"
        ),
        pytest.param(
            {"agentRuntime": ENGINE, "sessionId": "../sessions/other"},
            id="a session id with a path",
        ),
        pytest.param(
            {"agentRuntime": ENGINE, "sessionId": SESSION, "pageSize": 0},
            id="no turns at all",
        ),
        pytest.param(
            {"agentRuntime": ENGINE, "sessionId": SESSION, "pageSize": 2.5},
            id="a fraction of a turn",
        ),
    ],
)
async def test_invalid_inputs_fail_before_any_call(
    module: Any, port_client: MagicMock, properties: dict[str, Any]
) -> None:
    run = make_run(**properties)
    read = AsyncMock()

    with (
        patch.object(module, "ocean") as mock_ocean,
        patch.object(module, "read_session_events", read),
        patch(
            "gcp_core.actions.utils.cloud_platform_token.get",
            AsyncMock(return_value="tok"),
        ),
    ):
        mock_ocean.port_client = port_client
        with pytest.raises(InvalidActionParametersError):
            await module.ReadAgentConversationExecutor().execute(run)

    read.assert_not_awaited()


@pytest.mark.parametrize("value", [20, 20.0])
async def test_a_whole_number_of_turns_is_taken_as_a_count(
    module: Any, port_client: MagicMock, value: Any
) -> None:
    """Port types a numeric input as `number`, and this reaches the API in a query string."""
    run = make_run(agentRuntime=ENGINE, sessionId=SESSION, pageSize=value)

    read = await run_executor(module, port_client, run, CONVERSATION)

    assert read.await_args is not None
    assert read.await_args.args[2] == 20
    assert isinstance(read.await_args.args[2], int)


async def test_a_session_that_does_not_exist_is_reported_not_raised_raw(
    module: Any, port_client: MagicMock
) -> None:
    """The listing answers 404 with its own message, unlike a class-method read, which answers an
    unknown user with an empty success."""
    run = make_run(agentRuntime=ENGINE, sessionId=SESSION)
    missing = httpx.HTTPStatusError(
        "not found",
        request=httpx.Request("GET", "https://x"),
        response=httpx.Response(
            404,
            json={
                "error": {
                    "code": 404,
                    "message": f"Session {ENGINE}/sessions/{SESSION} not found.",
                    "status": "NOT_FOUND",
                }
            },
            request=httpx.Request("GET", "https://x"),
        ),
    )

    with pytest.raises(module.AgentRuntimeError) as error:
        await run_executor(module, port_client, run, missing)

    assert "not found" in str(error.value)
    port_client.report_run_completed.assert_not_awaited()


async def test_reads_of_one_conversation_do_not_queue_behind_each_other(
    module: Any,
) -> None:
    """Nothing is changed by a read, so there is nothing to serialise."""
    run = make_run(agentRuntime=ENGINE, sessionId=SESSION)

    key = await module.ReadAgentConversationExecutor()._get_partition_key(run)

    assert key is None


async def test_a_turn_is_capped_in_the_output_as_well_as_the_transcript(
    module: Any, port_client: MagicMock
) -> None:
    """The transcript being capped does not bound what a workflow node is handed: the turns reach
    Port inside the run's output, which nothing on the way truncates."""
    run = WorkflowNodeRun(
        id="wf-3",
        node_uid="node-1",
        status=WorkflowNodeRunStatus.IN_PROGRESS,
        config=WorkflowIntegrationActionConfig(
            type="INTEGRATION_ACTION",
            installationId="inst-1",
            integrationProvider="gcp",
            integrationInvocationType=ACTION,
            integrationActionExecutionProperties={
                "agentRuntime": ENGINE,
                "sessionId": SESSION,
            },
        ),
    )

    await run_executor(module, port_client, run, [event("agent", "x" * 20000, 0)])

    assert len(run.output["turns"][0]["text"]) == module.MAX_AGENT_TEXT_CHARS


async def test_more_turns_than_a_run_should_read_is_refused(
    module: Any, port_client: MagicMock
) -> None:
    """Every page is a request the run waits on, and the run holds one of the pod's action workers
    throughout, so the count a caller may ask for is bounded like the send's timeout is.
    """
    from gcp_core.actions.models import MAX_CONVERSATION_TURNS

    run = make_run(
        agentRuntime=ENGINE, sessionId=SESSION, pageSize=MAX_CONVERSATION_TURNS + 1
    )
    read = AsyncMock()

    with (
        patch.object(module, "ocean") as mock_ocean,
        patch.object(module, "read_session_events", read),
        patch(
            "gcp_core.actions.utils.cloud_platform_token.get",
            AsyncMock(return_value="tok"),
        ),
    ):
        mock_ocean.port_client = port_client
        with pytest.raises(InvalidActionParametersError):
            await module.ReadAgentConversationExecutor().execute(run)

    read.assert_not_awaited()


async def test_the_largest_allowed_count_is_accepted(
    module: Any, port_client: MagicMock
) -> None:
    from gcp_core.actions.models import MAX_CONVERSATION_TURNS

    run = make_run(
        agentRuntime=ENGINE, sessionId=SESSION, pageSize=MAX_CONVERSATION_TURNS
    )

    read = await run_executor(module, port_client, run, CONVERSATION)

    assert read.await_args is not None
    assert read.await_args.args[2] == MAX_CONVERSATION_TURNS


async def test_a_listing_that_stopped_early_is_not_reported_as_empty(
    module: Any, port_client: MagicMock
) -> None:
    """The listing offered another page and returned nothing, so no answer was read. Saying the
    conversation is empty would be a claim this run cannot make."""
    run = make_run(agentRuntime=ENGINE, sessionId=SESSION)

    with pytest.raises(module.AgentRuntimeError) as error:
        await run_executor(module, port_client, run, ([], False))

    assert "could not be read" in str(error.value)
    port_client.report_run_completed.assert_not_awaited()


async def test_a_listing_that_stopped_early_says_at_least(
    module: Any, port_client: MagicMock
) -> None:
    """Turns were read, but not to the end, so the count is a floor rather than the total."""
    run = make_run(agentRuntime=ENGINE, sessionId=SESSION)

    await run_executor(module, port_client, run, (CONVERSATION[:2], False))

    message = port_client.report_run_completed.await_args.kwargs["message"]
    assert "holds at least 2 turn(s)" in message
    assert "stopped before its end" in message


async def test_a_listing_read_to_its_end_says_holds(
    module: Any, port_client: MagicMock
) -> None:
    run = make_run(agentRuntime=ENGINE, sessionId=SESSION)

    await run_executor(module, port_client, run, (CONVERSATION[:2], True))

    message = port_client.report_run_completed.await_args.kwargs["message"]
    assert "holds 2 turn(s)" in message
    assert "at least" not in message


@pytest.mark.parametrize(
    "failure",
    [
        pytest.param(httpx.ConnectError("no route"), id="never reached the API"),
        pytest.param(httpx.ReadTimeout("stalled"), id="answer never finished"),
        pytest.param(httpx.DecodingError("bad encoding"), id="body undecodable"),
        pytest.param(
            json.JSONDecodeError("not json", "doc", 0), id="answered with non-JSON"
        ),
    ],
)
async def test_a_listing_that_fails_names_the_session_rather_than_the_exception(
    module: Any, port_client: MagicMock, failure: Exception
) -> None:
    """A read changes nothing, so every one of these is a plain failure and none needs the unknown
    wording the writes use."""
    run = make_run(agentRuntime=ENGINE, sessionId="sess-1")

    with pytest.raises(module.AgentRuntimeError) as error:
        await run_executor(module, port_client, run, failure)

    assert "sess-1" in str(error.value)
    port_client.report_run_completed.assert_not_awaited()


async def test_a_turn_in_an_unreadable_shape_is_reported_not_raised(
    module: Any, port_client: MagicMock
) -> None:
    run = make_run(agentRuntime=ENGINE, sessionId="sess-1")

    with pytest.raises(module.AgentRuntimeError) as error:
        await run_executor(module, port_client, run, [{"content": "just text"}])

    assert "cannot read" in str(error.value)
    port_client.report_run_completed.assert_not_awaited()


async def test_a_turn_missing_a_field_the_schema_requires_is_reported(
    module: Any, port_client: MagicMock
) -> None:
    """`author` and `timestamp` are required of every event, and the turn is built from them, so
    an event without one must reach Port as a reason rather than a KeyError."""
    run = make_run(agentRuntime=ENGINE, sessionId="sess-1")

    with pytest.raises(module.AgentRuntimeError) as error:
        await run_executor(
            module, port_client, run, [{"timestamp": "2026-01-01T00:00:00Z"}]
        )

    assert "cannot read" in str(error.value)


async def test_the_default_turn_count_is_the_endpoint_s_own(module: Any) -> None:
    """Pinned to the literal the API documents, so raising the constant cannot pass unnoticed."""
    assert module.DEFAULT_EVENT_COUNT == 100


async def test_a_read_that_outlasted_its_bound_says_to_ask_for_fewer_turns(
    module: Any, port_client: MagicMock
) -> None:
    """A whole-listing timeout is the one failure the caller can act on themselves, and it is
    reached only while this arm precedes the one that also catches TimeoutError."""
    run = make_run(agentRuntime=ENGINE, sessionId=SESSION, pageSize=1000)

    with pytest.raises(module.AgentRuntimeError) as error:
        await run_executor(module, port_client, run, TimeoutError("waited too long"))

    assert "Ask for fewer turns" in str(error.value)
    port_client.report_run_completed.assert_not_awaited()
