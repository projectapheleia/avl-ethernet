# Copyright 2026 Apheleia
#
# Description:
# Build a WaveDrom diagram (strict JSON, for the docs' ``.. wavedrom::`` blocks) from an
# example's dump.vcd.
#
# Run the example with the trace on (avl.Factory.set_variable("*.agent.cfg.has_trace", True))
# and pick a window from the time_ps column of the trace CSV:
#
#   python doc/tools/wavedrom_from_sim.py examples/ethernet/gmii-loopback gmii_if gtx_clk \
#       tx_en txd tx_er --start 16000 --cycles 14 --skip 30:66
#
# One character per period of the clock; each signal is sampled on the rising edge. A bus
# is labelled with its value in hex, lane 0 first when --lanes gives a lane count (XGMII).
# --skip A:B replaces cycles A to B of the window (counted from 0) with a WaveDrom gap.
# --ddr samples on both edges, for an XGMII run with cfg.ddr.
import argparse
import bisect
import json


def parse(path, scope, want):
    """History of each wanted signal of one scope: name -> ([times], [values], width)."""
    ids, hist, here = {}, {}, []
    with open(path) as f:
        t = 0
        for line in f:
            p = line.split()
            if not p:
                continue
            if p[0] == "$scope":
                here.append(p[2])
            elif p[0] == "$upscope":
                here.pop()
            elif p[0] == "$var":
                if here and here[-1] == scope and p[4] in want:
                    ids.setdefault(p[3], []).append(p[4])
                    hist[p[4]] = ([], [], int(p[2]))
            elif p[0][0] == "#":
                t = int(p[0][1:])
            elif p[0][0] in "bB" and len(p) == 2:
                for n in ids.get(p[1], ()):
                    hist[n][0].append(t)
                    hist[n][1].append(p[0][1:])
            elif p[0][0] in "01xXzZ" and len(p) == 1:
                for n in ids.get(p[0][1:], ()):
                    hist[n][0].append(t)
                    hist[n][1].append(p[0][0])
    return hist


def at(h, t):
    """Value of a signal at time t (the last change at or before it)."""
    i = bisect.bisect_right(h[0], t) - 1
    return h[1][i] if i >= 0 else "x"


def label(bits, width, lanes):
    if any(c in "xXzZ" for c in bits):
        return None
    v = int(bits, 2)
    if lanes and width == 8 * lanes:
        return " ".join(f"{(v >> (8 * i)) & 0xFF:02X}" for i in range(lanes))
    return f"{v:0{(width + 3) // 4}X}"


def main():
    ap = argparse.ArgumentParser(description="WaveDrom JSON from an example's dump.vcd")
    ap.add_argument("example", help="example directory (holds dump.vcd)")
    ap.add_argument("scope", help="interface instance, e.g. gmii_if")
    ap.add_argument("clock", help="clock to sample on")
    ap.add_argument("signals", nargs="+")
    ap.add_argument("--start", type=int, required=True, help="time of the first sample, in ps")
    ap.add_argument("--cycles", type=int, default=16)
    ap.add_argument("--skip", action="append", default=[], help="A:B, cycles to show as a gap")
    ap.add_argument("--lanes", type=int, default=0)
    ap.add_argument("--ddr", action="store_true")
    ap.add_argument("--name", action="append", default=[], help="signal=Label")
    a = ap.parse_args()

    hist = parse(f"{a.example}/dump.vcd", a.scope, {a.clock, *a.signals})
    ck = hist[a.clock]
    edges = [t for t, v in zip(ck[0], ck[1], strict=True) if t >= a.start and (a.ddr or v == "1")]
    skips = [tuple(int(x) for x in s.split(":")) for s in a.skip]
    cols = []  # sample index, or None for a gap
    for n in range(a.cycles):
        cut = next((s for s in skips if s[0] <= n <= s[1]), None)
        if cut is None:
            cols.append(n)
        elif n == cut[0]:
            cols.append(None)
    names = dict(n.split("=", 1) for n in a.name)

    rows = [{"name": names.get(a.clock, a.clock.upper()),
             "wave": "".join("|" if c is None else ("p" if i == 0 or cols[i - 1] is None else ".") for i, c in enumerate(cols))}]
    if a.ddr:
        rows[0]["wave"] = "".join("|" if c is None else "hl"[c % 2] for c in cols)
    for s in a.signals:
        h, wave, data, last = hist[s], "", [], None
        for c in cols:
            if c is None:
                wave, last = wave + "|", None
                continue
            bits = at(h, edges[c] - 1)  # the value the edge samples
            if bits == last:
                wave += "."
            elif h[2] == 1:
                wave += bits.lower() if bits in "01" else "x"
            else:
                text = label(bits, h[2], a.lanes)
                wave += "x" if text is None else "="
                if text is not None:
                    data.append(text)
            last = bits
        row = {"name": names.get(s, s.upper()), "wave": wave}
        if data:
            row["data"] = data
        rows.append(row)
    print(json.dumps({"signal": rows, "config": {"hscale": 2 if a.lanes else 1}}))


if __name__ == "__main__":
    main()
