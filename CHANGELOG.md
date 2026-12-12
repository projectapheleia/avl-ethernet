# Changelog

## 0.1.0 (2026-12-12)

First version.

- **Interfaces.** `mii_if` (10 and 100 Mb/s), `gmii_if` (1000 Mb/s) and `xgmii_if` with four
  or eight lanes (XGMII at 2.5, 5 and 10 Gb/s, 25GMII, XLGMII, 50GMII, CGMII, 200GMII,
  400GMII and the 800GMII of IEEE Std 802.3df-2024), with one transfer per clock or, on an XGMII, one per edge.
- **Frames.** `Frame` builds, packs and parses basic, tagged and envelope frames and the
  MAC Control frames PAUSE and PFC.
- **Agent.** MAC driver (transmit path) and PHY driver (receive path) with sequences;
  the Deficit Idle Count, link fault signaling, PAUSE and PHY loopback.
- **Monitor and checker.** Both directions decoded into packets and events; 27 rules with
  their clauses in IEEE Std 802.3-2022, `cfg.expected_errors` for negative tests.
- **Scoreboard, coverage, trace.** Frame comparison per direction with loopback mode;
  covergroups for frames, gaps, errors and link state; CSV trace and text log, with the
  `avl-ethernet-trace` tool.
- **Capture files.** Sequences send the frames of a pcap or pcapng file, the scoreboard
  expects them and the trace writes them; pcapng records carry their interface, direction,
  error flags and a comment.
- **Examples.** Loopback on every interface, two MAC DUTs, a PHY DUT, PAUSE, error
  injection and a test driven from a capture file.

Not modelled: half duplex (collisions, bursting), the management interface, the PCS and
below, low power idle timing, pausing by priority.
