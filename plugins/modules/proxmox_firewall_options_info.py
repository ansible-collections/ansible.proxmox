#!/usr/bin/python
# Copyright: (c) 2026, Ansible Proxmox Collection contributors
# GNU General Public License v3.0+ (see COPYING or https://www.gnu.org/licenses/gpl-3.0.txt)
# SPDX-License-Identifier: GPL-3.0-or-later

from __future__ import absolute_import, division, print_function

__metaclass__ = type

DOCUMENTATION = r"""
module: proxmox_firewall_options_info
short_description: Read Proxmox VE firewall options at a selected scope
description:
- Retrieves firewall options for one cluster, node, SDN VNet, QEMU VM or LXC container.
version_added: 1.0.0
extends_documentation_fragment:
- ansible.proxmox.proxmox_base
- ansible.proxmox.proxmox_https_options
- ansible.proxmox.proxmox_firewall_options
attributes:
  check_mode:
    support: full
    description: Read-only in normal and check mode.
notes:
- A missing node, guest or visible VNet returns C(null). A malformed response or failed API request is an error.
- C(firewall_options) reports values at the selected scope, including defaults for unset options, but not settings
  inherited from other scopes. It does not distinguish explicitly saved values from defaults.
- C(digest) is preserved when provided by the API.
- Defaults are read from the target PVE host's C(apidoc.js) over the existing HTTPS connection; missing or invalid
  schema data fails the module. For fields without a schema default, known firewall behavior is used; unknown new fields
  are returned as null rather than assigned a guessed default.
- Boolean values are normalized to true/false. C(log_ratelimit) is a property string whether saved or defaulted.
- On PVE 9, unset guest DHCP is enabled by the firewall backend and GUI, although the API schema documents its default as 0.
"""

EXAMPLES = r"""
- name: Read cluster firewall options
  ansible.proxmox.proxmox_firewall_options_info:
    api_host: pve.example.com
    api_token_id: ansible@pve!automation
    api_token_secret: "{{ vault_proxmox_token_secret }}"
    scope: cluster

- name: Read an SDN VNet's firewall options
  ansible.proxmox.proxmox_firewall_options_info:
    api_host: pve.example.com
    api_token_id: ansible@pve!automation
    api_token_secret: "{{ vault_proxmox_token_secret }}"
    scope: vnet
    vnet: myvnet

- name: Read a node's firewall options
  ansible.proxmox.proxmox_firewall_options_info:
    api_host: pve.example.com
    api_token_id: ansible@pve!automation
    api_token_secret: "{{ vault_proxmox_token_secret }}"
    scope: node
    node: pve01
"""

RETURN = r"""
firewall_options:
  description:
  - Current options for the selected scope, or null when that resource does not exist.
  - Includes defaults for unset options and the API digest when available, but does not inherit options from other scopes.
  - Boolean fields are normalized and log_ratelimit is a property string.
  - Known fallback defaults are used where the schema has none; unknown new options have null values when unset.
  - The option names and applicable scopes are documented in the proxmox_firewall_options module.
  type: dict
  returned: always
  contains:
    digest:
      description: Configuration digest when supplied by the API; can be passed to the management module.
      type: str
    enable:
      description: Cluster firewall state (integer) or scoped enablement (boolean).
      type: raw
    ebtables:
      description: Whether ebtables is enabled (cluster only).
      type: bool
    dhcp:
      description: Guest DHCP setting (QEMU/LXC; PVE 9 defaults to true when unset).
      type: bool
    ipfilter:
      description: Guest IP filtering (QEMU/LXC).
      type: bool
    log_level_in:
      description: Incoming log level (node/QEMU/LXC).
      type: str
    log_level_out:
      description: Outgoing log level (node/QEMU/LXC).
      type: str
    log_level_forward:
      description: Forward log level (node/VNet).
      type: str
    log_nf_conntrack:
      description: Node conntrack logging.
      type: bool
    macfilter:
      description: Guest MAC filtering (QEMU/LXC).
      type: bool
    ndp:
      description: Neighbor discovery (node/QEMU/LXC).
      type: bool
    nf_conntrack_allow_invalid:
      description: Allow invalid conntrack packets on nodes.
      type: bool
    nf_conntrack_helpers:
      description: Node conntrack helper protocols.
      type: str
    nosmurfs:
      description: SMURFS filter on nodes.
      type: bool
    nf_conntrack_max:
      description: Maximum tracked node connections.
      type: int
    nf_conntrack_tcp_timeout_established:
      description: Node established TCP timeout.
      type: int
    nf_conntrack_tcp_timeout_syn_recv:
      description: Node TCP SYN-received timeout.
      type: int
    nftables:
      description: Node nftables firewall backend.
      type: bool
    policy_in:
      description: Input policy (cluster/QEMU/LXC; falls back to DROP).
      type: str
    policy_out:
      description: Output policy (cluster/QEMU/LXC; falls back to ACCEPT).
      type: str
    policy_forward:
      description: Forward policy (cluster/VNet; falls back to ACCEPT).
      type: str
    protection_synflood:
      description: Node SYN-flood protection.
      type: bool
    protection_synflood_burst:
      description: Node SYN-flood rate burst.
      type: int
    protection_synflood_rate:
      description: Node SYN-flood rate.
      type: int
    radv:
      description: Guest router advertisements (QEMU/LXC).
      type: bool
    smurf_log_level:
      description: Node SMURFS log level.
      type: str
    tcp_flags_log_level:
      description: Node TCP flags log level.
      type: str
    tcpflags:
      description: Node TCP flags filter.
      type: bool
    log_ratelimit:
      description: Cluster log-rate-limit property string, including defaults for omitted subfields.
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
from ansible_collections.ansible.proxmox.plugins.module_utils.proxmox_info import ProxmoxInfoModule
from ansible_collections.ansible.proxmox.plugins.module_utils.proxmox_resource import ProxmoxResourceModule


class ProxmoxFirewallOptionsInfoModule(ProxmoxFirewallScope, ProxmoxInfoModule):
    result_key = "firewall_options"

    def get_info(self):
        saved = self.firewall_options(missing_ok=True)
        if saved is None:
            return None
        scope = self.module.params.get("scope", "cluster")
        defaults, booleans = self.firewall_schema_defaults(scope)
        result = self.firewall_effective_options(scope, saved, defaults, booleans)
        if scope == "cluster" and isinstance(result.get("log_ratelimit"), dict):
            result["log_ratelimit"] = ProxmoxResourceModule._serialize_formatted_options(result["log_ratelimit"])
        if "digest" in saved:
            result["digest"] = saved["digest"]
        return result


def main():
    module = AnsibleModule(
        argument_spec=proxmox_argument_spec(firewall_scope_spec(FIREWALL_OPTION_SCOPES)),
        supports_check_mode=True,
        required_together=proxmox_required_together(),
        mutually_exclusive=proxmox_mutually_exclusive(),
    )
    ProxmoxFirewallOptionsInfoModule(module).execute()


if __name__ == "__main__":
    main()
