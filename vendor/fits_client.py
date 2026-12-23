"""Standard-library client and command-line interface for Fabrinet FITS SOAP.

The service exposes three operations (fn_Handshake, fn_Log, fn_Query), each
returning a ``Result`` string ("True"/"False") plus a ``Message`` string.
See README.md and "Fabrinet Web Service for ABU.pdf" for the protocol details.
"""

from __future__ import annotations

import argparse
import configparser
import os
import ssl
import sys
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence, Tuple, Union
from xml.sax.saxutils import escape


SOAP_NS = "http://schemas.xmlsoap.org/soap/envelope/"
OPERATION_NS = "http://tempuri.org/"
TEST_URL = "https://service-t.fabrinet.co.th/FBNFITSService/FBNFITSServices.svc"

# The PDF does not document the SOAPAction header. This is the standard WCF
# form; verify it against "<endpoint>?singleWsdl" before using a real service,
# and override with --soapaction / --interface if it differs.
DEFAULT_SOAPACTION_TEMPLATE = "http://tempuri.org/{interface_name}/{operation}"

# Body element order per operation, taken from the PDF's XML request examples
# (not its prose tables, which disagree: they say "product"/"serial_number").
OPERATION_FIELDS = {
    "fn_Handshake": (
        "project_id", "user_name", "user_password", "model", "operation",
        "revision", "serial",
    ),
    "fn_Log": (
        "project_id", "user_name", "user_password", "model", "operation",
        "revision", "parameters", "values", "fsp",
    ),
    "fn_Query": (
        "project_id", "user_name", "user_password", "model", "operation",
        "revision", "serial", "parameters", "fsp",
    ),
    # Same request fields as fn_Query, but the reply is a table (.NET DataSet),
    # not Result/Message. Field order taken from a captured sample request.
    "fn_Query_Table": (
        "project_id", "user_name", "user_password", "model", "operation",
        "revision", "serial", "parameters", "fsp",
    ),
}

COMMAND_OPERATION = {
    "handshake": "fn_Handshake",
    "log": "fn_Log",
    "query": "fn_Query",
    "query-table": "fn_Query_Table",
}


class FitsError(Exception):
    """Base exception for FITS client errors."""


class FitsTransportError(FitsError):
    """The SOAP request could not be delivered or the HTTP response failed."""


class FitsFault(FitsError):
    """The service returned a SOAP Fault."""


class FitsResponseError(FitsError):
    """The service returned malformed or incomplete XML."""


@dataclass
class FitsConfig:
    url: str
    project_id: str
    user_name: str
    user_password: str
    # Default revision. A call may pass its own `revision=` instead (it wins).
    revision: str = ""
    # `model` is NOT here on purpose: it is passed per call to handshake/log/query
    # so a single client can talk to several models.
    interface_name: str = "IFBNFITSServices"
    timeout: float = 30.0
    verify_ssl: bool = True


@dataclass
class FitsResult:
    ok: bool
    message: str
    raw_xml: str


@dataclass
class QueryResult(FitsResult):
    # Keys keep the FITS numeric prefix, e.g. {"1_Serial_no": "PCBA0001"}.
    fields: Dict[str, str] = field(default_factory=dict)


@dataclass
class TableResult:
    """Reply of fn_Query_Table: a list of rows, each a {column: value} dict."""
    rows: List[Dict[str, str]]
    raw_xml: str

    @property
    def ok(self) -> bool:
        # The reply has no Result flag; a SOAP Fault raises instead.
        return True


# --------------------------------------------------------------------------- #
# Response parsing
# --------------------------------------------------------------------------- #

def _local_name(tag: str) -> str:
    """Strip both the "{ns}" ElementTree prefix and any "ns:" text prefix."""
    return tag.split("}")[-1].split(":")[-1]


def _find_text(root: ET.Element, name: str) -> Optional[str]:
    for element in root.iter():
        if _local_name(element.tag) == name:
            return element.text or ""
    return None


def _split_result_fields(message: str, fsp: str) -> Dict[str, str]:
    """Parse a successful fn_Query message ("1_Serial_no:PCBA0001, 2_Wo:X")."""
    fields: Dict[str, str] = {}
    for item in message.split(fsp):
        item = item.strip()
        if ":" in item:
            key, value = item.split(":", 1)
            fields[key.strip()] = value.strip()
    return fields


def _parse_response(xml: str, query: bool = False, fsp: str = ",") -> FitsResult:
    try:
        root = ET.fromstring(xml)
    except (ET.ParseError, ValueError) as exc:
        raise FitsResponseError("Malformed SOAP response: {}".format(exc)) from exc

    for element in root.iter():
        if _local_name(element.tag) == "Fault":
            raise FitsFault(_find_text(element, "faultstring") or "Unknown SOAP fault")

    result_text = _find_text(root, "Result")
    if result_text is None:
        raise FitsResponseError("SOAP response is missing Result")
    message = _find_text(root, "Message") or ""
    ok = result_text.strip().lower() == "true"
    if not query:
        return FitsResult(ok=ok, message=message, raw_xml=xml)

    # On failure the message is a free-text error, not "key:value" data, so it
    # must not be parsed into fields (its colons would produce junk entries).
    fields = _split_result_fields(message, fsp) if ok else {}
    return QueryResult(ok=ok, message=message, raw_xml=xml, fields=fields)


def _parse_table_response(xml: str) -> TableResult:
    """Parse the DataSet diffgram of fn_Query_Table into a list of row dicts."""
    try:
        root = ET.fromstring(xml)
    except (ET.ParseError, ValueError) as exc:
        raise FitsResponseError("Malformed SOAP response: {}".format(exc)) from exc

    for element in root.iter():
        if _local_name(element.tag) == "Fault":
            raise FitsFault(_find_text(element, "faultstring") or "Unknown SOAP fault")

    diffgram = next(
        (e for e in root.iter() if _local_name(e.tag) == "diffgram"), None
    )
    if diffgram is None:
        raise FitsResponseError("fn_Query_Table response has no diffgram (table data)")

    rows: List[Dict[str, str]] = []
    # diffgram > <DataSet name> > <row> ... ; an empty result has no row elements.
    for dataset in diffgram:
        for row in dataset:
            rows.append({_local_name(col.tag): (col.text or "") for col in row})
    return TableResult(rows=rows, raw_xml=xml)


# --------------------------------------------------------------------------- #
# Client
# --------------------------------------------------------------------------- #

class FitsClient:
    def __init__(self, config: FitsConfig, soapaction_override: Optional[str] = None):
        self.config = config
        # A full SOAPAction, or a template using {interface_name}/{operation}.
        self.soapaction_override = soapaction_override

    # -- request building --------------------------------------------------- #

    def _base_fields(self, model: str) -> Dict[str, str]:
        return {
            "project_id": self.config.project_id,
            "user_name": self.config.user_name,
            "user_password": self.config.user_password,
            "model": model,
        }

    @staticmethod
    def _joined(value: Union[str, Sequence[str]], fsp: str) -> str:
        if isinstance(value, str):
            return value
        return fsp.join(str(item) for item in value)

    def _revision(self, revision: Optional[str]) -> str:
        """The per-call revision if given, else the configured default."""
        value = revision if revision is not None else self.config.revision
        if not value:
            raise FitsError(
                "revision is not set: pass revision=... or set it in the config"
            )
        return value

    def handshake_fields(
        self, model: str, operation: str, serial: str, revision: Optional[str] = None
    ) -> Dict[str, str]:
        fields = self._base_fields(model)
        fields.update(operation=operation, revision=self._revision(revision), serial=serial)
        return fields

    def log_fields(
        self, model: str, operation: str, parameters, values, fsp: str = ",",
        revision: Optional[str] = None,
    ) -> Dict[str, str]:
        fields = self._base_fields(model)
        fields.update(
            operation=operation,
            revision=self._revision(revision),
            parameters=self._joined(parameters, fsp),
            values=self._joined(values, fsp),
            fsp=fsp,
        )
        return fields

    def query_fields(
        self, model: str, operation: str, serial: str, parameters, fsp: str = ",",
        revision: Optional[str] = None,
    ) -> Dict[str, str]:
        fields = self._base_fields(model)
        fields.update(
            operation=operation,
            revision=self._revision(revision),
            serial=serial,
            parameters=self._joined(parameters, fsp),
            fsp=fsp,
        )
        return fields

    def action_for(self, operation: str) -> str:
        template = self.soapaction_override or DEFAULT_SOAPACTION_TEMPLATE
        return template.format(
            interface_name=self.config.interface_name, operation=operation
        )

    def build_envelope(self, op: str, body_fields: dict) -> str:
        if op not in OPERATION_FIELDS:
            raise ValueError("Unsupported FITS operation: {}".format(op))
        missing = [name for name in OPERATION_FIELDS[op] if name not in body_fields]
        if missing:
            raise ValueError("Missing body fields: {}".format(", ".join(missing)))
        lines = [
            '<?xml version="1.0"?>',
            '<x:Envelope xmlns:x="{}" xmlns:tem="{}">'.format(SOAP_NS, OPERATION_NS),
            "  <x:Header/>",
            "  <x:Body>",
            "    <tem:{}>".format(op),
        ]
        for name in OPERATION_FIELDS[op]:
            value = escape(str(body_fields[name]))
            lines.append("      <tem:{0}>{1}</tem:{0}>".format(name, value))
        lines.extend([
            "    </tem:{}>".format(op),
            "  </x:Body>",
            "</x:Envelope>",
        ])
        return "\n".join(lines)

    # -- transport -------------------------------------------------------- #

    def _post(self, action: str, xml: str) -> str:
        request = urllib.request.Request(
            self.config.url,
            data=xml.encode("utf-8"),
            headers={
                "Content-Type": "text/xml; charset=utf-8",
                "SOAPAction": action,
            },
            method="POST",
        )
        context = None
        if not self.config.verify_ssl:
            print("WARNING: TLS certificate verification is disabled.", file=sys.stderr)
            context = ssl._create_unverified_context()
        try:
            with urllib.request.urlopen(
                request, timeout=self.config.timeout, context=context
            ) as response:
                return response.read().decode("utf-8")
        except urllib.error.HTTPError as exc:
            # WCF often returns a useful SOAP Fault inside an HTTP 4xx/5xx body.
            try:
                error_xml = exc.read().decode("utf-8")
            except (UnicodeDecodeError, OSError):
                error_xml = ""
            if error_xml:
                try:
                    _parse_response(error_xml)
                except FitsFault:
                    raise
                except FitsResponseError:
                    pass
            raise FitsTransportError(
                "HTTP error {}: {}".format(exc.code, exc.reason)
            ) from exc
        except urllib.error.URLError as exc:
            raise FitsTransportError("Network error: {}".format(exc.reason)) from exc
        except (OSError, TimeoutError) as exc:
            raise FitsTransportError("Transport error: {}".format(exc)) from exc

    # -- operations ------------------------------------------------------ #

    def send(
        self, op: str, fields: Dict[str, str], query: bool = False, fsp: str = ","
    ) -> FitsResult:
        """Build the envelope for ``op``, POST it, and parse the response."""
        xml = self.build_envelope(op, fields)
        return _parse_response(
            self._post(self.action_for(op), xml), query=query, fsp=fsp
        )

    def handshake(
        self, model: str, operation: str, serial: str, revision: Optional[str] = None
    ) -> FitsResult:
        return self.send(
            "fn_Handshake", self.handshake_fields(model, operation, serial, revision)
        )

    def log(
        self, model: str, operation: str, parameters, values, fsp: str = ",",
        revision: Optional[str] = None,
    ) -> FitsResult:
        return self.send(
            "fn_Log",
            self.log_fields(model, operation, parameters, values, fsp, revision),
        )

    def query(
        self, model: str, operation: str, serial: str, parameters, fsp: str = ",",
        revision: Optional[str] = None,
    ) -> QueryResult:
        result = self.send(
            "fn_Query",
            self.query_fields(model, operation, serial, parameters, fsp, revision),
            query=True,
            fsp=fsp,
        )
        assert isinstance(result, QueryResult)
        return result


    def query_table_fields(
        self, model: str, operation: str, serial: str, parameters, fsp: str = ",",
        revision: Optional[str] = None,
    ) -> Dict[str, str]:
        return self.query_fields(model, operation, serial, parameters, fsp, revision)

    def query_table(
        self, model: str, operation: str, serial: str, parameters, fsp: str = ",",
        revision: Optional[str] = None,
    ) -> TableResult:
        """fn_Query_Table: ``parameters`` is e.g. "get_wip_operation,<workorder>,<part_no>"."""
        fields = self.query_table_fields(model, operation, serial, parameters, fsp, revision)
        xml = self.build_envelope("fn_Query_Table", fields)
        return _parse_table_response(self._post(self.action_for("fn_Query_Table"), xml))


# --------------------------------------------------------------------------- #
# CLI
# --------------------------------------------------------------------------- #

def _add_common_flags(parser: argparse.ArgumentParser, suppress_defaults: bool = False) -> None:
    # Subparsers use SUPPRESS so a flag given only at the top level is not
    # overwritten by the subparser's own (unset) copy of that flag.
    default = argparse.SUPPRESS if suppress_defaults else None
    parser.add_argument("--url", default=default)
    parser.add_argument("--project-id", default=default)
    parser.add_argument("--user", default=default)
    parser.add_argument("--password", default=default)
    parser.add_argument("--revision", default=default)
    parser.add_argument("--config", default=default)
    parser.add_argument("--interface", default=default)
    parser.add_argument("--timeout", type=float, default=default)
    parser.add_argument("--insecure", action="store_true", default=default)
    parser.add_argument("--dry-run", action="store_true", default=default)
    parser.add_argument(
        "--machine", action="store_true", default=default,
        help="print OK=/MESSAGE=/FIELD:.../ERROR= lines instead of human-readable text",
    )
    parser.add_argument(
        "--soapaction", default=default,
        help="full SOAPAction, or a template using {interface_name} and {operation}",
    )


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Fabrinet FITS SOAP client")
    _add_common_flags(parser)
    subparsers = parser.add_subparsers(dest="command", required=True)

    def command(name: str, help_text: str) -> argparse.ArgumentParser:
        sub = subparsers.add_parser(name, help=help_text)
        # Accept the global flags after the subcommand too (handy on Windows).
        _add_common_flags(sub, suppress_defaults=True)
        sub.add_argument("--operation", default="2000")
        # `model` changes often, so it is required on every call, never from config.
        sub.add_argument("--model", required=True)
        return sub

    handshake = command("handshake", "check whether a serial may run an operation")
    handshake.add_argument("--serial", required=True)

    log = command("log", "save operation data")
    log.add_argument("--parameters", required=True)
    log.add_argument("--values", required=True)
    log.add_argument("--fsp", default=",")

    query = command("query", "query operation data")
    query.add_argument("--serial", required=True)
    query.add_argument("--parameters", required=True)
    query.add_argument("--fsp", default=",")

    qtable = command("query-table", "fn_Query_Table: query that returns a table of rows")
    qtable.add_argument("--serial", required=True)
    qtable.add_argument("--parameters", required=True)
    qtable.add_argument("--fsp", default=",")
    return parser


def _ini_values(path: str) -> Dict[str, str]:
    parser = configparser.ConfigParser()
    if os.path.isfile(path):
        try:
            with open(path, "r", encoding="utf-8") as handle:
                parser.read_file(handle)
        except (OSError, configparser.Error) as exc:
            raise FitsError("Cannot read config {!r}: {}".format(path, exc)) from exc
    return dict(parser["fits"]) if parser.has_section("fits") else {}


def _as_bool(value: object, default: bool) -> bool:
    if value is None:
        return default
    if isinstance(value, bool):
        return value
    return str(value).strip().lower() in ("1", "true", "yes", "on")


def _resolve_config(args: argparse.Namespace) -> FitsConfig:
    ini = _ini_values(getattr(args, "config", None) or "fits_config.ini")

    # key -> (CLI attribute, environment variable)
    sources = {
        "url": ("url", "FITS_URL"),
        "project_id": ("project_id", "FITS_PROJECT_ID"),
        "user_name": ("user", "FITS_USER"),
        "user_password": ("password", "FITS_PASSWORD"),
        "revision": ("revision", "FITS_REVISION"),
    }
    values = {
        key: (getattr(args, cli, None) or os.environ.get(env) or ini.get(key))
        for key, (cli, env) in sources.items()
    }
    missing = [key for key, value in values.items() if not value]
    if missing:
        raise FitsError("Missing configuration: {}".format(", ".join(sorted(missing))))

    interface = getattr(args, "interface", None) or ini.get("interface_name") or "IFBNFITSServices"

    timeout_value = getattr(args, "timeout", None)
    if timeout_value is None:
        timeout_value = ini.get("timeout", "30")
    try:
        timeout = float(timeout_value)
    except (TypeError, ValueError) as exc:
        raise FitsError("timeout must be a number, got {!r}".format(timeout_value)) from exc

    verify_ssl = _as_bool(ini.get("verify_ssl"), True) and not getattr(args, "insecure", False)

    return FitsConfig(
        interface_name=interface, timeout=timeout, verify_ssl=verify_ssl, **values
    )


def _request_for_args(client: FitsClient, args: argparse.Namespace) -> Tuple[str, Dict[str, str]]:
    if args.command == "handshake":
        return "fn_Handshake", client.handshake_fields(
            args.model, args.operation, args.serial
        )
    if args.command == "log":
        return "fn_Log", client.log_fields(
            args.model, args.operation, args.parameters, args.values, args.fsp
        )
    if args.command == "query-table":
        return "fn_Query_Table", client.query_table_fields(
            args.model, args.operation, args.serial, args.parameters, args.fsp
        )
    return "fn_Query", client.query_fields(
        args.model, args.operation, args.serial, args.parameters, args.fsp
    )


def _machine_escape(value: str) -> str:
    # Order matters: backslash first, so a real "\n" byte and the two-char
    # literal "\n" decode unambiguously on the reading side.
    return value.replace("\\", "\\\\").replace("\n", "\\n").replace("\r", "\\r")


def main(argv: Optional[Sequence[str]] = None) -> int:
    args = _build_parser().parse_args(argv)
    machine = getattr(args, "machine", False)
    try:
        config = _resolve_config(args)
        client = FitsClient(config, soapaction_override=getattr(args, "soapaction", None))
        op, fields = _request_for_args(client, args)

        if getattr(args, "dry_run", False):
            print("URL: {}".format(config.url))
            print("SOAPAction: {}".format(client.action_for(op)))
            print(client.build_envelope(op, fields))
            return 0

        if args.command == "query-table":
            table = _parse_table_response(
                client._post(client.action_for(op), client.build_envelope(op, fields))
            )
            if machine:
                print("OK=true")
                print("ROWS={}".format(len(table.rows)))
                for i, row in enumerate(table.rows, 1):
                    for key, value in row.items():
                        print("ROW.{}.{}={}".format(i, key, _machine_escape(value)))
            else:
                print("rows: {}".format(len(table.rows)))
                for i, row in enumerate(table.rows, 1):
                    print("[{}] ".format(i) + ", ".join(
                        "{}={}".format(k, v) for k, v in row.items()))
            return 0

        result = client.send(op, fields, query=(args.command == "query"))
        if machine:
            print("OK={}".format("true" if result.ok else "false"))
            print("MESSAGE={}".format(_machine_escape(result.message)))
            if isinstance(result, QueryResult):
                for key, value in result.fields.items():
                    print("FIELD:{}={}".format(key, _machine_escape(value)))
        else:
            print("ok: {}".format(result.ok))
            print("message: {}".format(result.message))
            if isinstance(result, QueryResult):
                print("fields:")
                for key, value in result.fields.items():
                    print("  {}: {}".format(key, value))
        return 0 if result.ok else 2
    except FitsError as exc:
        if machine:
            print("ERROR={}".format(_machine_escape(str(exc))), file=sys.stderr)
        else:
            print("error: {}".format(exc), file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
