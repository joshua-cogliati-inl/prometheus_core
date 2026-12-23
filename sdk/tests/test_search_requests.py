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

"""Requests the search resource builds from the generated Nexus operations."""

from __future__ import annotations

from prometheus_api.storage_client import paging
from prometheus_api.storage_client.resources.search import (
    advanced_request,
    query_request,
    recent_request,
)


def test_query_request_asks_for_the_project_and_shows_archived_records():
    """Covers REQ-002-11: simple search is the generated filter-records operation."""
    method, path, request = query_request(1, 2, "sample")

    assert method == "GET"
    assert path == "/organizations/1/query/records"
    assert request == {"params": {"userQuery": "sample", "projectIds": [2], "hideArchived": False}}


def test_advanced_request_accepts_pascal_case_and_camel_case_filter_keys():
    """Covers REQ-002-14: the documented ``Filter``/``Operator`` keys still work."""
    filters = [
        {"Filter": "properties", "Operator": "LIKE", "Value": "active"},
        {"filter": "priority", "operator": ">", "value": "5", "connector": "AND"},
    ]

    method, path, request = advanced_request(1, [2, 3], filters, "text", 2, 10)

    assert (method, path) == ("POST", "/organizations/1/query/records/advanced/paginated")
    assert request["json"] == [
        {"filter": "properties", "operator": "LIKE", "value": "active"},
        {"filter": "priority", "operator": ">", "value": "5", "connector": "AND"},
    ]
    assert request["params"] == {
        "textSearch": "text",
        "projects": [2, 3],
        "PageNumber": 2,
        "PageSize": 10,
    }


def test_advanced_request_keeps_a_filter_key_the_generated_model_does_not_know():
    """Covers REQ-002-14: an unknown key is sent as given, as before the migration."""
    _, _, request = advanced_request(1, [2], [{"Filter": "x", "Extra": 1}], None, 1, 25)

    assert request["json"] == [{"filter": "x", "Extra": 1}]


def test_advanced_request_leaves_out_an_empty_text_search():
    """Covers REQ-002-14: ``text_search`` of ``""`` or ``None`` is not sent."""
    for empty in ("", None):
        _, _, request = advanced_request(1, [2], [], empty, 1, 25)

        assert "textSearch" not in request["params"]


def test_recent_request_sorts_newest_first_within_the_project():
    """Covers REQ-002-15: ``recent`` pages the sorted listing of the active project."""
    method, path, request = recent_request(1, 2, 3, 100)

    assert method == "GET"
    assert path == "/organizations/1/query/records/paginated"
    assert request == {
        "params": {
            "projectIds": [2],
            "sortBy": paging.SORT_DATE_NEW,
            "PageNumber": 3,
            "PageSize": 100,
        }
    }
