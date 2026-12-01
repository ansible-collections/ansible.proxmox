#!/usr/bin/python
# Copyright: (c) 2026, Ansible Proxmox Collection contributors
# GNU General Public License v3.0+ (see COPYING or https://www.gnu.org/licenses/gpl-3.0.txt)
# SPDX-License-Identifier: GPL-3.0-or-later

from __future__ import absolute_import, division, print_function

__metaclass__ = type

DOCUMENTATION = r"""
---
module: proxmox_sdn_subnet_info
short_description: Retrieve Proxmox SDN subnet information
description:
  - List subnets in a VNet or across all visible VNets, optionally filtered by zone or subnet.
  - O(subnet) accepts the Proxmox-generated subnet ID or its network CIDR.
  - Returns an empty list if no subnet matches.
version_added: "1.0.0"
options:
  vnet:
    description: Limit results to this VNet. Omit to search all visible VNets.
    type: str
  zone:
    description: Limit results to VNets in this SDN zone. Omit to return subnets across all zones.
    type: str
  subnet:
    description: Subnet ID or network CIDR. Omit to return all matching subnets.
    type: str
  running:
    description: Return the running configuration rather than the saved configuration.
    type: bool
  pending:
    description: Return pending changes relative to the running configuration.
    type: bool
extends_documentation_fragment:
  - ansible.proxmox.proxmox_base
  - ansible.proxmox.proxmox_https_options
attributes:
  check_mode:
    support: full
    description: Reads subnet information without making changes.
notes:
  - The API only returns resources visible through SDN.Audit or SDN.Allocate permissions on the applicable VNet.
  - Omitting O(vnet) lists VNets first, then queries the subnets of each matching VNet.
seealso:
  - module: ansible.proxmox.proxmox_sdn_subnet
"""

EXAMPLES = r"""
- name: List all visible subnets
  ansible.proxmox.proxmox_sdn_subnet_info:
    api_host: pve.example.com
    api_token_id: ansible@pve!automation
    api_token_secret: "{{ vault_proxmox_token_secret }}"

- name: Get the subnet in a VNet by CIDR
  ansible.proxmox.proxmox_sdn_subnet_info:
    api_host: pve.example.com
    api_token_id: ansible@pve!automation
    api_token_secret: "{{ vault_proxmox_token_secret }}"
    vnet: office
    subnet: 192.0.2.0/24
"""

RETURN = r"""
subnets:
  description: Matching subnet configurations, or an empty list if none match.
  returned: always
  type: list
  elements: dict
  contains:
    subnet:
      description: Proxmox-generated subnet ID.
      type: str
      returned: always
    cidr:
      description: Network CIDR.
      type: str
      returned: always
    vnet:
      description: VNet containing this subnet.
      type: str
      returned: always
"""

from ansible.module_utils.basic import AnsibleModule

from ansible_collections.ansible.proxmox.plugins.module_utils.proxmox import (
    proxmox_argument_spec,
    proxmox_mutually_exclusive,
    proxmox_required_together,
)
from ansible_collections.ansible.proxmox.plugins.module_utils.proxmox_info import ProxmoxInfoModule


class ProxmoxSdnSubnetInfoModule(ProxmoxInfoModule):
    """Query visible VNets and their subnets."""

    result_key = "subnets"

    def get_info(self):
        params = self.module.params
        query = {name: int(params[name]) for name in ("running", "pending") if params.get(name) is not None}
        vnets = self._get_vnets(params, query)
        results = []
        for vnet in vnets:
            if self._matches_vnet(vnet, params):
                results.extend(self._get_vnet_subnets(vnet, query, params.get("subnet")))
        return results

    def _get_vnets(self, params, query):
        """Return the requested VNet or list VNets for zone/all-subnet queries."""
        if params.get("vnet") is not None and params.get("zone") is None:
            vnets = [{"vnet": params["vnet"]}]
        else:
            vnets = self.call_api("Listing SDN VNets", self.api.cluster.sdn.vnets.get, **query)
        self._validate_api_list(vnets, "SDN VNets")
        return vnets

    @staticmethod
    def _matches_vnet(vnet, params):
        """Check optional VNet and zone filters against one VNet record."""
        return (
            (params.get("vnet") is None or vnet.get("vnet") == params["vnet"])
            and (params.get("zone") is None or vnet.get("zone") == params["zone"])
        )

    def _get_vnet_subnets(self, vnet, query, subnet_filter):
        """Retrieve and filter subnet records for a single matching VNet."""
        name = vnet.get("vnet")
        if not name:
            self.client.fail_request("SDN VNets endpoint returned an unexpected response.")
        subnets = self._get_subnets(name, query)
        if subnets is None:
            return []
        self._validate_api_list(subnets, "SDN subnets")
        return [
            item for item in subnets
            if subnet_filter is None or subnet_filter in (item.get("subnet"), item.get("cidr"))
        ]

    def _validate_api_list(self, resources, resource_label):
        """Fail if a list endpoint returns a malformed payload."""
        if not isinstance(resources, list) or any(not isinstance(item, dict) for item in resources):
            self.client.fail_request("{0} endpoint returned an unexpected response.".format(resource_label))

    def _get_subnets(self, vnet, query):
        """List subnets, treating Proxmox's missing-VNet 500 as no results."""
        operation = "Listing SDN subnets in {0}".format(vnet)
        try:
            return self.api.cluster.sdn.vnets(vnet).subnets.get(**query)
        except Exception as exception:
            missing_vnet = "sdn vnet '{0}' does not exist".format(vnet)
            if self.client.exception_status(exception) == 500 and missing_vnet in str(exception):
                return None
            self.client.fail_request(operation, exception, parameters=query)


def main():
    module = AnsibleModule(
        argument_spec=proxmox_argument_spec({
            "vnet": {"type": "str"},
            "zone": {"type": "str"},
            "subnet": {"type": "str"},
            "running": {"type": "bool"},
            "pending": {"type": "bool"},
        }),
        supports_check_mode=True,
        required_together=proxmox_required_together(),
        mutually_exclusive=proxmox_mutually_exclusive(),
    )
    ProxmoxSdnSubnetInfoModule(module).execute_info_module()


if __name__ == "__main__":
    main()
