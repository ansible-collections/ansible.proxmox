#!/usr/bin/python
# Copyright: (c) 2026, Ansible Proxmox Collection contributors
# GNU General Public License v3.0+ (see COPYING or https://www.gnu.org/licenses/gpl-3.0.txt)
# SPDX-License-Identifier: GPL-3.0-or-later

from __future__ import absolute_import, division, print_function

__metaclass__ = type

DOCUMENTATION = r"""
module: proxmox_firewall_options
short_description: Manage Proxmox VE firewall options at a selected scope
description:
- Updates only the specified options at cluster, node, SDN VNet, QEMU VM or LXC container scope.
- Unspecified options are preserved. Use O(delete) to remove an explicit setting and inherit the native default.
version_added: 1.0.0
options:
  delete:
    type: list
    elements: str
    description:
    - Option names to reset through the API delete directive.
    - Each name must apply to the selected scope and must not also be set.
  digest:
    type: str
    description:
    - Optional expected configuration digest. Requires a matching digest in the GET response.
    - The current digest is passed with writes when available.
  enable:
    type: int
    description: Enable or disable the firewall with 0 or 1. Applies to all scopes.
  ebtables:
    type: bool
    description: Enable ebtables rules. Cluster only.
  log_ratelimit:
    type: str
    description: Native log-rate-limit property string (for example C(enable=1,burst=5,rate=1/second)). Cluster only.
  policy_forward:
    type: str
    choices: [ACCEPT, DROP]
    description: Forward traffic policy. Cluster and SDN VNet only.
  policy_in:
    type: str
    choices: [ACCEPT, REJECT, DROP]
    description: Input traffic policy. Cluster, QEMU and LXC only.
  policy_out:
    type: str
    choices: [ACCEPT, REJECT, DROP]
    description: Output traffic policy. Cluster, QEMU and LXC only.
  log_level_forward:
    type: str
    choices: [emerg, alert, crit, err, warning, notice, info, debug, nolog]
    description: Forward traffic logging level. Node and SDN VNet only.
  log_level_in:
    type: str
    choices: [emerg, alert, crit, err, warning, notice, info, debug, nolog]
    description: Input traffic logging level. Node, QEMU and LXC only.
  log_level_out:
    type: str
    choices: [emerg, alert, crit, err, warning, notice, info, debug, nolog]
    description: Output traffic logging level. Node, QEMU and LXC only.
  ndp:
    type: bool
    description: Enable Neighbor Discovery Protocol. Node, QEMU and LXC only.
  log_nf_conntrack:
    type: bool
    description: Log connection-tracking information. Node only.
  nf_conntrack_allow_invalid:
    type: bool
    description: Allow invalid connection-tracking packets. Node only.
  nf_conntrack_helpers:
    type: str
    description: Comma-separated conntrack helpers (amanda, ftp, irc, netbios-ns, pptp, sane, sip, snmp, tftp). Node only.
  nf_conntrack_max:
    type: int
    description: Maximum tracked connections (at least 32768). Node only.
  nf_conntrack_tcp_timeout_established:
    type: int
    description: Established TCP connection timeout (at least 7875). Node only.
  nf_conntrack_tcp_timeout_syn_recv:
    type: int
    description: TCP SYN-received timeout (30 to 60). Node only.
  nftables:
    type: bool
    description: Enable the nftables-based firewall. Node only.
  nosmurfs:
    type: bool
    description: Enable SMURFS filtering. Node only.
  protection_synflood:
    type: bool
    description: Enable SYN-flood protection. Node only.
  protection_synflood_burst:
    type: int
    description: SYN-flood rate burst per source IP (at most 1000000). Node only.
  protection_synflood_rate:
    type: int
    description: SYN-flood rate per source IP (at most 1000000). Node only.
  smurf_log_level:
    type: str
    choices: [emerg, alert, crit, err, warning, notice, info, debug, nolog]
    description: SMURFS filter logging level. Node only.
  tcp_flags_log_level:
    type: str
    choices: [emerg, alert, crit, err, warning, notice, info, debug, nolog]
    description: Illegal TCP flags logging level. Node only.
  tcpflags:
    type: bool
    description: Filter illegal TCP flag combinations. Node only.
  dhcp:
    type: bool
    description: Enable DHCP. QEMU and LXC only.
  ipfilter:
    type: bool
    description: Enable default IP filters for guest interfaces. QEMU and LXC only.
  macfilter:
    type: bool
    description: Enable MAC address filtering. QEMU and LXC only.
  radv:
    type: bool
    description: Allow sending router advertisements. QEMU and LXC only.
extends_documentation_fragment:
- ansible.proxmox.proxmox_base
- ansible.proxmox.proxmox_https_options
- ansible.proxmox.proxmox_firewall
attributes:
  check_mode:
    support: full
    description: Reads and validates options, predicts changes without PUT.
notes:
- The API may omit options using their defaults. The module reads the target host's C(apidoc.js) over the existing HTTPS
  connection before predicting or writing changes; inaccessible or invalid schema data causes an explicit failure.
- A desired value equal to the effective default is idempotent, and resets a different explicit value through the native delete directive.
- On PVE 9, unset guest DHCP is enabled by the firewall backend even though the API schema lists a default of 0.
- Cluster enable values above 1 invoke Proxmox anti-lockout behavior and are rejected because PVE normalizes them on readback.
- Native write privileges depend on scope; this collection additionally checks propagated Administrator permissions.
"""

EXAMPLES = r"""
- name: Enable the cluster firewall
  ansible.proxmox.proxmox_firewall_options:
    api_host: pve.example.com
    api_token_id: ansible@pve!automation
    api_token_secret: "{{ vault_proxmox_token_secret }}"
    enable: 1
    policy_in: DROP

- name: Configure VM firewall options
  ansible.proxmox.proxmox_firewall_options:
    api_host: pve.example.com
    api_token_id: ansible@pve!automation
    api_token_secret: "{{ vault_proxmox_token_secret }}"
    scope: qemu
    node: pve01
    vmid: 100
    enable: 1
    ipfilter: true

- name: Configure every node firewall option after reviewing access rules
  ansible.proxmox.proxmox_firewall_options:
    api_host: pve.example.com
    api_token_id: ansible@pve!automation
    api_token_secret: "{{ vault_proxmox_token_secret }}"
    scope: node
    node: pve01
    enable: 1
    log_level_forward: nolog
    log_level_in: nolog
    log_level_out: nolog
    log_nf_conntrack: false
    ndp: true
    nf_conntrack_allow_invalid: false
    nf_conntrack_helpers: ""
    nf_conntrack_max: 262144
    nf_conntrack_tcp_timeout_established: 432000
    nf_conntrack_tcp_timeout_syn_recv: 60
    nftables: false
    nosmurfs: true
    protection_synflood: false
    protection_synflood_burst: 1000
    protection_synflood_rate: 200
    smurf_log_level: nolog
    tcp_flags_log_level: nolog
    tcpflags: false

- name: Reset the VNet forward policy to its native default
  ansible.proxmox.proxmox_firewall_options:
    api_host: pve.example.com
    api_token_id: ansible@pve!automation
    api_token_secret: "{{ vault_proxmox_token_secret }}"
    scope: vnet
    vnet: myvnet
    delete: [policy_forward]
"""

RETURN = r"""
firewall_options:
  description: Current options from Proxmox, or predicted options in check mode. Additional native fields are preserved.
  type: dict
  returned: always
  contains:
    enable:
      description: Firewall enable setting, when provided by the API or predicted.
      type: raw
    digest:
      description: Native configuration digest, when returned by the API. Check-mode predictions retain the original digest.
      type: str
"""

from ansible.module_utils.basic import AnsibleModule
from ansible_collections.ansible.proxmox.plugins.module_utils.proxmox import (
    proxmox_argument_spec,
    proxmox_mutually_exclusive,
    proxmox_required_together,
)
from ansible_collections.ansible.proxmox.plugins.module_utils.proxmox_firewall import (
    FIREWALL_OPTION_SCOPES,
    ProxmoxFirewallScope,
    firewall_scope_spec,
)
from ansible_collections.ansible.proxmox.plugins.module_utils.proxmox_resource import ProxmoxResourceModule

GUEST = ("qemu", "lxc")
OPTION_SCOPES = {
    "enable": FIREWALL_OPTION_SCOPES,
    "ebtables": ("cluster",),
    "log_ratelimit": ("cluster",),
    "policy_forward": ("cluster", "vnet"),
    "policy_in": ("cluster",) + GUEST,
    "policy_out": ("cluster",) + GUEST,
    "log_level_forward": ("node", "vnet"),
    "log_level_in": ("node",) + GUEST,
    "log_level_out": ("node",) + GUEST,
    "ndp": ("node",) + GUEST,
    **{name: ("node",) for name in (
        "log_nf_conntrack", "nf_conntrack_allow_invalid", "nf_conntrack_helpers", "nf_conntrack_max",
        "nf_conntrack_tcp_timeout_established", "nf_conntrack_tcp_timeout_syn_recv", "nftables", "nosmurfs",
        "protection_synflood", "protection_synflood_burst", "protection_synflood_rate",
        "smurf_log_level", "tcp_flags_log_level", "tcpflags",
    )},
    **dict.fromkeys(("dhcp", "ipfilter", "macfilter", "radv"), GUEST),
}
BOOLEAN = {
    "ebtables", "ndp", "log_nf_conntrack", "nf_conntrack_allow_invalid", "nftables", "nosmurfs",
    "protection_synflood", "tcpflags", "dhcp", "ipfilter", "macfilter", "radv",
}
INTEGER = {
    "enable", "nf_conntrack_max", "nf_conntrack_tcp_timeout_established",
    "nf_conntrack_tcp_timeout_syn_recv", "protection_synflood_burst", "protection_synflood_rate",
}
LOG_LEVELS = ["emerg", "alert", "crit", "err", "warning", "notice", "info", "debug", "nolog"]
LIMITS = {
    "nf_conntrack_max": (32768, None), "nf_conntrack_tcp_timeout_established": (7875, None),
    "nf_conntrack_tcp_timeout_syn_recv": (30, 60), "protection_synflood_burst": (0, 1000000),
    "protection_synflood_rate": (0, 1000000),
}


class ProxmoxFirewallOptionsModule(ProxmoxFirewallScope):
    result_key = "firewall_options"

    def _validate_option(self, name, value, scope, defaults):
        if scope not in OPTION_SCOPES[name]:
            self.module.fail_json(msg="{0} is not available for {1} firewall scope.".format(name, scope))
        if name not in defaults:
            self.module.fail_json(msg="{0} is not supported by the live {1} firewall schema.".format(name, scope))
        if name == "enable" and scope == "cluster" and value > 1:
            self.module.fail_json(
                msg="Cluster enable values above 1 invoke Proxmox anti-lockout behavior and are not supported; use 0 or 1."
            )
        if name == "enable" and value not in (0, 1):
            self.module.fail_json(msg="enable must be 0 or 1.")
        if name in LIMITS:
            minimum, maximum = LIMITS[name]
            if value < minimum or (maximum is not None and value > maximum):
                self.module.fail_json(msg="{0} is outside the API's supported range.".format(name))

    def _desired_parameters(self, scope, defaults):
        desired = {}
        for name in OPTION_SCOPES:
            value = self.module.params.get(name)
            if value is None:
                continue
            self._validate_option(name, value, scope, defaults)
            desired[name] = int(value) if name in BOOLEAN else value
        return desired

    def _reset_helpers_to_default(self, scope, desired, defaults):
        reset = scope == "node" and defaults.get("nf_conntrack_helpers") == "" and desired.get("nf_conntrack_helpers") == ""
        if reset:
            desired.pop("nf_conntrack_helpers")
        return reset

    def _requested_log_ratelimit_matches(self, scope, current, desired, defaults, booleans):
        if "log_ratelimit" not in desired:
            return False
        requested = self._parse_formatted_options(desired["log_ratelimit"])
        for key in ("0", "1"):
            if requested.get(key) == "":
                requested["enable"] = requested.pop(key) or key
        existing = self.firewall_effective_options(scope, current, defaults, booleans)["log_ratelimit"]
        return bool(requested) and all(str(existing.get(key)) == value for key, value in requested.items())

    def _validate_deletions(self, scope, deletions, specified):
        if len(deletions) != len(set(deletions)):
            self.module.fail_json(msg="delete must not contain duplicate option names.")
        for name in deletions:
            applicable = OPTION_SCOPES.get(name)
            if applicable is None or scope not in applicable or name in specified:
                self.module.fail_json(msg="delete contains an invalid, unavailable or simultaneously set option: {0}.".format(name))

    @staticmethod
    def _is_nondefault_value(name, current, defaults):
        return (
            name in current
            and current[name] not in (None, "")
            and not ProxmoxResourceModule.parameter_values_equal(current[name], defaults.get(name))
        )

    def _updates(self, current, defaults, booleans):
        scope = self.module.params["scope"]
        desired = self._desired_parameters(scope, defaults)
        specified = set(desired)
        reset_helpers = self._reset_helpers_to_default(scope, desired, defaults)
        if self._requested_log_ratelimit_matches(scope, current, desired, defaults, booleans):
            desired.pop("log_ratelimit")
        defaults = {name: value for name, value in defaults.items() if name != "log_ratelimit"}
        deletions = self.module.params.get("delete") or []
        self._validate_deletions(scope, deletions, specified)
        updates = ProxmoxResourceModule.get_parameter_updates(current, desired, defaults)
        reset = set(updates.get("delete", "").split(",")) - {""}
        if reset_helpers and current.get("nf_conntrack_helpers"):
            reset.add("nf_conntrack_helpers")
        for name in deletions:
            if self._is_nondefault_value(name, current, defaults):
                reset.add(name)
        if reset:
            updates["delete"] = ",".join(sorted(reset))
        return updates

    def execute(self):
        current = self.firewall_options()
        defaults, booleans = self.firewall_schema_defaults(self.module.params["scope"])
        updates = self._updates(current, defaults, booleans)
        if not updates:
            self.exit(changed=False, resource=current)
        if self.module.check_mode:
            self.exit(changed=True, resource=ProxmoxResourceModule.apply_parameter_updates(current, updates))
        digest = current.get("digest")
        self.call_mutation(
            "Updating firewall options", self.api.put, self._firewall_options_endpoint,
            **dict(updates, **({"digest": digest} if digest is not None else {})),
        )
        result = self.firewall_options(readback=True)
        if self._updates(result, defaults, booleans):
            self.client.fail_request("Firewall options update could not be verified.")
        self.exit(changed=True, resource=result)


def main():
    options = firewall_scope_spec(FIREWALL_OPTION_SCOPES)
    for name in OPTION_SCOPES:
        if name in BOOLEAN:
            option_type = "bool"
        elif name in INTEGER:
            option_type = "int"
        else:
            option_type = "str"
        spec = {"type": option_type}
        if name.startswith("log_level_") or name in ("smurf_log_level", "tcp_flags_log_level"):
            spec["choices"] = LOG_LEVELS
        elif name == "policy_forward":
            spec["choices"] = ["ACCEPT", "DROP"]
        elif name in ("policy_in", "policy_out"):
            spec["choices"] = ["ACCEPT", "REJECT", "DROP"]
        options[name] = spec
    options.update({"delete": {"type": "list", "elements": "str"}, "digest": {"type": "str"}})
    module = AnsibleModule(
        argument_spec=proxmox_argument_spec(options),
        supports_check_mode=True,
        required_together=proxmox_required_together(),
        mutually_exclusive=proxmox_mutually_exclusive(),
    )
    ProxmoxFirewallOptionsModule(module).execute()


if __name__ == "__main__":
    main()
