#!/usr/bin/python
# Copyright: (c) 2026, Ansible Proxmox Collection contributors
# GNU General Public License v3.0+ (see COPYING or https://www.gnu.org/licenses/gpl-3.0.txt)
# SPDX-License-Identifier: GPL-3.0-or-later

from __future__ import absolute_import, division, print_function

__metaclass__ = type

DOCUMENTATION = r"""
module: proxmox_firewall_rules_info
short_description: Retrieve Proxmox VE firewall rules
description:
- Lists ordered firewall rules at cluster, node, SDN VNet, QEMU VM or LXC container scope.
- Optionally retrieves one rule by its position.
version_added: 1.0.0
options:
  pos:
    type: int
    description: Optional zero-based rule position at any scope. Omit to retrieve all rules for the selected scope.
extends_documentation_fragment:
- ansible.proxmox.proxmox_base
- ansible.proxmox.proxmox_https_options
- ansible.proxmox.proxmox_firewall
attributes:
  check_mode:
    support: full
    description: Reads current firewall rules without mutations.
notes:
- A missing node, guest or visible VNet returns an empty list. A missing rule position also returns an empty list.
- Rules are returned in native order and retain API fields including position, digest, and derived IP version when provided.
- Forward rules only take effect when the nftables firewall is activated in the host options.
"""

EXAMPLES = r"""
- name: Read all cluster firewall rules
  ansible.proxmox.proxmox_firewall_rules_info:
    api_host: pve.example.com
    api_token_id: ansible@pve!automation
    api_token_secret: "{{ vault_proxmox_token_secret }}"
    scope: cluster

- name: Read a single VM firewall rule
  ansible.proxmox.proxmox_firewall_rules_info:
    api_host: pve.example.com
    api_token_id: ansible@pve!automation
    api_token_secret: "{{ vault_proxmox_token_secret }}"
    scope: qemu
    node: pve01
    vmid: 100
    pos: 0

- name: Read VNet forward rules
  ansible.proxmox.proxmox_firewall_rules_info:
    api_host: pve.example.com
    api_token_id: ansible@pve!automation
    api_token_secret: "{{ vault_proxmox_token_secret }}"
    scope: vnet
    vnet: myvnet
"""

RETURN = r"""
firewall_rules:
  description: Ordered native firewall rules; empty if the selected resource or rule position is missing.
  type: list
  elements: dict
  returned: always
  contains:
    pos:
      description: Zero-based rule position.
      type: int
    type:
      description: Rule direction/type.
      type: str
    action:
      description: Rule action or security-group name.
      type: str
    comment:
      description: Optional rule comment.
      type: str
    dest:
      description: Optional destination address, network, range, alias or IP set.
      type: str
    dport:
      description: Optional destination port or range.
      type: str
    enable:
      description: Whether the rule is enabled.
      type: int
    digest:
      description: Ruleset digest, when supplied by Proxmox.
      type: str
    icmp_type:
      description: Optional ICMP type, returned using the module parameter name; Proxmox calls it C(icmp-type).
      type: str
    iface:
      description: Optional interface name.
      type: str
    ipversion:
      description: Address IP version derived by Proxmox.
      type: int
    log:
      description: Optional rule logging level.
      type: str
    macro:
      description: Optional predefined firewall macro, returned using Proxmox's preferred capitalization.
      type: str
    proto:
      description: Optional IP protocol.
      type: str
    source:
      description: Optional source address, network, range, alias or IP set.
      type: str
    sport:
      description: Optional source port or range.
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
    firewall_rule_result_value,
    firewall_scope_spec,
)
from ansible_collections.ansible.proxmox.plugins.module_utils.proxmox_info import ProxmoxInfoModule


class ProxmoxFirewallRulesInfoModule(ProxmoxFirewallScope, ProxmoxInfoModule):
    result_key = "firewall_rules"

    def prepare_result(self, changed, resource=None, **values):
        return super().prepare_result(changed, resource=firewall_rule_result_value(resource), **values)

    def get_info(self):
        pos = self.module.params.get("pos")
        if pos is not None and pos < 0:
            self.module.fail_json(msg="pos must be zero or greater.")
        root = self.firewall_endpoint(missing_ok=True, scopes=FIREWALL_OPTION_SCOPES)
        if root is None:
            return []
        endpoint = root + "/rules"
        rules = self.firewall_rule_records(endpoint)
        self.firewall_rule_digest(rules, check_expected=False)
        if pos is not None:
            return [rules[pos]] if pos < len(rules) else []
        return rules


def main():
    options = firewall_scope_spec(FIREWALL_OPTION_SCOPES)
    options["pos"] = {"type": "int"}
    module = AnsibleModule(
        argument_spec=proxmox_argument_spec(options),
        supports_check_mode=True,
        required_together=proxmox_required_together(),
        mutually_exclusive=proxmox_mutually_exclusive(),
    )
    ProxmoxFirewallRulesInfoModule(module).execute()


if __name__ == "__main__":
    main()
