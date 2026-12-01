# Copyright: (c) 2026, Ansible Proxmox Collection contributors
# GNU General Public License v3.0+ (see COPYING or https://www.gnu.org/licenses/gpl-3.0.txt)
# SPDX-License-Identifier: GPL-3.0-or-later

from __future__ import absolute_import, division, print_function

__metaclass__ = type

from unittest.mock import Mock

import pytest

from ansible_collections.ansible.proxmox.plugins.modules import proxmox_sdn_subnet
from ansible_collections.ansible.proxmox.plugins.modules.proxmox_sdn_subnet import ProxmoxSdnSubnetModule


CIDR = "192.0.2.0/24"
ID = "office-192.0.2.0-24"
RECORD = {"cidr": CIDR, "subnet": ID, "vnet": "office", "type": "subnet", "digest": "digest-1"}


@pytest.mark.parametrize("check_mode", [False, True])
def test_create_and_repeat(sdn_subnet_environment, check_mode):
    ranges = [{"start_address": "192.0.2.100", "end_address": "192.0.2.200"}]
    module, client, api = sdn_subnet_environment(check_mode=check_mode, gateway="192.0.2.1", dhcp_range=ranges, snat=True)
    handler = ProxmoxSdnSubnetModule(module, client)
    with pytest.raises(module.Exit) as result:
        handler.execute()
    assert result.value.args[0]["changed"] is True
    assert result.value.args[0]["subnet"]["cidr"] == CIDR
    if check_mode:
        assert api.writes == []
        assert "digest" not in result.value.args[0]["subnet"]
    else:
        assert api.writes == [("POST", "office", {
            "subnet": CIDR, "vnet": "office", "type": "subnet", "gateway": "192.0.2.1",
            "dhcp-range": ["start-address=192.0.2.100,end-address=192.0.2.200"], "snat": 1,
        })]
        with pytest.raises(module.Exit) as repeated:
            handler.execute()
        assert repeated.value.args[0]["changed"] is False
        assert len(api.writes) == 1


@pytest.mark.parametrize("check_mode", [False, True])
def test_update_clears_and_preserves_unspecified_options(sdn_subnet_environment, check_mode):
    current = dict(RECORD, gateway="192.0.2.1", snat=1, dnszoneprefix="old")
    module, client, api = sdn_subnet_environment(
        records={"office": {ID: current}}, check_mode=check_mode, gateway="", snat=False,
        dhcp_dns_server="192.0.2.53", lock_token="lock",
    )
    handler = ProxmoxSdnSubnetModule(module, client)
    with pytest.raises(module.Exit) as result:
        handler.execute()
    value = result.value.args[0]["subnet"]
    assert result.value.args[0]["changed"] is True
    assert "gateway" not in value
    assert "snat" not in value
    assert value["dnszoneprefix"] == "old"
    assert value["dhcp-dns-server"] == "192.0.2.53"
    assert api.writes == ([] if check_mode else [("PUT", "office", ID, {
        "dhcp-dns-server": "192.0.2.53", "delete": "snat,gateway", "digest": "digest-1", "lock-token": "lock",
    })])
    assert ("digest" in value) is not check_mode


def test_range_comparison_ignores_order_and_api_representation(sdn_subnet_environment):
    ranges = [{"start-address": "192.0.2.100", "end-address": "192.0.2.150"},
              {"start-address": "192.0.2.200", "end-address": "192.0.2.250"}]
    requested = [{"start_address": item["start-address"], "end_address": item["end-address"]} for item in reversed(ranges)]
    module, client, api = sdn_subnet_environment(records={"office": {ID: dict(RECORD, **{"dhcp-range": ranges})}}, dhcp_range=requested)
    handler = ProxmoxSdnSubnetModule(module, client)
    with pytest.raises(module.Exit) as result:
        handler.execute()
    assert result.value.args[0]["changed"] is False
    assert api.writes == []


@pytest.mark.parametrize("check_mode", [False, True])
def test_empty_range_clears_existing_ranges(sdn_subnet_environment, check_mode):
    current = dict(RECORD, **{"dhcp-range": [{"start-address": "192.0.2.100", "end-address": "192.0.2.200"}]})
    module, client, api = sdn_subnet_environment(records={"office": {ID: current}}, dhcp_range=[], check_mode=check_mode)
    handler = ProxmoxSdnSubnetModule(module, client)
    with pytest.raises(module.Exit) as result:
        handler.execute()
    assert result.value.args[0]["changed"] is True
    assert "dhcp-range" not in result.value.args[0]["subnet"]
    assert api.writes == ([] if check_mode else [("PUT", "office", ID, {"delete": "dhcp-range", "digest": "digest-1"})])


@pytest.mark.parametrize("check_mode", [False, True])
def test_remove_subnet_by_api_id(sdn_subnet_environment, check_mode):
    module, client, api = sdn_subnet_environment(records={"office": {ID: RECORD}}, state="absent", check_mode=check_mode)
    handler = ProxmoxSdnSubnetModule(module, client)
    with pytest.raises(module.Exit) as result:
        handler.execute()
    assert result.value.args[0] == {"changed": True, "subnet": None}
    assert api.writes == ([] if check_mode else [("DELETE", "office", ID, {})])


def test_absent_subnet_is_idempotent(sdn_subnet_environment):
    module, client, api = sdn_subnet_environment(state="absent")
    handler = ProxmoxSdnSubnetModule(module, client)
    with pytest.raises(module.Exit) as result:
        handler.execute()
    assert result.value.args[0] == {"changed": False, "subnet": None}
    assert api.writes == []


@pytest.mark.parametrize("value", ["192.0.2.1/24", "invalid"])
def test_reject_invalid_cidr(sdn_subnet_environment, value):
    module, client, api = sdn_subnet_environment(subnet=value)
    handler = ProxmoxSdnSubnetModule(module, client)
    with pytest.raises(module.Fail):
        handler.execute()
    assert api.reads == []


def test_reject_digest_on_create_and_mismatch_on_update(sdn_subnet_environment):
    module, client, api = sdn_subnet_environment(digest="wrong")
    handler = ProxmoxSdnSubnetModule(module, client)
    with pytest.raises(module.Fail):
        handler.execute()
    api.records = {"office": {ID: RECORD}}
    with pytest.raises(module.Fail):
        handler.execute()
    assert api.writes == []


def test_failed_readback_reports_completed_change(sdn_subnet_environment, monkeypatch):
    module, client, api = sdn_subnet_environment()
    endpoint_type = type(api.cluster.sdn.vnets("office").subnets)
    monkeypatch.setattr(endpoint_type, "post", lambda _self, **_params: None)
    handler = ProxmoxSdnSubnetModule(module, client)
    with pytest.raises(module.Fail) as failure:
        handler.execute()
    assert failure.value.args[0]["changed"] is True


def test_main_argument_spec(monkeypatch, sdn_subnet_environment):
    module, _client, _api = sdn_subnet_environment()
    factory = Mock(return_value=module)
    monkeypatch.setattr(proxmox_sdn_subnet, "AnsibleModule", factory)
    execute = Mock()
    monkeypatch.setattr(ProxmoxSdnSubnetModule, "execute", execute)
    proxmox_sdn_subnet.main()
    spec = factory.call_args.kwargs
    assert spec["supports_check_mode"] is True
    assert spec["argument_spec"]["dhcp_range"]["options"]["start_address"]["required"] is True
    assert spec["argument_spec"]["lock_token"]["no_log"] is True
    execute.assert_called_once()
