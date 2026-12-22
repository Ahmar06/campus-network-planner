#!/usr/bin/env python3
"""
Campus Network Capacity Planner
-------------------------------
1. plan     : departments.json se bandwidth, link speeds, VLSM subnets nikalta hai
              aur GNS3 ke liye ready Cisco configs (EDGE, CORE, ACC1, ACC2) generate karta hai.
2. compare  : GNS3 mein iperf3 se napi hui speed ko calculated demand se compare karta hai.

Usage:
    python campus_planner.py plan    departments.json -o output
    python campus_planner.py compare departments.json measured.json
"""
import argparse
import csv
import ipaddress
import json
import math
import sys
from pathlib import Path

LINK_SPEEDS = [100, 1000, 10000, 40000]          # Mbps (Fast/Gig/10G/40G)
WAN_SPEEDS = [50, 100, 200, 500, 1000, 2000, 5000, 10000]


def fmt(mbps):
    return f"{mbps // 1000}G" if mbps >= 1000 else f"{mbps}M"


def pick(speeds, need, util):
    """Sab se chhoti standard speed jahan need <= speed * util."""
    for s in speeds:
        if need <= s * util:
            return s
    return speeds[-1]


# ----------------------------------------------------------------- planning
def build_plan(cfg):
    growth = cfg.get("growth", 0.25)
    util = cfg.get("max_link_utilization", 0.7)
    max_over = cfg.get("max_oversubscription", 20)
    base = ipaddress.ip_network(cfg["base_network"])

    depts = []
    for d in cfg["departments"]:
        name = d["name"].replace(" ", "_")
        hosts = math.ceil(d["users"] * (1 + growth)) + 1          # +1 gateway
        host_bits = max(2, (hosts + 1).bit_length())               # 2^bits >= hosts+2
        prefix = 32 - host_bits
        peak = d["users"] * d["mbps_per_user"] * d["concurrency"] * (1 + growth)
        port = d.get("port_mbps", 100)
        uplink = pick(LINK_SPEEDS, peak, util)
        while d["users"] * port / uplink > max_over and uplink < LINK_SPEEDS[-1]:
            uplink = LINK_SPEEDS[LINK_SPEEDS.index(uplink) + 1]
        depts.append({
            "name": name, "vlan": d["vlan"], "users": d["users"],
            "switch": d["switch"], "deny_to": d.get("deny_to", []),
            "hosts_needed": hosts, "prefix": prefix,
            "peak_mbps": round(peak, 1), "uplink_mbps": uplink,
            "oversub": round(d["users"] * port / uplink, 1),
            "util_pct": round(100 * peak / uplink, 1),
        })

    # VLSM: bade subnets pehle allocate hote hain
    cursor = int(base.network_address)
    for d in sorted(depts, key=lambda x: (x["prefix"], x["vlan"])):
        size = 2 ** (32 - d["prefix"])
        if cursor % size:
            cursor += size - cursor % size
        net = ipaddress.ip_network((cursor, d["prefix"]))
        if not net.subnet_of(base):
            sys.exit(f"Base network {base} mein jagah khatam: {d['name']}")
        d["net"] = net
        d["network"] = str(net.network_address)
        d["netmask"] = str(net.netmask)
        d["wildcard"] = str(net.hostmask)
        d["gateway"] = str(net.network_address + 1)
        d["usable"] = net.num_addresses - 2
        cursor += size
        d["cidr"] = str(net)
    depts.sort(key=lambda x: x["vlan"])

    total_peak = sum(d["peak_mbps"] for d in depts)
    core = pick(LINK_SPEEDS, total_peak, util)
    wan = pick(WAN_SPEEDS, total_peak * cfg.get("internet_share", 0.4), util)
    return {"cfg": cfg, "depts": depts, "total_peak": round(total_peak, 1),
            "core_mbps": core, "wan_mbps": wan}


def table(p):
    rows = [("Dept", "VLAN", "Users", "Peak Mbps", "Uplink", "Util%", "Oversub", "Subnet", "Gateway", "Switch")]
    for d in p["depts"]:
        rows.append((d["name"], d["vlan"], d["users"], d["peak_mbps"], fmt(d["uplink_mbps"]),
                     d["util_pct"], f"{d['oversub']}:1", d["cidr"], d["gateway"], d["switch"]))
    w = [max(len(str(r[i])) for r in rows) for i in range(len(rows[0]))]
    out = []
    for n, r in enumerate(rows):
        out.append("  ".join(str(c).ljust(w[i]) for i, c in enumerate(r)))
        if n == 0:
            out.append("  ".join("-" * x for x in w))
    out.append("")
    out.append(f"Total peak demand   : {p['total_peak']} Mbps")
    out.append(f"Core / Edge link    : {fmt(p['core_mbps'])} (2 links redundancy ke liye)")
    out.append(f"Internet (ISP) link : {fmt(p['wan_mbps'])} "
               f"(internet_share = {p['cfg'].get('internet_share', 0.4)})")
    return "\n".join(out)


# ----------------------------------------------------------- config writers
def edge_nets(cfg):
    n = ipaddress.ip_network(cfg["edge_link"])
    return n, str(n.network_address + 1), str(n.network_address + 2)


def gen_edge(p):
    cfg = p["cfg"]
    n, edge_ip, _ = edge_nets(cfg)
    base = ipaddress.ip_network(cfg["base_network"])
    return "\n".join([
        "! ===== EDGE router (Internet + NAT) =====",
        "hostname EDGE", "no ip domain-lookup", "!",
        "interface GigabitEthernet0/0",
        " description to NAT cloud (Internet)",
        " ip address dhcp", " ip nat outside", " no shutdown", "!",
        "interface GigabitEthernet0/1",
        " description to CORE",
        f" ip address {edge_ip} {n.netmask}", " ip nat inside", " no shutdown", "!",
        "ip route 0.0.0.0 0.0.0.0 192.168.122.1",
        f"access-list 1 permit {base.network_address} {base.hostmask}",
        "ip nat inside source list 1 interface GigabitEthernet0/0 overload", "!",
        "router ospf 1", " router-id 1.1.1.1",
        f" network {n.network_address} {n.hostmask} area 0",
        " default-information originate", "!", "end", ""])


def switch_ports(p):
    """Core ports: Gi0/0 = EDGE, Gi0/1.. = access switches."""
    names = sorted({d["switch"] for d in p["depts"]})
    return {sw: f"GigabitEthernet0/{i + 1}" for i, sw in enumerate(names)}


def gen_core(p):
    cfg = p["cfg"]
    n, _, core_ip = edge_nets(cfg)
    base = ipaddress.ip_network(cfg["base_network"])
    by_name = {d["name"]: d for d in p["depts"]}
    L = ["! ===== CORE (Layer-3 switch, IOSvL3) =====",
         "hostname CORE", "no ip domain-lookup", "ip routing",
         "spanning-tree mode rapid-pvst", "!"]
    for d in p["depts"]:
        L += [f"vlan {d['vlan']}", f" name {d['name']}"]
    L.append("!")
    for d in p["depts"]:
        L.append(f"ip dhcp excluded-address {d['gateway']}")
    for d in p["depts"]:
        L += [f"ip dhcp pool {d['name']}",
              f" network {d['network']} {d['netmask']}",
              f" default-router {d['gateway']}",
              f" dns-server {cfg.get('dns', '8.8.8.8')}", " lease 1"]
    L.append("!")
    for d in p["depts"]:                       # ACLs
        if d["deny_to"]:
            L.append(f"ip access-list extended BLOCK-{d['name'].upper()}")
            for tgt in d["deny_to"]:
                t = by_name[tgt]
                L.append(f" deny ip {d['network']} {d['wildcard']} {t['network']} {t['wildcard']}")
            L.append(" permit ip any any")
    L.append("!")
    for d in p["depts"]:                       # SVIs
        L += [f"interface Vlan{d['vlan']}", f" description {d['name']} gateway",
              f" ip address {d['gateway']} {d['netmask']}"]
        if d["deny_to"]:
            L.append(f" ip access-group BLOCK-{d['name'].upper()} in")
        L += [" no shutdown", "!"]
    L += ["interface GigabitEthernet0/0", " description to EDGE", " no switchport",
          f" ip address {core_ip} {n.netmask}", " no shutdown", "!"]
    for sw, port in switch_ports(p).items():
        vl = ",".join(str(d["vlan"]) for d in p["depts"] if d["switch"] == sw)
        L += [f"interface {port}", f" description trunk to {sw}",
              " switchport trunk encapsulation dot1q", " switchport mode trunk",
              f" switchport trunk allowed vlan {vl}", " no shutdown", "!"]
    L += ["router ospf 1", " router-id 2.2.2.2", " passive-interface default",
          " no passive-interface GigabitEthernet0/0",
          f" network {base.network_address} {base.hostmask} area 0",
          f" network {n.network_address} {n.hostmask} area 0", "!", "end", ""]
    return "\n".join(L)


def gen_access(p, sw):
    mine = [d for d in p["depts"] if d["switch"] == sw]
    L = [f"! ===== {sw} (Access switch, IOSvL2) =====", f"hostname {sw}",
         "no ip domain-lookup", "spanning-tree mode rapid-pvst", "!"]
    for d in mine:
        L += [f"vlan {d['vlan']}", f" name {d['name']}"]
    L += ["!", "interface GigabitEthernet0/0", " description trunk to CORE",
          " switchport trunk encapsulation dot1q", " switchport mode trunk",
          " switchport trunk allowed vlan " + ",".join(str(d["vlan"]) for d in mine),
          " no shutdown", "!"]
    for i, d in enumerate(mine, start=1):
        L += [f"interface GigabitEthernet0/{i}", f" description {d['name']} host (VPCS)",
              " switchport mode access", f" switchport access vlan {d['vlan']}",
              " spanning-tree portfast", " no shutdown", "!"]
    L += ["end", ""]
    return "\n".join(L)


def dhcp_range(net):
    return str(net.network_address + 2), str(net.broadcast_address - 1)


def gen_vyos_edge(p):
    cfg = p["cfg"]
    n, edge_ip, _ = edge_nets(cfg)
    base = ipaddress.ip_network(cfg["base_network"])
    L = ["# ===== EDGE (VyOS 1.4) =====",
         "# Login: vyos / vyos. Phir 'configure' likhein aur neeche ki lines paste karein.",
         "set system host-name EDGE",
         f"set system name-server {cfg.get('dns', '8.8.8.8')}",
         "set interfaces ethernet eth0 description 'to NAT cloud'",
         "set interfaces ethernet eth0 address dhcp",
         "set interfaces ethernet eth1 description 'to CORE'",
         f"set interfaces ethernet eth1 address {edge_ip}/{n.prefixlen}",
         "set protocols static route 0.0.0.0/0 next-hop 192.168.122.1",
         "set nat source rule 100 outbound-interface name eth0",
         f"set nat source rule 100 source address {base}",
         "set nat source rule 100 translation address masquerade",
         "set protocols ospf parameters router-id 1.1.1.1",
         f"set protocols ospf area 0 network {n}",
         "set protocols ospf default-information originate",
         "commit", "save", ""]
    return "\n".join(L)


def vyos_ports(p):
    """CORE eth0 = EDGE, eth1.. = access switches."""
    names = sorted({d["switch"] for d in p["depts"]})
    return {sw: f"eth{i + 1}" for i, sw in enumerate(names)}


def gen_vyos_core(p):
    cfg = p["cfg"]
    n, _, core_ip = edge_nets(cfg)
    base = ipaddress.ip_network(cfg["base_network"])
    dns = cfg.get("dns", "8.8.8.8")
    ports = vyos_ports(p)
    by_name = {d["name"]: d for d in p["depts"]}
    L = ["# ===== CORE (VyOS 1.4, router-on-a-stick with VLAN sub-interfaces) =====",
         "# Login: vyos / vyos. Phir 'configure' likhein aur neeche ki lines paste karein.",
         "set system host-name CORE",
         "set interfaces ethernet eth0 description 'to EDGE'",
         f"set interfaces ethernet eth0 address {core_ip}/{n.prefixlen}"]
    for sw, eth in ports.items():
        L.append(f"set interfaces ethernet {eth} description 'trunk to {sw}'")
    for d in p["depts"]:
        eth = ports[d["switch"]]
        L += [f"set interfaces ethernet {eth} vif {d['vlan']} description {d['name']}",
              f"set interfaces ethernet {eth} vif {d['vlan']} address {d['gateway']}/{d['net'].prefixlen}"]
    for i, d in enumerate(p["depts"], start=1):
        start, stop = dhcp_range(d["net"])
        pre = f"set service dhcp-server shared-network-name {d['name']} subnet {d['cidr']}"
        L += [f"{pre} subnet-id {i}",
              f"{pre} option default-router {d['gateway']}",
              f"{pre} option name-server {dns}",
              f"{pre} lease 86400",
              f"{pre} range 0 start {start}",
              f"{pre} range 0 stop {stop}"]
    rule = 10
    for d in p["depts"]:
        for tgt in d["deny_to"]:
            t = by_name[tgt]
            pre = f"set firewall ipv4 forward filter rule {rule}"
            L += [f"{pre} action drop", f"{pre} description '{d['name']} to {tgt} blocked'",
                  f"{pre} source address {d['cidr']}", f"{pre} destination address {t['cidr']}"]
            rule += 10
    L += ["set protocols ospf parameters router-id 2.2.2.2",
          f"set protocols ospf area 0 network {base}",
          f"set protocols ospf area 0 network {n}"]
    for d in p["depts"]:
        L.append(f"set protocols ospf interface {ports[d['switch']]}.{d['vlan']} passive")
    L += ["commit", "save", ""]
    return "\n".join(L)


def gen_gns3_switches(p):
    ports = vyos_ports(p)
    L = ["GNS3 built-in 'Ethernet switch' ki settings",
         "(switch pe right-click -> Configure -> Ports, phir har port ka Type aur VLAN set karein)", ""]
    for sw, eth in ports.items():
        L += [f"{sw}:",
              f"  Ethernet0 : Type = dot1q, VLAN = 1   (link to CORE {eth})"]
        for i, d in enumerate([x for x in p["depts"] if x["switch"] == sw], start=1):
            L.append(f"  Ethernet{i} : Type = access, VLAN = {d['vlan']}   (VPCS-{d['name']})")
        L.append("")
    L += ["VyOS adapters: EDGE = 2 (eth0 NAT, eth1 CORE), CORE = 3 (eth0 EDGE, eth1 ACC1, eth2 ACC2)", ""]
    return "\n".join(L)


def gen_vpcs(p):
    L = ["# VPCS commands (har VPCS ke console mein paste karein)", ""]
    for d in p["depts"]:
        L += [f"# VPCS-{d['name']}  ->  {d['switch']} port, VLAN {d['vlan']}",
              "ip dhcp", "show ip", f"ping {d['gateway']}", "ping 8.8.8.8", ""]
    others = ", ".join(f"{d['name']}={d['gateway']}" for d in p["depts"])
    blk = ", ".join(f"{d['name']} to {t}" for d in p["depts"] for t in d["deny_to"])
    L += ["# Inter-VLAN test: kisi bhi VPCS se dusre VLAN ke gateway ko ping karein:", f"# {others}",
          f"# In ka ping FAIL hona chahiye (ACL block): {blk}", ""]
    return "\n".join(L)


def gen_md(p):
    cfg = p["cfg"]
    return (f"# Capacity Plan - {cfg.get('campus', 'Campus')}\n\n```\n{table(p)}\n```\n\n"
            f"Assumptions: growth {int(cfg['growth'] * 100)}%, max link utilisation "
            f"{int(cfg['max_link_utilization'] * 100)}%, max oversubscription "
            f"{cfg['max_oversubscription']}:1.\n\n"
            "Formula: `peak = users x Mbps_per_user x concurrency x (1 + growth)`; "
            "uplink = chhoti standard speed jahan `peak <= speed x max_utilisation`.\n")


def cmd_plan(a):
    p = build_plan(json.load(open(a.config)))
    out = Path(a.out)
    (out / "configs").mkdir(parents=True, exist_ok=True)
    (out / "configs" / "EDGE.cfg").write_text(gen_edge(p))
    (out / "configs" / "CORE.cfg").write_text(gen_core(p))
    for sw in switch_ports(p):
        (out / "configs" / f"{sw}.cfg").write_text(gen_access(p, sw))
    (out / "vyos").mkdir(parents=True, exist_ok=True)
    (out / "vyos" / "EDGE_vyos.txt").write_text(gen_vyos_edge(p))
    (out / "vyos" / "CORE_vyos.txt").write_text(gen_vyos_core(p))
    (out / "vyos" / "GNS3_switch_settings.txt").write_text(gen_gns3_switches(p))
    (out / "vpcs_commands.txt").write_text(gen_vpcs(p))
    (out / "plan.md").write_text(gen_md(p))
    with open(out / "plan.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["dept", "vlan", "users", "peak_mbps", "uplink_mbps", "util_pct",
                    "oversub", "subnet", "gateway", "usable_hosts", "switch"])
        for d in p["depts"]:
            w.writerow([d["name"], d["vlan"], d["users"], d["peak_mbps"], d["uplink_mbps"],
                        d["util_pct"], d["oversub"], d["cidr"], d["gateway"], d["usable"], d["switch"]])
    print(table(p))
    print(f"\nFiles '{out}/' mein ban gayi: configs/*.cfg, vpcs_commands.txt, plan.md, plan.csv")


def cmd_compare(a):
    p = build_plan(json.load(open(a.config)))
    measured = json.load(open(a.measured))
    print(f"{'Dept':10} {'Calculated peak':>16} {'Measured (iperf3)':>18}  Result")
    ok_all = True
    for d in p["depts"]:
        m = measured.get(d["name"])
        if m is None:
            print(f"{d['name']:10} {d['peak_mbps']:>13} Mbps {'-':>18}  no data")
            continue
        ok = m >= d["peak_mbps"]
        ok_all &= ok
        print(f"{d['name']:10} {d['peak_mbps']:>13} Mbps {m:>14} Mbps  {'PASS' if ok else 'FAIL - link kam hai'}")
    print("\nOverall:", "PASS - plan measured capacity se match karta hai" if ok_all else "FAIL - kuch links upgrade karein")


def main():
    ap = argparse.ArgumentParser(description="Campus Network Capacity Planner")
    sub = ap.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("plan"); a.add_argument("config"); a.add_argument("-o", "--out", default="output")
    a.set_defaults(f=cmd_plan)
    b = sub.add_parser("compare"); b.add_argument("config"); b.add_argument("measured")
    b.set_defaults(f=cmd_compare)
    args = ap.parse_args()
    args.f(args)


if __name__ == "__main__":
    main()
