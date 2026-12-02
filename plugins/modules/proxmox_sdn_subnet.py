#!/usr/bin/python
# Copyright: (c) 2026, Ansible Proxmox Collection contributors
# GNU General Public License v3.0+ (see COPYING or https://www.gnu.org/licenses/gpl-3.0.txt)
# SPDX-License-Identifier: GPL-3.0-or-later

from __future__ import absolute_import, division, print_function

__metaclass__ = type

DOCUMENTATION = r"""
---
module: proxmox_sdn_subnet
short_description: Manage Proxmox SDN subnets
description:
  - Create, update, or delete a subnet attached to an existing SDN VNet.
  - O(subnet) is the network CIDR used for creation; Proxmox assigns an internal ID based on its zone and the CIDR.
  - Omitted configuration options are preserved. Use an empty string or an empty DHCP range list to clear an optional setting.
  - Changes to saved SDN configuration must be applied separately in Proxmox to take effect on nodes.
version_added: "1.0.0"
options:
  vnet:
    description: ID of the VNet containing the subnet.
    type: str
    required: true
  subnet:
    description: Network CIDR (for example, C(192.0.2.0/24)).
    type: str
    required: true
  state:
    description: Whether the subnet should exist.
    type: str
    choices: [present, absent]
    default: present
  gateway:
    description: Gateway IP address assigned to the VNet for layer-3 zones.
    type: str
  dhcp_dns_server:
    description: DNS server IP address for DHCP, in the same address family as the subnet.
    type: str
  dhcp_range:
    description: DHCP ranges. An empty list removes all existing ranges.
    type: list
    elements: dict
    suboptions:
      start_address:
        description: First address in the range.
        type: str
        required: true
      end_address:
        description: Last address in the range.
        type: str
        required: true
  dnszoneprefix:
    description: DNS domain zone prefix.
    type: str
  snat:
    description: Enable source NAT (masquerading) for this subnet.
    type: bool
  digest:
    description: Optional digest for protecting updates to an existing subnet against concurrent changes.
    type: str
  lock_token:
    description: Optional token for unlocking the global SDN configuration during writes.
    type: str
extends_documentation_fragment:
  - ansible.proxmox.proxmox_base
  - ansible.proxmox.proxmox_https_options
  - ansible.proxmox.proxmox_task
attributes:
  check_mode:
    support: full
    description: Predicts subnet changes without writing to the API.
notes:
  - Requires SDN.Allocate permission on the VNet's SDN ACL path.
  - The API validates gateway, DHCP and DNS values. Check mode does not validate server-side constraints.
seealso:
  - module: ansible.proxmox.proxmox_sdn_subnet_info
"""

EXAMPLES = r"""
- name: Create a subnet with DHCP
  ansible.proxmox.proxmox_sdn_subnet:
    api_host: pve.example.com
    api_token_id: ansible@pve!automation
    api_token_secret: "{{ vault_proxmox_token_secret }}"
    vnet: office
    subnet: 192.0.2.0/24
    gateway: 192.0.2.1
    dhcp_dns_server: 192.0.2.53
    dhcp_range:
      - start_address: 192.0.2.100
        end_address: 192.0.2.200
    dnszoneprefix: office
    snat: true

- name: Remove a subnet
  ansible.proxmox.proxmox_sdn_subnet:
    api_host: pve.example.com
    api_token_id: ansible@pve!automation
    api_token_secret: "{{ vault_proxmox_token_secret }}"
    vnet: office
    subnet: 192.0.2.0/24
    state: absent
"""

RETURN = r"""
subnet:
  description: Current or predicted subnet configuration, or null when absent.
  returned: always
  type: dict
  contains:
    cidr:
      description: Network CIDR.
      type: str
      returned: when the subnet exists
    subnet:
      description: Proxmox-generated subnet ID.
      type: str
      returned: when the subnet exists in Proxmox
    digest:
      description: Current configuration digest; omitted for predicted changes in check mode.
      type: str
      returned: when supplied by the API
"""

import ipaddress
import re

from ansible.module_utils.basic import AnsibleModule

from ansible_collections.ansible.proxmox.plugins.module_utils.proxmox import (
    proxmox_mutually_exclusive,
    proxmox_required_together,
    proxmox_resource_argument_spec,
)
from ansible_collections.ansible.proxmox.plugins.module_utils.proxmox_resource import ProxmoxResourceModule


SUBNET_OPTIONS = {
    "gateway": "gateway",
    "dhcp_dns_server": "dhcp-dns-server",
    "dhcp_range": "dhcp-range",
    "dnszoneprefix": "dnszoneprefix",
    "snat": "snat",
}


class ProxmoxSdnSubnetModule(ProxmoxResourceModule):
    """Reconcile an SDN subnet using the shared resource lifecycle."""

    result_key = "subnet"

    def _endpoint(self):
        return self.api.cluster.sdn.vnets(self.module.params["vnet"]).subnets

    def _find_subnet(self):
        """Find the subnet by CIDR; the API's path ID is not the creation CIDR."""
        subnets = self.call_api("Listing SDN subnets", self._endpoint().get)
        if not isinstance(subnets, list) or any(not isinstance(item, dict) for item in subnets):
            self.client.fail_request("SDN subnets endpoint returned an unexpected response.")
        return next((item for item in subnets if item.get("cidr") == self.cidr), None)

    def get_resource(self):
        params = self.module.params
        if re.fullmatch(r"[A-Za-z][A-Za-z0-9]{0,6}[A-Za-z0-9]", params["vnet"]) is None:
            self.module.fail_json(msg="vnet must be 2 to 8 alphanumeric characters and start with a letter.")
        try:
            network = ipaddress.ip_network(params["subnet"], strict=True)
        except ValueError:
            self.module.fail_json(msg="subnet must be a network CIDR with no host bits set.")
        self.cidr = str(network)
        if params["state"] == "absent" and params.get("digest") is not None:
            self.module.fail_json(msg="digest cannot be supplied with state=absent.")
        resource = self._find_subnet()
        if resource is None:
            if params["state"] == "present" and params.get("digest") is not None:
                self.module.fail_json(msg="digest can only be used when updating an existing subnet.")
            return None
        if params["state"] == "present" and params.get("digest") is not None and params["digest"] != resource.get("digest"):
            self.module.fail_json(msg="SDN subnet digest does not match; read the current configuration before retrying.")
        return resource

    @staticmethod
    def _canonical_ranges(value):
        """Compare API property strings and returned mappings without ordering noise."""
        ranges = []
        for item in value or []:
            if isinstance(item, str):
                item = ProxmoxResourceModule._parse_formatted_options(item)
            ranges.append((item.get("start-address"), item.get("end-address")))
        return sorted(ranges)

    def _configuration(self):
        """Map supplied Ansible options to the API, separating requested clears."""
        values, clears = {}, []
        for option, api_name in SUBNET_OPTIONS.items():
            value = self.module.params.get(option)
            if value is None:
                continue
            if option == "dhcp_range":
                value = ["start-address={0},end-address={1}".format(item["start_address"], item["end_address"]) for item in value]
            elif option == "snat":
                value = int(value)
            if value == "" or value == []:
                clears.append(api_name)
            else:
                values[api_name] = value
        return values, clears

    def get_update_parameters(self, resource):
        values, clears = self._configuration()
        ranges = values.get("dhcp-range")
        if ranges is not None and self._canonical_ranges(ranges) == self._canonical_ranges(resource.get("dhcp-range")):
            values.pop("dhcp-range")
        updates = self.get_parameter_updates(resource, values, {"snat": 0})
        deletions = updates.get("delete", "").split(",") if "delete" in updates else []
        for name in clears:
            if resource.get(name) not in (None, "", []):
                deletions.append(name)
        if deletions:
            updates["delete"] = ",".join(deletions)
        return updates

    def _write_options(self):
        token = self.module.params.get("lock_token")
        return {"lock-token": token} if token is not None else {}

    def create_resource(self):
        params = self._configuration()[0]
        params.update({"subnet": self.cidr, "vnet": self.module.params["vnet"], "type": "subnet"})
        params.update(self._write_options())
        self.call_mutation("Creating SDN subnet", self._endpoint().post, **params)
        resource = self._find_subnet()
        if resource is None or self.get_update_parameters(resource):
            self.client.fail_request("Created SDN subnet could not be verified.")
        return resource

    def update_resource(self, resource, updates):
        params = dict(updates, **self._write_options())
        digest = self.module.params.get("digest") or resource.get("digest")
        if digest is not None:
            params["digest"] = digest
        self.call_mutation("Updating SDN subnet", self._endpoint()(resource["subnet"]).put, **params)
        updated = self._find_subnet()
        if updated is None or self.get_update_parameters(updated):
            self.client.fail_request("Updated SDN subnet could not be verified.")
        return updated

    def delete_resource(self, resource):
        self.call_mutation("Deleting SDN subnet", self._endpoint()(resource["subnet"]).delete, **self._write_options())
        if self._find_subnet() is not None:
            self.client.fail_request("SDN subnet deletion could not be verified.")
        return None

    def get_check_mode_resource(self, operation, resource=None, updates=None):
        if operation == "create":
            return {"cidr": self.cidr, "vnet": self.module.params["vnet"], "type": "subnet", **self._configuration()[0]}
        predicted = super().get_check_mode_resource(operation, resource=resource, updates=updates)
        if operation == "update":
            predicted.pop("digest", None)
        return predicted


def main():
    module = AnsibleModule(
        argument_spec=proxmox_resource_argument_spec({
            "vnet": {"type": "str", "required": True},
            "subnet": {"type": "str", "required": True},
            "gateway": {"type": "str"},
            "dhcp_dns_server": {"type": "str"},
            "dhcp_range": {"type": "list", "elements": "dict", "options": {
                "start_address": {"type": "str", "required": True},
                "end_address": {"type": "str", "required": True},
            }},
            "dnszoneprefix": {"type": "str"},
            "snat": {"type": "bool"},
            "digest": {"type": "str"},
            "lock_token": {"type": "str", "no_log": True},
        }),
        supports_check_mode=True,
        required_together=proxmox_required_together(),
        mutually_exclusive=proxmox_mutually_exclusive(),
    )
    ProxmoxSdnSubnetModule(module).execute()


if __name__ == "__main__":
    main()
