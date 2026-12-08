# Copyright: (c) 2026, Ansible Proxmox Collection contributors
# GNU General Public License v3.0+ (see COPYING or https://www.gnu.org/licenses/gpl-3.0.txt)
# SPDX-License-Identifier: GPL-3.0-or-later

from __future__ import absolute_import, division, print_function

__metaclass__ = type


class ModuleDocFragment:
    DOCUMENTATION = r"""
options:
  scope:
    type: str
    choices: [cluster, node, vnet, qemu, lxc]
    default: cluster
    description: Firewall options scope. C(cluster) is datacenter-wide; C(vnet) selects an SDN VNet.
  node:
    type: str
    description: Required for C(node), C(qemu) and C(lxc); omit for C(cluster) and C(vnet).
  vmid:
    type: int
    description: Guest ID from 100 to 999999999. Required for C(qemu) and C(lxc); omit otherwise.
  vnet:
    type: str
    description: SDN VNet ID (2 to 8 alphanumeric characters, starting with a letter). Required for C(vnet); omit otherwise.
notes:
- Requires Proxmox VE 9 and a propagated C(Administrator) role on the relevant
  C(/), C(/nodes/{node}), C(/vms/{vmid}) or C(/sdn/zones/{zone}/{vnet}) path.
- Node, guest and VNet discovery is refreshed on each invocation; API or discovery errors fail rather than implying absence.
"""

    # Alias and IP-set endpoints exist only at datacenter and guest scope.
    GUEST_SCOPES = r"""
options:
  scope:
    type: str
    choices: [cluster, qemu, lxc]
    default: cluster
    description: Datacenter configuration or configuration local to one QEMU/LXC guest.
  node:
    type: str
    description: Required with guest scopes; omit with cluster scope.
  vmid:
    type: int
    description: Guest ID between 100 and 999999999. Required with guest scopes; omit with cluster scope.
notes:
- Supports Proxmox VE 9. Requires propagated C(Administrator) on C(/) for datacenter scope or C(/vms/{vmid}) for guest scope.
- Reads and validates fresh node/guest discovery. Discovery or API errors fail explicitly instead of implying that configuration is absent.
"""
