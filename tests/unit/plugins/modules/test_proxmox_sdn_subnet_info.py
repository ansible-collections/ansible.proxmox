# Copyright: (c) 2026, Ansible Proxmox Collection contributors
# GNU General Public License v3.0+ (see COPYING or https://www.gnu.org/licenses/gpl-3.0.txt)
# SPDX-License-Identifier: GPL-3.0-or-later

from __future__ import absolute_import, division, print_function

__metaclass__ = type

from unittest.mock import Mock

import pytest
from proxmoxer.core import ResourceException

from ansible_collections.ansible.proxmox.plugins.modules import proxmox_sdn_subnet_info
from ansible_collections.ansible.proxmox.plugins.modules.proxmox_sdn_subnet_info import ProxmoxSdnSubnetInfoModule


RECORD = {"cidr": "192.0.2.0/24", "subnet": "office-192.0.2.0-24", "vnet": "office"}


@pytest.mark.parametrize("check_mode", [False, True])
def test_list_all_vnets_without_zone(sdn_subnet_environment, check_mode):
    records = {"office": {RECORD["subnet"]: RECORD}, "guest": {"other": {"subnet": "other", "cidr": "2001:db8::/64", "vnet": "guest"}}}
    module, client, api = sdn_subnet_environment(records=records, vnet=None, subnet=None, check_mode=check_mode)
    handler = ProxmoxSdnSubnetInfoModule(module, client)
    with pytest.raises(module.Exit) as result:
        handler.execute()
    assert result.value.args[0] == {"changed": False, "subnets": [RECORD, records["guest"]["other"]]}
    assert api.reads == [("VNETS", {}), ("SUBNETS", "office", {}), ("SUBNETS", "guest", {})]
    assert api.writes == []


@pytest.mark.parametrize("subnet", ["office-192.0.2.0-24", "192.0.2.0/24"])
def test_specific_subnet_can_use_id_or_cidr(sdn_subnet_environment, subnet):
    module, client, api = sdn_subnet_environment(records={"office": {RECORD["subnet"]: RECORD}}, subnet=subnet, running=True)
    handler = ProxmoxSdnSubnetInfoModule(module, client)
    with pytest.raises(module.Exit) as result:
        handler.execute()
    assert result.value.args[0] == {"changed": False, "subnets": [RECORD]}
    assert api.reads == [("SUBNETS", "office", {"running": 1})]


def test_missing_subnet_returns_empty_list(sdn_subnet_environment):
    module, client, api = sdn_subnet_environment(
        records={"office": {RECORD["subnet"]: RECORD}}, subnet="not-a-subnet"
    )
    handler = ProxmoxSdnSubnetInfoModule(module, client)
    with pytest.raises(module.Exit) as result:
        handler.execute()
    assert result.value.args[0] == {"changed": False, "subnets": []}
    assert api.reads == [("SUBNETS", "office", {})]


def test_zone_filters_vnets_and_passes_pending(sdn_subnet_environment):
    module, client, api = sdn_subnet_environment(records={"office": {RECORD["subnet"]: RECORD}}, vnet=None, zone="other", subnet=None, pending=True)
    handler = ProxmoxSdnSubnetInfoModule(module, client)
    with pytest.raises(module.Exit) as result:
        handler.execute()
    assert result.value.args[0] == {"changed": False, "subnets": []}
    assert api.reads == [("VNETS", {"pending": 1})]


def test_vnet_and_zone_use_one_vnet_read(sdn_subnet_environment):
    module, client, api = sdn_subnet_environment(records={"office": {RECORD["subnet"]: RECORD}}, zone="office", subnet=None)
    handler = ProxmoxSdnSubnetInfoModule(module, client)
    with pytest.raises(module.Exit) as result:
        handler.execute()
    assert result.value.args[0]["subnets"] == [RECORD]
    assert api.reads == [("VNETS", {}), ("SUBNETS", "office", {})]


def test_missing_vnet_returns_empty_list_for_proxmox_500(sdn_subnet_environment):
    module, client, api = sdn_subnet_environment(vnet="missing", subnet="192.0.2.0/24")
    api.subnet_errors["missing"] = ResourceException(500, "Internal Server Error", "sdn vnet 'missing' does not exist")
    handler = ProxmoxSdnSubnetInfoModule(module, client)
    with pytest.raises(module.Exit) as result:
        handler.execute()
    assert result.value.args[0] == {"changed": False, "subnets": []}
    assert api.reads == [("SUBNETS", "missing", {})]


def test_other_subnet_api_errors_still_fail(sdn_subnet_environment):
    module, client, api = sdn_subnet_environment(vnet="office")
    api.subnet_errors["office"] = ResourceException(500, "Internal Server Error", "unexpected failure")
    handler = ProxmoxSdnSubnetInfoModule(module, client)
    with pytest.raises(module.Fail) as failure:
        handler.execute()
    assert failure.value.args[0]["status_code"] == 500


def test_unexpected_response_fails(sdn_subnet_environment, monkeypatch):
    module, client, api = sdn_subnet_environment(vnet=None)
    monkeypatch.setattr(api, "get", Mock(return_value={"invalid": True}))
    handler = ProxmoxSdnSubnetInfoModule(module, client)
    with pytest.raises(module.Fail):
        handler.execute()


def test_unexpected_subnet_list_response_fails(sdn_subnet_environment, monkeypatch):
    module, client, api = sdn_subnet_environment(vnet="office")
    endpoint = api.cluster.sdn.vnets("office").subnets
    monkeypatch.setattr(type(endpoint), "get", Mock(return_value={"invalid": True}))
    handler = ProxmoxSdnSubnetInfoModule(module, client)
    with pytest.raises(module.Fail) as failure:
        handler.execute()
    assert failure.value.args[0]["msg"] == "SDN subnets endpoint returned an unexpected response."


def test_main_arguments(monkeypatch, sdn_subnet_environment):
    module, _client, _api = sdn_subnet_environment()
    factory = Mock(return_value=module)
    monkeypatch.setattr(proxmox_sdn_subnet_info, "AnsibleModule", factory)
    execute = Mock()
    monkeypatch.setattr(ProxmoxSdnSubnetInfoModule, "execute_info_module", execute)
    proxmox_sdn_subnet_info.main()
    spec = factory.call_args.kwargs
    assert spec["supports_check_mode"] is True
    assert "state" not in spec["argument_spec"]
    assert "zone" in spec["argument_spec"]
    execute.assert_called_once()
