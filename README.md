# Solis Modbus CLI

An interactive command-line tool for reading and changing settings on a Ginlong Solis inverter over Modbus TCP.

It can:

- read and set the three overvoltage limits (HV1–HV3)
- read and switch the Backup Supply on or off
- read and switch Off-Grid mode on or off

> **Warning:** This tool writes directly to inverter registers. Wrong values can change how your inverter behaves or take it out of grid compliance. Check that the values are allowed for your model and local grid rules before you write them, and use the tool at your own risk.

## Requirements

- Python 3.10 or newer
- An inverter (or a Modbus TCP gateway / data logger connected to it) reachable over the network, with Modbus TCP enabled (default port `502`)
- [pymodbus](https://pypi.org/project/pymodbus/) `>=3.16.2,<4` (installed from `requirements.txt`)

## Installation

```bash
git clone git@github.com:dym/solis-modbus-cli.git
cd solis-modbus-cli

python3 -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate

pip install -r requirements.txt
```

## Usage

Start the CLI with the inverter's IP address:

```bash
python solis_modbus_cli.py 192.168.1.100
```

Use `--port` if your device listens on a port other than 502:

```bash
python solis_modbus_cli.py 192.168.1.100 --port 8899
```

Once it connects, you get a `cli>` prompt. Commands follow the format:

```
<object> <action> [arguments]
```

Type `help` to list the commands, and `exit`, `quit`, `q`, Ctrl+C or Ctrl+D to close the connection and leave.

### Commands

| Command | Description |
| --- | --- |
| `hv get <1\|2\|3>` | Read overvoltage limit HV1, HV2 or HV3 (in volts) |
| `hv set <1\|2\|3> <value>` | Set an overvoltage limit, in volts (e.g. `258.0`) |
| `backup state` | Show whether Backup Supply is on or off |
| `backup set <on\|off>` | Turn Backup Supply on or off |
| `offgrid state` | Show whether Off-Grid mode is on or off |
| `offgrid set <on\|off>` | Turn Off-Grid mode on or off |

### Example session

```
$ python solis_modbus_cli.py 192.168.1.100
[+] Connected to 192.168.1.100:502
[*] Enter 'help' to get some usage information.
[*] Enter 'exit' or 'quit' to finish.

cli> hv get 1
[*] Reading HV1 (register 43090)...
[+] Received HV1 value: 253.0V
cli> hv set 1 258.0
[+] Writing value 258.0V into register 43090...
[+] Done.
cli> offgrid state
[*] Reading OffGrid State (register 43110)...
[+] Received OffGrid State: off
cli> quit
[*] Closing connection...
```

## Registers used

All registers are holding registers on Modbus device ID `1`.

| Setting | Register | Notes |
| --- | --- | --- |
| HV1 overvoltage limit | 43090 | Value in 0.1 V units (2580 = 258.0 V) |
| HV2 overvoltage limit | 43092 | Value in 0.1 V units |
| HV3 overvoltage limit | 43452 | Value in 0.1 V units |
| Off-Grid mode | 43110 | Bit 2 (`0b100`); other bits are kept as they are |
| Backup Supply | 43111 | `0` = off, `1` = on |

Register addresses can differ between Solis models and firmware versions, so check them against the Modbus documentation for your inverter.

## Configuration

These constants at the top of `solis_modbus_cli.py` can be changed:

- `DEVICE_ID` (default `1`): the Modbus unit/device ID of the inverter
- `TIMEOUT` (default `3`): connection and request timeout, in seconds

## Troubleshooting

- **`Can't connect to <ip>:<port>`:** check the IP address and port, that Modbus TCP is enabled on the inverter or data logger, and that no firewall blocks the port.
- **`Modbus error while reading register ...`:** the device didn't answer in time or the connection dropped. Try again, or raise `TIMEOUT`.
- **`Device returned an error for register ...`:** the inverter rejected the request. The register may not exist on your model, or `DEVICE_ID` may be wrong.
