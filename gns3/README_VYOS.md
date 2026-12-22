# Free setup (bina Cisco images): GNS3 + VyOS + built-in Ethernet switch

Files: `output/vyos/EDGE_vyos.txt`, `CORE_vyos.txt`, `GNS3_switch_settings.txt`, `output/vpcs_commands.txt`

## Topology
    NAT -- EDGE(VyOS) -- CORE(VyOS) -- ACC1 (GNS3 Ethernet switch) -- VPCS-CS, VPCS-Admin, VPCS-Library
                                    \-- ACC2 (GNS3 Ethernet switch) -- VPCS-Labs, VPCS-Hostel

## Steps
1. GNS3 install karein (gns3.com). Windows par GNS3 VM bhi setup karein (VMware Workstation Player ya VirtualBox).
2. GNS3 -> File -> Import appliance (ya Marketplace) se **VyOS** (1.4 / sagitta) download karke import karein.
3. Project mein devices: NAT cloud, 2x VyOS (EDGE, CORE), 2x "Ethernet switch" (ACC1, ACC2), 5x VPCS.
4. Adapters: EDGE = 2, CORE = 3 (VyOS pe right-click -> Configure -> Network, device band ho tab).
5. Links:
   - NAT -> EDGE eth0
   - EDGE eth1 -> CORE eth0
   - CORE eth1 -> ACC1 Ethernet0
   - CORE eth2 -> ACC2 Ethernet0
   - ACC1 Ethernet1/2/3 -> VPCS CS / Admin / Library
   - ACC2 Ethernet1/2 -> VPCS Labs / Hostel
6. Switch settings: `GNS3_switch_settings.txt` ke mutabiq har switch pe right-click -> Configure -> Ports (trunk port = dot1q, baaqi access + VLAN).
7. Sab start karein. VyOS login: `vyos` / `vyos`.
8. EDGE console: `configure` likhein, `EDGE_vyos.txt` paste karein (commit + save file mein hi hai). CORE ke liye `CORE_vyos.txt`.
9. VPCS pe: `ip dhcp`, `ping <gateway>`, `ping 8.8.8.8`. Hostel -> Admin (10.10.3.1) FAIL hona chahiye.
10. Check: CORE par `show ip ospf neighbor`, `show dhcp server leases`; EDGE par `show nat source translations`.
11. Wireshark: link pe right-click -> Start capture (EDGE-CORE link pe OSPF/ICMP, CORE-ACC link pe VLAN tags).
12. iperf3: 2 Alpine/Ubuntu Docker containers lagayen (GNS3 VM chahiye), phir `iperf3 -s` aur `iperf3 -c <ip>`.

## Note
Ye configs VyOS 1.4 syntax mein hain. Agar `show version` mein 1.3 aaye to DHCP/NAT/firewall ka syntax thoda alag hai, tab bataiye.
