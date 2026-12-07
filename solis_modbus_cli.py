import argparse
import csv
import ipaddress
import shlex
import sys
from time import sleep
from pymodbus.client import ModbusTcpClient
from pymodbus.exceptions import ModbusException


DEVICE_ID = 1
TIMEOUT = 3

# Register dump settings
DUMP_BLOCK_SIZE = 50      # registers per request
DUMP_BLOCK_DELAY = 5      # seconds to wait between requests, to avoid flooding the inverter
DUMP_RETRIES = 1          # extra attempts for a block that fails

def validate_ip(ip_str):
    try:
        ip = ipaddress.ip_address(ip_str)
        return str(ip)
    except ValueError:
        raise argparse.ArgumentTypeError(f"'{ip_str}' is not a valid IP address.")


class BaseHandler:
    def __init__(self, modbus_client):
        self.client = modbus_client

    def read_register(self, reg_addr):
        """Return the register value, or None if the read failed."""
        try:
            res = self.client.read_holding_registers(address=reg_addr, count=1, device_id=DEVICE_ID)
        except ModbusException as e:
            print(f"[-] Modbus error while reading register {reg_addr}: {e}")
            return None
        if res.isError():
            print(f"[-] Device returned an error for register {reg_addr}: {res}")
            return None
        return res.registers[0]

    def write_register(self, reg_addr, value):
        try:
            res = self.client.write_register(address=reg_addr, value=value, device_id=DEVICE_ID)
        except ModbusException as e:
            print(f"[-] Modbus error while writing register {reg_addr}: {e}")
            return False
        return not res.isError()


class BackupSupplyHandler(BaseHandler):
    """Backup Supply handler"""
    reg_addr = 43111

    def help(self):
        return (
            " backup state               - Get Backup Supply state\n"
            " backup set <value>         - Set new Backup Supply state (e.g. backup set on)"
        )

    def handle(self, verb, args):
        if verb == "state":
            print(f"[*] Reading Backup Supply value (register {self.reg_addr})...")
            value = self.read_register(self.reg_addr)
            if value is None:
                return
            print(f"[+] Received Backup Supply value: {'on' if value else 'off'}")
        elif verb == "set":
            if not args or args[0] not in ('on', 'off'):
                print("[-] Error: enter value.")
                return
            value = 0 if args[0] == 'off' else 1
            print(f"[+] Sending Backup Supply value '{value}'...")
            result = self.write_register(self.reg_addr, value)
            print(f"[{'+' if result else '-'}] Done.")
        else:
            print(f"[-] Backup: unsupported action '{verb}'. Use state/set.")


class BatteryReserveHandler(BaseHandler):
    """Battery Reserve handler"""
    reg_addr = 43024

    def help(self):
        return (
            " batres get                 - Get Battery Reserve value\n"
            " batres set <value>         - Set new Battery Reserve value"
        )

    def handle(self, verb, args):
        if verb == "get":
            print(f"[*] Reading Battery Reserve value (register {self.reg_addr})...")
            value = self.read_register(self.reg_addr)
            if value is None:
                return
            print(f"[+] Received Battery Reserve value: {value}")
        elif verb == "set":
            value = int(args[0])
            if not (0 <= value <= 100):
                print("[-] Error: enter a value between 0 and 100.")
                return
            print(f"[+] Sending Battery Reserve value '{value}'...")
            result = self.write_register(self.reg_addr, value)
            print(f"[{'+' if result else '-'}] Done.")
        else:
            print(f"[-] Battery Reserve: unsupported action '{verb}'. Use get/set.")


class DumpHandler(BaseHandler):
    """Register dump to a CSV file"""
    # This command takes its arguments directly, without an action word.
    takes_verb = False

    def help(self):
        return (
            " dump <start> <end> <file>  - Dump registers start..end (inclusive) to a CSV file\n"
            "                              (e.g. dump 43000 43099 dump_43000.csv)"
        )

    @staticmethod
    def _ascii(val):
        hi, lo = val >> 8, val & 0xFF
        return (chr(hi) if 32 <= hi <= 126 else '.') + (chr(lo) if 32 <= lo <= 126 else '.')

    def _read_block(self, address, count):
        """Read one block, retrying on failure. Returns a list of values or None."""
        for attempt in range(DUMP_RETRIES + 1):
            if attempt:
                sleep(DUMP_BLOCK_DELAY)
            try:
                res = self.client.read_holding_registers(address=address, count=count, device_id=DEVICE_ID)
            except ModbusException as e:
                print(f"[-] Modbus error at registers {address}-{address + count - 1}: {e}")
                continue
            if res.isError():
                print(f"[-] Device returned an error for registers {address}-{address + count - 1}: {res}")
                continue
            return res.registers
        return None

    def handle(self, args):
        if len(args) != 3:
            print("[-] Error: usage: dump <start> <end> <file>")
            return
        try:
            start, end = int(args[0]), int(args[1])
        except ValueError:
            print("[-] Error: start and end registers should be integers.")
            return
        if not (0 <= start <= end <= 0xFFFF):
            print("[-] Error: registers should satisfy 0 <= start <= end <= 65535.")
            return
        filename = args[2]

        total = end - start + 1
        blocks = total // DUMP_BLOCK_SIZE
        print(f"[*] Dumping registers {start}-{end} ({total} registers, {blocks} requests) into '{filename}'...")
        print("[*] Press Ctrl+C to stop the dump early; rows read so far are kept.")
        print(f"[*] Waiting {DUMP_BLOCK_DELAY} seconds before start...")
        sleep(DUMP_BLOCK_DELAY)

        failed = []
        written = 0
        try:
            with open(filename, 'w', newline='') as csvfile:
                writer = csv.writer(csvfile)
                writer.writerow(['Address', 'Decimal', 'Hex', 'ASCII'])

                addr = start
                while addr <= end:
                    count = min(DUMP_BLOCK_SIZE, end - addr + 1)
                    values = self._read_block(addr, count)
                    if values is None:
                        failed.append((addr, addr + count - 1))
                    else:
                        for i, val in enumerate(values):
                            writer.writerow([addr + i, val, f"0x{val:04X}", self._ascii(val)])
                        written += len(values)
                        csvfile.flush()
                        print(f"[+] Registers {addr}-{addr + count - 1} done ({written}/{total}).")
                    addr += count
                    if addr <= end:
                        sleep(DUMP_BLOCK_DELAY)
        except OSError as e:
            print(f"[-] Can't write file '{filename}': {e}")
            return
        except KeyboardInterrupt:
            print(f"\n[*] Dump stopped by user. {written} registers saved to '{filename}'.")
            return

        print(f"[+] Dump finished: {written}/{total} registers saved to '{filename}'.")
        if failed:
            ranges = ", ".join(f"{a}-{b}" for a, b in failed)
            print(f"[-] These ranges could not be read and are missing from the file: {ranges}")


class HVHandler(BaseHandler):
    """Overvoltage limits handler"""
    registers = {'1': 43090, '2': 43092, '3': 43452}

    def help(self):
        return (
            " hv get <1|2|3>             - Read value\n"
            " hv set <1|2|3> <value>     - Set new value (e.g.: hv set 1 258.0)"
        )

    def handle(self, verb, args):
        if not args:
            print("[-] Error: enter overvoltage limit number (1, 2 or 3).")
            return
            
        hv_num = args[0]
        if hv_num not in self.registers:
            print(f"[-] Error: unknown overvoltage limit HV{hv_num}. Available: 1, 2, 3.")
            return

        reg_addr = self.registers[hv_num]

        if verb == "get":
            print(f"[*] Reading HV{hv_num} (register {reg_addr})...")
            value = self.read_register(reg_addr)
            if value is None:
                return
            print(f"[+] Received HV{hv_num} value: {value / 10:.1f}V")
        elif verb == "set":
            if len(args) < 2:
                print(f"[-] Error: enter value for HV{hv_num}.")
                return
            try:
                val = float(args[1])
                print(f"[+] Writing value {val}V into register {reg_addr}...")
                result = self.write_register(reg_addr, int(val * 10))
                print(f"[{'+' if result else '-'}] Done.")
            except ValueError:
                print("[-] Error: Value should be a number.")
        else:
            print(f"[-] HV: unsupported action '{verb}'. Use get/set.")


class OffGridModeHandler(BaseHandler):
    """Off Grid Mode handler"""
    reg_addr = 43110
    mask = 0b100

    def help(self):
        return (
            " offgrid state              - Get Offgrid State\n"
            " offgrid set <state>        - Set new Offgrid State (e.g. offgrid set on)"
        )

    def handle(self, verb, args):
        if verb == "state":
            print(f"[*] Reading OffGrid State (register {self.reg_addr})...")
            value = self.read_register(self.reg_addr)
            if value is None:
                return
            state = (value & self.mask) == self.mask
            print(f"[+] Received OffGrid State: {'on' if state else 'off'}")
        elif verb == "set":
            if not args or args[0] not in ('on', 'off'):
                print("[-] Error: enter value.")
                return
            new_state = True if args[0] == 'on' else False
            value = self.read_register(self.reg_addr)
            if value is None:
                # Never write a bitmask register based on a failed read.
                print("[-] Offgrid: could not read current state, nothing written.")
                return
            state = (value & self.mask) == self.mask
            if state == new_state:
                print(f"[-] Offgrid: no changes in state.")
                return

            new_value = value ^ self.mask
            print(f"[+] Sending OffGrid State '{new_value}'...")
            result = self.write_register(self.reg_addr, new_value)
            print(f"[{'+' if result else '-'}] Done.")
        else:
            print(f"[-] Offgrid: unsupported action '{verb}'. Use state/set.")


class OverdischargeSOCHandler(BaseHandler):
    """Battery Overdischarge SOC handler"""
    reg_addr = 43011

    def help(self):
        return (
            " overdischarge get          - Get Battery Overdischarge SOC value\n"
            " overdischarge set <value>  - Set new Battery Overdischarge SOC value"
        )

    def handle(self, verb, args):
        if verb == "get":
            print(f"[*] Reading Overdischarge SOC value (register {self.reg_addr})...")
            value = self.read_register(self.reg_addr)
            if value is None:
                return
            print(f"[+] Received Overdischarge SOC value: {value}")
        elif verb == "set":
            value = int(args[0])
            if not (0 <= value <= 100):
                print("[-] Error: enter a value between 0 and 100.")
                return
            print(f"[+] Sending Overdischarge SOC value '{value}'...")
            result = self.write_register(self.reg_addr, value)
            print(f"[{'+' if result else '-'}] Done.")
        else:
            print(f"[-] Overdischarge SOC: unsupported action '{verb}'. Use get/set.")


class InverterCLI:
    def __init__(self, ip, port=502):
        self.ip = ip
        self.port = port
        self.client = None
        
        self.client = ModbusTcpClient(self.ip, port=self.port, timeout=TIMEOUT)
        if self.client.connect():
            print(f"[+] Connected to {self.ip}:{self.port}")
        else:
            print(f"[-] Can't connect to {self.ip}:{self.port}")
            sys.exit(1)
        
        self.routers = {
            "backup": BackupSupplyHandler(self.client),
            "batres": BatteryReserveHandler(self.client),
            "dump": DumpHandler(self.client),
            "hv": HVHandler(self.client),
            "offgrid": OffGridModeHandler(self.client),
            "overdischarge": OverdischargeSOCHandler(self.client),
        }

    def run(self):
        print("[*] Enter 'help' to get some usage information.")
        print("[*] Enter 'exit' or 'quit' to finish.\n")
        
        while True:
            try:
                cmd_line = input("cli> ").strip()
                if not cmd_line:
                    continue
                    
                if cmd_line.lower() in ['exit', 'quit', 'q']:
                    print("[*] Closing connection...")
                    if self.client:
                        self.client.close()
                    break
                    
                parts = shlex.split(cmd_line)
                noun = parts[0].lower()

                if noun == "help":
                    print("\n--- AVAILABLE COMMANDS ---")
                    print("[*] Commands format: <object> <action> <arguments> (e.g.: hv set 1 258.0)")
                    for name, handler in self.routers.items():
                        desc = handler.__doc__ or "No description"
                        print(f"\n[{name.upper()}] - {desc}")
                        if hasattr(handler, 'help'):
                            print(handler.help())
                    print("\n------------------------\n")
                    continue

                if noun not in self.routers:
                    print(f"[-] Unknown subject: '{noun}'. Available: {', '.join(self.routers.keys())}")
                    continue
                    
                handler = self.routers[noun]
                if not getattr(handler, 'takes_verb', True):
                    handler.handle(parts[1:])
                    continue

                if len(parts) < 2:
                    print(f"[-] Set action for '{noun}'. See help.")
                    continue

                verb = parts[1].lower()
                args = parts[2:]

                handler.handle(verb, args)
                
            except KeyboardInterrupt:
                print("\n[*] Keyboard interrupted (Ctrl+C). Closing connection...")
                if self.client:
                    self.client.close()
                break
            except EOFError:
                print("\n[*] End of input (Ctrl+D). Closing connection...")
                if self.client:
                    self.client.close()
                break
            except Exception as e:
                print(f"[-] Internal error: {e}")


if __name__ == '__main__':
    parser = argparse.ArgumentParser(
        description='Ginlong Solis inverter client',
        epilog='Example: python solis_cli.py 192.168.1.100',
    )
    parser.add_argument(
        'ip_addr',
        type=validate_ip,
        help='IP address of the inverter'
    )
    parser.add_argument("--port", type=int, default=502)
    args = parser.parse_args()
    app = InverterCLI(args.ip_addr, args.port)
    app.run()
