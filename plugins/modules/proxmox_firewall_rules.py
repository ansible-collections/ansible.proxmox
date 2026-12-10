#!/usr/bin/python
# Copyright: (c) 2026, Ansible Proxmox Collection contributors
# GNU General Public License v3.0+ (see COPYING or https://www.gnu.org/licenses/gpl-3.0.txt)
# SPDX-License-Identifier: GPL-3.0-or-later

from __future__ import absolute_import, division, print_function

__metaclass__ = type

DOCUMENTATION = r"""
module: proxmox_firewall_rules
short_description: Manage Proxmox VE firewall rules at a selected scope
description:
- Reconciles one ordered firewall rule at cluster, node, SDN VNet, QEMU VM or LXC container scope.
- Omit optional rule fields to preserve them on update; use O(delete) to clear optional fields.
version_added: 1.0.0
options:
  state:
    type: str
    choices: [present, absent]
    default: present
    description: Whether the rule should exist. Applies to all scopes.
  pos:
    type: int
    description:
    - Optional zero-based rule position. Applies to all scopes.
    - With C(state=present), omit to create at position zero, or supply an existing position to update that rule.
    - With C(state=absent), supply the position of the rule to delete.
  type:
    type: str
    choices: [in, out, forward, group]
    description: Rule direction/type. Required with C(state=present); applies to all scopes, and VNet only accepts C(forward).
  action:
    type: str
    description: Rule action C(ACCEPT), C(DROP), C(REJECT), or a security-group name. Required with C(state=present); applies to all scopes.
  enable:
    type: bool
    description:
    - Enable or disable the rule. Applies to all scopes.
    - Use C(false) to disable; do not clear this field with O(delete), because Proxmox enables rules when O(enable) is omitted.
  comment:
    type: str
    description:
    - Rule comment at all scopes; use O(delete) or an empty value to clear it.
    - With O(pos) omitted, the comment participates in exact-match detection but need not be unique.
    - With O(pos) supplied, comment is an ordinary rule field and does not identify the rule being updated.
    - With C(state=absent), this is one of the optional fields used to identify the rule for deletion.
  macro:
    type: str
    description: Predefined firewall macro. Proxmox compares names case-insensitively and may return canonical capitalization.
  source:
    type: str
    description: Source address, range, list, alias or IP-set expression. Applies to all scopes.
  dest:
    type: str
    description: Destination address, range, list, alias or IP-set expression. Applies to all scopes.
  proto:
    type: str
    description: Protocol name or number. Applies to all scopes.
  sport:
    type: str
    description: Source port, service, range or list expression. Applies to all scopes.
  dport:
    type: str
    description: Destination port, service, range or list expression. Applies to all scopes.
  icmp_type:
    type: str
    description: ICMP type; requires an ICMP protocol. Sent to the API as C(icmp-type). Applies to all scopes.
  iface:
    type: str
    description: Network interface at all scopes where supported. Guest scopes use network keys such as C(net0).
  log:
    type: str
    choices: [emerg, alert, crit, err, warning, notice, info, debug, nolog]
    description: Rule log level. Applies to all scopes; C(nolog) removes an explicit log level.
  delete:
    type: list
    elements: str
    choices: [comment, dest, dport, icmp-type, iface, log, macro, proto, source, sport]
    description:
    - Optional rule fields to clear on update, using native API field names. Applies to all scopes.
    - C(enable) cannot be cleared because Proxmox enables a rule when O(enable) is omitted.
  digest:
    type: str
    description: Optional expected native rule-list digest for concurrent-update protection. Applies to all scopes.
extends_documentation_fragment:
- ansible.proxmox.proxmox_base
- ansible.proxmox.proxmox_https_options
- ansible.proxmox.proxmox_task
- ansible.proxmox.proxmox_firewall
attributes:
  check_mode:
    support: full
    description: Reads and validates the selected ruleset and predicts changes without writes.
notes:
- >-
  With C(state=present) and no O(pos), a new rule is inserted at position zero unless an exact existing rule match
  is found. Rules may share a comment; different rule fields create distinct rules.
- >-
  With C(state=present) and O(pos), the position must already exist and selects the rule to update. Omitted optional
  fields are preserved; use O(delete) to clear them.
- >-
  C(state=absent) requires O(pos) and at least one rule field with a value as an identity selector. All supplied
  fields are compared only with the rule at O(pos). Duplicate rules elsewhere do not prevent deletion. An empty
  O(pos) is already absent; an occupied O(pos) with different fields fails safely.
- >-
  With C(type=group), O(action) must name an existing security group; only O(enable), O(comment), and O(iface) are
  supported as additional rule fields.
- Deleting an already-absent marked rule is idempotent. If the identified rule moved to another position, the module fails safely.
- Forward rules only take effect when the nftables firewall is activated in the host options.
- Does not enable a firewall. Firewall policy or rule changes can affect active traffic.
"""

EXAMPLES = r"""
- name: Ensure a cluster HTTPS allow rule at position zero
  ansible.proxmox.proxmox_firewall_rules:
    api_host: pve.example.com
    api_token_id: ansible@pve!automation
    api_token_secret: "{{ vault_proxmox_token_secret }}"
    scope: cluster
    type: in
    action: ACCEPT
    proto: tcp
    dport: "443"
    enable: true
    comment: Allow HTTPS

- name: Add a rule to a QEMU VM
  ansible.proxmox.proxmox_firewall_rules:
    api_host: pve.example.com
    api_token_id: ansible@pve!automation
    api_token_secret: "{{ vault_proxmox_token_secret }}"
    scope: qemu
    node: pve01
    vmid: 100
    type: in
    action: ACCEPT
    proto: tcp
    dport: "22"

- name: Define a reusable security group
  ansible.proxmox.proxmox_firewall_security_group:
    api_host: pve.example.com
    api_token_id: ansible@pve!automation
    api_token_secret: "{{ vault_proxmox_token_secret }}"
    name: web_servers
    rules:
      - type: in
        action: ACCEPT
        proto: tcp
        dport: "443"
        enable: false

- name: Add a disabled cluster rule referencing the security group
  ansible.proxmox.proxmox_firewall_rules:
    api_host: pve.example.com
    api_token_id: ansible@pve!automation
    api_token_secret: "{{ vault_proxmox_token_secret }}"
    scope: cluster
    type: group
    action: web_servers
    enable: false
    comment: Test web_servers group reference

- name: Update the HTTPS rule at position zero
  ansible.proxmox.proxmox_firewall_rules:
    api_host: pve.example.com
    api_token_id: ansible@pve!automation
    api_token_secret: "{{ vault_proxmox_token_secret }}"
    scope: cluster
    pos: 0
    type: in
    action: ACCEPT
    proto: tcp
    dport: "8443"
    enable: true
    comment: Allow HTTPS

- name: Remove the rule at position zero from a VNet
  ansible.proxmox.proxmox_firewall_rules:
    api_host: pve.example.com
    api_token_id: ansible@pve!automation
    api_token_secret: "{{ vault_proxmox_token_secret }}"
    scope: vnet
    vnet: myvnet
    pos: 0
    comment: Allow HTTPS
    state: absent

- name: Remove one HTTPS rule when several rules share a comment
  ansible.proxmox.proxmox_firewall_rules:
    api_host: pve.example.com
    api_token_id: ansible@pve!automation
    api_token_secret: "{{ vault_proxmox_token_secret }}"
    scope: cluster
    pos: 3
    state: absent
    type: in
    action: ACCEPT
    comment: webservers firewall rules
    source: 192.0.2.0/24
    sport: "1024:65535"
    dest: 198.51.100.10
    dport: "443"
"""

RETURN = r"""
firewall_rule:
  description: Verified or check-mode-predicted native rule, or null after deletion.
  type: dict
  returned: always
  contains:
    pos:
      description: Zero-based position.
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
      description: Native ruleset digest when returned by Proxmox.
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

import copy

from ansible.module_utils.basic import AnsibleModule
from ansible_collections.ansible.proxmox.plugins.module_utils.proxmox import (
    proxmox_mutually_exclusive,
    proxmox_required_together,
    proxmox_resource_argument_spec,
)
from ansible_collections.ansible.proxmox.plugins.module_utils.proxmox_firewall import (
    FIREWALL_OPTION_SCOPES,
    ProxmoxFirewallScope,
    firewall_rule_result_value,
    firewall_scope_spec,
)
from ansible_collections.ansible.proxmox.plugins.module_utils.proxmox_resource import ProxmoxResourceModule

RULE_FIELDS = {
    "comment": "comment",
    "dest": "dest",
    "dport": "dport",
    "enable": "enable",
    "icmp_type": "icmp-type",
    "iface": "iface",
    "log": "log",
    "macro": "macro",
    "proto": "proto",
    "source": "source",
    "sport": "sport",
}
DELETE_CHOICES = ("comment", "dest", "dport", "icmp-type", "iface", "log", "macro", "proto", "source", "sport")
DELETABLE_FIELDS = frozenset(DELETE_CHOICES)
RULE_METADATA = frozenset(("digest", "ipversion", "pos"))
RULE_TYPES = ("in", "out", "forward", "group")
RULE_ACTIONS = ("ACCEPT", "DROP", "REJECT")
RULE_LOG_LEVELS = ("emerg", "alert", "crit", "err", "warning", "notice", "info", "debug", "nolog")
RULE_FIELD_ARGUMENT_SPEC = {
    "type": {"type": "str", "choices": list(RULE_TYPES)},
    "action": {"type": "str"},
    "enable": {"type": "bool"},
    "comment": {"type": "str"},
    "macro": {"type": "str"},
    "source": {"type": "str"},
    "dest": {"type": "str"},
    "proto": {"type": "str"},
    "sport": {"type": "str"},
    "dport": {"type": "str"},
    "icmp_type": {"type": "str"},
    "iface": {"type": "str"},
    "log": {"type": "str", "choices": list(RULE_LOG_LEVELS)},
}


class ProxmoxFirewallRulesModule(ProxmoxFirewallScope, ProxmoxResourceModule):
    result_key = "firewall_rule"

    def prepare_result(self, changed, resource=None, **values):
        return super().prepare_result(changed, resource=firewall_rule_result_value(resource), **values)

    def _endpoint(self, missing_ok=False):
        root = self.firewall_endpoint(missing_ok=missing_ok, scopes=FIREWALL_OPTION_SCOPES)
        return root + "/rules" if root is not None else None

    def _desired_rule(self):
        params = self.module.params
        self._validate_rule_fields()
        desired = {"type": params["type"], "action": params["action"]}
        for parameter, api_field in RULE_FIELDS.items():
            value = params.get(parameter)
            if value is None:
                continue
            if parameter == "comment":
                value = self.firewall_comment(value)
            if value == "":
                continue
            if parameter == "log" and value == "nolog":
                continue
            desired[api_field] = int(value) if parameter == "enable" else value
        return desired

    def _validate_rule_fields(self):
        params = self.module.params
        rule_type, action = params.get("type"), params.get("action")
        if rule_type not in RULE_TYPES or not isinstance(action, str) or not action:
            self.module.fail_json(msg="A present firewall rule requires a supported type and nonempty action.")
        if params["scope"] == "vnet" and rule_type != "forward":
            self.module.fail_json(msg="VNet firewall rules must use type=forward.")
        if action not in RULE_ACTIONS:
            self.firewall_name(action, maximum=18)
        if rule_type == "group":
            allowed = {"enable", "comment", "iface"}
            unsupported = [name for name in RULE_FIELDS if name not in allowed and params.get(name) is not None]
            unsupported.extend(name for name in (params.get("delete") or []) if name not in allowed)
            if unsupported:
                self.module.fail_json(
                    msg=(
                        "Rules with type=group only support action, enable, comment, and iface; "
                        "unsupported fields: {0}."
                    ).format(", ".join(sorted(set(unsupported))))
                )

    @staticmethod
    def _rule_values(rule):
        values = {
            key: value for key, value in rule.items()
            if key not in RULE_METADATA and value not in (None, "")
        }
        if values.get("log") == "nolog":
            values.pop("log")
        if "enable" in values:
            values["enable"] = int(values["enable"])
        return values

    def get_resource(self, readback=False):
        params = self.module.params
        present = params.get("state", "present") == "present"
        pos = params.get("pos")
        if pos is not None and pos < 0:
            self.module.fail_json(msg="pos must be zero or greater.")
        if present:
            self._validate_rule_fields()
            if pos is None and params.get("delete"):
                self.module.fail_json(msg="delete requires pos because it updates an existing rule.")
        elif pos is None:
            self.module.fail_json(msg="pos is required with state=absent.")
        else:
            self._absent_rule_criteria = self._get_absent_rule_criteria()
        self._rules_endpoint = self._endpoint(missing_ok=params.get("state") == "absent" and not readback)
        if self._rules_endpoint is None:
            return None
        self._rules = self.firewall_rule_records(self._rules_endpoint)
        self._digest = self.firewall_rule_digest(self._rules, check_expected=not readback)
        if not present:
            return self._absent_rule(pos)
        if pos is None:
            return self._find_create_match()
        if pos >= len(self._rules):
            self.module.fail_json(msg="pos must identify an existing rule; omit pos to create a new rule.")
        self._rule_position = pos
        return dict(self._rules[pos])

    def _find_create_match(self):
        desired = self._desired_rule()
        expected = dict(desired)
        expected.setdefault("enable", 0)
        matches = []
        for rule in self._rules:
            current = self._rule_values(rule)
            current.setdefault("enable", 0)
            if self._rule_values_equal(current, expected):
                matches.append(rule)
        if len(matches) > 1:
            self.module.fail_json(msg="Multiple existing rules match this request; provide pos to manage one.")
        if matches:
            self._rule_position = int(matches[0]["pos"])
            return dict(matches[0])

        self._rule_position = 0
        return None

    def _get_absent_rule_criteria(self):
        params = self.module.params
        if params.get("delete"):
            self.module.fail_json(msg="delete cannot be used with state=absent; supply rule fields to identify the rule.")

        criteria = {}
        field_names = {"type": "type", "action": "action"}
        field_names.update(RULE_FIELDS)
        for parameter, api_field in field_names.items():
            value = params.get(parameter)
            if value is None:
                continue
            if isinstance(value, str) and value == "":
                self.module.fail_json(msg="Rule identity fields supplied with state=absent must be nonempty.")
            if parameter == "comment":
                value = self.firewall_comment(value)
                if not value:
                    self.module.fail_json(msg="The comment identity field must be nonempty.")
            elif parameter == "enable":
                value = int(value)
            criteria[api_field] = value

        if not criteria:
            self.module.fail_json(msg="state=absent requires at least one rule field to identify the rule.")
        return criteria

    @staticmethod
    def _rule_field_values_equal(field, current, desired):
        if field == "enable":
            return ProxmoxResourceModule.parameter_values_equal(current, desired)
        if field == "macro" and isinstance(current, str) and isinstance(desired, str):
            return current.casefold() == desired.casefold()
        return current == desired

    @classmethod
    def _rule_values_equal(cls, current, desired):
        return current.keys() == desired.keys() and all(
            cls._rule_field_values_equal(field, current[field], desired[field]) for field in current
        )

    def _rule_matches_criteria(self, rule, criteria):
        current = self._rule_values(rule)
        for field, value in criteria.items():
            if field == "enable":
                actual = current.get(field, 0)
            elif field == "log" and value == "nolog":
                actual = current.get(field, "nolog")
            else:
                actual = current.get(field)
            if not self._rule_field_values_equal(field, actual, value):
                return False
        return True

    def _absent_rule(self, pos):
        criteria = self._absent_rule_criteria
        if pos >= len(self._rules):
            return None
        rule = self._rules[pos]
        if not self._rule_matches_criteria(rule, criteria):
            self.module.fail_json(
                msg="The rule at position {0} does not match the supplied identity fields; refusing to delete it.".format(pos)
            )
        self._rule_position = pos
        return dict(rule)

    def get_update_parameters(self, resource):
        desired = self._desired_rule()
        current = self._rule_values(resource)
        updates = self._changed_rule_fields(current, desired)

        deletions = self._requested_deletions(desired)
        needed = [name for name in deletions if name in current]
        if needed:
            updates["delete"] = ",".join(sorted(needed))
        return updates

    @classmethod
    def _changed_rule_fields(cls, current, desired):
        updates = {}
        for name, value in desired.items():
            if name == "log" and value == "nolog":
                continue
            if not cls._rule_field_values_equal(name, current.get(name), value):
                updates[name] = value
        return updates

    def _requested_deletions(self, desired):
        params = self.module.params
        explicit = params.get("delete") or []
        automatic = ["log"] if self.module.params.get("log") == "nolog" else []
        automatic.extend(
            RULE_FIELDS[name]
            for name in RULE_FIELDS
            if isinstance(params.get(name), str) and params[name] == ""
        )
        deletions = [RULE_FIELDS.get(name, name) for name in explicit] + automatic
        if len(deletions) != len(set(deletions)):
            self.module.fail_json(msg="delete must not contain duplicate rule fields.")
        if "enable" in deletions:
            self.module.fail_json(
                msg="enable cannot be deleted: Proxmox enables a firewall rule when enable is omitted. Set enable=false to disable it."
            )
        invalid = set(deletions) - DELETABLE_FIELDS
        if invalid or set(deletions).intersection(desired):
            self.module.fail_json(msg="delete contains an unsupported or simultaneously set rule field.")
        return deletions

    def _readback_rule(self):
        rules = self.firewall_rule_records(self._rules_endpoint)
        self.firewall_rule_digest(rules, check_expected=False)
        pos = self._rule_position
        return dict(rules[pos]) if pos < len(rules) else None

    def _verified_rule(self):
        rule = self._readback_rule()
        if rule is None or self.get_update_parameters(rule):
            self.client.fail_request("The requested firewall rule change could not be verified.")
        return rule

    def _rule_matches_parameters(self, rule, desired):
        return not self._changed_rule_fields(self._rule_values(rule), desired)

    def create_resource(self):
        if self.module.params.get("delete"):
            self.module.fail_json(msg="delete cannot be used when creating a firewall rule.")
        desired = self._desired_rule()
        values = dict(desired)
        if self._digest is not None:
            values["digest"] = self._digest
        self.call_mutation("Creating firewall rule", self.api.post, self._rules_endpoint, **values)
        rules = self.firewall_rule_records(self._rules_endpoint)
        self.firewall_rule_digest(rules, check_expected=False)
        if not rules or not self._rule_matches_parameters(rules[0], desired):
            self.client.fail_request("The newly created firewall rule could not be verified.")
        self._rule_position = 0
        return self._verified_rule()

    def update_resource(self, resource, updates):
        endpoint = self._rules_endpoint + "/{0}".format(self._rule_position)
        values = dict(updates)
        if self._digest is not None:
            values["digest"] = self._digest
        self.call_mutation("Updating firewall rule", self.api.put, endpoint, **values)
        return self._verified_rule()

    def delete_resource(self, resource):
        pos = self._rule_position
        endpoint = self._rules_endpoint + "/{0}".format(pos)
        values = {"digest": self._digest} if self._digest is not None else {}
        self.call_mutation("Deleting firewall rule", self.api.delete, endpoint, **values)
        rules = self.firewall_rule_records(self._rules_endpoint)
        self.firewall_rule_digest(rules, check_expected=False)
        expected = [self._rule_values(rule) for index, rule in enumerate(self._rules) if index != pos]
        actual = [self._rule_values(rule) for rule in rules]
        if actual != expected:
            self.client.fail_request("Firewall rule deletion could not be verified.")
        return None

    def get_check_mode_resource(self, operation, resource=None, updates=None):
        if operation == "delete":
            return None
        if operation == "create":
            result = dict(self._desired_rule(), pos=0)
            return result
        result = dict(resource)
        for name in updates.get("delete", "").split(","):
            if name:
                result.pop(name, None)
        result.update({key: value for key, value in updates.items() if key != "delete"})
        result.pop("digest", None)
        if "source" in updates or "dest" in updates:
            result.pop("ipversion", None)
        return result


def main():
    options = firewall_scope_spec(FIREWALL_OPTION_SCOPES)
    options.update(
        {
            "pos": {"type": "int"},
            "delete": {"type": "list", "elements": "str", "choices": list(DELETE_CHOICES)},
            "digest": {"type": "str"},
        }
    )
    options.update(copy.deepcopy(RULE_FIELD_ARGUMENT_SPEC))
    module = AnsibleModule(
        argument_spec=proxmox_resource_argument_spec(options),
        supports_check_mode=True,
        required_if=[
            ("state", "present", ("type", "action")),
            ("state", "absent", ("pos",)),
        ],
        required_together=proxmox_required_together(),
        mutually_exclusive=proxmox_mutually_exclusive(),
    )
    ProxmoxFirewallRulesModule(module).execute()


if __name__ == "__main__":
    main()
