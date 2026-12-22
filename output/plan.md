# Capacity Plan - Demo Campus

```
Dept     VLAN  Users  Peak Mbps  Uplink  Util%  Oversub  Subnet          Gateway      Switch
-------  ----  -----  ---------  ------  -----  -------  --------------  -----------  ------
CS       10    120    210.0      1G      21.0   12.0:1   10.10.0.0/24    10.10.0.1    ACC1  
Admin    20    40     90.0       1G      9.0    4.0:1    10.10.3.0/26    10.10.3.1    ACC1  
Library  30    60     75.0       1G      7.5    6.0:1    10.10.2.0/25    10.10.2.1    ACC1  
Labs     40    100    400.0      1G      40.0   10.0:1   10.10.2.128/25  10.10.2.129  ACC2  
Hostel   50    200    262.5      1G      26.2   20.0:1   10.10.1.0/24    10.10.1.1    ACC2  

Total peak demand   : 1037.5 Mbps
Core / Edge link    : 10G (2 links redundancy ke liye)
Internet (ISP) link : 1G (internet_share = 0.4)
```

Assumptions: growth 25%, max link utilisation 70%, max oversubscription 20:1.

Formula: `peak = users x Mbps_per_user x concurrency x (1 + growth)`; uplink = chhoti standard speed jahan `peak <= speed x max_utilisation`.
