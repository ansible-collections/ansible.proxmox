# Copyright: (c) 2026, Ansible Proxmox Collection contributors
# GNU General Public License v3.0+ (see COPYING or https://www.gnu.org/licenses/gpl-3.0.txt)
# SPDX-License-Identifier: GPL-3.0-or-later

from __future__ import absolute_import, division, print_function

__metaclass__ = type

import copy
import json
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
import yaml
from proxmoxer.core import ResourceException

from ansible_collections.ansible.proxmox.plugins.doc_fragments.proxmox_firewall import ModuleDocFragment
from ansible_collections.ansible.proxmox.plugins.doc_fragments.proxmox_firewall_guest import (
    ModuleDocFragment as FirewallGuestDocFragment,
)
from ansible_collections.ansible.proxmox.plugins.module_utils.proxmox_firewall import (
    FIREWALL_OPTION_SCOPES,
    firewall_scope_spec,
    uri_to_template,
)
from ansible_collections.ansible.proxmox.plugins.modules.proxmox_firewall_options import (
    BOOLEAN,
    EXAMPLES as ACTION_EXAMPLES,
    INTEGER,
    OPTION_SCOPES,
    ProxmoxFirewallOptionsModule as Action,
)
from ansible_collections.ansible.proxmox.plugins.modules.proxmox_firewall_options_info import (
    RETURN as INFO_RETURN,
    ProxmoxFirewallOptionsInfoModule as Info,
)

EXPECTED_DEFAULTS = {
    "cluster": {
        "enable": 0, "ebtables": True, "policy_in": "DROP", "policy_out": "ACCEPT",
        "policy_forward": "ACCEPT", "log_ratelimit": {"enable": 1, "burst": 5, "rate": "1/second"},
    },
    "node": {
        "enable": True, "log_level_in": "nolog", "log_level_out": "nolog", "log_level_forward": "nolog",
        "log_nf_conntrack": False, "ndp": True, "nf_conntrack_allow_invalid": False, "nf_conntrack_helpers": "",
        "nf_conntrack_max": 262144, "nf_conntrack_tcp_timeout_established": 432000, "nf_conntrack_tcp_timeout_syn_recv": 60,
        "nftables": False, "nosmurfs": True, "protection_synflood": False,
        "protection_synflood_burst": 1000, "protection_synflood_rate": 200,
        "smurf_log_level": "nolog", "tcp_flags_log_level": "nolog", "tcpflags": False,
    },
    "vnet": {"enable": False, "log_level_forward": "nolog", "policy_forward": "ACCEPT"},
    "qemu": {
        "dhcp": True, "enable": False, "ipfilter": False, "log_level_in": "nolog", "log_level_out": "nolog",
        "macfilter": True, "ndp": True, "policy_in": "DROP", "policy_out": "ACCEPT", "radv": False,
    },
}
EXPECTED_DEFAULTS["lxc"] = EXPECTED_DEFAULTS["qemu"]
NO_API_DEFAULT = {
    "cluster": {"log_ratelimit", "policy_forward", "policy_in", "policy_out"},
    "node": {"log_level_forward", "log_level_in", "log_level_out", "nosmurfs", "smurf_log_level", "tcp_flags_log_level"},
    "vnet": {"log_level_forward", "policy_forward"},
    "qemu": {"ipfilter", "log_level_in", "log_level_out", "policy_in", "policy_out", "radv"},
    "lxc": {"ipfilter", "log_level_in", "log_level_out", "policy_in", "policy_out", "radv"},
}
SCHEMA_PATHS = {
    "cluster": "/cluster/firewall/options",
    "node": "/nodes/{node}/firewall/options",
    "vnet": "/cluster/sdn/vnets/{vnet}/firewall/options",
    "qemu": "/nodes/{node}/qemu/{vmid}/firewall/options",
    "lxc": "/nodes/{node}/lxc/{vmid}/firewall/options",
}


@pytest.mark.parametrize(
    "fragment,scopes",
    [
        (ModuleDocFragment.DOCUMENTATION, FIREWALL_OPTION_SCOPES),
        (FirewallGuestDocFragment.DOCUMENTATION, ("cluster", "qemu", "lxc")),
    ],
)
def test_firewall_scope_docs_match_argument_specs(fragment, scopes):
    documented = yaml.safe_load(fragment)["options"]
    spec = firewall_scope_spec(scopes)
    assert documented["scope"]["choices"] == spec["scope"]["choices"]
    assert set(documented) == set(spec)


@pytest.mark.parametrize(
    "configured,expected_rate_limit",
    [
        ({}, {"enable": 1, "burst": 5, "rate": "1/second"}),
        ({"log_ratelimit": "0,burst=9"}, {"enable": 0, "burst": 9, "rate": "1/second"}),
        ({"log_ratelimit": "enable=1,rate=2/minute"}, {"enable": 1, "burst": 5, "rate": "2/minute"}),
    ],
)
def test_cluster_info_merges_defaults_without_changing_saved_options(options_environment, firewall_run, configured, expected_rate_limit):
    module, client, api, options = options_environment()
    options.update(configured, enable=1, policy_in="ACCEPT", digest="current")
    result = firewall_run(Info, module, client)
    assert result["changed"] is False
    assert set(result) == {"changed", "firewall_options"}
    assert result["firewall_options"] == {
        "ebtables": True,
        "enable": 1,
        "policy_in": "ACCEPT",
        "policy_out": "ACCEPT",
        "policy_forward": "ACCEPT",
        "log_ratelimit": "enable={enable},burst={burst},rate={rate}".format(**expected_rate_limit),
        "digest": "current",
    }
    assert "effective_firewall_options" not in result
    assert options == dict(configured, enable=1, policy_in="ACCEPT", digest="current")
    api.put.assert_not_called()


def test_cluster_info_fills_an_empty_saved_response(options_environment, firewall_run):
    module, client, api, options = options_environment()
    result = firewall_run(Info, module, client)
    assert result["firewall_options"]["policy_in"] == "DROP"
    assert result["firewall_options"]["enable"] == 0
    assert result["firewall_options"]["log_ratelimit"] == "enable=1,burst=5,rate=1/second"
    assert options == {}
    assert "effective_firewall_options" not in result
    api.put.assert_not_called()


def test_cluster_info_retains_new_rate_limit_fields(options_environment, firewall_run):
    module, client, api, options = options_environment()
    options["log_ratelimit"] = "enable=1,burst=9,rate=1/second,newrate=4"
    result = firewall_run(Info, module, client)
    assert result["firewall_options"]["log_ratelimit"] == options["log_ratelimit"]
    assert "effective_firewall_options" not in result
    api.put.assert_not_called()


def test_noop_setter_keeps_a_read_only_saved_options_snapshot(options_environment, firewall_run):
    module, client, api, options = options_environment(check_mode=True)
    options.update(digest="current", enable=1)
    result = firewall_run(Action, module, client)
    assert result["changed"] is False
    assert result["firewall_options"] == options
    api.put.assert_not_called()


@pytest.mark.parametrize(
    "native,expected",
    [(True, True), (False, False), (1, True), (0, False), ("1", True), ("0", False)],
)
def test_cluster_ebtables_merged_value_is_always_boolean(options_environment, firewall_run, native, expected):
    module, client, api, options = options_environment()
    options["ebtables"] = native
    result = firewall_run(Info, module, client)
    assert options["ebtables"] == native
    assert result["firewall_options"]["ebtables"] is expected
    api.put.assert_not_called()


@pytest.mark.parametrize(
    "parameters",
    [
        {"scope": "node", "node": "pve01"},
        {"scope": "vnet", "vnet": "myvnet"},
        {"scope": "qemu", "node": "pve01", "vmid": 100},
        {"scope": "lxc", "node": "pve01", "vmid": 101},
    ],
)
def test_noncluster_info_includes_only_its_scope_defaults(options_environment, firewall_run, parameters):
    module, client, api, options = options_environment(**parameters)
    result = firewall_run(Info, module, client)
    assert options == {}
    scope = parameters["scope"]
    assert result["firewall_options"] == EXPECTED_DEFAULTS[scope]
    assert set(result["firewall_options"]) == {name for name, scopes in OPTION_SCOPES.items() if scope in scopes}
    assert result["firewall_options"]["enable"] is (scope == "node")
    if scope in ("qemu", "lxc"):
        assert result["firewall_options"]["dhcp"] is True
        assert result["firewall_options"]["policy_in"] == "DROP"
    assert "effective_firewall_options" not in result
    api.put.assert_not_called()


@pytest.mark.parametrize(
    "parameters,configured,expected",
    [
        (
            {"scope": "node", "node": "pve01"},
            {"enable": "0", "nosmurfs": 0, "nf_conntrack_max": 32768},
            {"enable": False, "nosmurfs": False, "nf_conntrack_max": 32768},
        ),
        ({"scope": "vnet", "vnet": "myvnet"}, {"enable": 1, "policy_forward": "DROP"}, {"enable": True, "policy_forward": "DROP"}),
        ({"scope": "qemu", "node": "pve01", "vmid": 100}, {"dhcp": 0, "policy_in": "ACCEPT"}, {"dhcp": False, "policy_in": "ACCEPT"}),
        ({"scope": "lxc", "node": "pve01", "vmid": 101}, {"radv": "1", "log_level_in": "info"}, {"radv": True, "log_level_in": "info"}),
    ],
)
def test_noncluster_info_overrides_defaults_without_modifying_saved_options(options_environment, firewall_run, parameters, configured, expected):
    module, client, api, options = options_environment(**parameters)
    options.update(configured, digest="current")
    result = firewall_run(Info, module, client)
    assert options == dict(configured, digest="current")
    assert all(result["firewall_options"][key] == value for key, value in expected.items())
    assert result["firewall_options"]["digest"] == "current"
    assert "effective_firewall_options" not in result
    api.put.assert_not_called()


def test_effective_defaults_cover_all_supported_options():
    for scope in FIREWALL_OPTION_SCOPES:
        names = {name for name, scopes in OPTION_SCOPES.items() if scope in scopes}
        assert set(EXPECTED_DEFAULTS[scope]) == names
    documented = yaml.safe_load(INFO_RETURN)
    assert set(documented) == {"firewall_options"}
    assert set(documented["firewall_options"]["contains"]) == set(OPTION_SCOPES) | {"digest"}


def test_node_example_includes_every_supported_node_option():
    example = next(
        task["ansible.proxmox.proxmox_firewall_options"]
        for task in yaml.safe_load(ACTION_EXAMPLES)
        if task["name"].startswith("Configure every node firewall option")
    )
    assert example["scope"] == "node"
    assert example["node"] == "pve01"
    assert {name for name in example if name in OPTION_SCOPES} == {
        name for name, scopes in OPTION_SCOPES.items() if "node" in scopes
    }


@pytest.mark.parametrize(
    "uri,template",
    [
        ("cluster/firewall/options", SCHEMA_PATHS["cluster"]),
        ("nodes/pve01/firewall/options?foo=bar", SCHEMA_PATHS["node"]),
        ("nodes/pve01/qemu/100/firewall/options", SCHEMA_PATHS["qemu"]),
        ("nodes/pve01/lxc/101/firewall/options", SCHEMA_PATHS["lxc"]),
        ("cluster/sdn/vnets/myvnet/firewall/options", SCHEMA_PATHS["vnet"]),
    ],
)
def test_firewall_schema_uri_templates(uri, template):
    assert uri_to_template(uri) == template


def test_live_schema_default_changes_affect_info_and_set_idempotency(options_environment, firewall_run):
    module, client, api, options = options_environment(scope="node", node="pve01", nf_conntrack_max=524288)
    api.schema_properties["node"]["nf_conntrack_max"]["default"] = 524288
    assert firewall_run(Info, module, client)["firewall_options"]["nf_conntrack_max"] == 524288
    assert firewall_run(Action, module, client)["changed"] is False
    assert options == {}
    api.put.assert_not_called()
    options["nf_conntrack_max"] = 262144
    assert firewall_run(Action, module, client)["changed"] is True
    api.put.assert_called_once_with("nodes/pve01/firewall/options", delete="nf_conntrack_max")
    assert firewall_run(Action, module, client)["changed"] is False


def test_schema_policy_default_takes_precedence_over_fallback(options_environment, firewall_run):
    module, client, api, options = options_environment(policy_in="ACCEPT")
    api.schema_properties["cluster"]["policy_in"]["default"] = "ACCEPT"
    assert firewall_run(Info, module, client)["firewall_options"]["policy_in"] == "ACCEPT"
    assert firewall_run(Action, module, client)["changed"] is False
    assert options == {}
    api.put.assert_not_called()


def test_new_schema_field_is_returned_without_guessing_unknown_default(options_environment, firewall_run):
    module, client, api, options = options_environment(scope="node", node="pve01")
    api.schema_properties["node"]["future_field"] = {"type": "integer", "default": 42}
    api.schema_properties["node"]["future_boolean"] = {"type": "boolean"}
    result = firewall_run(Info, module, client)
    assert result["firewall_options"]["future_field"] == 42
    assert result["firewall_options"]["future_boolean"] is None
    assert options == {}


def test_future_pve_version_uses_new_guest_schema_dhcp_default(options_environment, firewall_run):
    module, client, api, options = options_environment(scope="qemu", node="pve01", vmid=100, dhcp=False)
    api.pve_version = "10.0.1"
    assert firewall_run(Info, module, client)["firewall_options"]["dhcp"] is False
    assert firewall_run(Action, module, client)["changed"] is False
    assert options == {}
    api.put.assert_not_called()


def test_new_schema_rate_limit_default_is_used_in_info_and_set(options_environment, firewall_run):
    module, client, api, options = options_environment(log_ratelimit="0,burst=8")
    api.schema_properties["cluster"]["log_ratelimit"]["default"] = "0,burst=8,rate=2/minute"
    assert firewall_run(Info, module, client)["firewall_options"]["log_ratelimit"] == "enable=0,burst=8,rate=2/minute"
    assert firewall_run(Action, module, client)["changed"] is False
    assert options == {}
    api.put.assert_not_called()


def test_schema_fallback_url_uses_the_same_session_without_redirects(options_environment, firewall_run):
    module, client, api, _options = options_environment()
    original = api._store["session"].get.side_effect
    urls = []

    def get(url, **kwargs):
        urls.append(url)
        assert kwargs == {"allow_redirects": False}
        if url.endswith("/pve-docs/api-viewer/apidoc.js"):
            return SimpleNamespace(status_code=404)
        return original(url.replace("/api-viewer/", "/pve-docs/api-viewer/"), **kwargs)

    api._store["session"].get.side_effect = get
    assert firewall_run(Info, module, client)["firewall_options"]["policy_in"] == "DROP"
    assert urls == [
        "https://pve01.example:8006/pve-docs/api-viewer/apidoc.js",
        "https://pve01.example:8006/api-viewer/apidoc.js",
    ]


@pytest.mark.parametrize("status", [302, 403, 500])
def test_schema_request_errors_fail_before_writes(options_environment, status):
    module, client, api, _options = options_environment(policy_in="ACCEPT", check_mode=True)
    api._store["session"].get.side_effect = lambda *_args, **_kwargs: SimpleNamespace(status_code=status)
    handler = Action(module, client)
    with pytest.raises(module.Fail, match="firewall API schema"):
        handler.execute()
    api.put.assert_not_called()


def test_missing_schema_does_not_report_guessed_defaults(options_environment):
    module, client, api, _options = options_environment()
    api._store["session"].get.side_effect = lambda *_args, **_kwargs: SimpleNamespace(status_code=404)
    handler = Info(module, client)
    with pytest.raises(module.Fail, match="apidoc.js"):
        handler.execute()
    api.put.assert_not_called()


@pytest.mark.parametrize("text", ["not a schema", "const apiSchema = {};", "const apiSchema = [];"])
def test_invalid_schema_cannot_imply_default_values(options_environment, text):
    module, client, api, _options = options_environment()
    api._store["session"].get.side_effect = lambda *_args, **_kwargs: SimpleNamespace(status_code=200, text=text)
    handler = Info(module, client)
    with pytest.raises(module.Fail):
        handler.execute()
    api.put.assert_not_called()


def test_invalid_cluster_rate_limit_cannot_be_reported_as_effective(options_environment):
    module, client, api, options = options_environment()
    options["log_ratelimit"] = "burst=invalid"
    handler = Info(module, client)
    with pytest.raises(module.Fail, match="invalid log rate limiting"):
        handler.execute()
    api.put.assert_not_called()


def test_invalid_cluster_ebtables_is_not_reported_as_effective(options_environment):
    module, client, api, options = options_environment()
    options["ebtables"] = "invalid"
    handler = Info(module, client)
    with pytest.raises(module.Fail, match="invalid ebtables"):
        handler.execute()
    api.put.assert_not_called()


@pytest.fixture
def options_environment(firewall_environment):
    def create(**parameters):
        module, client, api = firewall_environment(**parameters)
        module.params.update(vnet=None, delete=None)
        module.params.update(parameters)
        options = {}
        original_get = api._get
        schema_properties = {}
        for scope, defaults in EXPECTED_DEFAULTS.items():
            properties = {"digest": {"type": "string"}, "delete": {"type": "string"}}
            for name, value in defaults.items():
                meta = {"type": "boolean" if name in BOOLEAN or name == "enable" and scope != "cluster" else "integer" if name in INTEGER else "string"}
                if name not in NO_API_DEFAULT[scope]:
                    meta["default"] = 0 if name == "dhcp" and scope in ("qemu", "lxc") else int(value) if isinstance(value, bool) else value
                properties[name] = meta
            schema_properties[scope] = properties
        schema = [{"children": [
            {"path": path, "info": {"PUT": {"parameters": {"properties": schema_properties[scope]}}}}
            for scope, path in SCHEMA_PATHS.items()
        ]}]
        api.pve_version = "9.3.1"

        def docs_get(url, **kwargs):
            assert kwargs == {"allow_redirects": False}
            assert url == "https://pve01.example:8006/pve-docs/api-viewer/apidoc.js"
            return SimpleNamespace(status_code=200, text="const apiSchema = " + json.dumps(schema) + ";\nExt.onReady(() => {})")

        api.schema_properties = schema_properties
        api._store = {"base_url": "https://pve01.example:8006/api2/json", "session": Mock(get=Mock(side_effect=docs_get))}

        def get(path, **values):
            if path == "cluster/sdn/vnets":
                return [{"vnet": "myvnet", "zone": "myzone"}]
            if path == "version":
                return {"version": api.pve_version}
            if path.endswith("/firewall/options"):
                return copy.deepcopy(options)
            return original_get(path, **values)

        def put(path, **values):
            if values.pop("digest", None) not in (None, options.get("digest")):
                raise ResourceException(409, "Conflict", "digest mismatch")
            for name in values.pop("delete", "").split(","):
                options.pop(name, None)
            options.update(values)

        api.get.side_effect = get
        api.put.side_effect = put
        return module, client, api, options

    return create


@pytest.mark.parametrize(
    "parameters,endpoint,permission",
    [
        ({}, "cluster/firewall/options", "/"),
        ({"scope": "node", "node": "pve01"}, "nodes/pve01/firewall/options", "/nodes/pve01"),
        ({"scope": "vnet", "vnet": "myvnet"}, "cluster/sdn/vnets/myvnet/firewall/options", "/sdn/zones/myzone/myvnet"),
        ({"scope": "qemu", "node": "pve01", "vmid": 100}, "nodes/pve01/qemu/100/firewall/options", "/vms/100"),
        ({"scope": "lxc", "node": "pve01", "vmid": 101}, "nodes/pve01/lxc/101/firewall/options", "/vms/101"),
    ],
)
def test_options_each_scope_idempotence_and_info(options_environment, firewall_run, parameters, endpoint, permission):
    module, client, api, options = options_environment(**parameters)
    module.params["enable"] = 1 if module.params["scope"] != "node" else 0
    module.check_mode = True
    assert firewall_run(Action, module, client)["changed"] is True
    assert options == {}
    api.put.assert_not_called()
    module.check_mode = False
    assert firewall_run(Action, module, client)["changed"] is True
    api.put.assert_called_once_with(endpoint, enable=module.params["enable"])
    assert firewall_run(Action, module, client)["changed"] is False
    assert firewall_run(Info, module, client)["firewall_options"]["enable"] == module.params["enable"]
    client.validate_pve_permissions.assert_any_call(api, permission)


def test_options_only_set_requested_values_and_reset_defaults(options_environment, firewall_run):
    module, client, api, options = options_environment(scope="qemu", node="pve01", vmid=100, ipfilter=True)
    options.update(enable=1, macfilter=0, policy_in="DROP")
    assert firewall_run(Action, module, client)["firewall_options"]["policy_in"] == "DROP"
    api.put.assert_called_once_with("nodes/pve01/qemu/100/firewall/options", ipfilter=1)
    module.params.update(ipfilter=None, macfilter=True)
    assert firewall_run(Action, module, client)["changed"] is True
    assert api.put.call_args.kwargs == {"delete": "macfilter"}
    assert firewall_run(Action, module, client)["changed"] is False


@pytest.mark.parametrize("original_policy", ["ACCEPT", "DROP", "REJECT"])
def test_cluster_logging_update_preserves_input_policy(options_environment, firewall_run, original_policy):
    rate = "enable=1,burst=7,rate=1/second"
    module, client, api, options = options_environment(log_ratelimit=rate)
    options["policy_in"] = original_policy
    result = firewall_run(Action, module, client)
    assert result["firewall_options"]["policy_in"] == original_policy
    api.put.assert_called_once_with("cluster/firewall/options", log_ratelimit=rate)
    assert firewall_run(Action, module, client)["changed"] is False
    assert options["policy_in"] == original_policy


def test_options_delete_and_digest(options_environment, firewall_run):
    module, client, api, options = options_environment(scope="cluster", delete=["policy_out"], digest="abcd")
    options.update(policy_out="DROP", enable=1, digest="abcd")
    result = firewall_run(Action, module, client)
    assert result["changed"] is True
    assert result["firewall_options"]["enable"] == 1
    api.put.assert_called_once_with("cluster/firewall/options", delete="policy_out", digest="abcd")
    assert firewall_run(Action, module, client)["changed"] is False


@pytest.mark.parametrize(
    "parameters",
    [
        {"scope": "node"}, {"scope": "node", "node": "pve01", "vmid": 100},
        {"scope": "cluster", "vnet": "myvnet"}, {"scope": "vnet", "vnet": "../x"},
        {"scope": "vnet", "vnet": "myvnet", "node": "pve01"},
        {"scope": "qemu", "node": "pve01", "vmid": 100, "vnet": "myvnet"},
        {"scope": "lxc", "node": "pve01", "vmid": 99},
    ],
)
def test_invalid_scope_parameters_do_not_call_api(options_environment, parameters):
    module, client, api = options_environment(**parameters)[:3]
    handler = Action(module, client)
    with pytest.raises(module.Fail):
        handler.execute()
    api.get.assert_not_called()
    api.put.assert_not_called()


@pytest.mark.parametrize("parameters", [
    {"scope": "cluster", "dhcp": True},
    {"scope": "node", "node": "pve01", "policy_in": "DROP"},
    {"scope": "qemu", "node": "pve01", "vmid": 100, "nf_conntrack_max": 32768},
    {"scope": "node", "node": "pve01", "nf_conntrack_max": 1},
    {"scope": "vnet", "vnet": "myvnet", "enable": 2},
    {"scope": "cluster", "enable": 2},
    {"scope": "cluster", "delete": ["dhcp"]},
    {"scope": "cluster", "delete": ["enable"], "enable": 1},
])
def test_invalid_options_never_write(options_environment, parameters):
    module, client, api = options_environment(**parameters)[:3]
    handler = Action(module, client)
    with pytest.raises(module.Fail):
        handler.execute()
    api.put.assert_not_called()


def test_cluster_enable_above_one_is_rejected_before_write(options_environment):
    module, client, api = options_environment(scope="cluster", enable=2)[:3]
    handler = Action(module, client)
    with pytest.raises(module.Fail, match="Proxmox anti-lockout behavior"):
        handler.execute()
    api.put.assert_not_called()


def test_missing_resource_is_null_for_info_but_fails_action(options_environment, firewall_run):
    module, client, api = options_environment(scope="qemu", node="pve02", vmid=100, enable=1)[:3]
    result = firewall_run(Info, module, client)
    assert result["firewall_options"] is None
    assert set(result) == {"changed", "firewall_options"}
    handler = Action(module, client)
    with pytest.raises(module.Fail, match="does not exist"):
        handler.execute()
    assert all("firewall/options" not in call.args[0] for call in api.get.call_args_list)


def test_stale_digest_and_readback_failure_preserve_mutation_state(options_environment, firewall_run):
    module, client, api, options = options_environment(enable=1, digest="stale")
    options["digest"] = "current"
    stale_handler = Action(module, client)
    with pytest.raises(module.Fail, match="digest does not match"):
        stale_handler.execute()
    api.put.assert_not_called()
    module.params["digest"] = "current"
    original = api.get.side_effect

    def get(path, **values):
        if api.put.called and path.endswith("/firewall/options"):
            raise ResourceException(500, "unavailable", "readback failed")
        return original(path, **values)

    api.get.side_effect = get
    readback_handler = Action(module, client)
    with pytest.raises(module.Fail) as failure:
        readback_handler.execute()
    assert failure.value.args[0]["changed"] is True


def test_malformed_options_response_fails(options_environment):
    module, client, api = options_environment()[:3]
    api.get.side_effect = lambda *_args, **_kwargs: []
    handler = Info(module, client)
    with pytest.raises(module.Fail, match="invalid mapping"):
        handler.execute()


def test_vnet_zone_optional_in_listing(options_environment, firewall_run):
    module, client, api = options_environment(scope="vnet", vnet="myvnet")[:3]
    original = api.get.side_effect

    def get(path, **values):
        if path == "cluster/sdn/vnets":
            return [{"vnet": "myvnet"}]
        if path == "cluster/sdn/vnets/myvnet":
            return {"vnet": "myvnet", "zone": "myzone"}
        return original(path, **values)

    api.get.side_effect = get
    assert firewall_run(Info, module, client)["firewall_options"]["policy_forward"] == "ACCEPT"
    client.validate_pve_permissions.assert_called_with(api, "/sdn/zones/myzone/myvnet")


def test_numeric_string_boolean_is_idempotent(options_environment, firewall_run):
    module, client, api, options = options_environment(scope="node", node="pve01", ndp=True, nftables=False)
    options.update(ndp="1", nftables="0")
    assert firewall_run(Action, module, client)["changed"] is False
    api.put.assert_not_called()


def test_log_ratelimit_canonical_order_is_idempotent(options_environment, firewall_run):
    module, client, api, options = options_environment(log_ratelimit="enable=1,burst=5,rate=1/second")
    options["log_ratelimit"] = "rate=1/second,enable=1,burst=5"
    assert firewall_run(Action, module, client)["changed"] is False
    api.put.assert_not_called()


@pytest.mark.parametrize(
    "parameters",
    [
        {"scope": "cluster", "enable": 0, "policy_in": "DROP", "log_ratelimit": "enable=1,burst=5"},
        {"scope": "node", "node": "pve01", "enable": 1, "log_level_in": "nolog", "nosmurfs": True, "nf_conntrack_helpers": ""},
        {"scope": "vnet", "vnet": "myvnet", "enable": 0, "policy_forward": "ACCEPT"},
        {"scope": "qemu", "node": "pve01", "vmid": 100, "dhcp": True, "policy_out": "ACCEPT"},
        {"scope": "lxc", "node": "pve01", "vmid": 101, "dhcp": True, "ipfilter": False},
    ],
)
def test_omitted_effective_defaults_need_no_write(options_environment, firewall_run, parameters):
    module, client, api = options_environment(**parameters)[:3]
    assert firewall_run(Action, module, client)["changed"] is False
    api.put.assert_not_called()


def test_guest_dhcp_disabled_when_unset_requires_a_write(options_environment, firewall_run):
    module, client, api, options = options_environment(scope="qemu", node="pve01", vmid=100, dhcp=False)
    assert firewall_run(Action, module, client)["changed"] is True
    api.put.assert_called_once_with("nodes/pve01/qemu/100/firewall/options", dhcp=0)
    assert options["dhcp"] == 0
    assert firewall_run(Action, module, client)["changed"] is False


def test_node_empty_conntrack_helpers_reset_by_deletion(options_environment, firewall_run):
    module, client, api, options = options_environment(scope="node", node="pve01", nf_conntrack_helpers="")
    options["nf_conntrack_helpers"] = "ftp"
    assert firewall_run(Action, module, client)["changed"] is True
    api.put.assert_called_once_with("nodes/pve01/firewall/options", delete="nf_conntrack_helpers")
    assert firewall_run(Action, module, client)["changed"] is False


def test_write_failure_is_reported_without_changed(options_environment):
    module, client, api = options_environment(policy_in="ACCEPT")[:3]
    api.put.side_effect = ResourceException(403, "Forbidden", "write denied")
    handler = Action(module, client)
    with pytest.raises(module.Fail) as failure:
        handler.execute()
    assert failure.value.args[0]["status_code"] == 403
    assert not failure.value.args[0].get("changed", False)


def test_ignored_write_is_not_reported_as_success(options_environment):
    module, client, api = options_environment(policy_in="ACCEPT")[:3]
    api.put.side_effect = lambda *_args, **_kwargs: None
    handler = Action(module, client)
    with pytest.raises(module.Fail, match="could not be verified") as failure:
        handler.execute()
    assert failure.value.args[0]["changed"] is True
