"""Resync tests that run through the DSP path.

Ocean posts raw batches to the ingest endpoint and lifecycle notifications to
the lifecycle API; the harness derives entities from the raw data.
"""

from typing import Any

import pytest

from port_ocean.integration_testing import IntegrationTestHarness, ResyncResult

from test_integration_resync import (
    TestFakeIntegrationErrorHandling,
    TestFakeIntegrationResync,
    TestFakeIntegrationSelectorFilter,
)


class TestDspResync(TestFakeIntegrationResync):
    """The entity assertions of the regular resync test, through the DSP path."""

    dsp_enabled = True

    @pytest.mark.asyncio
    async def test_raw_batches_describe_each_kind(
        self, harness: IntegrationTestHarness, resync: ResyncResult
    ) -> None:
        batches = harness.port_mock.raw_batches
        assert {batch["kind"] for batch in batches} == {
            "fake-department",
            "fake-person",
        }

        for batch in batches:
            assert batch["eventType"] == "resync"
            assert isinstance(batch["extractionTimestamp"], int)
            assert batch["eventId"]
            assert batch["resyncStartTime"]
            for entry in batch["data"]:
                metadata = entry["metadata"]
                assert metadata["operation"] == "upsert"
                assert isinstance(metadata["extractionTimestamp"], int)
                assert "selectorHash" in metadata
                assert entry["items"]
                assert {"request", "response"} <= set(entry)

    @pytest.mark.asyncio
    async def test_resource_index_points_at_the_matching_mapping_block(
        self, harness: IntegrationTestHarness, resync: ResyncResult
    ) -> None:
        resources = self.create_mapping_config()["resources"]

        for batch in harness.port_mock.raw_batches:
            for entry in batch["data"]:
                index = entry["metadata"]["resourceIndex"]
                assert resources[index]["kind"] == batch["kind"]

    @pytest.mark.asyncio
    async def test_raw_items_are_the_third_party_records(
        self, harness: IntegrationTestHarness, resync: ResyncResult
    ) -> None:
        person_items: list[dict[str, Any]] = [
            item
            for batch in harness.port_mock.raw_batches
            if batch["kind"] == "fake-person"
            for entry in batch["data"]
            for item in entry["items"]
        ]

        assert {item["id"] for item in person_items} == {"person-1", "person-2"}

    @pytest.mark.asyncio
    async def test_lifecycle_reports_the_resync_and_every_kind(
        self, harness: IntegrationTestHarness, resync: ResyncResult
    ) -> None:
        events = harness.port_mock.lifecycle_events
        statuses = [event["status"] for event in events]

        assert statuses[0] == "started"
        assert statuses[-1] == "finished"
        assert "failed" not in statuses
        kinds_finished = {
            event.get("kind_identifier")
            for event in events
            if event["status"] == "finished" and event.get("kind_identifier")
        }
        assert any("fake-department" in str(kind) for kind in kinds_finished)
        assert any("fake-person" in str(kind) for kind in kinds_finished)
        assert resync.lifecycle_failures == []


class TestDspSelectorFilter(TestFakeIntegrationSelectorFilter):
    """Selector filtering, through the DSP path."""

    dsp_enabled = True


class TestDspKindFailure(TestFakeIntegrationErrorHandling):
    """A failing third-party call is reported through the lifecycle API."""

    dsp_enabled = True

    @pytest.mark.asyncio
    async def test_no_persons_on_api_error(self, resync: ResyncResult) -> None:
        person_entities = [
            e for e in resync.upserted_entities if e.get("blueprint") == "fakePerson"
        ]
        assert person_entities == []

        failed_kinds = [
            str(event.get("kind_identifier")) for event in resync.lifecycle_failures
        ]
        assert any("fake-person" in kind for kind in failed_kinds)
        assert resync.errors

    @pytest.mark.asyncio
    async def test_resync_still_finishes_when_a_kind_fails(
        self, harness: IntegrationTestHarness, resync: ResyncResult
    ) -> None:
        resync_level = [
            event["status"]
            for event in harness.port_mock.lifecycle_events
            if "kind_identifier" not in event
        ]

        assert resync_level == ["started", "finished"]
