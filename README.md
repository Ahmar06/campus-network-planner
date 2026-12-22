# Campus Network Capacity Planning Tool

Computer Networks project: ek campus network ka capacity plan, uska simulation aur GNS3 topology.

**Live simulator:** https://ahmar06.github.io/campus-network-planner/

## Localhost par chalana (auto-save, copy paste nahi)
1. Python 3 install hona chahiye.
2. Windows par `run.bat` par double-click karein (Mac/Linux par `./run.sh`). Ya terminal mein `python server.py`.
3. Browser khud khul jata hai: http://localhost:8000
4. Page mein users, bandwidth ya block/unblock ke ticks badlein. `planner/departments.json` khud update hoti hai aur `output/` ki Cisco/VyOS configs khud dobara ban jati hain.

Server sirf aapke computer (127.0.0.1) par chalta hai. Band karne ke liye terminal mein Ctrl+C dabayen.

## Kya kya hai
| Folder | Kya hai |
|---|---|
| `server.py`, `run.bat`, `run.sh` | Local server jo browser ke badlav `departments.json` aur `output/` mein khud likhta hai |
| `index.html` | Browser simulator: topology mein DHCP, ping, NAT aur ACL block (tick boxes se block/unblock), Wireshark jaisa packet log, capacity table aur calculator |
| `planner/` | Python tool: departments se bandwidth, link speeds, VLSM subnets aur router/switch configs generate karta hai |
| `output/` | Planner ka generated output: Cisco configs (`configs/`), VyOS configs (`vyos/`), `plan.csv`, `plan.md` |
| `gns3/` | GNS3 portable project (`campus_network.gns3project`) aur VyOS setup guide |

## Python tool chalana
```
cd planner
python campus_planner.py plan departments.json -o ../output
python campus_planner.py compare departments.json measured_example.json
```
Python 3 chahiye, koi extra library nahi.

## Design
- 5 departments (CS, Admin, Library, Labs, Hostel), har ek ki apni VLAN aur subnet (VLSM, base 10.10.0.0/16)
- Peak demand = users x Mbps per user x concurrency x 1.25 (growth), link utilisation 70% se kam
- Routing: OSPF, internet: NAT (EDGE router), DHCP: CORE
- Security policy (ACL): Hostel to Admin, Hostel to Labs, Library to Admin block

## GNS3
`gns3/campus_network.gns3project` ko GNS3 mein File, Import portable project se kholein. Steps `gns3/README_VYOS.md` mein hain.
