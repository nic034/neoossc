import pathlib
import re
import sys
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
import port_map


class PortMapTests(unittest.TestCase):
    def test_spot_checks_from_upstream_formulas(self):
        cases = {
            "LAB.001.002.9:F1": "GOUT.001.002.0079",
            "MLAB.003.001:DATAIN.3": "GOUT.003.001.0083",
            "LAB.001.002:CLKIN.1": "TCLK.001.002.0001",
            "DSP.016.001.0:DATAIN.8": "GOUT.016.002.0008",
            "DSP.016.001.11:DATAIN.8": "GOUT.016.001.0038",
            "DSP.016.001:RESULT.73": "GIN.016.001.0036",
            "DSP.016.001:ENABLE.2": "GOUT.016.002.0033",
            "M10K.005.004:ADDRA.0": "GOUT.005.004.0042",
            "M10K.005.004:ADDRB.11": "GOUT.005.004.0030",
            "M10K.005.004:DATAAIN.19": "GOUT.005.004.0066",
            "M10K.005.004:DATABIN.19": "GOUT.005.004.0065",
            "M10K.005.004:DATABOUT.19": "GIN.005.004.0039",
            "M10K.005.004:CLKIN.7": "GOUT.005.004.0028",
        }
        for name, expected in cases.items():
            with self.subTest(name=name):
                self.assertEqual(port_map.pnode_to_raw(name), expected)

    def test_complete_valid_domains_are_accepted(self):
        names = []
        for block in ("LAB", "MLAB"):
            for bank in range(10):
                for port in ("E0", "F0", "A", "B", "C", "D", "E1", "F1",
                             "FFT0", "FFT1", "FFB0", "FFB1", "FFT1L", "FFB1L"):
                    names.append(f"{block}.001.002.{bank}:{port}")
            for port, count in (("DATAIN", 4), ("CLKIN", 2), ("ACLR", 2)):
                names.extend(f"{block}.001.002:{port}.{pin}" for pin in range(count))
        for bank in range(12):
            names.extend(f"DSP.016.001.{bank}:DATAIN.{pin}" for pin in range(9))
        for port, count in (("RESULT", 74), ("ACLR", 4), ("ENABLE", 3), ("CLKIN", 6)):
            names.extend(f"DSP.016.001:{port}.{pin}" for pin in range(count))
        names.extend(f"DSP.016.001:{port}" for port in ("NEGATE", "LOADCONST", "ACCUMULATE", "SUB"))
        m10k_domains = {
            "BYTEENABLEA": 2, "BYTEENABLEB": 2, "ENABLE": 4, "ACLR": 2,
            "RDEN": 2, "WREN": 2, "ADDRA": 12, "ADDRB": 12,
            "DATAAIN": 20, "DATABIN": 20, "DATAAOUT": 20,
            "DATABOUT": 20, "CLKIN": 8,
        }
        for port, count in m10k_domains.items():
            names.extend(f"M10K.005.004:{port}.{pin}" for pin in range(count))
        names.extend(("M10K.005.004:ADDRSTALLA", "M10K.005.004:ADDRSTALLB"))

        self.assertEqual(len(names), 623)
        raw = [port_map.pnode_to_raw(name) for name in names]
        self.assertNotIn(None, raw)
        self.assertTrue(all(re.fullmatch(r"[A-Z0-9]+\.\d{3}\.\d{3}\.\d{4}", item) for item in raw))

    def test_invalid_domains_fail_closed(self):
        invalid = (
            "LAB.001.002.10:A", "LAB.001.002:DATAIN.4",
            "LAB.001.002.0:CLKIN.0", "DSP.016.001.12:DATAIN.0",
            "DSP.016.001.0:DATAIN.9", "DSP.016.001:RESULT.74",
            "DSP.016.001:ENABLE.3", "M10K.005.004:ADDRA.12",
            "M10K.005.004:DATAAIN.20", "M10K.005.004:CLKIN.8",
            "M10K.005.004.0:ADDRA.0", "not-a-port",
        )
        for name in invalid:
            with self.subTest(name=name):
                self.assertIsNone(port_map.pnode_to_raw(name))

    def test_recorded_mistral_oracle(self):
        oracle_dir = ROOT / "results" / "port_map_oracle"
        files = sorted(oracle_dir.glob("*_p2ri.txt"))
        self.assertEqual([p.name for p in files], ["gt150f_p2ri.txt", "gt75f_p2ri.txt"])
        checked = 0
        for path in files:
            for line in path.read_text().splitlines():
                self.assertFalse(line.startswith("ERROR "), line)
                parts = line.split()
                if len(parts) != 3:
                    continue
                pnode, raw, _polarity = parts
                parsed = port_map.parse_pnode(pnode)
                if parsed is None or parsed[0] not in ("LAB", "MLAB", "DSP", "M10K"):
                    continue
                converted = port_map.pnode_to_raw(pnode)
                if converted is None:
                    continue
                self.assertEqual(converted, raw, pnode)
                checked += 1
        self.assertGreater(checked, 500)


if __name__ == "__main__":
    unittest.main()
