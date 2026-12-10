# Copyright: (c) 2026, Ansible Proxmox Collection contributors
# GNU General Public License v3.0+ (see COPYING or https://www.gnu.org/licenses/gpl-3.0.txt)
# SPDX-License-Identifier: GPL-3.0-or-later

from __future__ import absolute_import, division, print_function

__metaclass__ = type

import copy
import hashlib
import json
import re
from collections import defaultdict
from unittest.mock import Mock

import pytest
from proxmoxer.core import ResourceException

from ansible_collections.ansible.proxmox.plugins.modules.proxmox_firewall_rules import (
    ProxmoxFirewallRulesModule as Action,
)
from ansible_collections.ansible.proxmox.plugins.modules.proxmox_firewall_rules_info import (
    ProxmoxFirewallRulesInfoModule as Info,
)


class FirewallRulesApi:
    """Small native rules API fake with list digests and positional updates."""

    def __init__(self, discovery_api):
        self.discovery_api = discovery_api
        self.rules = defaultdict(list)
        self.get = Mock(side_effect=self._get)
        self.post = Mock(side_effect=self._post)
        self.put = Mock(side_effect=self._put)
        self.delete = Mock(side_effect=self._delete)

    @staticmethod
    def _parse_path(path):
        match = re.fullmatch(r"(.+/firewall)/rules(?:/(\d+))?", path)
        if match is None:
            return None
        root, pos = match.groups()
        return root, int(pos) if pos is not None else None

    @staticmethod
    def _digest(rules):
        payload = json.dumps(rules, sort_keys=True).encode()
        return hashlib.sha1(payload, usedforsecurity=False).hexdigest()

    def _rows(self, root):
        rules = copy.deepcopy(self.rules.get(root, []))
        digest = self._digest(rules)
        return [dict(rule, pos=pos, digest=digest) for pos, rule in enumerate(rules)]

    def _get(self, path, **parameters):
        if path in ("nodes", "cluster/resources"):
            return self.discovery_api._get(path, **parameters)
        if path == "cluster/sdn/vnets":
            return [{"vnet": "myvnet", "zone": "myzone"}]
        parsed = self._parse_path(path)
        if parsed is None:
            raise AssertionError("Unexpected rules API GET path: " + path)
        root, pos = parsed
        rows = self._rows(root)
        if pos is None:
            return rows
        if pos >= len(rows):
            raise ResourceException(404, "Not Found", "firewall rule does not exist")
        return rows[pos]

    def _check_digest(self, root, parameters):
        expected = parameters.get("digest")
        rows = self._rows(root)
        actual = rows[0]["digest"] if rows else None
        if expected is not None and expected != actual:
            raise ResourceException(409, "Conflict", "firewall rules digest changed")

    def _post(self, path, **parameters):
        parsed = self._parse_path(path)
        if parsed is None or parsed[1] is not None:
            raise AssertionError("Unexpected rules API POST path: " + path)
        root = parsed[0]
        self._check_digest(root, parameters)
        values = dict(parameters)
        values.pop("digest", None)
        values.pop("pos", None)
        if isinstance(values.get("macro"), str):
            values["macro"] = values["macro"].upper()
        self.rules[root].insert(0, values)

    def _put(self, path, **parameters):
        parsed = self._parse_path(path)
        if parsed is None or parsed[1] is None:
            raise AssertionError("Unexpected rules API PUT path: " + path)
        root, pos = parsed
        self._check_digest(root, parameters)
        values = dict(parameters)
        values.pop("digest", None)
        row = self.rules[root][pos]
        for name in values.pop("delete", "").split(","):
            if name:
                if name == "enable":
                    row["enable"] = 1
                else:
                    row.pop(name, None)
        if isinstance(values.get("macro"), str):
            values["macro"] = values["macro"].upper()
        row.update(values)

    def _delete(self, path, **parameters):
        parsed = self._parse_path(path)
        if parsed is None or parsed[1] is None:
            raise AssertionError("Unexpected rules API DELETE path: " + path)
        root, pos = parsed
        self._check_digest(root, parameters)
        self.rules[root].pop(pos)


@pytest.fixture
def firewall_rules_environment(firewall_environment):
    def create(**parameters):
        module, client, discovery_api = firewall_environment()
        module.params.update(
            {
                "scope": "cluster",
                "node": None,
                "vmid": None,
                "vnet": None,
                "state": "present",
                "pos": None,
                "type": "in",
                "action": "ACCEPT",
                "enable": None,
                "comment": None,
                "macro": None,
                "source": None,
                "dest": None,
                "proto": None,
                "sport": None,
                "dport": None,
                "icmp_type": None,
                "iface": None,
                "log": None,
                "delete": None,
                "digest": None,
            }
        )
        if parameters.get("state") == "absent":
            module.params.update({"type": None, "action": None})
        module.params.update(parameters)
        api = FirewallRulesApi(discovery_api)
        client._api = api
        client.validate_pve_permissions = Mock()
        return module, client, api

    return create


@pytest.mark.parametrize(
    "parameters,endpoint,permission",
    [
        ({}, "cluster/firewall/rules", "/"),
        ({"scope": "node", "node": "pve01"}, "nodes/pve01/firewall/rules", "/nodes/pve01"),
        (
            {"scope": "vnet", "vnet": "myvnet", "type": "forward"},
            "cluster/sdn/vnets/myvnet/firewall/rules",
            "/sdn/zones/myzone/myvnet",
        ),
        ({"scope": "qemu", "node": "pve01", "vmid": 100}, "nodes/pve01/qemu/100/firewall/rules", "/vms/100"),
        ({"scope": "lxc", "node": "pve01", "vmid": 101}, "nodes/pve01/lxc/101/firewall/rules", "/vms/101"),
    ],
)
def test_rule_create_check_mode_idempotency_and_info(
    firewall_rules_environment, firewall_run, parameters, endpoint, permission
):
    module, client, api = firewall_rules_environment(**parameters, enable=True, comment="managed")
    module.check_mode = True
    prediction = firewall_run(Action, module, client)
    assert prediction["changed"] is True
    assert prediction["firewall_rule"]["pos"] == 0
    assert prediction["firewall_rule"]["enable"] == 1
    assert api.rules == {}
    api.post.assert_not_called()

    module.check_mode = False
    result = firewall_run(Action, module, client)
    assert result["changed"] is True
    assert result["firewall_rule"]["action"] == "ACCEPT"
    api.post.assert_called_once_with(endpoint, action="ACCEPT", comment="managed", enable=1, type=module.params["type"])

    assert firewall_run(Action, module, client)["changed"] is False
    module.params["pos"] = None
    listed = firewall_run(Info, module, client)
    module.params["pos"] = 0
    selected = firewall_run(Info, module, client)
    assert listed["firewall_rules"][0]["comment"] == "managed"
    assert selected["firewall_rules"] == listed["firewall_rules"]
    client.validate_pve_permissions.assert_any_call(api, permission)


def test_macro_normalization_handles_native_canonical_casing_on_create(firewall_rules_environment, firewall_run):
    module, client, api = firewall_rules_environment(macro="ssh")

    created = firewall_run(Action, module, client)

    assert created["changed"] is True
    assert created["firewall_rule"]["macro"] == "SSH"
    assert api.rules["cluster/firewall"][0]["macro"] == "SSH"
    assert firewall_run(Action, module, client)["changed"] is False
    api.post.assert_called_once()

    module.params["pos"] = None
    info = firewall_run(Info, module, client)
    assert info["firewall_rules"][0]["macro"] == "SSH"


def test_macro_normalization_prevents_case_only_updates_and_verification_failure(
    firewall_rules_environment, firewall_run
):
    module, client, api = firewall_rules_environment(pos=0, macro="sSh", dport="443")
    api.rules["cluster/firewall"] = [{"type": "in", "action": "ACCEPT", "macro": "SSH", "dport": "80"}]

    result = firewall_run(Action, module, client)

    assert result["changed"] is True
    assert result["firewall_rule"]["macro"] == "SSH"
    assert result["firewall_rule"]["dport"] == "443"
    api.put.assert_called_once()
    assert "macro" not in api.put.call_args.kwargs
    assert firewall_run(Action, module, client)["changed"] is False


def test_macro_normalization_applies_to_absent_identity_fields(firewall_rules_environment, firewall_run):
    module, client, api = firewall_rules_environment(
        state="absent",
        pos=0,
        type="in",
        action="ACCEPT",
        macro="ssh",
    )
    api.rules["cluster/firewall"] = [{"type": "in", "action": "ACCEPT", "macro": "SSH"}]

    result = firewall_run(Action, module, client)

    assert result["changed"] is True
    assert api.delete.call_args.args[0] == "cluster/firewall/rules/0"
    assert api.rules["cluster/firewall"] == []


def test_security_group_reference_rule_allows_only_group_parameters(firewall_rules_environment, firewall_run):
    module, client, api = firewall_rules_environment(
        type="group",
        action="web_servers",
        enable=False,
        comment="Use the web servers group",
        iface="net0",
    )
    result = firewall_run(Action, module, client)
    assert result["changed"] is True
    assert result["firewall_rule"]["type"] == "group"
    assert result["firewall_rule"]["action"] == "web_servers"
    api.post.assert_called_once_with(
        "cluster/firewall/rules",
        action="web_servers",
        comment="Use the web servers group",
        enable=0,
        iface="net0",
        type="group",
    )


@pytest.mark.parametrize(
    "parameters",
    [
        {"proto": "tcp"},
        {"sport": "111"},
        {"delete": ["proto"]},
    ],
)
def test_security_group_reference_rule_rejects_unsupported_fields_before_api_call(
    firewall_rules_environment, parameters
):
    module, client, api = firewall_rules_environment(type="group", action="web_servers", **parameters)
    handler = Action(module, client)
    with pytest.raises(module.Fail, match="type=group only support action"):
        handler.execute()
    api.post.assert_not_called()
    api.put.assert_not_called()


@pytest.mark.parametrize(
    "parameters,endpoint,rule_type",
    [
        ({}, "cluster/firewall/rules", "in"),
        ({"scope": "node", "node": "pve01"}, "nodes/pve01/firewall/rules", "in"),
        (
            {"scope": "vnet", "vnet": "myvnet"},
            "cluster/sdn/vnets/myvnet/firewall/rules",
            "forward",
        ),
        ({"scope": "qemu", "node": "pve01", "vmid": 100}, "nodes/pve01/qemu/100/firewall/rules", "in"),
        ({"scope": "lxc", "node": "pve01", "vmid": 101}, "nodes/pve01/lxc/101/firewall/rules", "in"),
    ],
)
def test_absent_rule_uses_position_to_delete_duplicate_fields_in_every_scope(
    firewall_rules_environment, firewall_run, parameters, endpoint, rule_type
):
    rule = {"type": rule_type, "action": "ACCEPT", "comment": "shared", "dport": "443"}
    module, client, api = firewall_rules_environment(
        **parameters,
        state="absent",
        pos=1,
        type=rule_type,
        action="ACCEPT",
        comment="shared",
        dport="443",
    )
    root = endpoint.rsplit("/rules", 1)[0]
    api.rules[root] = [dict(rule), dict(rule)]

    result = firewall_run(Action, module, client)

    assert result["changed"] is True
    assert api.delete.call_args.args[0] == endpoint + "/1"
    assert api.rules[root] == [rule]


def test_absent_rule_deletion_does_not_cross_into_another_scope(firewall_rules_environment, firewall_run):
    rule = {"type": "in", "action": "DROP", "comment": "shared"}
    module, client, api = firewall_rules_environment(
        scope="node",
        node="pve01",
        state="absent",
        pos=0,
        type="in",
        action="DROP",
        comment="shared",
    )
    api.rules["cluster/firewall"] = [dict(rule)]
    api.rules["nodes/pve01/firewall"] = [dict(rule)]

    result = firewall_run(Action, module, client)

    assert result["changed"] is True
    assert api.delete.call_args.args[0] == "nodes/pve01/firewall/rules/0"
    assert api.rules["nodes/pve01/firewall"] == []
    assert api.rules["cluster/firewall"] == [rule]


def test_rule_update_only_touches_specified_fields_and_verifies_readback(firewall_rules_environment, firewall_run):
    module, client, api = firewall_rules_environment(pos=0, source="192.0.2.0/24")
    api.rules["cluster/firewall"] = [
        {"type": "in", "action": "ACCEPT", "proto": "tcp", "dport": "443", "enable": 1},
        {"type": "out", "action": "DROP", "comment": "keep"},
    ]
    before = copy.deepcopy(api.rules)
    module.check_mode = True
    predicted = firewall_run(Action, module, client)
    assert predicted["changed"] is True
    assert predicted["firewall_rule"]["source"] == "192.0.2.0/24"
    assert api.rules == before
    api.put.assert_not_called()

    module.check_mode = False
    updated = firewall_run(Action, module, client)
    assert updated["changed"] is True
    assert updated["firewall_rule"]["dport"] == "443"
    assert api.rules["cluster/firewall"][1] == before["cluster/firewall"][1]
    assert firewall_run(Action, module, client)["changed"] is False
    module.params["pos"] = None
    independent = firewall_run(Info, module, client)
    assert independent["firewall_rules"][0]["source"] == "192.0.2.0/24"
    api.put.assert_called_once()


def test_rule_delete_optional_field_and_idempotency(firewall_rules_environment, firewall_run):
    module, client, api = firewall_rules_environment(pos=0, delete=["comment"], action="DROP")
    api.rules["cluster/firewall"] = [{"type": "in", "action": "DROP", "comment": "remove me"}]
    module.check_mode = True
    assert firewall_run(Action, module, client)["changed"] is True
    assert api.rules["cluster/firewall"][0]["comment"] == "remove me"
    module.check_mode = False
    result = firewall_run(Action, module, client)
    assert result["changed"] is True
    assert "comment" not in result["firewall_rule"]
    assert firewall_run(Action, module, client)["changed"] is False
    module.params["pos"] = None
    assert firewall_run(Info, module, client)["firewall_rules"][0]["action"] == "DROP"


def test_deleting_enable_is_rejected_before_native_write_can_enable_rule(firewall_rules_environment):
    module, client, api = firewall_rules_environment(pos=0, action="DROP", delete=["enable"])
    api.rules["cluster/firewall"] = [{"type": "in", "action": "DROP", "enable": 0}]

    handler = Action(module, client)
    with pytest.raises(module.Fail, match="enable cannot be deleted"):
        handler.execute()

    assert api.rules["cluster/firewall"][0]["enable"] == 0
    api.put.assert_not_called()


def test_rule_absent_check_mode_delete_and_missing_rule_idempotency(firewall_rules_environment, firewall_run):
    module, client, api = firewall_rules_environment(state="absent", pos=0, comment="owned")
    api.rules["cluster/firewall"] = [{"type": "in", "action": "DROP", "comment": "owned"}]
    module.check_mode = True
    assert firewall_run(Action, module, client)["changed"] is True
    module.params["pos"] = None
    assert firewall_run(Info, module, client)["firewall_rules"]
    module.params["pos"] = 0
    api.delete.assert_not_called()
    module.check_mode = False
    result = firewall_run(Action, module, client)
    assert result["changed"] is True
    assert result["firewall_rule"] is None
    assert firewall_run(Action, module, client)["changed"] is False
    module.params["pos"] = None
    assert firewall_run(Info, module, client)["firewall_rules"] == []


def test_info_missing_position_returns_empty_list(firewall_rules_environment, firewall_run):
    module, client, api = firewall_rules_environment(pos=2)
    api.rules["cluster/firewall"] = [{"type": "in", "action": "DROP"}]
    result = firewall_run(Info, module, client)
    assert result["changed"] is False
    assert result["firewall_rules"] == []
    api.get.assert_called_with("cluster/firewall/rules")


def test_icmp_type_return_uses_module_friendly_name(firewall_rules_environment, firewall_run):
    module, client, api = firewall_rules_environment(proto="icmp", icmp_type="echo-request")
    created = firewall_run(Action, module, client)

    assert api.rules["cluster/firewall"][0]["icmp-type"] == "echo-request"
    assert created["firewall_rule"]["icmp_type"] == "echo-request"
    assert "icmp-type" not in created["firewall_rule"]

    module.params["pos"] = None
    info = firewall_run(Info, module, client)
    assert info["firewall_rules"][0]["icmp_type"] == "echo-request"
    assert "icmp-type" not in info["firewall_rules"][0]


def test_absent_rule_identity_guard_fails_if_position_has_another_rule(firewall_rules_environment):
    module, client, api = firewall_rules_environment(state="absent", pos=0, comment="owned-rule")
    api.rules["cluster/firewall"] = [
        {"type": "in", "action": "DROP", "comment": "another-rule"},
        {"type": "in", "action": "ACCEPT", "comment": "owned-rule"},
    ]
    handler = Action(module, client)
    with pytest.raises(module.Fail, match="does not match the supplied identity fields"):
        handler.execute()
    assert api.rules["cluster/firewall"] == [
        {"type": "in", "action": "DROP", "comment": "another-rule"},
        {"type": "in", "action": "ACCEPT", "comment": "owned-rule"},
    ]
    api.delete.assert_not_called()


def test_absent_rule_identity_guard_is_idempotent_when_position_is_empty(firewall_rules_environment, firewall_run):
    module, client, api = firewall_rules_environment(state="absent", pos=0, comment="owned-rule")
    result = firewall_run(Action, module, client)
    assert result["changed"] is False
    assert api.rules == {}
    api.delete.assert_not_called()


def test_absent_fields_and_position_delete_one_of_identical_rules(firewall_rules_environment, firewall_run):
    rule = {"type": "in", "action": "DROP", "comment": "shared", "dport": "443"}
    module, client, api = firewall_rules_environment(
        state="absent",
        pos=1,
        type=rule["type"],
        action=rule["action"],
        comment=rule["comment"],
        dport=rule["dport"],
    )
    api.rules["cluster/firewall"] = [dict(rule), dict(rule)]

    module.check_mode = True
    prediction = firewall_run(Action, module, client)
    assert prediction["changed"] is True
    assert api.rules["cluster/firewall"] == [dict(rule), dict(rule)]
    api.delete.assert_not_called()

    module.check_mode = False
    result = firewall_run(Action, module, client)
    assert result["changed"] is True
    assert api.rules["cluster/firewall"] == [dict(rule)]
    api.delete.assert_called_once()
    assert api.delete.call_args.args[0] == "cluster/firewall/rules/1"

    assert firewall_run(Action, module, client)["changed"] is False
    api.delete.assert_called_once()


@pytest.mark.parametrize(
    "parameters",
    [
        {"scope": "vnet", "vnet": "myvnet", "type": "in"},
        {"scope": "cluster", "pos": 1, "type": "in"},
        {"scope": "cluster", "pos": 0, "delete": ["type"]},
    ],
)
def test_invalid_rule_requests_fail_before_mutation(firewall_rules_environment, parameters):
    module, client, api = firewall_rules_environment(**parameters)
    handler = Action(module, client)
    with pytest.raises(module.Fail):
        handler.execute()
    api.post.assert_not_called()
    api.put.assert_not_called()
    api.delete.assert_not_called()


def test_missing_guest_rules_info_and_absent_action_are_empty(firewall_rules_environment, firewall_run):
    module, client, api = firewall_rules_environment(
        scope="qemu", node="pve02", vmid=100, state="absent", pos=0, comment="owned"
    )
    assert firewall_run(Info, module, client)["firewall_rules"] == []
    assert firewall_run(Action, module, client)["changed"] is False
    api.post.assert_not_called()
    api.put.assert_not_called()
    api.delete.assert_not_called()


def test_stale_rule_digest_fails_before_writes(firewall_rules_environment):
    module, client, api = firewall_rules_environment(digest="stale", source="192.0.2.1")
    api.rules["cluster/firewall"] = [{"type": "in", "action": "ACCEPT"}]
    handler = Action(module, client)
    with pytest.raises(module.Fail, match="digest does not match"):
        handler.execute()
    api.put.assert_not_called()
    api.post.assert_not_called()


def test_new_rule_without_position_is_inserted_at_zero(firewall_rules_environment, firewall_run):
    module, client, api = firewall_rules_environment()
    api.rules["cluster/firewall"] = [{"type": "in", "action": "DROP"}]
    created = firewall_run(Action, module, client)
    assert created["changed"] is True
    assert created["firewall_rule"]["pos"] == 0
    assert created["firewall_rule"]["action"] == "ACCEPT"
    api.post.assert_called_once()
    api.put.assert_not_called()


def test_new_rule_without_position_allows_a_shared_comment(firewall_rules_environment, firewall_run):
    module, client, api = firewall_rules_environment(comment="webservers firewall rules", proto="tcp", dport="443")
    api.rules["cluster/firewall"] = [
        {
            "type": "in",
            "action": "ACCEPT",
            "enable": 0,
            "comment": "webservers firewall rules",
            "proto": "tcp",
            "dport": "80",
        }
    ]

    created = firewall_run(Action, module, client)
    assert created["changed"] is True
    assert created["firewall_rule"]["pos"] == 0
    assert created["firewall_rule"]["comment"] == "webservers firewall rules"
    assert api.rules["cluster/firewall"][1]["dport"] == "80"
    assert len(api.rules["cluster/firewall"]) == 2

    assert firewall_run(Action, module, client)["changed"] is False
    assert len(api.rules["cluster/firewall"]) == 2
    api.post.assert_called_once()


def test_new_rule_without_position_is_idempotent_for_exact_match(firewall_rules_environment, firewall_run):
    module, client, api = firewall_rules_environment(comment="managed")
    api.rules["cluster/firewall"] = [
        {"type": "out", "action": "DROP"},
        {"type": "in", "action": "ACCEPT", "comment": "managed", "enable": 0},
    ]
    result = firewall_run(Action, module, client)
    assert result["changed"] is False
    assert result["firewall_rule"]["pos"] == 1
    api.post.assert_not_called()
    api.put.assert_not_called()


def test_explicit_position_must_identify_existing_rule(firewall_rules_environment):
    module, client, api = firewall_rules_environment(pos=1)
    api.rules["cluster/firewall"] = [{"type": "in", "action": "DROP"}]
    handler = Action(module, client)
    with pytest.raises(module.Fail, match="pos must identify an existing rule"):
        handler.execute()
    api.post.assert_not_called()
    api.put.assert_not_called()


def test_absent_requires_position(firewall_rules_environment):
    module, client, api = firewall_rules_environment(state="absent", pos=None, comment="owned")
    handler = Action(module, client)
    with pytest.raises(module.Fail, match="pos is required with state=absent"):
        handler.execute()
    api.delete.assert_not_called()


def test_absent_rule_fields_guard_deletes_one_rule_with_shared_comment(firewall_rules_environment, firewall_run):
    criteria = {
        "type": "in",
        "action": "ACCEPT",
        "comment": "webservers firewall rules",
        "source": "192.0.2.0/24",
        "sport": "1024:65535",
        "dest": "198.51.100.10",
        "dport": "443",
    }
    module, client, api = firewall_rules_environment(
        state="absent",
        pos=1,
        type=criteria["type"],
        action=criteria["action"],
        comment=criteria["comment"],
        source=criteria["source"],
        sport=criteria["sport"],
        dest=criteria["dest"],
        dport=criteria["dport"],
    )
    api.rules["cluster/firewall"] = [
        {
            "type": "in",
            "action": "ACCEPT",
            "enable": 0,
            "comment": "webservers firewall rules",
            "dport": "80",
        },
        {
            "type": "in",
            "action": "ACCEPT",
            "enable": 1,
            "comment": "webservers firewall rules",
            "source": "192.0.2.0/24",
            "sport": "1024:65535",
            "dest": "198.51.100.10",
            "dport": "443",
        },
        {"type": "out", "action": "DROP", "comment": "other"},
    ]
    before = copy.deepcopy(api.rules["cluster/firewall"])

    module.check_mode = True
    prediction = firewall_run(Action, module, client)
    assert prediction["changed"] is True
    assert prediction["firewall_rule"] is None
    assert api.rules["cluster/firewall"] == before
    api.delete.assert_not_called()

    module.check_mode = False
    result = firewall_run(Action, module, client)
    assert result["changed"] is True
    assert api.rules["cluster/firewall"] == [before[0], before[2]]
    api.delete.assert_called_once()
    assert api.delete.call_args.args[0] == "cluster/firewall/rules/1"

    handler = Action(module, client)
    with pytest.raises(module.Fail, match="does not match the supplied identity fields"):
        handler.execute()
    api.delete.assert_called_once()

    module.params["pos"] = len(api.rules["cluster/firewall"])
    assert firewall_run(Action, module, client)["changed"] is False
    api.delete.assert_called_once()


def test_absent_rule_fields_guard_uses_position_when_fields_match_multiple_rules(firewall_rules_environment, firewall_run):
    module, client, api = firewall_rules_environment(state="absent", pos=0, action="DROP")
    api.rules["cluster/firewall"] = [
        {"type": "in", "action": "DROP", "comment": "one"},
        {"type": "out", "action": "DROP", "comment": "two"},
    ]
    result = firewall_run(Action, module, client)
    assert result["changed"] is True
    assert api.rules["cluster/firewall"] == [{"type": "out", "action": "DROP", "comment": "two"}]
    api.delete.assert_called_once()
    assert api.delete.call_args.args[0] == "cluster/firewall/rules/0"


@pytest.mark.parametrize(
    "parameters,message",
    [
        ({"state": "absent", "pos": 0}, "at least one rule field"),
        ({"state": "absent", "pos": 0, "comment": ""}, "must be nonempty"),
        ({"state": "absent", "pos": 0, "action": "DROP", "delete": ["comment"]}, "delete cannot be used"),
    ],
)
def test_invalid_absent_identity_requests_fail_before_mutation(firewall_rules_environment, parameters, message):
    module, client, api = firewall_rules_environment(**parameters)
    handler = Action(module, client)
    with pytest.raises(module.Fail, match=message):
        handler.execute()
    api.post.assert_not_called()
    api.put.assert_not_called()
    api.delete.assert_not_called()
