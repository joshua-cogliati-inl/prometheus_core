# This file is part of Prometheus
# https://inl.gov/super-intelligence/prometheus/
#
# Copyright 2026 Battelle Energy Alliance, LLC
# All rights reserved, see NOTICE.txt for full restrictions
# https://github.com/idaholab/prometheus_core/blob/main/NOTICE.txt
#
# Licensed under the MIT License, please see LICENSE for details
# https://github.com/idaholab/prometheus_core/blob/main/LICENSE
#
# SPDX-License-Identifier: MIT

"""Requests the relationships resource builds from the generated Nexus operations."""

from __future__ import annotations

from prometheus_api.storage_client.resources.relationships import (
    bulk_edge_request,
    create_edge_request,
    create_relationship_type_request,
    find_edge_request,
    list_relationship_types_request,
)

JSON = {"Content-Type": "application/json"}


def test_create_edge_request_keeps_the_snake_case_body_and_the_data_source():
    """Covers REQ-003-15: the edge body keeps the names the route reads."""
    payload = {
        "origin_id": 1,
        "destination_id": 2,
        "properties": {"weight": {"unit": "kg"}, "note": None},
        "relationship_id": 9,
    }

    method, path, request = create_edge_request(1, 2, payload, 5)

    assert (method, path) == ("POST", "/organizations/1/projects/2/edges")
    assert request == {"params": {"dataSourceId": 5}, "json": payload, "headers": JSON}


def test_create_edge_request_without_a_type_sends_no_relationship_id():
    """Covers REQ-003-15: an edge without a type has no ``relationship_id``."""
    payload = {"origin_id": 1, "destination_id": 2, "properties": {}}

    _, _, request = create_edge_request(1, 2, payload, 5)

    assert request["json"] == payload


def test_bulk_edge_request_posts_every_edge_in_one_request():
    """Covers REQ-003-15: bulk create sends the edges as a JSON list."""
    payloads = [
        {"origin_id": 1, "destination_id": 2, "properties": {}, "relationship_id": 9},
        {"origin_id": 2, "destination_id": 3, "properties": {"a": 1}},
    ]

    method, path, request = bulk_edge_request(1, 2, payloads, 5)

    assert (method, path) == ("POST", "/organizations/1/projects/2/edges/bulk")
    assert request == {"params": {"dataSourceId": 5}, "json": payloads, "headers": JSON}


def test_find_edge_request_asks_by_the_two_ends_and_leaves_hide_archived_to_the_server():
    """Covers REQ-003-16: only ``originId`` and ``destinationId`` are sent."""
    method, path, request = find_edge_request(1, 2, 10, 20)

    assert (method, path) == ("GET", "/organizations/1/projects/2/edges/by-relationship")
    assert request == {"params": {"originId": 10, "destinationId": 20}}


def test_relationship_type_requests_use_the_project_route():
    """Covers REQ-003-15: types are listed and created at ``/projects/{project}/relationships``."""
    assert list_relationship_types_request(2) == (
        "GET",
        "/projects/2/relationships",
        {"params": {}},
    )

    method, path, request = create_relationship_type_request(2, "depends_on")

    assert (method, path) == ("POST", "/projects/2/relationships")
    assert request == {"json": {"name": "depends_on", "description": "depends_on"}, "headers": JSON}
