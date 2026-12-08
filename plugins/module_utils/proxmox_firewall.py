# Copyright: (c) 2026, Ansible Proxmox Collection contributors
# GNU General Public License v3.0+ (see COPYING or https://www.gnu.org/licenses/gpl-3.0.txt)
# SPDX-License-Identifier: GPL-3.0-or-later

from __future__ import absolute_import, division, print_function

__metaclass__ = type

import json
import re
from urllib.parse import quote

from .proxmox_base import ProxmoxBase

FIREWALL_OPTION_SCOPES = ("cluster", "node", "vnet", "qemu", "lxc")

# Defaults PVE uses but does not declare in its firewall options API schema.
FIREWALL_SCHEMA_FALLBACKS = {
    "nosmurfs": 1,
    "policy_in": "DROP",
    "policy_out": "ACCEPT",
    "policy_forward": "ACCEPT",
    "ipfilter": 0,
    "radv": 0,
    "log_ratelimit": {"enable": 1, "burst": 5, "rate": "1/second"},
}


def uri_to_template(uri):
    """Replace concrete firewall resource identifiers with API schema placeholders."""
    path = "/" + uri.split("?", 1)[0].lstrip("/")
    path = re.sub(r"^/nodes/[^/]+", "/nodes/{node}", path)
    path = re.sub(r"/(qemu|lxc)/[^/]+", r"/\1/{vmid}", path)
    return re.sub(r"^/cluster/sdn/vnets/[^/]+", "/cluster/sdn/vnets/{vnet}", path)


class ProxmoxFirewallScope(ProxmoxBase):
    """Resolve firewall configuration scope with checked, fresh discovery."""

    def firewall_endpoint(self, missing_ok=False, scopes=("cluster", "qemu", "lxc")):
        params = self.module.params
        scope, node, vmid, vnet = (params.get("scope", "cluster"), params.get("node"), params.get("vmid"), params.get("vnet"))
        if scope not in scopes:
            self.module.fail_json(msg="Unsupported firewall scope: {0}.".format(scope))
        if scope == "cluster":
            if node is not None or vmid is not None or vnet is not None:
                self.module.fail_json(msg="cluster scope does not accept node, vmid or vnet.")
            self.client.validate_pve_permissions(self.api, "/")
            return "cluster/firewall"
        if scope == "vnet":
            if node is not None or vmid is not None or not isinstance(vnet, str) or re.fullmatch(r"[A-Za-z][A-Za-z0-9]{0,6}[A-Za-z0-9]", vnet) is None:
                self.module.fail_json(msg="vnet scope requires a 2 to 8 character alphanumeric vnet and does not accept node or vmid.")
            vnets = self.firewall_records("cluster/sdn/vnets", "vnet")
            selected = next((row for row in vnets if row["vnet"] == vnet), None)
            if selected is None:
                if missing_ok:
                    return None
                self.client.fail_request("The selected firewall VNet does not exist or is not visible.")
            if not selected.get("zone"):
                selected = self.call_api("Reading SDN VNet zone", self.api.get, "cluster/sdn/vnets/{0}".format(quote(vnet, safe="")))
            if (
                not isinstance(selected, dict)
                or not isinstance(selected.get("zone"), str)
                or re.fullmatch(r"[A-Za-z][A-Za-z0-9]{0,6}[A-Za-z0-9]", selected["zone"]) is None
            ):
                self.client.fail_request("SDN VNet discovery returned an invalid zone.")
            self.client.validate_pve_permissions(self.api, "/sdn/zones/{0}/{1}".format(selected["zone"], vnet))
            return "cluster/sdn/vnets/{0}/firewall".format(quote(vnet, safe=""))
        if vnet is not None or (scope == "node" and vmid is not None):
            self.module.fail_json(msg="{0} scope does not accept {1}.".format(scope, "vnet" if vnet is not None else "vmid"))
        if not isinstance(node, str) or re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9.-]*", node) is None:
            self.module.fail_json(msg="Node or guest scope requires a valid node name.")
        if scope != "node" and (not isinstance(vmid, int) or not 100 <= vmid <= 999999999):
            self.module.fail_json(msg="Guest scope requires vmid between 100 and 999999999.")
        self.client.validate_pve_permissions(self.api, "/nodes/{0}".format(node) if scope == "node" else "/vms/{0}".format(vmid))
        nodes = self.firewall_records("nodes", "node")
        node_exists = self.validate_proxmox_resource_exist("node", node, lambda: nodes, resource_key="node", fail_on_missing=False)
        if node_exists:
            if scope == "node":
                return "nodes/{0}/firewall".format(quote(node, safe=""))
            guests = self.firewall_records("cluster/resources", "vmid", required=("node", "type"), type="vm")
            if any(str(g["vmid"]) == str(vmid) and g["node"] == node and g["type"] == scope for g in guests):
                return "nodes/{0}/{1}/{2}/firewall".format(quote(node, safe=""), scope, vmid)
        if missing_ok:
            return None
        self.client.fail_request("The selected firewall node/guest/type does not exist at this location.")

    def firewall_options(self, missing_ok=False, readback=False):
        root = self.firewall_endpoint(missing_ok=missing_ok, scopes=FIREWALL_OPTION_SCOPES)
        if root is None:
            return None
        self._firewall_options_endpoint = root + "/options"
        options = self.call_api("Reading firewall options", self.api.get, self._firewall_options_endpoint)
        if not isinstance(options, dict):
            self.client.fail_request("Firewall options API returned an invalid mapping.")
        expected = self.module.params.get("digest")
        if not readback and expected is not None and options.get("digest") != expected:
            self.client.fail_request("Firewall configuration digest does not match; read the current configuration before retrying.")
        return options

    def _firewall_schema(self):
        """Read the schema from the same PVE origin and HTTPS session."""
        store = getattr(self.api, "_store", None)
        if (
            not isinstance(store, dict)
            or not isinstance(store.get("base_url"), str)
            or "/api2/" not in store["base_url"]
            or not hasattr(store.get("session"), "get")
        ):
            self.client.fail_request("Unable to access the Proxmox HTTPS session for firewall schema discovery.")
        origin = store["base_url"].split("/api2/", 1)[0]
        if not origin.startswith("https://"):
            self.client.fail_request("Firewall schema discovery requires an HTTPS Proxmox origin.")
        for path in ("/pve-docs/api-viewer/apidoc.js", "/api-viewer/apidoc.js", "/pve2/api-viewer/apidoc.js"):
            try:
                response = store["session"].get(origin + path, allow_redirects=False)
            except Exception as exception:
                self.client.fail_request("Reading the firewall API schema", exception)
            if response.status_code == 404:
                continue
            if response.status_code != 200:
                self.client.fail_request("Reading the firewall API schema returned HTTP {0}.".format(response.status_code))
            if not isinstance(response.text, str):
                self.client.fail_request("Proxmox API schema response is not text.")
            match = re.search(r"\bapiSchema\s*=\s*", response.text)
            if match is None:
                self.client.fail_request("Could not locate apiSchema in the Proxmox API documentation.")
            try:
                schema = json.JSONDecoder().raw_decode(response.text, match.end())[0]
            except (TypeError, ValueError) as exception:
                self.client.fail_request("Parsing the firewall API schema", exception)
            if not isinstance(schema, list):
                self.client.fail_request("Proxmox API schema is not a list.")
            return schema
        self.client.fail_request("Proxmox does not serve apidoc.js at any supported API viewer path.")

    def fetch_schema_defaults(self, uri):
        """Return current endpoint defaults and boolean fields from the live PVE schema."""
        template = uri_to_template(uri)
        pending = list(self._firewall_schema())
        while pending:
            endpoint = pending.pop()
            if not isinstance(endpoint, dict):
                self.client.fail_request("Proxmox API schema contains an invalid endpoint.")
            if endpoint.get("path") != template:
                children = endpoint.get("children") or []
                if not isinstance(children, list):
                    self.client.fail_request("Proxmox API schema contains invalid children.")
                pending.extend(children)
                continue
            info = endpoint.get("info") or {}
            if not isinstance(info, dict):
                self.client.fail_request("Firewall options schema contains invalid methods.")
            method = info.get("PUT") or info.get("POST") or info.get("GET") or {}
            if not isinstance(method, dict) or not isinstance(method.get("parameters"), dict):
                self.client.fail_request("Firewall options schema contains invalid parameters.")
            properties = method["parameters"].get("properties")
            if not isinstance(properties, dict):
                self.client.fail_request("Firewall options schema has no parameter definitions for {0}.".format(template))
            defaults = {}
            booleans = set()
            for name, metadata in properties.items():
                if name in ("digest", "delete", "vnet", "node", "vmid"):
                    continue
                if not isinstance(metadata, dict):
                    self.client.fail_request("Firewall options schema contains invalid parameter metadata.")
                if metadata.get("type") == "boolean":
                    booleans.add(name)
                fallback = "nolog" if name.endswith("log_level") or name.startswith("log_level_") else FIREWALL_SCHEMA_FALLBACKS.get(name)
                defaults[name] = metadata.get("default", fallback)  # Unknown future options remain None.
            if not properties:
                self.client.fail_request("Firewall options schema is empty for {0}.".format(template))
            return defaults, booleans
        self.client.fail_request("Firewall options schema does not contain {0}.".format(template))

    def firewall_schema_defaults(self, scope):
        """Resolve defaults after reading the options; correct known PVE 9 DHCP metadata."""
        defaults, booleans = self.fetch_schema_defaults(self._firewall_options_endpoint)
        if scope in ("qemu", "lxc") and defaults.get("dhcp") == 0:
            version = self.call_api("Reading Proxmox VE version", self.api.get, "version")
            if not isinstance(version, dict) or re.match(r"^(\d+)\.", str(version.get("version", ""))) is None:
                self.client.fail_request("Unable to verify the Proxmox VE version for guest DHCP defaults.")
            if int(version["version"].split(".", 1)[0]) == 9:
                defaults["dhcp"] = 1  # PVE 9's firewall backend enables unset guest DHCP.
        return defaults, booleans

    def firewall_effective_options(self, scope, options, defaults, booleans):
        """Overlay schema defaults on a native options mapping without modifying it."""
        effective = {**defaults, **{key: value for key, value in options.items() if key != "digest"}}
        for name in booleans.intersection(effective):
            value = effective[name]
            if value is None:
                continue
            if value not in (True, False, 0, 1, "0", "1"):
                self.client.fail_request("Firewall API returned an invalid {0} setting.".format(name))
            effective[name] = value in (True, 1, "1")
        if scope == "cluster" and "log_ratelimit" in defaults:
            default_rate = defaults["log_ratelimit"]
            rate_limit = dict(default_rate) if isinstance(default_rate, dict) else {"enable": 1, "burst": 5, "rate": "1/second"}
            sources = (default_rate, options.get("log_ratelimit")) if isinstance(default_rate, str) else (options.get("log_ratelimit"),)
            for source in sources:
                for key, value in self._parse_formatted_options(source).items():
                    if key in ("0", "1") and value == "":
                        rate_limit["enable"] = int(key)
                    elif key in ("enable", "burst"):
                        try:
                            rate_limit[key] = int(value)
                        except ValueError:
                            self.client.fail_request("Firewall API returned invalid log rate limiting settings.")
                    elif key == "rate":
                        rate_limit[key] = value
                    elif value:
                        rate_limit[key] = value
                    else:
                        self.client.fail_request("Firewall API returned an unsupported log rate limiting setting.")
            effective["log_ratelimit"] = rate_limit
        return effective

    def firewall_records(self, endpoint, key, required=(), **parameters):
        records = self.call_api("Reading {0}".format(endpoint), self.api.get, endpoint, **parameters)
        keys = {key}.union(required)
        if not isinstance(records, list) or any(not isinstance(row, dict) or not keys.issubset(row) for row in records):
            self.client.fail_request("Firewall discovery returned an invalid list; refusing to report absence.")
        for row in records:
            for field in keys:
                value = row[field]
                valid = isinstance(value, (int, str)) and str(value).isdigit() if field in ("vmid", "pos") else isinstance(value, str) and bool(value)
                if not valid:
                    self.client.fail_request("Firewall discovery returned invalid identity or reference fields.")
        return records

    def firewall_digest(self, records, check_expected=True):
        digest = records[0].get("digest") if records else None
        if records and (not isinstance(digest, str) or not digest or any(row.get("digest") != digest for row in records)):
            self.client.fail_request("Firewall API did not return a consistent configuration digest.")
        requested = self.module.params.get("digest")
        if check_expected and requested is not None and requested != digest:
            self.client.fail_request("Firewall configuration digest does not match; read the current configuration before retrying.")
        return digest

    def firewall_name(self, name, maximum=64):
        if not isinstance(name, str) or not 2 <= len(name) <= maximum or re.fullmatch(r"[A-Za-z][A-Za-z0-9_-]+", name) is None:
            self.module.fail_json(msg="Firewall name must contain 2 to {0} letters, digits, underscores or dashes and start with a letter.".format(maximum))
        return name

    def firewall_comment(self, value):
        if value is None:
            return None
        if not isinstance(value, str) or "\n" in value or "\r" in value:
            self.module.fail_json(msg="Firewall comments must be strings without line breaks.")
        value = value.strip()
        if value == "0":
            self.module.fail_json(msg="A literal zero firewall comment cannot be persisted by Proxmox; use an empty string to clear it.")
        return value


def firewall_scope_spec(scopes=("cluster", "qemu", "lxc")):
    """Arguments shared by firewall resources; callers opt in to additional scopes."""
    spec = {
        "scope": {"type": "str", "choices": list(scopes), "default": "cluster"},
        "node": {"type": "str"},
        "vmid": {"type": "int"},
    }
    if "vnet" in scopes:
        spec["vnet"] = {"type": "str"}
    return spec
