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

"""The request ``items.list`` builds from the generated paginated-records operation."""

from __future__ import annotations

from prometheus_api.storage_client.resources.items import list_request


def test_list_request_sends_only_the_paging_without_filters():
    """Covers REQ-002-05 and REQ-002-22: absent filters are left to the server's defaults."""
    method, path, request = list_request(1, 2, 3, 50, None)

    assert method == "GET"
    assert path == "/organizations/1/projects/2/records/paginated"
    assert request == {"params": {"PageNumber": 3, "PageSize": 50}}


def test_list_request_sends_the_filters_the_caller_gave_under_their_route_names():
    """Covers REQ-002-05 and REQ-002-22: all four filters, falsy values kept."""
    _, _, request = list_request(
        1,
        2,
        1,
        10,
        {"dataSourceId": 7, "fileType": "csv", "hideArchived": False, "isInsightEligible": True},
    )

    assert request["params"] == {
        "dataSourceId": 7,
        "fileType": "csv",
        "hideArchived": False,
        "isInsightEligible": True,
        "PageNumber": 1,
        "PageSize": 10,
    }


def test_list_request_leaves_out_a_filter_whose_value_is_none():
    """Covers REQ-002-22: ``None`` means no filter, not an empty query value."""
    _, _, request = list_request(1, 2, 1, 10, {"fileType": None})

    assert "fileType" not in request["params"]
