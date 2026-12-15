import unittest
from unittest import mock

from core.hardware.attenuator_programmer import AttenuatorProgrammer
from import_data.constants import ELEMENT_CHANNEL_COUNT, UART_BAUD_RATE
from core.hardware.interfaces.spectrometer import SpectrometerController
from core.hardware.protocols.uart_protocol import UARTSpectrometerController
from core.hardware.sequence_engine import SequenceEngine
from core.hardware.transports.uart_transport import UARTTransport


class FakeController:
    def __init__(self):
        self.calls = []

    def connect(self):
        self.calls.append(("connect",))
        return True

    def reset(self):
        self.calls.append(("reset",))
        return True

    def pulse_stop_bit(self):
        self.calls.append(("pulse_stop_bit",))
        return True

    def set_stop_bit_on(self):
        self.calls.append(("set_stop_bit_on",))
        return True

    def argon_purge(self, purge_sec):
        self.calls.append(("argon_purge", purge_sec))
        return True

    def prespark(self, source_code, preburn_ms):
        self.calls.append(("prespark", source_code, preburn_ms))
        return True

    def integrate(self, integ_ms, elements):
        self.calls.append(("integrate", integ_ms, elements))
        return {element["ele"]: 123 for element in elements}

    def clean(self, clean_ms):
        self.calls.append(("clean", clean_ms))
        return True

    def shutdown(self):
        self.calls.append(("shutdown",))
        return True

    def set_attenuator(self, itg_no, att_value):
        self.calls.append(("set_attenuator", itg_no, att_value))
        return True

    def close(self):
        self.calls.append(("close",))


class FakeTransport:
    def __init__(self):
        self.commands = []
        self.connected = False

    def connect(self, endpoint=None):
        self.connected = True
        return True

    def write_line(self, command):
        self.commands.append(command)
        return True

    def read_line(self, timeout=1.0):
        return "K"

    def clear_buffers(self):
        pass

    def close(self):
        self.connected = False


class ADCTransport(FakeTransport):
    def read_line(self, timeout=1.0):
        if self.commands and self.commands[-1] == "I":
            return "D,123"
        return "K"


class HardwareAbstractionTests(unittest.TestCase):
    def setUp(self):
        # Delays are PC-side sleeps (as in the old standalone test app); record instead of waiting.
        self.sleeps = []
        patcher = mock.patch("time.sleep", side_effect=self.sleeps.append)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_sequence_engine_uses_semantic_controller_operations(self):
        controller = FakeController()
        engine = SequenceEngine(controller)

        result = engine.execute_integration(
            25,
            [{"seq": "1", "itg": 1, "ele": "Fe"}],
        )

        self.assertEqual(result, {"Fe": 123})
        self.assertEqual(controller.calls[0][0], "integrate")

    def test_attenuator_programmer_does_not_know_protocol_commands(self):
        controller = FakeController()
        programmer = AttenuatorProgrammer(controller)

        count = programmer.program_all([{"itg_no": 1, "att_value": 7}])

        self.assertEqual(count, ELEMENT_CHANNEL_COUNT)
        self.assertEqual(controller.calls[0], ("set_attenuator", 1, 7))
        self.assertEqual(controller.calls[1], ("set_attenuator", 2, 0))

    def test_uart_protocol_translates_mcu_operations(self):
        transport = FakeTransport()
        controller = UARTSpectrometerController(transport)

        self.assertTrue(controller.connect())
        self.assertTrue(controller.set_attenuator(1, 7))

        self.assertEqual(
            transport.commands[:4],
            ["O,A,C2", "O,A,9E", "O,A,00", "O,B,16"],
        )
        self.assertEqual(transport.commands[-3:], ["O,A,00", "O,A,47", "O,A,47"])
        self.assertEqual(self.sleeps[-1], 0.1)

    def test_uart_protocol_keeps_same_element_rows_separate_by_ar_number(self):
        transport = ADCTransport()
        controller = UARTSpectrometerController(transport)

        results = controller.integrate(
            25,
            [
                {"ar_no": 1, "itg": 3, "ele": "FE"},
                {"ar_no": 2, "itg": 8, "ele": "FE"},
            ],
        )

        self.assertEqual(results, {"AR:1": 123, "AR:2": 123})

    def test_uart_protocol_uses_frontend_source_code_directly(self):
        transport = FakeTransport()
        controller = UARTSpectrometerController(transport)

        self.assertTrue(controller.prespark(0xB, 10))

        # C9, RESET+src, 100ms, START+src, 1s, RESET+src, preburn
        self.assertEqual(
            transport.commands,
            ["O,A,C9", "O,B,3B", "O,B,2B", "O,B,3B"],
        )
        self.assertEqual(self.sleeps, [0.1, 1.0, 0.01])

    def test_uart_protocol_argon_purge_and_stop_pulse(self):
        transport = FakeTransport()
        controller = UARTSpectrometerController(transport)

        self.assertTrue(controller.argon_purge(3))
        self.assertEqual(
            transport.commands,
            ["O,B,30", "O,B,20", "O,B,30", "O,A,CB"],
        )
        self.assertEqual(self.sleeps, [0.1, 1.0, 3.0])

        transport.commands.clear()
        self.assertTrue(controller.pulse_stop_bit())
        self.assertEqual(transport.commands, ["O,B,10", "O,B,00"])
        self.assertEqual(self.sleeps[-1], 1.0)

        transport.commands.clear()
        self.assertTrue(controller.set_stop_bit_on())
        self.assertEqual(transport.commands, ["O,B,10"])

    def test_full_sequence_port_b_stream_and_reset_between_start_and_stop(self):
        transport = ADCTransport()
        engine = SequenceEngine(UARTSpectrometerController(transport))
        page1 = {
            "purge_seq1": "10",
            "source_seq1": "9: Normal Spark",
            "preburn_seq1": "2",
            "integ_seq1": "3",
            "integ_seq2": "0",
            "integ_seq3": "0",
            "clean_value": "0",
        }
        results = engine.execute_full_sequence(
            page1, [{"seq": "1", "itg": 1, "ele": "FE"}]
        )

        self.assertEqual(results, {"FE": 123})
        self.assertFalse([c for c in transport.commands if c.startswith("T,")])

        port_b = [int(c[4:], 16) for c in transport.commands if c.startswith("O,B,")]
        self.assertEqual(
            port_b,
            [
                0x10, 0x00,              # pre-run STOP pulse
                0x30, 0x20, 0x30,        # argon: RESET, START, RESET
                0x39, 0x29, 0x39,        # prespark: RESET, START, RESET (+9)
                0x10, 0x00,              # measure-begin STOP pulse
                0x10, 0x00,              # post-integration STOP pulse
                0x10,                    # STOP left on after clean
            ],
        )

        # START must never go straight to STOP (or STOP straight to START).
        for before, after in zip(port_b, port_b[1:]):
            self.assertFalse(before & 0x30 == 0x20 and after & 0x30 == 0x10)
            self.assertFalse(before & 0x30 == 0x10 and after & 0x30 == 0x20)

    def test_sequence_engine_parses_hex_source_selection(self):
        self.assertEqual(SequenceEngine._source_code_from_selection("B: Custom"), 0xB)
        self.assertEqual(SequenceEngine._source_code_from_selection("F: Custom"), 0xF)

    def test_uart_transport_matches_mcu_baud_rate(self):
        self.assertEqual(UARTTransport().baud_rate, UART_BAUD_RATE)


if __name__ == "__main__":
    unittest.main()
