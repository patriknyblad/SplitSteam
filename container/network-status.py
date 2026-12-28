#!/usr/bin/python3
"""Tells Steam that the container is online.

Steam doesn't try the network to find out. It asks NetworkManager on the system
bus, and without an answer it says that there is no internet connection and can't
leave offline mode. The real NetworkManager needs root and wants to manage the
network, so this answers in its place: one wired connection that is always up.
If the internet is really down, Steam still notices when its connections fail.

GLib comes with Steam, so this uses it through ctypes instead of adding a package.
"""
import ctypes
import functools
import socket
import sys
from pathlib import Path

NAME = "org.freedesktop.NetworkManager"
ROOT = "/org/freedesktop/NetworkManager"
DEVICE, ACTIVE = f"{ROOT}/Devices/1", f"{ROOT}/ActiveConnection/1"
IP4, PROFILE = f"{ROOT}/IP4Config/1", f"{ROOT}/Settings/1"
UUID = "5b1a5a1e-0000-4000-8000-000000000001"


def quote(text):
    """Text for GVariant's notation."""
    return "'" + text.replace("\\", "\\\\").replace("'", "\\'") + "'"


def network():
    """Return the interface with the default route, its hardware address and IP."""
    name, mac, address = "eth0", "02:00:00:00:00:01", "10.0.2.100"
    try:
        for line in Path("/proc/net/route").read_text().splitlines()[1:]:
            fields = line.split()
            if fields[1] == "00000000":
                name = fields[0]
                mac = Path(f"/sys/class/net/{name}/address").read_text().strip()
                break
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
            probe.connect(("192.0.2.1", 9))  # only picks a route; sends nothing
            address = probe.getsockname()[0]
    except (OSError, IndexError):
        pass
    return name, mac, address


def build_objects(name, mac, address):
    """Return {path: {interface: {property: (type, value)}}}.

    The names and types are from NetworkManager's own interface files.
    """
    none = ("o", "'/'")
    empty = ("ao", "[]")
    yes, no = ("b", "true"), ("b", "false")

    def one(path):
        return "ao", f"[{quote(path)}]"

    def path(value):
        return "o", quote(value)

    def text(value):
        return "s", quote(value)

    def number(value):
        return "u", str(value)

    full = number(4)  # NM_CONNECTIVITY_FULL
    ip = {"Ip4Config": path(IP4), "Dhcp4Config": none,
          "Ip6Config": none, "Dhcp6Config": none}
    return {
        ROOT: {NAME: {
            "Devices": one(DEVICE), "AllDevices": one(DEVICE), "Checkpoints": empty,
            "NetworkingEnabled": yes, "WirelessEnabled": no, "WirelessHardwareEnabled": no,
            "WwanEnabled": no, "WwanHardwareEnabled": no, "WimaxEnabled": no,
            "WimaxHardwareEnabled": no, "RadioFlags": number(0),
            "ActiveConnections": one(ACTIVE), "PrimaryConnection": path(ACTIVE),
            "PrimaryConnectionType": text("802-3-ethernet"), "Metered": number(4),
            "ActivatingConnection": none, "Startup": no, "Version": text("1.46.0"),
            "VersionInfo": ("au", "[77824]"), "Capabilities": ("au", "[]"),
            "State": number(70),  # NM_STATE_CONNECTED_GLOBAL
            "Connectivity": full, "ConnectivityCheckAvailable": no,
            "ConnectivityCheckEnabled": no, "ConnectivityCheckUri": text(""),
            "GlobalDnsConfiguration": ("a{sv}", "{}")}},
        DEVICE: {
            f"{NAME}.Device": {
                "Udi": text(f"/sys/class/net/{name}"), "Path": text(""),
                "Interface": text(name), "IpInterface": text(name), "Driver": text("veth"),
                "DriverVersion": text(""), "FirmwareVersion": text(""),
                "Capabilities": number(3), "Ip4Address": number(0),
                "State": number(100),  # NM_DEVICE_STATE_ACTIVATED
                "StateReason": ("(uu)", "(100, 0)"), "ActiveConnection": path(ACTIVE), **ip,
                "Managed": yes, "Autoconnect": yes, "FirmwareMissing": no,
                "NmPluginMissing": no, "DeviceType": number(1),  # ethernet
                "AvailableConnections": one(PROFILE), "PhysicalPortId": text(""),
                "Mtu": number(1500), "Metered": number(4), "LldpNeighbors": ("aa{sv}", "[]"),
                "Real": yes, "Ip4Connectivity": full, "Ip6Connectivity": number(1),
                "InterfaceFlags": number(65539), "HwAddress": text(mac), "Ports": empty},
            f"{NAME}.Device.Wired": {
                "HwAddress": text(mac), "PermHwAddress": text(mac), "Speed": number(1000),
                "S390Subchannels": ("as", "[]"), "Carrier": yes}},
        ACTIVE: {f"{NAME}.Connection.Active": {
            "Connection": path(PROFILE), "SpecificObject": none, "Id": text("Wired"),
            "Uuid": text(UUID), "Type": text("802-3-ethernet"), "Devices": one(DEVICE),
            "State": number(2), "StateFlags": number(12), "Default": yes, "Default6": no, **ip,
            "Vpn": no, "Controller": none, "Master": none}},
        IP4: {f"{NAME}.IP4Config": {
            "Addresses": ("aau", "[]"),
            "AddressData": ("aa{sv}", f"[{{'address': <{quote(address)}>, 'prefix': <uint32 24>}}]"),
            "Gateway": text(""), "Routes": ("aau", "[]"), "RouteData": ("aa{sv}", "[]"),
            "Nameservers": ("au", "[]"), "NameserverData": ("aa{sv}", "[]"),
            "Domains": ("as", "[]"), "Searches": ("as", "[]"), "DnsOptions": ("as", "[]"),
            "DnsPriority": ("i", "100"), "WinsServers": ("au", "[]"),
            "WinsServerData": ("as", "[]")}},
        f"{ROOT}/Settings": {f"{NAME}.Settings": {
            "Connections": one(PROFILE), "Hostname": text(socket.gethostname()),
            "CanModify": no, "VersionId": ("t", "1")}},
        PROFILE: {f"{NAME}.Settings.Connection": {
            "Unsaved": no, "Flags": number(0), "Filename": text("")}},
    }


def variant(kind, value):
    """Write a value so that it keeps its type inside other values."""
    return f"<@{kind} {value}>"


def all_objects(objects):
    """The answer to GetManagedObjects, which NetworkManager's library asks first."""
    return "({%s},)" % ", ".join(
        "objectpath %s: {%s}" % (quote(path), ", ".join(
            "%s: {%s}" % (quote(interface), ", ".join(
                f"{quote(key)}: {variant(*value)}" for key, value in properties.items()))
            for interface, properties in interfaces.items()))
        for path, interfaces in objects.items())


# Questions with an answer, as {(interface, method): (input, output, answer)}.
# Requests to change something aren't here, so they are refused.
def build_methods(objects):
    settings = (f"({{'connection': {{'id': <'Wired'>, 'uuid': <{quote(UUID)}>, "
                "'type': <'802-3-ethernet'>}, '802-3-ethernet': {}},)")
    return {
        ("org.freedesktop.DBus.ObjectManager", "GetManagedObjects"):
            ("", "a{oa{sa{sv}}}", all_objects(objects)),
        (NAME, "GetDevices"): ("", "ao", f"([{quote(DEVICE)}],)"),
        (NAME, "GetAllDevices"): ("", "ao", f"([{quote(DEVICE)}],)"),
        (NAME, "GetPermissions"): ("", "a{ss}", "({},)"),
        (NAME, "CheckConnectivity"): ("", "u", "(4,)"),
        (NAME, "state"): ("", "u", "(70,)"),
        (f"{NAME}.Settings", "ListConnections"): ("", "ao", f"([{quote(PROFILE)}],)"),
        (f"{NAME}.Settings.Connection", "GetSettings"): ("", "a{sa{sv}}", settings),
    }


def describe(objects, methods):
    """The interfaces as D-Bus XML."""
    found = {"org.freedesktop.DBus.ObjectManager": {}}
    for interfaces in objects.values():
        found.update(interfaces)
    lines = ["<node>"]
    for interface, properties in found.items():
        lines.append(f'<interface name="{interface}">')
        for (owner, method), (takes, gives, _) in methods.items():
            if owner == interface:
                lines.append(f'<method name="{method}">')
                if takes:
                    lines.append(f'<arg type="{takes}" direction="in"/>')
                lines.append(f'<arg type="{gives}" direction="out"/></method>')
        for key, (kind, _) in properties.items():
            lines.append(f'<property name="{key}" type="{kind}" access="read"/>')
        lines.append("</interface>")
    return "\n".join([*lines, "</node>"])


# --- GLib -------------------------------------------------------------------

P, S = ctypes.c_void_p, ctypes.c_char_p
ON_CALL = ctypes.CFUNCTYPE(None, P, S, S, S, S, P, P, P)
ON_GET = ctypes.CFUNCTYPE(P, P, S, S, S, S, P, P)
ON_LOST = ctypes.CFUNCTYPE(None, P, S, P)


class Table(ctypes.Structure):
    _fields_ = [("call", ON_CALL), ("get", ON_GET), ("set", P), ("padding", P * 8)]


def load():
    glib = ctypes.CDLL("libgio-2.0.so.0")  # brings GLib and GObject with it
    for name, result, *arguments in (
            ("g_bus_get_sync", P, ctypes.c_int, P, P),
            ("g_variant_type_new", P, S),
            ("g_variant_parse", P, P, S, P, P, P),
            ("g_dbus_node_info_new_for_xml", P, S, P),
            ("g_dbus_node_info_lookup_interface", P, P, S),
            ("g_dbus_connection_register_object", ctypes.c_uint, P, S, P, P, P, P, P),
            ("g_dbus_method_invocation_return_value", None, P, P),
            ("g_bus_own_name_on_connection", ctypes.c_uint, P, S, ctypes.c_uint, P, ON_LOST, P, P),
            ("g_main_loop_new", P, P, ctypes.c_int),
            ("g_main_loop_run", None, P), ("g_main_loop_quit", None, P)):
        function = getattr(glib, name)
        function.restype, function.argtypes = result, arguments
    return glib


def serve():
    glib = load()
    objects = build_objects(*network())
    methods = build_methods(objects)

    @functools.cache
    def type_of(kind):
        return glib.g_variant_type_new(kind.encode())

    def value(kind, text):
        parsed = glib.g_variant_parse(type_of(kind), text.encode(),
                                      None, None, None)
        if not parsed:
            sys.exit(f"network-status: bad value for {kind}: {text}")
        return parsed

    # Find mistakes now, not when Steam asks.
    for interfaces in objects.values():
        for properties in interfaces.values():
            for each in properties.values():
                value(*each)
    for _, gives, answer in methods.values():
        value(f"({gives})", answer)

    @ON_CALL
    def call(_bus, _sender, _path, interface, method, _arguments, invocation, _data):
        _, gives, answer = methods[interface.decode(), method.decode()]
        glib.g_dbus_method_invocation_return_value(invocation, value(f"({gives})", answer))

    @ON_GET
    def get(_bus, _sender, path, interface, key, _error, _data):
        return value(*objects[path.decode()][interface.decode()][key.decode()])

    bus = glib.g_bus_get_sync(1, None, None)  # the system bus
    if not bus:
        sys.exit("network-status: can't reach the bus")
    xml = glib.g_dbus_node_info_new_for_xml(describe(objects, methods).encode(), None)
    table = Table(call, get)
    places = [("/org/freedesktop", "org.freedesktop.DBus.ObjectManager")]
    places += [(path, interface) for path, interfaces in objects.items() for interface in interfaces]
    for path, interface in places:
        info = glib.g_dbus_node_info_lookup_interface(xml, interface.encode())
        if not glib.g_dbus_connection_register_object(
                bus, path.encode(), info, ctypes.byref(table), None, None, None):
            sys.exit(f"network-status: can't offer {interface}")

    loop = glib.g_main_loop_new(None, 0)
    lost = ON_LOST(lambda _bus, _name, _data: glib.g_main_loop_quit(loop))
    glib.g_bus_own_name_on_connection(bus, NAME.encode(), 0, None, lost, None, None)
    glib.g_main_loop_run(loop)
    sys.exit("network-status: lost the name on the bus")


if __name__ == "__main__":
    serve()
